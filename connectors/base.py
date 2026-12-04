"""Connector contract. A connector wraps one external system behind a uniform surface:

  name, system, auth_mode        who it talks to and how it authenticates
  capabilities()                 operations grouped as triggers, reads, writes and reversals
  call(operation, params)        run one operation; reads and triggers are free, writes and reversals need allow_write=True
  health()                       reachability with latency, plus the last structured error seen
  ConnectorError                 system message class and number, retryable flag (SAP message ID/NUMBER, Maximo reasonCode, HTTP status)

Every write declares its reversal: the name of a reversal operation on the same connector, or a "manual: ..." note when the
system offers no API to undo it. Nothing here decides anything: policy, approval and execution stay in the agent."""
import dataclasses
import datetime as dt
import re
import time
from typing import Any, Callable, Optional

GROUPS = ("triggers", "reads", "writes", "reversals")
MANUAL = "manual:"


HOST_KW = re.compile(r"""(?i)\b(host\s*=\s*)(['"]?)[^'",)\s]+\2""")
URL_HOST = re.compile(r"(?i)\b([a-z][a-z0-9+.\-]*://)[^\s/'\"?#)]+")
IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b")


def scrub(text):
    """Hostnames and IP addresses out of error and health text (requests embeds host='...' and full URLs in connection errors)."""
    text = HOST_KW.sub(lambda m: f"{m.group(1)}{m.group(2)}<host>{m.group(2)}", str(text))
    text = URL_HOST.sub(lambda m: m.group(1) + "<host>", text)
    return IPV4.sub("<host>", text)


class ConnectorError(Exception):
    """A failure in the vocabulary of the target system. message_class/message_number are SAP T100 ID and NUMBER, a Maximo
    reasonCode split into prefix and number, or CONNECTOR for failures raised by the framework itself."""

    def __init__(self, system, message_class, message_number, message, retryable=False, status=None):
        message = scrub(message)
        super().__init__(f"{system} {message_class} {message_number}: {message}")
        self.system, self.message_class, self.message_number = system, message_class, str(message_number)
        self.message, self.retryable, self.status = message, bool(retryable), status

    def as_dict(self):
        return {"system": self.system, "message_class": self.message_class, "message_number": self.message_number,
                "message": self.message, "retryable": self.retryable, "status": self.status}


@dataclasses.dataclass(frozen=True)
class Operation:
    name: str
    group: str
    summary: str
    handler: Callable[..., Any]
    params: dict = dataclasses.field(default_factory=dict)  # parameter name -> description
    required: tuple = ()
    reversal: Optional[str] = None  # writes: reversal operation name, or "manual: ..."
    reverses: Any = ()  # reversals: the write(s) this undoes (a name or a tuple of names)
    example: dict = dataclasses.field(default_factory=dict)  # parameters the console's test-call button starts with (reads)
    sample: Any = None  # {"request": {...}, "response": {...}} or a callable returning it; unmasked, the console masks it

    def __post_init__(self):
        if self.group not in GROUPS:
            raise ValueError(f"Unknown capability group {self.group!r}; expected one of {GROUPS}")
        reverses = (self.reverses,) if isinstance(self.reverses, str) else tuple(self.reverses or ())
        object.__setattr__(self, "reverses", reverses)

    def describe(self):
        return {"name": self.name, "group": self.group, "summary": self.summary, "params": dict(self.params), "required": list(self.required),
                "reversal": self.reversal, "reverses": list(self.reverses), "example": dict(self.example)}


@dataclasses.dataclass
class Health:
    healthy: bool
    latency_ms: int
    detail: str
    checked_at: str
    last_error: Optional[dict] = None

    def as_dict(self):
        return dataclasses.asdict(self)


@dataclasses.dataclass
class CallResult:
    ok: bool
    operation: str
    latency_ms: int
    data: Any = None


