"""Release gate for the operator guide, with no live Pi access."""
import ast
import json
import re
from pathlib import Path
import runpy
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
ROLES = ROOT / "roles"
UI = runpy.run_path(str(ROLES / "pi_ui/files/demo-ui-data"))
GUIDE = json.loads((ROOT / "ui/catalog.json").read_text())
SCHEDULE = yaml.safe_load((ROOT / "group_vars/all/schedules.yml").read_text())["pi_schedule"]


class Catalog(unittest.TestCase):
    def test_timer_coverage(self):
        documented = {entry["timer"] for entry in GUIDE.values() if entry["timer"]}
        self.assertEqual(set(SCHEDULE), documented, "Update ui/catalog.json timer references")
        self.assertEqual(set(SCHEDULE), UI["JOBS"], "Update the snapshot timer allowlist")

    def test_report_coverage(self):
        source = ROLES / "pi_reliability/files/demo-report"
        tree = ast.parse(source.read_text())
        # Capture literal issue keys wherever a check is defined or returned.
        ids = {node.value for node in ast.walk(tree)
               if isinstance(node, ast.Constant) and isinstance(node.value, str)
               and re.fullmatch(r"[PR][0-9]+(?:/R[0-9]+)?", node.value)}
        ids.discard("R3/R5")  # Combined events heading, separate report entries.
        self.assertEqual(ids, set(UI["LABELS"]), "Update snapshot report labels")
        self.assertFalse(ids - GUIDE.keys(), f"Missing guide entries: {ids - GUIDE.keys()}")
        maintenance = runpy.run_path(str(ROLES / "pi_maintenance/files/demo-maintenance"))
        for job, checks in maintenance["JOBS"].items():
            for issue in checks:
                self.assertIn(issue, ids)
                self.assertEqual(GUIDE[issue]["timer"], job)

    def test_health_allowlist(self):
        tree = ast.parse((ROLES / "pi_local/files/demo-health").read_text())
        checks = {node.slice.value for node in ast.walk(tree)
                  if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name)
                  and node.value.id == "checks" and isinstance(node.slice, ast.Constant)}
        units = {item.value for node in ast.walk(tree) if isinstance(node, ast.For)
                 and isinstance(node.target, ast.Name) and node.target.id == "unit"
                 for item in node.iter.elts}
        self.assertEqual(UI["CHECKS"], checks | units, "Update P4 and the health allowlist")
        self.assertIn("P4", GUIDE)

    def test_useful_entries(self):
        for issue, item in GUIDE.items():
            with self.subTest(issue=issue):
                self.assertTrue(f"## {issue} " in (ROOT / "docs/guide.md").read_text())
                for field in ("title", "category", "purpose", "interpretation", "action", "retention", "command"):
                    self.assertTrue(item[field].strip())
                self.assertIsInstance(item["dependencies"], list)
                self.assertFalse(set(item["dependencies"]) - GUIDE.keys())
                self.assertNotRegex(item["command"], r"[;|&<>\n]")


if __name__ == "__main__":
    unittest.main()
