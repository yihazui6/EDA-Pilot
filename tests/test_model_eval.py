import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import model_eval as ev


class Evaluation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.batch = self.root/"输入"
        self.out = self.root/"报告"

    def grade(self, case, **updates):
        answer = deepcopy(ev.BANK[case][1])
        answer.update(updates)
        return ev.evaluate(case, {"answer":answer}, self.root/"image.svg")

    def test_fixed_inputs(self):
        m = ev.prepare(self.batch,"test")
        self.assertEqual(len(m["jobs"]),48)
        for case in ev.BANK:
            texts = [ev.prompt(case,a).split(ev.CONTRACT)[1] for a in ev.SKILLS]
            self.assertEqual(len(set(texts)),1)
        with self.assertRaises(FileExistsError):
            ev.prepare(self.batch,"test")
        with self.assertRaises(ValueError):
            ev.prepare(self.out,"test",1)

    def test_reference(self):
        for case in ev.BANK:
            self.assertTrue(self.grade(case)["ok"],case)

    def test_bom_and_pins(self):
        for case,(_,ref) in ev.BANK.items():
            for field in ("bom","pins"):
                changed = dict(ref[field])
                changed[next(iter(changed))] = "INVALID"
                self.assertFalse(self.grade(case,**{field:changed})["ok"])

    def test_audit(self):
        self.assertEqual(self.grade("audit",errors=[])["missed"],3)
        self.assertFalse(self.grade("audit",errors=ev.BANK["audit"][1]["errors"]+["TP3.1"])["ok"])

    def test_bad_layout(self):
        for x in (400, 1005, True, 406):
            anchors = dict(ev.BANK["layout"][1]["anchors"],SW2=[x,860])
            self.assertFalse(self.grade("layout",anchors=anchors)["ok"])
        self.assertFalse(self.grade("layout",anchors={"SW1":[0,0],"SW2":[400,0],"SW3":[800,0]})["ok"])

    def test_no_false_pass(self):
        m = ev.prepare(self.batch,"test")
        one,two,three = list(m["jobs"])[:3]
        answers = self.batch/"answers"
        ev.save(answers/(one+".json"),{"id":two,"answer":{}})
        (answers/(two+".json")).write_text('{"id":1,"id":2}')
        (answers/(three+".json")).write_text('{"seconds":NaN}')
        report = ev.score(self.batch,self.out)
        for group in report["groups"].values():
            self.assertEqual(group["graded"],0)
            self.assertEqual(group["first_rate"],0)
            self.assertIsNone(group["skill_tokens"])
        with self.assertRaises(ValueError):
            ev.compare(self.out,self.out)
        result=ev.compare(self.out,self.out,True)["change"]["A"]
        self.assertEqual(result["current_graded"],0)
        self.assertNotIn("missed",result)

    def test_prompt_change(self):
        ev.prepare(self.batch,"test")
        next((self.batch/"prompts").iterdir()).write_text("changed")
        with self.assertRaisesRegex(ValueError,"题面"):
            ev.score(self.batch,self.out)

    def test_run_change(self):
        ev.prepare(self.batch,"test")
        file = self.batch/"run.json"
        file.write_text('{"rounds":1}')
        with self.assertRaisesRegex(ValueError,"批次"):
            ev.score(self.batch,self.out)

    def test_metrics(self):
        for row in ({"seconds":0},{"skill_tokens":True},{"interventions":-1},
                    {"native_match":True},{"blind_score":6}):
            with self.assertRaises(ValueError):
                ev.metrics(row)
        self.assertEqual(ev.metrics({"interventions":0}),{"interventions":0})

    def test_fixture_and_blind(self):
        ev.prepare(self.batch,"fixture",offline=True)
        ev.score(self.batch,self.out)
        with self.assertRaisesRegex(ValueError,"自检"):
            ev.compare(self.out,self.out)
        ratings = ev.load(self.out/"blind/ratings-template.json")
        self.assertEqual(len(ratings),6)
        for rating in ratings.values():
            rating["score"] = 4
        ev.save(self.batch/"ratings.json",ratings)
        report = ev.score(self.batch,self.root/"review")
        self.assertEqual(report["groups"]["A"]["blind_score"],4)

    @patch.object(ev,"layout")
    def test_deltas(self, mock):
        for n in (1,2):
            folder = self.root/str(n)
            m = ev.prepare(folder,"synthetic-test")
            for token,(case,arm,i) in m["jobs"].items():
                answer = deepcopy(ev.BANK[case][1])
                if n==2 and case=="audit":
                    answer["errors"]=[]
                ev.save(folder/"answers"/(token+".json"),dict(id=token,answer=answer,seconds=n))
            ev.score(folder,folder/"result")
        a,b = (self.root/str(i)/"result" for i in (1,2))
        delta = ev.compare(a,b)["change"]["B"]
        self.assertEqual(delta["seconds"],1)
        self.assertEqual(delta["missed"],6)
        self.assertEqual(delta["first_rate"],-0.125)
        self.assertIsNone(delta["blind_score"])
        (a/"report.json").write_text("{}")
        with self.assertRaisesRegex(ValueError,"报告"):
            ev.compare(a,b)


if __name__=="__main__":
    unittest.main()
