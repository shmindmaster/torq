"""One shared demo state for many short-lived copies: a gzipped tar in S3, replaced with conditional writes.

Readers take the newest copy. A writer first takes a lock object (created only when absent), so two writers never
overwrite each other. `pack` and `unpack` move the state files; `S3Store` and the tests' in-memory store share one interface."""
import io
import os
import shutil
import tarfile
import time
import uuid


class Conflict(Exception):
    pass


class S3Store:
    def __init__(self, bucket, client=None):
        if client is None:
            import boto3
            client = boto3.client("s3")
        self.bucket, self.s3 = bucket, client

    def get(self, key, etag=None):
        """(body, etag); (None, etag) when unchanged; (None, None) when absent."""
        try:
            r = self.s3.get_object(Bucket=self.bucket, Key=key, **({"IfNoneMatch": etag} if etag else {}))
        except Exception as e:  # noqa: BLE001  botocore ClientError
            code = str(getattr(e, "response", {}).get("Error", {}).get("Code", ""))
            if code in ("304", "NotModified"):
                return None, etag
            if code in ("NoSuchKey", "404"):
                return None, None
            raise
        return r["Body"].read(), r["ETag"]

    def put(self, key, body, match=None, absent=False):
        cond = {"IfMatch": match} if match else {"IfNoneMatch": "*"} if absent else {}
        try:
            return self.s3.put_object(Bucket=self.bucket, Key=key, Body=body, **cond)["ETag"]
        except Exception as e:  # noqa: BLE001
            if str(getattr(e, "response", {}).get("Error", {}).get("Code", "")) in ("PreconditionFailed", "ConditionalRequestConflict", "412", "409"):
                raise Conflict(key) from e
            raise

    def delete(self, key):
        self.s3.delete_object(Bucket=self.bucket, Key=key)


class Lock:
    """A lock object in the store. One left by a copy that died is taken over after `stale` seconds, which must be
    longer than the function's timeout so that a writer still running never loses it."""

    def __init__(self, store, key="lock", wait=20, stale=150, clock=time.time, sleep=time.sleep):
        self.store, self.key, self.wait, self.stale, self.clock, self.sleep = store, key, wait, stale, clock, sleep

    def __enter__(self):
        end = self.clock() + self.wait
        while True:
            mine = self.mine = f"{self.clock()} {uuid.uuid4().hex}".encode()
            try:
                self.store.put(self.key, mine, absent=True)
                return self
            except Conflict:
                body, etag = self.store.get(self.key)
                if body and self.clock() - float(body.split()[0]) > self.stale:
                    try:
                        self.store.put(self.key, mine, match=etag)
                        return self
                    except Conflict:
                        pass
                if self.clock() >= end:
                    raise
                self.sleep(0.2)

    def __exit__(self, *exc):
        if self.store.get(self.key)[0] == self.mine:  # never remove a successor's lock
            self.store.delete(self.key)


def pack(root, paths):
    """Gzipped tar of the files and directories (relative to root) that exist."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz", compresslevel=3) as t:
        for p in paths:
            full = os.path.join(root, p)
            if os.path.exists(full):
                t.add(full, arcname=p)
    return out.getvalue()


def unpack(root, body, clear=()):
    """Replace the state under root with the packed copy. `clear` lists directories emptied first, so deleted files stay deleted."""
    for p in clear:
        full = os.path.join(root, p)
        shutil.rmtree(full, ignore_errors=True)
        os.makedirs(full, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(body), mode="r:gz") as t:
        t.extractall(root, filter="data")
