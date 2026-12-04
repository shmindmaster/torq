"""Product hygiene: documents that existed only in the private lab stay out of this tree.

Run:  python -I tests/test_hygiene.py"""
import os
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)

# Paths removed when this public copy was prepared. Do not re-add them.
PRIVATE_LAB_DOCS = (
    "docs/00_INDEX.md",
    "docs/01_Use_Cases.md",
    "docs/03_SAP_Screen_Flows.md",
    "docs/04_Maximo_Screen_Flows.md",
    "docs/06_Integration_Architecture.md",
    "docs/07_Demo_Script.md",
    "docs/08_Hands_On_QA.md",
    "docs/09_Use_Case_Catalog_30.md",
    "docs/10_Anchor_STO_Full_Chain.md",
    "docs/11_FDE_Deployment_Playbook.md",
    "docs/12_Discovery_Workshop_Kit.md",
    "docs/13_Security_Permissions_Audit.md",
    "docs/LAB_RUNBOOK.md",
    "docs/PRODUCT.md",
    "docs/RUN_SHEET_2026-12-02.md",
)


class TestPublicTree(unittest.TestCase):
    def test_private_lab_docs_are_absent(self):
        present = [p for p in PRIVATE_LAB_DOCS if os.path.isfile(os.path.join(LAB, p))]
        self.assertEqual(present, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
