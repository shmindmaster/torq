"""Two copies of the Lambda build sharing one state: what one changes, the other shows. No AWS: the store is in memory.

Run:  python -I tests/test_serverless.py"""
import hashlib
import os
import shutil
import sys
import tempfile
import threading
import unittest

import requests

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(LAB, "deploy"))
sys.path.insert(0, LAB)
import serverless  # noqa: E402
from shared_state import Conflict, Lock  # noqa: E402


class MemoryStore:
    def __init__(self):
        self.objects, self.guard = {}, threading.Lock()

    def _tag(self, body):
        return hashlib.sha256(body).hexdigest()

    def get(self, key, etag=None):
        body = self.objects.get(key)
        if body is None:
            return None, None
        return (None, etag) if etag == self._tag(body) else (body, self._tag(body))

    def put(self, key, body, match=None, absent=False):
        with self.guard:
            old = self.objects.get(key)
            if absent and old is not None or match and (old is None or self._tag(old) != match):
                raise Conflict(key)
            self.objects[key] = body
            return self._tag(body)

    def delete(self, key):
        self.objects.pop(key, None)


class Serverless(unittest.TestCase):
    def copy(self, calls):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        for d in ("data", "config", "sap_connector", "maximo_connector", "console"):
            shutil.copytree(os.path.join(LAB, d), os.path.join(root, d), ignore=shutil.ignore_patterns("state.json", "__pycache__"))
        h = serverless.Hosted(self.store, 0, 0, 0, invoke=calls.append, root=root)
        threading.Thread(target=h.console.serve_forever, daemon=True).start()
        self.addCleanup(lambda: [s.shutdown() for s in (h.console, h.sap_srv, h.maximo_srv)])
        h.url = f"http://127.0.0.1:{h.console.server_address[1]}"
        return h

    def test_two_copies_share_one_state(self):
        self.store, calls = MemoryStore(), []
        a, b = self.copy(calls), self.copy(calls)
        ids = lambda h: {p["id"]: p["status"] for p in requests.get(h.url + "/api/proposals", timeout=60).json()["proposals"]}  # noqa: E731
        before = ids(a)
        self.assertEqual(before, ids(b))
        pid = next(r["id"] for r in requests.get(a.url + "/api/live", timeout=60).json()["proposals"] if r["status"] == "proposed" and r["type"] == "transfer")

        r = requests.post(f"{a.url}/api/live/{pid}/run", json={"approver": "Marcus Bell", "dry_run": False}, timeout=60)
        self.assertEqual(r.status_code, 202, r.text)
        self.assertEqual(len(calls), 1)
        self.assertTrue(b.load() and b.service.RUNS[pid]["active"])

        wrong = requests.post(b.url + serverless.WORKER_PATH, json={"pid": pid, "nonce": "guess"}, timeout=60)
        self.assertEqual(wrong.json(), {"ran": False})
        done = requests.post(b.url + serverless.WORKER_PATH, json=calls[0], timeout=120)
        self.assertEqual(done.json(), {"ran": True}, done.text)
        again = requests.post(a.url + serverless.WORKER_PATH, json=calls[0], timeout=60)
        self.assertEqual(again.json(), {"ran": False})

        snap = requests.get(f"{a.url}/api/live/{pid}", timeout=60).json()
        self.assertEqual(snap["run"]["state"], "completed", snap["run"])
        self.assertTrue(all(s["now"] is not None for s in snap["stock"]))
        self.assertNotEqual(ids(a)[pid], before[pid])

        self.assertEqual(requests.post(b.url + "/api/reset", json={}, timeout=60).status_code, 200)
        self.assertEqual(requests.post(b.url + "/api/scan", json={}, timeout=120).status_code, 200)
        self.assertEqual(ids(a)[pid], before[pid])

    def test_a_busy_lock_requeues_the_worker_and_answers_wait_for_the_save(self):
        self.store, calls = MemoryStore(), []
        a = self.copy(calls)
        real = serverless.Lock
        self.addCleanup(setattr, serverless, "Lock", real)
        serverless.Lock = lambda store, **kw: real(store, wait=0)
        pid = next(r["id"] for r in requests.get(a.url + "/api/live", timeout=60).json()["proposals"] if r["status"] == "proposed")
        self.assertEqual(requests.post(f"{a.url}/api/live/{pid}/run", json={"approver": "Marcus Bell"}, timeout=60).status_code, 202)
        job = calls.pop()
        with real(self.store):
            guess = requests.post(a.url + serverless.WORKER_PATH, json={"pid": pid, "nonce": "guess"}, timeout=60)
            self.assertEqual((guess.json(), calls), ({"ran": False, "queued": False}, []))  # a visitor cannot cause more calls
            r = requests.post(a.url + serverless.WORKER_PATH, json=job, timeout=60)
            self.assertEqual(r.json(), {"ran": False, "queued": True})
            self.assertEqual(calls, [{**job, "tries": 1}])
            b = self.copy(calls)  # a new copy starts and reads while another one writes
            self.assertTrue(requests.get(f"{b.url}/api/live/{pid}", timeout=60).ok)
            self.assertEqual(requests.post(a.url + "/api/reset", json={}, timeout=60).status_code, 503)
        self.assertEqual(requests.post(a.url + "/api/reset", json={}, timeout=60).status_code, 200)
        self.assertNotIn("lock", self.store.objects)

    def test_a_dead_writers_lock_is_taken_over(self):
        store, now = MemoryStore(), [1000.0]
        Lock(store, clock=lambda: now[0]).__enter__()
        with self.assertRaises(Conflict):
            Lock(store, wait=0, clock=lambda: now[0], sleep=lambda s: None).__enter__()
        first = Lock(store, clock=lambda: now[0])
        first.mine = store.objects["lock"]
        now[0] += 200
        with Lock(store, wait=0, clock=lambda: now[0]):
            first.__exit__(None, None, None)
            self.assertIn("lock", store.objects)
        self.assertNotIn("lock", store.objects)


if __name__ == "__main__":
    unittest.main()
