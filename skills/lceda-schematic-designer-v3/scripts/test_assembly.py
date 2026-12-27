"""Offline smoke tests for general module assembly. No project assets or EDA required."""
from pathlib import Path
import sys,unittest,tempfile
sys.path.insert(0,str(Path(__file__).resolve().parent))
from assemble import place,plan
from fixed_frames import merge
import argparse

def sample(ports):
    return dict(title='test',size=[300,200],ports=ports,flags={},parts={
     'R1':dict(ref='R1',id='part',code='C1',model='X',device='x',symbol='s',footprint='f',library='l',
          pins={'1':'power','2':'internal'},nc={'1':False,'2':False},pinXY={'1':[10,-60],'2':[50,-60]})},
     geometry=[[dict(id='txt',type='TEXT'),dict(x=17,y=-18,value='98')],
               [dict(id='part',type='COMPONENT'),dict(x=30,y=-60)],
               [dict(id='attr',type='ATTR'),dict(key='Designator',parentId='part',value='R1')],
               [dict(id='wire',type='WIRE'),{}],[dict(id='n',type='ATTR'),dict(parentId='wire',key='NET',value='internal')]])
class Assembly(unittest.TestCase):
 def setUp(self):
    from catalog import dump
    d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup);self.root=Path(d.name)
    dump(self.root/'unit.json',sample(['power']))
    self.s=dict(name='Example',project='Example',include=['consumer'],common=[],power=['power'],catalog={
    'consumer':dict(file='unit.json'),'provider':dict(file='unit.json',provides=['power'])})
 def test_auto(self):
    o,c,r=plan(self.s,self.root)
    self.assertEqual(r['added'],[['consumer','power','provider']])
    self.assertEqual(c['nets']['power'],['R1.1','R2.1'])
    self.assertEqual(c['nets']['internal_1'],['R2.2'])
    self.assertEqual([v['value'] for h,v in o['geometry'] if h['type']=='ATTR'],['R1','internal','R2','internal_1'])
    self.assertEqual([v['value'] for h,v in o['geometry'] if h['type']=='TEXT'][:2],['01','02'])
 def test_missing(self):
    del self.s['catalog']['provider']
    with self.assertRaisesRegex(ValueError,'provider'):plan(self.s,self.root)
 def test_ambiguous(self):
    self.s['catalog']['more']=self.s['catalog']['provider'].copy()
    with self.assertRaisesRegex(ValueError,'ambiguous'):plan(self.s,self.root)
 def test_space(self):
    with self.assertRaisesRegex(ValueError,'fit'):place({'module':dict(size=[800,1000])})
 def test_binding(self):
    from local_frame import compose
    m=sample(['power'])
    m['geometry'].append([dict(id='line',type='LINE'),{}])
    m['geometry'][-2][1]['valueVisible']=True
    rows={'C1':dict(geom=dict(pins=[dict(pinNumber='2',pinId='pin')]))}
    patch=dict(bind=[['R1','2','signal']],wires=[['signal','R',['R1.2',[80,-60]]]])
    with self.assertRaisesRegex(ValueError,'occupied'):compose(patch,m,rows,m)
    m['parts']['R1']['pins']['2']=''
    m['parts']['R1']['nc']['2']=True
    m['geometry'].append([dict(id='mark',type='ATTR'),dict(key='NO_CONNECT',parentId='part-pin')])
    out=compose(patch,m,rows,m)
    self.assertFalse(out['parts']['R1']['nc']['2'])
    self.assertTrue(m['parts']['R1']['nc']['2'])
    self.assertIn('signal',out['ports'])
    patch['wires']=[]
    with self.assertRaisesRegex(ValueError,'unwired'):compose(patch,m,rows,m)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('library',type=Path,nargs='?')
    lib=p.parse_args().library
    sys.path.insert(0,str(lib.resolve()/'scripts' if lib else Path(__file__).resolve().parent/'modules'))
    unittest.main(argv=['test'])
