"""Offline regression checks for progressive disclosure and relative references."""
from pathlib import Path
import re
import unittest

SKILL=Path(__file__).resolve().parents[1]/"skills/lceda-schematic-designer-v3"


class Entry(unittest.TestCase):
    def test_links(self):
        body=(SKILL/"SKILL.md").read_text("utf8")
        for item in re.findall(r"\]\(([^)]+)\)",body):
            self.assertTrue((SKILL/item).is_file(),item)
        for name in ("gates","execution","quality","identity","input","electrical","local-tools",
                     "circuit-library","memory","fixed-frames","shared-bus","design"):
            self.assertIn("references/"+name+".md",body)

    def test_boundary(self):
        body=(SKILL/"SKILL.md").read_text("utf8")
        for item in ("--brief","diff","freeze","eligible","write-v3","finish","verification.json","DRC","NC"):
            self.assertIn(item,body)
        self.assertNotIn("easyeda-agent",body)
        self.assertNotIn("easyeda-api",body)
        self.assertNotIn(".codex/",body)

if __name__=="__main__":
    unittest.main(verbosity=2)