class Connector:
    name = "connector"
    system = ""        # SAP, MAXIMO, SUPPLIER, NOTIFY ...
    auth_mode = "none"
    description = ""

    def __init__(self):
        self.last_error = None
        self._ops = {o.name: o for o in self.operations()}

    # ---- surface a subclass provides
    def operations(self):
        raise NotImplementedError

    def _probe(self):
        """Cheapest read that proves the system answers. Returns a short detail string or raises."""
        raise NotImplementedError

    def translate(self, exc):
        """Map a client exception to a ConnectorError. Adapters override this with the system's own vocabulary."""
        return ConnectorError(self.system, "CONNECTOR", "UNEXPECTED", f"{type(exc).__name__}: {exc}"[:300])

    # ---- shared behaviour
    def capabilities(self):
        out = {g: [] for g in GROUPS}
        for op in self._ops.values():
            out[op.group].append(op.describe())
        return out

    def operation(self, name):
        op = self._ops.get(name)
        if op is None:
            raise ConnectorError(self.system, "CONNECTOR", "UNKNOWN_OPERATION", f"{self.name} has no operation {name!r}")
        return op

    def sample(self, name):
        s = self.operation(name).sample
        return (s() if callable(s) else s) or {}

    def validate(self):
        """Contract problems of this connector: a write without a reversal, a reversal that points nowhere."""
        problems = []
        for op in self._ops.values():
            if op.group == "writes":
                if not op.reversal:
                    problems.append(f"{op.name}: write declares no reversal")
                elif not op.reversal.startswith(MANUAL) and (op.reversal not in self._ops or self._ops[op.reversal].group != "reversals"):
                    problems.append(f"{op.name}: reversal {op.reversal!r} is not a reversal operation of {self.name}")
            if op.group == "reversals":
                if not op.reverses:
                    problems.append(f"{op.name}: reversal names no write it reverses")
                for w in op.reverses:
                    if w not in self._ops or self._ops[w].group != "writes":
                        problems.append(f"{op.name}: reverses {w!r}, which is not a write of {self.name}")
        return problems

    def call(self, operation, params=None, allow_write=False):
        """Caller mistakes (unknown operation, blocked write, bad parameters) raise without touching last_error: that field is for the system's own failures."""
        op = self.operation(operation)
        params = dict(params or {})
        if op.group in ("writes", "reversals") and not allow_write:
            raise ConnectorError(self.system, "CONNECTOR", "WRITE_BLOCKED", f"{op.name} is a {op.group[:-1]} and needs allow_write=True")
        missing = [p for p in op.required if params.get(p) in (None, "")]
        if missing:
            raise ConnectorError(self.system, "CONNECTOR", "BAD_PARAMS", f"{op.name} needs {', '.join(missing)}")
        t0 = time.perf_counter()
        try:
            data = op.handler(**params)
        except ConnectorError as e:
            raise self._record(e)
        except TypeError as e:  # unexpected keyword: the caller sent a parameter the operation does not take
            raise ConnectorError(self.system, "CONNECTOR", "BAD_PARAMS", f"{op.name}: {e}")
        except Exception as e:  # noqa: BLE001
            raise self._record(self.translate(e)) from e
        return CallResult(True, op.name, int((time.perf_counter() - t0) * 1000), data)

    def _record(self, err):
        self.last_error = {**err.as_dict(), "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
        return err

    def health(self):
        t0 = time.perf_counter()
        try:
            detail, ok = self._probe(), True
        except ConnectorError as e:
            detail, ok = e.message, False
            self._record(e)
        except Exception as e:  # noqa: BLE001
            err = self._record(self.translate(e))
            detail, ok = err.message, False
        return Health(ok, int((time.perf_counter() - t0) * 1000), scrub(detail)[:300], dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), self.last_error)


def network_error(system, exc):
    """A retryable NETWORK/UNREACHABLE error when exc is a connection failure or timeout, else None."""
    try:
        import requests
    except ImportError:  # pragma: no cover
        return None
    if isinstance(exc, (requests.exceptions.ConnectionError, requests.exceptions.Timeout)):
        return ConnectorError(system, "NETWORK", "UNREACHABLE", f"{type(exc).__name__}: {str(exc)[:200]}", retryable=True)
    return None


RETRYABLE_HTTP = {429, 500, 502, 503, 504}
