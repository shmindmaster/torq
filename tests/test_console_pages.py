"""Console page smoke: every product view is in the navigation and the page script parses (when node is installed).

Run:  python -I tests/test_console_pages.py"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, TESTS)
sys.path.insert(0, LAB)
from test_e2e import CONSOLE, Lab  # noqa: E402

VIEWS = ["overview", "inbox", "executions", "audit", "master-data", "value", "connections", "episodes", "suite", "exceptions", "guardrails", "runbooks"]


class TestPages(Lab):
    def page(self):
        srv = CONSOLE.make_server(0, self.o)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        return self.http.get(f"http://127.0.0.1:{srv.server_address[1]}/").text

    def test_every_view_is_in_the_navigation_and_routed(self):
        html = self.page()
        for v in VIEWS:
            self.assertIn(f'data-r="{v}"', html, v)
        self.assertIn('class="skip"', html)  # skip link for keyboard users
        for case in ("episodes", "suite", "exceptions", "guardrails", "runbooks"):
            self.assertIn(f'case "{case}"', html, case)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_page_script_parses(self):
        script = re.search(r"<script>(.*?)</script>", self.page(), re.S).group(1)
        d = tempfile.mkdtemp(prefix="lab_js_")
        try:
            path = os.path.join(d, "page.js")
            with open(path, "w", encoding="utf-8") as f:
                f.write(script)
            r = subprocess.run(["node", "--check", path], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
