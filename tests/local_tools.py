"""End-to-end CLI tests. Only synthetic data in disposable folders."""
from pathlib import Path
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from portable import SKILL, fixture, put
from memory import sample


class LocalTools(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="独立 工具 ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.scripts = shutil.copytree(SKILL/"scripts", self.root/"tools",
                                       ignore=shutil.ignore_patterns("__pycache__"))
        self.env = dict(os.environ, PYTHONPATH="", PYTHONNOUSERSITE="1",
                        EDA_PILOT_MEMORY=str(self.root/"memory"),
                        EDA_PILOT_LIBRARY=str(self.root/"library"))
        self.lib = self.root/"library/library.sqlite"
        self.mem = self.root/"memory/evidence.sqlite3"
        put(self.root, "before", sample())

    def cli(self, *args, ok=True):
        p = subprocess.run([sys.executable,"-B","-X","utf8",self.scripts/"pilot.py",*args],
                           env=self.env,cwd=self.root,capture_output=True,encoding="utf8",timeout=25)
        self.assertEqual(p.returncode==0,ok,(args,p.stdout,p.stderr))
        result=json.loads(p.stdout)
        self.assertEqual(result["ok"],ok,result)
        return result.get("result",result.get("error"))

    def test_empty_scope(self):
        self.cli("memory","init")
        for args in [("--board"," "),("--board",""),("--page","p"," "),("--page","","q"),("--code"," ")]:
            self.cli("memory","recall",*args,ok=False)
            p=subprocess.run([sys.executable,"-B","-X","utf8",self.scripts/"pilot.py","context",*args],
                             cwd=self.root,env=self.env,capture_output=True)
            self.assertNotEqual(p.returncode,0,args)
        self.cli("memory","capture","before.json","--board","X",ok=False)
        bad=sample()
        bad["doc"]["uuid"]=" "
        put(self.root,"bad",bad)
        self.cli("memory","capture","bad.json",ok=False)

    def test_memory_dir(self):
        self.env["EDA_PILOT_MEMORY"]="rel"
        self.cli("memory","init",ok=False)
        self.assertFalse((self.root/"rel").exists())
        self.cli("--memory-dir","override","memory","init")
        self.assertTrue((self.root/"override/evidence.sqlite3").exists())

    def test_review_queue(self):
        case=self.cli("memory","capture","before.json")["case"]
        self.assertFalse(self.cli("memory","pending"))
        self.cli("memory","note",case,"verify")
        self.assertEqual(self.cli("memory","pending")[0]["case"],case)
        self.assertFalse(self.cli("memory","recall","--page","proj","page"))
        rid=self.cli("memory","approve",case,"--advice","fixture","--evidence","test")["review"]
        self.assertFalse(self.cli("memory","pending"))
        self.assertTrue(self.cli("memory","recall","--page","proj","page"))
        self.cli("memory","revoke",str(rid))
        self.assertFalse(self.cli("memory","pending"))
        self.assertFalse(self.cli("memory","recall","--page","proj","page"))

    def archive(self):
        self.cli("library","init")
        fixture(self.root/"record")
        return self.cli("library","finish","test","record")["modules"][0]

    def test_missing_readonly(self):
        ctx=self.cli("context","按键")
        self.assertEqual([v["status"] for v in ctx.values()],["missing","missing"])
        self.cli("memory","history",ok=False)
        self.cli("library","search","C1",ok=False)
        self.assertFalse(self.mem.exists() or self.lib.exists())
        self.cli("--memory-dir","custom","memory","init")
        self.assertTrue((self.root/"custom/evidence.sqlite3").exists())
        self.assertFalse(self.mem.exists())

    def test_review_scope(self):
        case=self.cli("memory","capture","before.json")["case"]
        self.cli("memory","note",case,"check pins")
        self.assertEqual(self.cli("context","--code","C231643")["memory"]["items"],[])
        args=["memory","approve",case,"--advice","check pins","--evidence","fixture","--code"]
        self.cli(*args,"wrong",ok=False)
        review=self.cli(*args,"C231643")["review"]
        self.assertEqual(self.cli("context","--code","C231643")["memory"]["items"][0]["id"],review)
        self.assertFalse(self.cli("memory","recall","--code","other"))
        self.cli("memory","revoke",str(review))
        self.assertFalse(self.cli("memory","recall","--code","C231643"))
        data=self.cli("memory","show",case)
        self.assertEqual(data["hypotheses"],["check pins"])
        self.assertEqual(data["reviews"][0]["active"],0)

    def test_compare(self):
        after=sample()
        after["parts"][0]["info"]["X"]+=10
        put(self.root,"after",after)
        case=self.cli("memory","compare","before.json","after.json")
        self.assertEqual(len(case["changes"]),1)
        after["doc"]["uuid"]="another"
        put(self.root,"after",after)
        self.cli("memory","compare","before.json","after.json",ok=False)
        self.assertEqual(len(self.cli("memory","history")),2)

    def test_inspect_then_finish(self):
        self.cli("library","init")
        fixture(self.root/"record")
        before=self.lib.read_bytes()
        plan=self.cli("library","inspect","demo","record")
        self.assertTrue(plan["dryRun"])
        self.assertEqual(before,self.lib.read_bytes())
        saved=self.cli("library","finish","demo","record")
        self.assertEqual(plan["modules"],saved["modules"])
        self.assertEqual(self.cli("library","inspect","demo","record")["counts"]["重复"],1)
        put(self.root/"record","target",dict(pid="wrong",page="u"))
        self.cli("library","inspect","demo","record",ok=False)

    def test_brief_preserves_scope_and_omissions(self):
        self.archive()
        for idx in range(6):
            self.cli("library","finish","sample-"+str(idx),"record")
        case=self.cli("memory","capture","before.json")["case"]
        self.cli("memory","approve",case,"--advice","verify pin","--evidence","test","--code","C231643")
        args=["context","TEST","--code","C231643"]
        full=self.cli(*args)
        brief=self.cli(*args,"--brief")
        self.assertEqual(brief["library"]["omitted"],2)
        self.assertEqual(brief["memory"]["omitted"],0)
        for kind in ["memory","library"]:
            self.assertNotIn("omitted",full[kind])
            self.assertEqual(brief[kind]["status"],full[kind]["status"])
            for original,compact in zip(full[kind]["items"],brief[kind]["items"]):
                self.assertEqual(compact,{k:original[k] for k in compact})
        self.assertEqual(brief["memory"]["items"][0]["advice"],"verify pin")
        self.assertIn("evidence",full["memory"]["items"][0])
        self.assertNotIn("evidence",brief["memory"]["items"][0])
        self.assertEqual(self.cli("context","TEST","--code","wrong","--brief")["memory"]["items"],[])

    def test_brief_partial_failure(self):
        self.archive()
        self.mem.parent.mkdir()
        self.mem.write_bytes(b"bad")
        data=self.cli("context","TEST","--brief",ok=False)
        self.assertEqual(data["memory"]["status"],"error")
        self.assertIn("error",data["memory"])
        self.assertEqual(data["library"]["items"][0]["title"],"Example")

    def test_versions(self):
        module=self.archive()
        self.assertEqual(self.cli("library","finish","test","record")["counts"]["重复"],1)
        item,=self.cli("library","search","C1")
        self.assertEqual(item["level"],"L1")
        slug=module["slug"]
        self.cli("library","get",slug,"1","module.json")
        self.cli("library","get",slug,"1","module.json",ok=False)
        proof=dict(document=item["digest"],slug=slug,revision=1,level=2,
                   reviewer="fixture",approved=True,evidence="fixture")
        put(self.root,"proof",proof)
        self.cli("library","grade",slug,"1","proof.json")
        put(self.root,"proof",dict(proof,level=3))
        self.cli("library","grade",slug,"1","proof.json",ok=False)
        self.assertEqual(self.cli("library","list")[0]["level"],"L2")
        self.assertFalse(self.cli("library","discover")[0]["portable"])

    def test_backup_restore(self):
        self.archive()
        self.cli("memory","capture","before.json")
        for kind in ["memory","library"]:
            target=["--"+kind+"-dir","recovered",kind]
            meta=self.cli(kind,"backup",kind+"-backup")
            self.cli(kind,"backup",kind+"-backup",ok=False)
            self.assertEqual(meta["counts"],self.cli(*target,"restore",kind+"-backup")["counts"])
            self.cli(*target,"restore",kind+"-backup",ok=False)
            f=self.root/(kind+"-backup")/meta["file"]
            f.write_bytes(f.read_bytes()+b"bad")
            self.cli("--"+kind+"-dir","broken",kind,"restore",kind+"-backup",ok=False)
            self.assertFalse((self.root/"broken"/meta["file"]).exists())

    def test_partial_failure(self):
        self.archive()
        self.mem.parent.mkdir()
        self.mem.write_bytes(b"bad")
        result=self.cli("context","C1",ok=False)
        self.assertEqual(result["memory"]["status"],"error")
        self.assertEqual(result["library"]["items"][0]["title"],"Example")
        self.assertEqual(self.mem.read_bytes(),b"bad")

    def test_tampered_data(self):
        self.archive()
        slug=self.cli("library","list")[0]["slug"]
        with closing(sqlite3.connect(self.lib)) as db,db:
            db.execute("UPDATE documents SET body='{}'")
        self.cli("library","status",ok=False)
        self.cli("library","get",slug,"1","bad.json",ok=False)
        self.assertFalse((self.root/"bad.json").exists())
        self.cli("memory","capture","before.json")
        with closing(sqlite3.connect(self.mem)) as db,db:
            db.execute("UPDATE samples SET data='{}'")
        self.cli("memory","backup","bad",ok=False)

    def test_readonly(self):
        self.archive()
        self.cli("memory","capture","before.json")
        old=(self.mem.read_bytes(),self.lib.read_bytes())
        self.cli("status")
        self.cli("context","TEST","--page","proj","page")
        self.cli("memory","history")
        self.cli("library","list")
        self.assertEqual(old,(self.mem.read_bytes(),self.lib.read_bytes()))


if __name__=="__main__":
    unittest.main(verbosity=2)
