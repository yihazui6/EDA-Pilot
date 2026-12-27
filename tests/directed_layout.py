"""No live editor or personal databases. Exercise all three layout paths."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from copy import deepcopy
import cases

SKILL=cases.SKILL
sys.path.insert(0,str(SKILL/'scripts'))
import board
import directed


class Layout(unittest.TestCase):
    cli=cases.Cases.cli

    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix='排版 V3 ')
        self.addCleanup(temp.cleanup)
        self.job=Path(temp.name)
        env=patch.dict(os.environ, EDA_PILOT_MEMORY=str(self.job/'memory'),
                       EDA_PILOT_LIBRARY=str(self.job/'library'))
        env.start()
        self.addCleanup(env.stop)
        self.auto=self.job/'auto'
        self.cli('demo',self.auto)
        self.data=board.read(self.auto/'input.json')
        self.spec=board.read(cases.DATA/'layout-ai.json')
        self.hybrid=board.read(cases.DATA/'layout-hybrid.json')
        self.first,self.second=self.spec['frames'].values()

    def test_locked_modes(self):
        selection,lock=self.job/'selection',self.job/'lock'
        self.cli('select',cases.DOC,selection,*cases.CACHE,'--requirements',cases.DATA/'requirements.json')
        self.cli('freeze',cases.DOC,lock,*cases.CACHE,'--lock',selection)
        folders=[]
        for mode in ['auto','ai','hybrid']:
            out=self.job/('locked-'+mode)
            args=[] if mode=='auto' else ['--layout',cases.DATA/('layout-'+mode+'.json')]
            result=self.cli('plan',cases.DOC,out,*cases.CACHE,'--lock',lock,*args)
            self.assertTrue(result['eligible'])
            plan=board.load_checked(out,result['review'],lock)
            self.assertEqual(self.cli('check',out)['stats']['pins'],34)
            self.assertEqual(len(plan['parts']),15)
            if mode=='ai':
                self.assertEqual(len([w for w in plan['wires'] if w['n']=='EN']),1)
            folders.append(out)
        html=self.job/'compare.html'
        result=self.cli('compare-layouts',*folders,'--html',html)
        self.assertEqual([e['mode'] for e in result['layouts']],['auto','ai','hybrid'])
        self.assertEqual(html.read_text('utf8').count('data:image/svg+xml;base64,'),3)
        self.cli('compare-layouts',folders[0],self.auto,expected=1)
        board.save(lock,{})
        with self.assertRaises(ValueError):
            board.load_checked(out,board.sha(out/'manifest.json'),lock)

    def test_round_trip(self):
        file=self.job/'editable.json'
        self.cli('layout-template',self.auto,file)
        self.cli('layout-template',self.auto,file,expected=1)
        out=self.job/'rebuilt'
        self.cli('demo',out,'--layout',file)
        self.assertFalse(self.cli('check',out)['eligible'])
        self.assertEqual((out/'preview.svg').read_bytes(),(self.auto/'preview.svg').read_bytes())
        self.assertNotIn('layout.json',board.read(self.auto/'manifest.json')['files'])

    def test_anchors(self):
        spec=dict(mode='hybrid',frames={'低有效按键':dict(anchors={'SW2':[500,700]})})
        out=self.job/'anchored'
        board.save(self.job/'anchor.json',spec)
        self.cli('demo',out,'--layout',self.job/'anchor.json')
        p=board.load_checked(out)
        xy={a['r']:[a['x'],a['y']] for a in p['parts']}
        self.assertEqual(xy['SW2'],[500,700])
        self.assertEqual(xy['R44'],[420,750])
        self.assertEqual(len(xy),15)
        self.assertFalse(self.cli('check',out)['eligible'])

    def test_no_wires(self):
        for f in self.spec['frames'].values():
            del f['wires']
        _,p,r=next(directed.candidates(self.data,self.spec))
        self.assertTrue(r['ok'],r['errors'])
        self.assertTrue(p['wires'])

    def test_mix(self):
        self.hybrid['frames']['滤波与复位']=self.second
        _,p,r=next(directed.candidates(self.data,self.hybrid))
        self.assertTrue(r['ok'],r['errors'])
        self.assertEqual(sum(a['role']=='manual' for a in p['parts']),6)
        self.assertEqual(sum(a['role']=='key' for a in p['parts']),9)

    def test_conflicts(self):
        f=self.hybrid['frames']['低有效按键']
        for anchors in [{'SW1':[50,50]},{'SW1':[450,800],'SW2':[450,800]},
                        {'SW1':[450,800],'R43':[800,800]}]:
            f['anchors']=anchors
            self.reject(self.hybrid)

    def reject(self,spec):
        try:
            rows=list(directed.candidates(self.data,spec))
        except ValueError:
            return
        self.assertTrue(rows and all(not result['ok'] for _,_,result in rows))

    def test_forbidden_fields(self):
        for extra in [dict(power=[]),dict(pins={}),dict(device='other'),dict(nets={}),
                      dict(mode='unknown'),dict(source='stale')]:
            self.reject(dict(self.spec,**extra))
        for row in [[300,400,45],[301,400,90],[True,400,0],[300,400,90,[0,0,'bad']]]:
            self.first['parts']['SW1']=row
            self.reject(self.spec)
        del self.first['parts']['SW1']
        self.reject(self.spec)

    def test_faults(self):
        for fault in ('diagonal','wire','incomplete','overlap','outside','caption','flag','orphan','duplicate'):
            with self.subTest(fault=fault):
                spec=deepcopy(self.spec)
                a,b=spec['frames'].values()
                paths=b['wires'][-1]['path']
                if fault=='diagonal':paths[0][0]+=5
                if fault=='wire':b['wires'][-1]['n']='GND'
                if fault=='incomplete':paths.pop()
                if fault=='overlap':b['box']=a['box']
                if fault=='outside':b['box'][0]=-100
                if fault=='caption':b['parts']['TP2'][3]=b['parts']['R1'][3]
                if fault=='flag':b['wires'][0]['flag'][2]='ground'
                if fault=='orphan':paths.append([700,455,725,455])
                if fault=='duplicate':paths.append(paths[0])
                self.reject(spec)

    def test_manual_rotation(self):
        # Rotate one physical probe, then update its terminal and caption.
        tp=self.second['parts']['TP2']
        tp[2]=180
        tp[0]=1280
        tp[3]=[1280,470,'middle']
        self.second['wires'][-1]['path'][-1][2]=1290
        # Approach the now right-facing pin from outside, not through the probe.
        self.second['wires'][-1]['path'][-1:]=[
            [980,435,1100,435],[1100,435,1100,390],[1100,390,1340,390],
            [1340,390,1340,435],[1340,435,1290,435]]
        self.second['wires'][-1]['text']=[1180,400,5,9]
        _,p,r=next(directed.candidates(self.data,self.spec))
        self.assertTrue(r['ok'],r['errors'])
        self.assertEqual(next(a['a'] for a in p['parts'] if a['r']=='TP2'),180)

    def test_no_fallback(self):
        self.second['wires'][-1]['path'].pop()
        file=self.job/'bad.json'
        board.save(file,self.spec)
        out=self.job/'failed'
        self.cli('demo',out,'--layout',file,expected=1)
        self.assertFalse((out/'manifest.json').exists())
        self.assertTrue(board.read(out/'candidates.json')[0]['errors'])

    def test_tamper(self):
        out=self.job/'valid'
        self.cli('demo',out,'--layout',cases.DATA/'layout-ai.json')
        self.cli('check',out)
        path=out/'layout.json'
        self.first['parts']['SW1'][0]+=5
        board.save(path,self.spec)
        self.cli('check',out,expected=1)
        # Even if all local file hashes are refreshed, geometry must match the instructions.
        check=board.read(out/'check.json')
        check['layoutDigest']=board.sha(path)
        board.save(out/'check.json',check)
        seal=board.read(out/'manifest.json')
        for f in ('check.json','layout.json'):
            seal['files'][f]=board.sha(out/f)
        board.save(out/'manifest.json',seal)
        self.assertIn('排版与约束不一致',self.cli('check',out,expected=1)['error'])


if __name__=='__main__':
    unittest.main(verbosity=2)
