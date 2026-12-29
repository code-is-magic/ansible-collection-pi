"""Regression tests for the local gate."""
import unittest
import yaml
from unittest.mock import patch

from tools import check, collection


class Gate(unittest.TestCase):
    def test_dependencies_fail_closed(self):
        with patch("shutil.which", return_value=None), self.assertRaisesRegex(SystemExit, "Missing required"):
            check.dependencies(False)

    def test_controller_dependency_recovery(self):
        missing = check.importlib.metadata.PackageNotFoundError("fixture")
        for error in (dict(side_effect=missing), dict(return_value="wrong-version")):
            with patch("importlib.metadata.version", **error), self.assertRaisesRegex(SystemExit, "make controller-setup"):
                check.dependencies(False)
        with patch("shutil.which", return_value="/bin/tool"), patch("os.access", return_value=False):
            with self.assertRaisesRegex(SystemExit, "make controller-setup"):
                check.dependencies(False)
        with patch("sys.argv", ["collection.py"]), patch("pathlib.Path.is_file", return_value=False):
            with self.assertRaisesRegex(SystemExit, "make controller-setup"):
                collection.main()

    def test_xz_is_required_before_media_tests(self):
        with patch("shutil.which", side_effect=lambda tool: None if tool == "xz" else "/bin/tool"):
            with self.assertRaisesRegex(SystemExit, "Missing required command xz"):
                check.dependencies(False)

    def test_single_inventory_target(self):
        pi = yaml.safe_load((check.ROOT / "host_vars/demo-pi.yml").read_text())
        for hosts in ({}, {"demo-pi": pi, "other": pi},
                      {"demo-pi": dict(pi, ansible_connection="local")},
                      {"demo-pi": dict(pi, ansible_ssh_common_args="")}):
            with self.subTest(hosts=list(hosts)), self.assertRaises(SystemExit):
                check.validate_inventory({"_meta": {"hostvars": hosts}})
        check.validate_inventory({"_meta": {"hostvars": {"demo-pi": pi}}})
