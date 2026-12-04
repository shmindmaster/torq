"""Connector contract (connectors/base.py): capability groups, write-to-reversal declaration, health with latency, structured errors.

Run:  python -I -m pytest tests/test_connectors_base.py -q
"""
import os
import sys
import unittest

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, LAB)

from connectors.base import Connector, ConnectorError, Operation  # noqa: E402


class Demo(Connector):
    name, system, auth_mode, description = "demo", "SAP", "basic", "A demo connector"

    def __init__(self, healthy=True):
        self.healthy = healthy
        super().__init__()

    def operations(self):
        return [
            Operation("lookup", "reads", "Read a thing", self._lookup, params={"key": "the key"}, required=("key",)),
            Operation("post_thing", "writes", "Write a thing", self._post, reversal="undo_thing"),
            Operation("undo_thing", "reversals", "Undo a thing", self._post, reverses="post_thing"),
            Operation("on_event", "triggers", "Inbound event", self._post),
        ]

    def _lookup(self, key):
        return {"key": key}

    def _post(self, **kw):
        return {"posted": kw}

    def _probe(self):
        if not self.healthy:
            raise ConnectorError("SAP", "M3", "897", "System is down", retryable=True)
        return "reachable"


class BaseContract(unittest.TestCase):
    def test_capabilities_are_grouped(self):
        caps = Demo().capabilities()
        self.assertEqual(set(caps), {"triggers", "reads", "writes", "reversals"})
        self.assertEqual([o["name"] for o in caps["reads"]], ["lookup"])
        self.assertEqual(caps["writes"][0]["reversal"], "undo_thing")
        self.assertEqual(caps["reversals"][0]["reverses"], ["post_thing"])

    def test_one_reversal_can_undo_several_writes(self):
        class Multi(Demo):
            def operations(self):
                return [Operation("a", "writes", "a", self._post, reversal="undo"), Operation("b", "writes", "b", self._post, reversal="undo"),
                        Operation("undo", "reversals", "undo both", self._post, reverses=("a", "b"))]
        self.assertEqual(Multi().validate(), [])
        self.assertEqual(Multi().capabilities()["reversals"][0]["reverses"], ["a", "b"])

    def test_samples_resolve_lazily_and_default_to_empty(self):
        class Sampled(Demo):
            def operations(self):
                return [Operation("lookup", "reads", "r", self._lookup, sample=lambda: {"request": {"method": "GET"}, "response": {"status": 200}}),
                        Operation("other", "reads", "r", self._lookup)]
        c = Sampled()
        self.assertEqual(c.sample("lookup"), {"request": {"method": "GET"}, "response": {"status": 200}})
        self.assertEqual(c.sample("other"), {})

    def test_unknown_group_is_rejected(self):
        with self.assertRaises(ValueError):
            Operation("x", "deletes", "bad group", lambda: None)

    def test_validate_flags_write_without_reversal_and_dangling_reversal(self):
        class Bad(Demo):
            def operations(self):
                return [Operation("w", "writes", "no reversal", self._post),
                        Operation("w2", "writes", "dangling", self._post, reversal="nope"),
                        Operation("w3", "writes", "manual", self._post, reversal="manual: close it by hand")]
        problems = Bad().validate()
        self.assertTrue(any("w " in p or p.startswith("w:") for p in problems), problems)
        self.assertTrue(any("nope" in p for p in problems), problems)
        self.assertFalse(any("w3" in p for p in problems), problems)
        self.assertEqual(Demo().validate(), [])

    def test_call_returns_result_with_latency(self):
        r = Demo().call("lookup", {"key": "A"})
        self.assertTrue(r.ok)
        self.assertEqual(r.data, {"key": "A"})
        self.assertGreaterEqual(r.latency_ms, 0)

    def test_missing_required_param_is_structured_error(self):
        with self.assertRaises(ConnectorError) as cm:
            Demo().call("lookup", {})
        self.assertEqual(cm.exception.message_class, "CONNECTOR")
        self.assertFalse(cm.exception.retryable)

    def test_writes_and_reversals_are_blocked_unless_allowed(self):
        c = Demo()
        for op in ("post_thing", "undo_thing"):
            with self.assertRaises(ConnectorError) as cm:
                c.call(op, {})
            self.assertEqual(cm.exception.message_number, "WRITE_BLOCKED")
        self.assertTrue(c.call("post_thing", {"a": 1}, allow_write=True).ok)

    def test_caller_mistakes_do_not_pollute_last_error(self):
        c = Demo()
        for call in (lambda: c.call("post_thing", {}), lambda: c.call("lookup", {}), lambda: c.call("nope", {})):
            with self.assertRaises(ConnectorError):
                call()
        self.assertIsNone(c.last_error)

    def test_unknown_operation(self):
        with self.assertRaises(ConnectorError) as cm:
            Demo().call("nope", {})
        self.assertEqual(cm.exception.message_number, "UNKNOWN_OPERATION")

    def test_health_ok_has_latency_and_no_error(self):
        h = Demo().health()
        self.assertTrue(h.healthy)
        self.assertGreaterEqual(h.latency_ms, 0)
        self.assertEqual(h.detail, "reachable")
        self.assertIsNone(h.last_error)

    def test_health_failure_keeps_structured_last_error_until_next_failure(self):
        c = Demo(healthy=False)
        h = c.health()
        self.assertFalse(h.healthy)
        self.assertEqual(h.last_error["message_class"], "M3")
        self.assertEqual(h.last_error["message_number"], "897")
        self.assertTrue(h.last_error["retryable"])
        c.healthy = True
        h2 = c.health()
        self.assertTrue(h2.healthy)
        self.assertEqual(h2.last_error["message_number"], "897", "the last error stays visible after recovery")

    def test_unexpected_exception_is_translated_not_leaked(self):
        class Boom(Demo):
            def _lookup(self, key):
                raise KeyError("boom")
        with self.assertRaises(ConnectorError) as cm:
            Boom().call("lookup", {"key": "x"})
        self.assertEqual(cm.exception.message_class, "CONNECTOR")
        self.assertEqual(cm.exception.message_number, "UNEXPECTED")
        self.assertFalse(cm.exception.retryable)

    def test_error_dict_shape(self):
        e = ConnectorError("MAXIMO", "BMXAA", "4195E", "not found", retryable=False, status=404).as_dict()
        self.assertEqual(e, {"system": "MAXIMO", "message_class": "BMXAA", "message_number": "4195E", "message": "not found", "retryable": False, "status": 404})


if __name__ == "__main__":
    unittest.main()
