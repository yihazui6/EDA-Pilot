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
        if args[0] in ('select','freeze') and not expected:
            from unittest.mock import patch
            with patch.object(sys,'path',[str(SKILL/'scripts'),*sys.path]):
                import board, consent
                with patch.object(consent,'human',return_value=True), patch.object(
                        consent,'log_dir',return_value=self.job/'approvals'), patch.object(
                        sys,'argv',['board.py',*map(str,args),'--confirm-window']):
                    return board.main()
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

    def test_markers(self):
        sys.path.insert(0, str(SKILL / "scripts"))
        self.addCleanup(sys.path.pop, 0)
        import audit, geometry, verify
        from types import SimpleNamespace
        tile = geometry.Tile(SimpleNamespace(power={"AGND", "3V3"}, gnd={"AGND"}), "core")
        for net, y in [("AGND", 10), ("3V3", 0), ("IO", -10)]:
            tile.end(net, (15,y), [[0,y,15,y]], "right")
        tile.finish()
        ground, supply, signal = tile.wires
        self.assertEqual([ground["flag"][2], supply["flag"][2]], ["ground", "power"])
        self.assertTrue(signal["text"])
        self.assertFalse(geometry.hit(geometry.mark_box(ground), geometry.mark_box(supply)))
        out = self.job / "markers"
        result = self.cli("demo", out)
        self.assertEqual(result["stats"]["powerLabels"], 0)
        data, plan = [json.loads((out / f).read_text(encoding="utf8")) for f in ("input.json", "plan.json")]
        w = next(w for w in plan["wires"] if w["flag"])
        x, y, kind = w["flag"]
        w.update(flag=None, text=[x,y,5,9])
        self.assertFalse(audit.audit(data, plan)["ok"])

        # A plan and a native snapshot agreeing on the same wrong type must fail.
        errors = []
        def check(ok, message, *args):
            if not ok: errors.append(message)
        row = dict(Key="NET", Value="IO", ValueVisible=True, X=1, Y=2, AlignMode=5, FontSize=9)
        snap = dict(wires=[dict(Net="IO", Line=[0,0,10,0], attrs=[row])], symbols=[])
        plan = dict(power=[], wires=[dict(n="IO", path=[[0,0,10,0]], text=[1,2,5,9])])
        verify._check_wires(plan, snap, check, {})
        self.assertFalse(errors)
        plan["power"] = ["IO"]
        verify._check_wires(plan, snap, check, {})
        self.assertTrue(any("标注与网络类别不符" in e for e in errors))
        errors.clear()
        plan["power"] = []
        snap["symbols"].append(dict(X=15,Y=10))
        verify._check_wires(plan, snap, check, {})
        self.assertTrue(any("多余电源标记" in e for e in errors))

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
