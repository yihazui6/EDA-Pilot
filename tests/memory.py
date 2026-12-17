"""Offline checks of the feedback path; all writes go into a disposable directory."""
from copy import deepcopy
import os
from unittest.mock import patch
import sys
import unittest
import cases
from cases import SKILL, DOC, CACHE, DATA

sys.path.insert(0, str(SKILL/'scripts'))
import experience as mem


def sample():
    entry = {'props':{'Designator':'SW1','Supplier Part':'C231643'},
             'pinInfoMap':{'1':{'net':'KEY_PREV'}}}
    return {'doc':{'parentProjectUuid':'proj','uuid':'page'},
            'parts':[dict(ref='SW1',info=dict(X=1,Y=2,Rotation=0),nc={'1':False})],
            'net':{'components':{'sw':entry}}, 'drc':[]}


class Memory(unittest.TestCase):
    cli = cases.Cases.cli

    def setUp(self):
        cases.Cases.setUp(self)
        env = patch.dict(os.environ, EDA_PILOT_MEMORY=str(self.job))
        env.start()
        self.addCleanup(env.stop)
        self.db = mem.database()
        self.addCleanup(self.db.close)
        self.first = mem.capture(self.db,mem.normalize(sample()))

    def test_rewire(self):
        changed = sample()
        changed['net']['components']['sw']['pinInfoMap']['1']['net'] = ''
        changed['parts'][0]['info']['X'] = 3
        result = mem.capture(self.db,mem.normalize(changed),self.first['sample'])
        self.assertEqual(len(result['changes']),2)
        self.assertIn('SW1.1',result['added'][0])
        self.assertTrue(result['candidates'])
        self.assertFalse(mem.recall(self.db,'sch',['C231643']))
        self.assertEqual(self.first,mem.capture(self.db,mem.normalize(sample())))

    def test_unresolved(self):
        changed = sample()
        pin = changed['net']['components']['sw']['pinInfoMap']['1']
        pin['netUnresolved'] = False
        self.assertEqual(self.first, mem.capture(self.db, mem.normalize(changed)))
        pin['netUnresolved'] = True
        result = mem.capture(self.db, mem.normalize(changed), self.first['sample'])
        self.assertNotEqual(result['sample'], self.first['sample'])
        self.assertEqual([c['item'] for c in result['changes']], ['连接/SW1.1'])
        self.assertIn('SW1.1 网络未解析', result['added'])
        fixed = mem.capture(self.db, mem.normalize(sample()), result['sample'])
        self.assertEqual(fixed['disappeared'], result['added'])

    def test_supplier_conflict(self):
        changed = sample()
        info = changed['parts'][0]['info']
        info['SupplierId'] = 'C231643'
        self.assertEqual(self.first, mem.capture(self.db, mem.normalize(changed)))
        info['SupplierId'] = 'C999'
        with self.assertRaisesRegex(ValueError, 'SW1.*料号'):
            mem.normalize(changed)
        changed['net']['components']['sw']['props']['Supplier Part'] = 'C999'
        updated = mem.normalize(changed)
        self.assertEqual(updated['codes'], ['C999'])
        self.assertEqual(mem.compare(mem.normalize(sample()), updated)['changes'][0]['item'], '物料/SW1')

    def test_primitive_ids(self):
        for group in ('wires', 'texts', 'rectangles'):
            with self.subTest(group=group):
                changed = sample()
                changed[group] = [{'PrimitiveId':'a'}, {'PrimitiveId':'b'}]
                self.assertIn(group+'/b', mem.normalize(changed)['facts'])
                for invalid in ('a', ' ', None):
                    changed[group][1]['PrimitiveId'] = invalid
                    with self.assertRaises(ValueError):
                        mem.normalize(changed)

    def test_scope(self):
        mem.approve(self.db,self.first['case'],'查按键','实测')
        self.assertFalse(mem.recall(self.db,'sch',['C231643']))
        self.assertTrue(mem.recall(self.db,'sch',identity=['proj','page']))
        with self.assertRaises(ValueError):
            mem.approve(self.db,self.first['case'],'查按键','实测','C999')
        changed = sample()
        changed['doc']['uuid'] = 'other'
        with self.assertRaises(ValueError):
            mem.capture(self.db,mem.normalize(changed),self.first['sample'])
        changed['parts'] *= 2
        with self.assertRaises(ValueError):
            mem.normalize(changed)

    def test_plan_recall(self):
        selection, lock, plan = [self.job/x for x in ('select','lock','plan')]
        mem.approve(self.db,self.first['case'],'核对按键','测试用例','C231643')
        self.cli('select',DOC,selection,*CACHE,'--requirements', DATA/'requirements.json')
        self.cli('freeze',DOC,lock,*CACHE,'--lock',selection)
        result = self.cli('plan',DOC,plan,*CACHE,'--lock',lock)
        self.assertEqual(result['localReminders'][0]['advice'],'核对按键')
        self.assertTrue(self.cli('check',plan)['layoutOK'])

    def test_pcb(self):
        a = dict(comps=[dict(d='U1',x=1,y=2,r=0,l=1,pads=[dict(n=1,net='VDD')])],
                 tracks=[dict(id='t',w=5)],arcs=[],vias=[],pours=[])
        b = deepcopy(a)
        b['comps'][0]['x'] = 4
        b['tracks'][0]['w'] = 0
        diff = mem.compare(mem.normalize(a,'a'),mem.normalize(b,'a'))
        self.assertEqual(len(diff['changes']),2)
        self.assertTrue(diff['added'])
        with self.assertRaises(ValueError):
            mem.compare(mem.normalize(a,'a'),mem.normalize(b,'b'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
