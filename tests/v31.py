"""Offline V3.1 checks. No real dialog acceptance, EDA session or production log."""
from pathlib import Path
import sys
from unittest.mock import patch
import unittest
import copy
import cases

DATA=cases.DATA
sys.path.insert(0,str(cases.SKILL/'scripts'))
import board,consent,contract,design_policy,refine
sys.path.insert(0,str(cases.SKILL/'scripts/modules'))
import designer_input

DOC=DATA/'example-v31.json'
REQ=['--requirements',DATA/'requirements-v31.json',*cases.CACHE]


class Guards(unittest.TestCase):
    setUp=cases.Cases.setUp
    cli=cases.Cases.cli

    def chain(self):
        a,b=self.job/'selected',self.job/'frozen'
        self.cli('select',DOC,a,*REQ)
        self.cli('freeze',DOC,b,*cases.CACHE,'--lock',a)
        return a,b

    def test_missing_or_cancel(self):
        a=self.job/'selection'
        self.cli('select',DOC,a,*REQ,expected=1)
        with patch.object(consent,'human',return_value=False),patch.object(sys,'argv',
                list(map(str,['board','select',DOC,a,*REQ,'--confirm-window']))):
            with self.assertRaisesRegex(ValueError,'未获'):board.main()
        self.assertFalse(a.exists())

    def test_receipt(self):
        a,b=self.chain()
        lock=board.read(b)
        with patch.object(consent,'log_dir',return_value=self.job/'approvals'):
            self.assertEqual(consent.verify_lock(lock),'core')
            forged=copy.deepcopy(lock)
            forged['confirmation']['decision']['record']='0'*64
            with self.assertRaises(ValueError):consent.verify_lock(forged)
            old=board.read(a)['confirmation']['decision']['id']
            (consent.log_dir()/(old+'.json')).write_text('{}',encoding='utf8')
            with self.assertRaises((ValueError,KeyError)):consent.verify_lock(lock)

    def test_write(self):
        _,b=self.chain()
        path=self.job/'preview'
        result=self.cli('plan',DOC,path,*cases.CACHE,'--lock',b)
        plan=board.load_checked(path,result['review'],b)
        self.assertTrue(board.read(path/'check.json')['optimized'])
        self.cli('write',path,self.job/'no-write','--session','offline00','--name',plan['name'],
                 '--approved',result['review'],'--lock',b,expected=1)
        args=(plan,'offline00',self.job/'no-write',plan['name'],path,result['review'],b)
        with patch.object(consent,'log_dir',return_value=self.job/'approvals'),patch.object(consent,'human') as ui:
            ui.return_value=False
            with self.assertRaisesRegex(ValueError,'未获'):consent.write(*args)
            ui.return_value=True
            self.assertEqual(consent.write(*args)['stage'],'write')
            def drift(*unused):
                (path/'preview.html').write_text('changed',encoding='utf8')
                return True
            ui.side_effect=drift
            with self.assertRaises(ValueError):consent.write(*args)
        self.assertFalse(args[2].exists())

    def test_change(self):
        a,_=self.chain()
        old=board.read(a)
        body=copy.deepcopy(old['body'])
        body['requirements']['summary'].append('新约束')
        with self.assertRaises(ValueError):contract.freeze(body,old)
        changed=contract.freeze(body,old,'新约束',contract.ticket(old,body))
        with patch.object(consent,'log_dir',return_value=self.job/'approvals'),patch.object(consent,'human',return_value=False) as ui:
            with self.assertRaises(ValueError):consent.authorize_lock(changed,old,'all')
            with self.assertRaises(ValueError):consent.authorize_lock(changed,old,None)
            self.assertEqual(ui.call_args.args[0],'change')
            ui.return_value=True
            consent.authorize_lock(changed,old,None)
            self.assertEqual(consent.verify_lock(changed),'core')
            changed['confirmation']['change']['record']=''
            with self.assertRaises(ValueError):consent.verify_lock(changed)

    def test_direct_freeze(self):
        _,b=self.chain()
        lock=contract.freeze(board.read(b)['body'])
        with self.assertRaises(ValueError):consent.verify_lock(lock)
        with patch.object(consent,'log_dir',return_value=self.job/'approvals'),patch.object(consent,'human',return_value=True) as ui:
            consent.authorize_lock(lock,None,'recommend')
            self.assertEqual([call.args[0] for call in ui.call_args_list],['selection','circuit'])
            self.assertEqual(consent.verify_lock(lock),'recommend')

    def test_alias(self):
        a=self.job/'old'
        self.cli('freeze',cases.DOC,a,*cases.CACHE,'--requirements',DATA/'requirements.json')
        lock=board.read(a)
        self.assertEqual(lock['confirmation']['legacy']['stage'],'legacy')
        self.assertIn('V3V3',lock['body']['power'])

    def test_domain(self):
        body=dict(stage='circuit',requirements=dict(summary=[],powerRoles=design_policy.ROLES.copy()),
                  parts={},power=list(design_policy.ROLES.values()))
        self.assertFalse(design_policy.inspect(body)['errors'])
        body['requirements']['powerRoles']['protected_5v']='VBUS'
        body['parts']['F1']=dict(pins={'1':'VBUS','2':'VBUS'})
        self.assertGreaterEqual(len(design_policy.inspect(body)['errors']),2)

    def test_evidence(self):
        req={'summary':[]}
        body=dict(stage='circuit',requirements=req,parts={'U1':dict(model='STM32F103C8T6',pins={'1':'USB_DP'})})
        self.assertTrue(design_policy.inspect(body)['errors'])
        claim=dict(ref='U1',feature='usb_device',source='unit fixture',section='1',conclusion='device',supported=True)
        req['capabilities']=[claim]
        self.assertFalse(design_policy.inspect(body)['errors'])
        req['capabilities'].append(dict(claim,feature='rom_usb_dfu'))
        self.assertTrue(design_policy.inspect(body)['errors'])
        req['capabilities'].pop()
        req['summary']=['BOOT0 USB DFU']
        self.assertTrue(design_policy.inspect(body)['errors'])

    def test_supply(self):
        v=dict(power=['GND','V3V3'],nets={'V3V3':[]},components={'R1':{'pins':{'1':'V3V3'}}})
        with self.assertRaises(ValueError):designer_input.map_supply(v,'+5V')
        v['nets']['+3.3V']=[]
        with self.assertRaises(ValueError):designer_input.map_supply(v,'+3.3V')
        del v['nets']['+3.3V']
        designer_input.map_supply(v,'+3.3V')
        self.assertEqual(v['components']['R1']['pins']['1'],'+3.3V')

    def test_split(self):
        path=[[0,0,20,0],[0,0,0,30],[0,0,-20,0],[0,0,0,-30]]
        spec={'frames':{'key':{'wires':[dict(text=[20,0],path=path)]}}}
        new=next(refine.split_label(spec))
        self.assertEqual(len(path),4)
        self.assertEqual(max(map(len,refine.nodes(new['frames']['key']['wires'][0]['path']).values())),3)

    def test_compare(self):
        auto=self.cli('demo',self.job/'classic','--classic')
        opt=self.cli('demo',self.job/'opt','--optimize')
        self.assertGreater(opt['compared'],auto['compared'])
        self.assertLess(opt['stats']['labels'],auto['stats']['labels'])
        for field in ('parts','pins','nets','nc'):
            self.assertEqual(auto['stats'][field],opt['stats'][field])


if __name__=='__main__':
    unittest.main(verbosity=2)
