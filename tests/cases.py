"""Public offline checks. No EDA session, credentials or network needed."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1] / "skills/lceda-schematic-designer-v3"
DATA = SKILL / "assets"
DOC = DATA / "example.json"
CACHE = ["--cache", DATA / "library.json"]


class Cases(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="eda pilot ")
        self.addCleanup(work.cleanup)
        self.job = Path(work.name)

    def cli(self, *args, expected=0):
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", SKILL / "scripts/board.py", *args],
            encoding="utf-8", capture_output=True, timeout=90,
        )
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        return json.loads(proc.stdout or proc.stderr)

    def test_preview(self):
        out = self.job / "preview"
        result = self.cli("demo", out)
        self.assertFalse(result["eligible"])
        self.assertEqual([result["stats"][k] for k in ("parts", "pins", "nets")], [15, 34, 6])
        for name in ("review.html", "preview.html"):
            self.assertGreater((out / name).stat().st_size, 0)

    def test_lock(self):
        selection, lock, plan = [self.job / x for x in ("selection.json", "lock.json", "plan")]
        self.cli("select", DOC, selection, *CACHE, "--requirements", DATA / "requirements.json")
        self.cli("freeze", DOC, lock, *CACHE, "--lock", selection)
        result = self.cli("plan", DOC, plan, *CACHE, "--lock", lock)
        self.assertTrue(result["locked"])
        self.assertTrue(self.cli("check", plan)["layoutOK"])

    def test_rewire(self):
        lock = self.job / "lock.json"
        selection = self.job / "selection.json"
        self.cli("select", DOC, selection, *CACHE, "--requirements", DATA / "requirements.json")
        self.cli("freeze", DOC, lock, *CACHE, "--lock", selection)
        original = lock.read_bytes()
        changed = self.job / "changed.json"
        doc = json.loads(DOC.read_text(encoding="utf-8"))
        doc["components"]["SW1"]["pins"]["1"] = "KEY_NEXT"
        changed.write_text(json.dumps(doc), encoding="utf-8")
        delta = self.cli("diff", changed, *CACHE, "--lock", lock, expected=1)
        self.assertFalse(delta["ok"])
        self.assertIn({"field": "parts.SW1.pins.1", "old": "KEY_PREV", "new": "KEY_NEXT"},
                      delta["changes"])
        self.assertEqual(original, lock.read_bytes())


if __name__ == "__main__":
    unittest.main(verbosity=2)
