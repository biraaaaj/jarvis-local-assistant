"""Unit tests for the allowlist and risk-classification layer."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from jarvis.permissions import (  # noqa: E402
    DeniedError, decide, validate_app, validate_command, validate_path, validate_url,
)


class PermissionsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = json.loads((ROOT / "jarvis.config.json").read_text(encoding="utf-8-sig"))
        self.roots = self.cfg["allowlists"]["folders"]

    def test_path_inside_allowlist(self) -> None:
        inside = self.roots[0]
        p = validate_path(inside + "\\notes.txt", self.roots)
        self.assertEqual(p.name, "notes.txt")

    def test_path_traversal_denied(self) -> None:
        with self.assertRaises(DeniedError):
            validate_path(self.roots[0] + "\\..\\secret.txt", self.roots)

    def test_path_outside_denied(self) -> None:
        with self.assertRaises(DeniedError):
            validate_path("C:\\Windows\\System32\\drivers\\etc\\hosts", self.roots)

    def test_command_exact_match(self) -> None:
        allowed = self.cfg["allowlists"]["commands"]
        self.assertEqual(validate_command("  Get-Date  ", allowed), "get-date")
        for bad in ["Get-Date; Remove-Item C:\\", "Get-Date | iex", "powershell -enc AAA",
                    "Remove-Item -Recurse -Force C:\\", "Get-Date && whoami"]:
            with self.subTest(bad=bad), self.assertRaises(DeniedError):
                validate_command(bad, allowed)

    def test_app_alias_and_exe(self) -> None:
        apps = self.cfg["allowlists"]["apps"]
        self.assertEqual(validate_app("notepad", apps), "notepad.exe")
        self.assertEqual(validate_app("Notepad.EXE", apps), "notepad.exe")
        with self.assertRaises(DeniedError):
            validate_app("cmd.exe", apps)

    def test_url_validation(self) -> None:
        self.assertEqual(validate_url("https://example.com", []), "https://example.com")
        for bad in ["file:///C:/Windows/win.ini", "http://user:pass@example.com", "javascript:alert(1)"]:
            with self.subTest(bad=bad), self.assertRaises(DeniedError):
                validate_url(bad, [])

    def test_risk_decisions(self) -> None:
        self.assertEqual(decide("read_file", {"path": self.roots[0] + "\\a.txt"}, self.cfg)[0], "auto")
        self.assertEqual(decide("write_file", {"path": self.roots[0] + "\\a.txt", "content": "x"}, self.cfg)[0], "ask")
        self.assertEqual(decide("run_command", {"command": "whoami"}, self.cfg)[0], "auto")
        self.assertEqual(decide("run_command", {"command": "git log --oneline -5"}, self.cfg)[0], "ask")
        self.assertEqual(decide("run_command", {"command": "rm -rf /"}, self.cfg)[0], "deny")
        self.assertEqual(decide("close_app", {"name": "notepad"}, self.cfg)[0], "ask")
        self.assertEqual(decide("launch_app", {"name": "notepad"}, self.cfg)[0], "auto")


if __name__ == "__main__":
    unittest.main()
