"""One clock for timestamps the agent writes (audit, decisions, proposals, execution steps). Real time unless a caller freezes it,
which the demo-week seeder does to spread a believable week of decisions over several days. Never used for SAP posting dates."""
import datetime as dt

_fixed = None


def now():
    return _fixed or dt.datetime.now(dt.timezone.utc)


def iso(ms=False):
    return now().isoformat(timespec="milliseconds" if ms else "seconds")


def freeze(t):
    global _fixed
    _fixed = t


def thaw():
    global _fixed
    _fixed = None
