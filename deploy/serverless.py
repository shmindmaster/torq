"""Torq on AWS Lambda: the same console and bundled mocks as the container, in one process, with their state in S3.

A Lambda copy is paused between requests and can be replaced at any time, so nothing may live only in its memory or disk:
  * the runtime files, data files and both mocks' state are one S3 object (deploy/shared_state.py);
  * a change is saved before its response is sent;
  * the live-execution page's background run is a second, asynchronous call of this function, not a thread;
  * the timed data reset happens on the first request after RESET_MINUTES.

Run by deploy/entrypoint.sh, which starts the product UI (Next.js) beside it. Needs TORQ_STATE_BUCKET."""
import importlib.util
import json
import os
import secrets
import shutil
import sys
import threading
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(HERE)
sys.path.insert(0, LAB)
sys.path.insert(0, HERE)

from shared_state import Conflict, Lock, S3Store, pack, unpack  # noqa: E402

WORKER_PATH = "/api/_worker"
WORKER_TRIES = 15  # each waits up to 20 s for the lock
STATE_KEY = "state.tar.gz"
SHARED = "runtime/_shared.json"
STATE_PATHS = ("runtime", "data", "sap_connector/state.json", "maximo_connector/state.json")


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(LAB, path))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Hosted:
    """The console, the two mocks and the shared copy of their state."""

    def __init__(self, store, console_port=8765, sap_port=8702, maximo_port=8701, invoke=None, reset_minutes=30, root=LAB):
        from agent.config import Config
        from agent.orchestrator import Orchestrator
        from console.live import service

        os.environ.setdefault("USER", "torq")  # Lambda runs as a user with no name; the audit log asks for one
        self.store, self.root, self.invoke, self.reset_seconds = store, root, invoke, reset_minutes * 60
        self.service, self.etag, self.writing, self.stepping = service, None, False, False
        self.mutex = threading.RLock()
        runtime = os.path.join(root, "runtime")
        os.makedirs(runtime, exist_ok=True)
        data = os.path.join(root, "data")
        sys.path.insert(0, data)
        maximo = _module("torq_maximo", "maximo_connector/server.py")
        sap = _module("torq_sap", "sap_connector/server.py")
        self.maximo_srv = maximo.make_server(maximo_port, os.path.join(root, "maximo_connector", "state.json"), data, reset=True)
        self.sap_srv = sap.make_server(sap_port, os.path.join(root, "sap_connector", "state.json"), data, reset=True, regenerate=False)
        for s in (self.maximo_srv, self.sap_srv):
            threading.Thread(target=s.serve_forever, daemon=True).start()
        cfg = Config(runtime_dir=runtime, sap_base=f"http://127.0.0.1:{self.sap_srv.server_address[1]}",
                     maximo_base=f"http://127.0.0.1:{self.maximo_srv.server_address[1]}", sap_mode="")
        self.orch = Orchestrator(cfg, allow_real_execute=False)
        update = self.orch.executor.on_update

        def checkpoint(p):  # pollers on other copies see each step of a live run; other changes are saved once, at the end
            update(p)
            if self.stepping:
                self.save()
        self.orch.executor.on_update = checkpoint
        self.orch.hosted = self
        service.SPAWN = lambda orch, *a: orch.hosted.spawn(orch, *a)
        self.console = self._console(console_port)
        if not self.load():  # no lock when there is a state: a new copy must be able to start during another copy's long run
            with Lock(self.store, wait=60):
                if not self.load():
                    self.reset()

    # ------------------------------------------------------------ state
    def _shared(self):
        try:
            with open(os.path.join(self.root, SHARED), encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return {}

    def save(self):
        shared = {"reset_at": self.reset_at, "runs": self.service.RUNS, "fault": getattr(self.orch, "fault", None),
                  "sap_failures": self.sap_srv.state.failures, "maximo_failures": self.maximo_srv.state.failures}
        with open(os.path.join(self.root, SHARED), "w", encoding="utf-8") as f:
            json.dump(shared, f)
        for s in (self.sap_srv, self.maximo_srv):
            with s.state.lock:
                s.state.save()
        # Conditional as well as locked: a save never silently replaces a copy this one has not seen.
        self.etag = self.store.put(STATE_KEY, pack(self.root, STATE_PATHS), match=self.etag, absent=not self.etag)

    def load(self):
        """Take the shared copy when it is newer than ours. False when there is none yet."""
        body, etag = self.store.get(STATE_KEY, self.etag)
        if etag is None:
            self.etag = None  # expired: the next save creates it again
            return False
        if body is None:
            return True
        unpack(self.root, body, clear=("runtime",))
        shared = self._shared()
        for s in (self.sap_srv, self.maximo_srv):
            with s.state.lock, open(s.state.path, encoding="utf-8") as f:
                s.state.d = json.load(f)
        self.sap_srv.state.failures = shared.get("sap_failures", {})
        self.maximo_srv.state.failures = shared.get("maximo_failures", {})
        self.orch.fault = shared.get("fault")
        self.service.RUNS.clear()
        self.service.RUNS.update(shared.get("runs", {}))
        self.reset_at = shared.get("reset_at", 0)
        self.etag = etag
        return True

    def reset(self):
        self.reset_at = time.time()
        self.service.RUNS.clear()
        self.orch.fault = None
        self.orch.reset_demo("hosted-reset")
        self.orch.scan("hosted-reset")
        self.save()

    def refresh(self):
        self.load()
        if time.time() - self.reset_at > self.reset_seconds:
            try:
                with Lock(self.store, wait=0):
                    self.load()
                    if time.time() - self.reset_at > self.reset_seconds:
                        self.reset()
                        print("data reset", flush=True)
            except Conflict:
                pass  # another copy is writing; a later request resets

    # ------------------------------------------------------------ live execution
    def spawn(self, orch, pid, runner, pace_ms, reason):
        runner["nonce"] = secrets.token_hex(16)
        runner["args"] = {"pace_ms": pace_ms, "reason": reason}
        self.save()  # the worker must find the run before it is called
        self.invoke({"pid": pid, "nonce": runner["nonce"]})

    def requeue(self, job):
        """Another writer held the lock: call the worker again, so a registered run is not left waiting."""
        tries = int(job.get("tries", 0)) + 1
        if tries >= WORKER_TRIES:
            return False
        self.invoke({**job, "tries": tries})
        return True

    def registered(self, body):
        """The run a visitor's request registered under this one-time code, or None."""
        runner, nonce = self.service.RUNS.get(str(body.get("pid"))), str(body.get("nonce"))
        return runner if runner and runner.get("active") and runner.get("nonce") == nonce else None

    def work(self, body):
        """The asynchronous call. Only a run that a visitor's request registered, and only once."""
        pid, runner = str(body.get("pid")), self.registered(body)
        if not runner:
            return False
        del runner["nonce"]
        args = runner.pop("args", {})
        self.save()
        self.stepping = True
        try:
            self.service.run_work(self.orch, pid, runner, args.get("pace_ms", 0), args.get("reason", ""))
        finally:
            self.stepping = False
        self.save()
        return True

    # ------------------------------------------------------------ console
    def _console(self, port):
        server = _module("torq_console", "console/server.py")
        hosted = self

        class Handler(server.Handler):
            held = None  # a writer's response, kept back until the change is saved and the lock released

            def send(self, status, raw, ctype="application/json", headers=None):
                if hosted.writing:
                    self.held = (status, raw, ctype, headers)
                else:
                    super().send(status, raw, ctype, headers)

            def route(self, method):
                path = urllib.parse.urlparse(self.path).path
                with hosted.mutex:
                    if method == "GET":
                        hosted.refresh()
                        return super().route(method)
                    self.held = None
                    job = self.body() if path == WORKER_PATH else None
                    try:
                        with Lock(hosted.store):
                            hosted.load()
                            hosted.writing = True
                            try:
                                if job is None:
                                    super().route(method)
                                else:
                                    self.jsend(200, {"ran": hosted.work(job)})
                                hosted.save()
                            finally:
                                hosted.writing = False
                    except Conflict:
                        if job is not None:
                            hosted.load()  # the path is public: only a registered run may cause another call
                            return self.jsend(200, {"ran": False, "queued": bool(hosted.registered(job)) and hosted.requeue(job)})
                        return self.jsend(503, {"error": "The demo is busy with another change. Try again in a moment."})
                    # Saved and unlocked: the copy may be paused as soon as this is sent.
                    if self.held:
                        self.send(*self.held)

        srv = server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
        srv.orch, srv.daemon_threads = self.orch, True
        return srv


def lambda_invoke(function, client=None):
    """Call this function again, asynchronously, with an event shaped like an HTTP API request (so the adapter forwards it)."""
    if client is None:
        import boto3
        client = boto3.client("lambda")

    def invoke(body):
        event = {"version": "2.0", "routeKey": "$default", "rawPath": WORKER_PATH, "rawQueryString": "", "headers": {"content-type": "application/json"},
                 "requestContext": {"http": {"method": "POST", "path": WORKER_PATH, "protocol": "HTTP/1.1", "sourceIp": "127.0.0.1"},
                                    "stage": "$default", "requestId": "worker", "accountId": "", "apiId": "", "domainName": "", "domainPrefix": "",
                                    "time": "", "timeEpoch": 0, "routeKey": "$default"},
                 "body": json.dumps(body), "isBase64Encoded": False}
        client.invoke(FunctionName=function, InvocationType="Event", Payload=json.dumps(event).encode())
    return invoke


if __name__ == "__main__":
    # The code directory is read-only on Lambda, and the mocks and data generator write beside themselves.
    work = "/tmp/torq"
    if os.path.abspath(LAB) != work:
        shutil.rmtree(work, ignore_errors=True)
        shutil.copytree(LAB, work, ignore=shutil.ignore_patterns("web-standalone", "__pycache__"))
        os.execv(sys.executable, [sys.executable, os.path.join(work, "deploy", "serverless.py")])
    hosted = Hosted(S3Store(os.environ["TORQ_STATE_BUCKET"]), invoke=lambda_invoke(os.environ["AWS_LAMBDA_FUNCTION_NAME"]),
                    reset_minutes=int(os.environ.get("RESET_MINUTES", "30")))
    print("console ready", flush=True)
    hosted.console.serve_forever()
