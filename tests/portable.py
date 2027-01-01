"""Standalone V3 smoke tests using disposable paths and invented components."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1] / "skills/lceda-schematic-designer-v3"
sys.path.insert(0, str(SKILL / "scripts"))
import circuits


def put(folder, name, value):
    (folder / (name + ".json")).write_text(json.dumps(value), encoding="utf8")


def fixture(folder):
    folder.mkdir()
    part = dict(ref="R1", info=dict(SupplierId="C1", X=5, Y=10, Rotation=0, Mirror=False),
                nc={"1": False, "2": True}, pins=[dict(PinNumber=k, X=k, Y=0) for k in (1, 2)])
    component = dict(props={"Designator": "R1", "Supplier Part": "C1"},
                     pinInfoMap={"1": dict(net="TEST"), "2": dict(net="")})
    snap = dict(saved=True, closed=True, doc=dict(parentProjectUuid="p", uuid="u"),
                parts=[part], wires=[], drc=[], net=dict(components=dict(example=component)))
    planned = dict(r="R1", frame=1, c="C1", model="sample", lib="lib", d="D", s="S", f="F",
                   pins={"1": [0, 0, "TEST"], "2": [0, 0, None]})
    put(folder, "input", dict(parts=[planned], frames=[dict(id=1, title="Example")]))
    put(folder, "snapshot", snap)
    put(folder, "10_reopen", dict(ok=True, value=snap))
    put(folder, "target", dict(pid="p", page="u"))
    put(folder, "verification", dict(ok=True, errors=[], origin=dict(page="u", ok=True),
                                     stats=dict(parts=1, drc=0, pinDifferences=0)))


class Portable(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="V3 独立 ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "本地 数据"
        self.scripts = shutil.copytree(SKILL, self.root / "单独安装",
                                       ignore=shutil.ignore_patterns("__pycache__")) / "scripts"
        self.env = dict(os.environ, EDA_PILOT_LIBRARY=str(self.home),
                        EDA_PILOT_MEMORY=str(self.root / "memory"), HOME=str(self.root),
                        USERPROFILE=str(self.root), PYTHONPATH="", PYTHONNOUSERSITE="1")
        self.records = self.root / "record"
        self.db = self.home / "library.sqlite"

    def cli(self, tool, *args, ok=True):
        p = subprocess.run([sys.executable, "-B", "-X", "utf8", self.scripts / tool, *args],
                           env=self.env, cwd=self.root, capture_output=True, encoding="utf8", timeout=45)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def count(self):
        with closing(sqlite3.connect(self.db.as_uri()+"?mode=ro", uri=True)) as db:
            return db.execute("SELECT count(*) FROM circuits").fetchone()[0]

    def test_standalone(self):
        self.cli("board.py", "demo", "demo")
        self.cli("test_assembly.py")
        self.cli("test_bus_plan.py")
        self.cli("test_gpio_labels.py")
        self.cli("assemble.py", "missing", "out", "--archive-candidates", ok=False)
        self.assertFalse((self.root/"out").exists())
        self.cli("circuits.py", "search", ok=False)
        self.assertFalse(self.db.exists())
        self.env["EDA_PILOT_LIBRARY"] = "relative"
        self.cli("pilot_library.py", "init", ok=False)

    def test_archive(self):
        self.cli("pilot_library.py", "init")
        self.cli("pilot_library.py", "init", ok=False)
        fixture(self.records)
        self.assertIn("L1", self.cli("circuits.py", "finish", "sample", "record"))
        self.assertIn("重复", self.cli("circuits.py", "finish", "sample", "record"))
        self.assertEqual(self.count(), 1)
        self.assertIn("Example", self.cli("circuits.py", "search", "C1"))
        card, = json.loads(self.cli("modules/discover.py"))
        self.assertFalse(card["portable"])
        self.cli("circuits.py", "get", card["slug"], "1", "module.json")
        self.cli("circuits.py", "get", card["slug"], "1", "module.json", ok=False)
        put(self.records, "target", dict(pid="other", page="u"))
        self.cli("circuits.py", "finish", "sample", "record", ok=False)
        self.assertEqual(self.count(), 1)
        self.cli("pilot_library.py", "export", "backup")
        if hasattr(sqlite3.Connection, "deserialize"):
            self.home = self.root / "restored"
            self.env["EDA_PILOT_LIBRARY"] = str(self.home)
            self.db = self.home / "library.sqlite"
            self.cli("pilot_library.py", "restore", "backup")
            self.assertEqual(self.count(), 1)
            self.cli("pilot_library.py", "restore", "backup", ok=False)

    def test_rollback_and_resume(self):
        self.cli("pilot_library.py", "init")
        put(self.root, "input", dict(components=dict(R1=dict(lcsc="C1"))))
        argv = ["circuits.py", "write-v3", "trial", str(self.root), str(self.records),
                "--lock", "lock", "--approved", "digest", "--session", "fixture", "--name", "fixture"]
        def simulate(cmd, check):
            self.assertEqual(Path(cmd[4]), SKILL / "scripts/board.py")
            self.assertEqual(cmd[8:], argv[5:])
            fixture(self.records)
        with patch.object(circuits.lib, "HOME", self.home), patch.object(sys, "argv", argv), \
             patch.object(subprocess, "run", side_effect=simulate) as native:
            with patch.object(circuits.lib, "check", side_effect=[None, ValueError("rollback")]):
                with self.assertRaisesRegex(RuntimeError, "finish"):
                    circuits.main()
            self.assertEqual(self.count(), 0)
            with self.assertRaisesRegex(ValueError, "finish"):
                circuits.main()
            with patch.object(sys, "argv", ["circuits.py", "finish", "trial", str(self.records)]):
                circuits.main()
                circuits.main()
            native.assert_called_once()
            self.assertEqual(self.count(), 1)

    def test_reject_bad_approval(self):
        self.cli("pilot_library.py", "init")
        self.cli("board.py", "demo", "preview")
        error = self.cli("circuits.py", "write-v3", "trial", "preview", "record",
                         "--lock", "lock", "--approved", "invalid", "--session", "fixture",
                         "--name", "fixture", ok=False)
        self.assertIn("确认版本与清单不匹配", error)
        self.assertFalse(self.records.exists())
        self.assertEqual(self.count(), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
