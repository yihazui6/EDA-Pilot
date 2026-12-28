"""Offline schematic V3.2 checks. Keep the v31 entry point for existing callers."""
from pathlib import Path
import sys
from unittest.mock import patch
import unittest
import copy
import json
import os
import cases

DATA=cases.DATA
sys.path.insert(0,str(cases.SKILL/'scripts'))
import board,consent,contract,design_policy,refine
sys.path.insert(0,str(cases.SKILL/'scripts/modules'))
import designer_input

DOC=DATA/'example-v31.json'
REQ=['--requirements',DATA/'requirements-v31.json',*cases.CACHE]


class Guards(unittest.TestCase):
    cli=cases.Cases.cli

    def setUp(self):
        cases.Cases.setUp(self)
        env=patch.dict(os.environ,EDA_PILOT_LIBRARY=str(self.job/'library'),
                       EDA_PILOT_MEMORY=str(self.job/'memory'))
        env.start()
        self.addCleanup(env.stop)

    def chain(self):
        a,b=self.job/'selected',self.job/'frozen'
        self.cli('select',DOC,a,*REQ)
        self.cli('freeze',DOC,b,*cases.CACHE,'--lock',a)
        return a,b

    def test_legacy_flag(self):
        path=self.job/'selected'
        self.cli('select',DOC,path,*REQ,'--confirm-window')
        self.assertNotIn('confirmation',board.read(path))

    def test_integrity(self):
        _,b=self.chain()
        lock=board.read(b)
        consent.verify_lock(lock)
        lock['body']['requirements']['summary'].append('changed')
        with self.assertRaises(ValueError):consent.verify_lock(lock)

    def test_write(self):
        _,b=self.chain()
        path=self.job/'preview'
        result=self.cli('plan',DOC,path,*cases.CACHE,'--lock',b)
        plan=board.load_checked(path,result['review'],b)
        self.assertTrue(board.read(path/'check.json')['optimized'])
        self.assertFalse(result['approvalRequired'])
        args=(plan,'offline00',self.job/'no-write',plan['name'],path,result['review'],b)
        for _ in range(2):
            self.assertEqual(consent.write(*args)['stage'],'write')
        with patch.object(board.native,'run',side_effect=RuntimeError('offline')) as run, patch.object(
                sys,'argv',list(map(str,['board','write',path,args[2],'--session',args[1],
                '--name',args[3],'--approved',args[5],'--lock',b]))):
            with self.assertRaisesRegex(RuntimeError,'offline'):board.main()
            run.assert_called_once()
        (path/'preview.html').write_text('changed',encoding='utf8')
        with self.assertRaises(ValueError):consent.write(*args)
        self.assertFalse(args[2].exists())

    def test_change(self):
        a,_=self.chain()
        old=board.read(a)
        body=copy.deepcopy(old['body'])
        body['requirements']['summary'].append('新约束')
        with self.assertRaises(ValueError):contract.freeze(body,old)
        changed=contract.freeze(body,old,'新约束',contract.ticket(old,body))
        consent.verify_lock(changed)
        self.assertTrue(changed['changes'])

    def test_direct_freeze(self):
        _,b=self.chain()
        consent.verify_lock(contract.freeze(board.read(b)['body']))

    def test_alias(self):
        a=self.job/'old'
        self.cli('freeze',cases.DOC,a,*cases.CACHE,'--requirements',DATA/'requirements.json')
        lock=board.read(a)
        self.assertIn('V3V3',consent.verify_lock(lock)['legacyNames'])
        self.assertIn('V3V3',lock['body']['power'])

    def test_power_provenance(self):
        _,b=self.chain()
        old=board.read(b)
        body=copy.deepcopy(old['body'])
        req=body['requirements']
        req['electrical']={'battery':{'minV':3.4,'ccMinV':3.0}}
        contract.requirements(req)
        args=body,old,'分开充电与系统工况',contract.ticket(old,body)
        with self.assertRaisesRegex(ValueError,'变更须记录'):contract.freeze(*args)
        req['sources']={'battery.'+k:dict(kind='assumption',value=v,basis='工况敏感性分析')
                        for k,v in req['electrical']['battery'].items()}
        contract.requirements(req)
        contract.freeze(body,old,args[2],contract.ticket(old,body))
        req['sources']['battery.minV']['value']=3.7
        with self.assertRaisesRegex(ValueError,'不匹配'):contract.requirements(req)

    def test_power_coverage(self):
        import electrical
        c=dict(pins={'1':'OUT','2':'FB'},lcsc='unknown',
               geom=dict(pins=[dict(pinNumber='1',pinName='SW'),dict(pinNumber='2',pinName='FB')]))
        result=electrical.evaluate(dict(components={'U1':c}),{})
        self.assertIn('POWER_STAGE_REVIEW',[i['code'] for i in result['warnings']])
        with self.assertRaises(ValueError):electrical.validate({'rail':dict(continuousMa=3,peakMa=2)})

    def test_evidence_text_not_verified(self):
        r=contract.assertions(dict(components={}),{'manual':{'背光':'未提供手册'}})
        self.assertEqual(r['warnings'][0]['code'],'MANUAL_REVIEW')
        self.assertFalse(r['checks'])

    def test_trial_rechecks_without_overwrite(self):
        _,lock=self.chain()
        before=self.job/'base'
        self.cli('plan',DOC,before,*cases.CACHE,'--lock',lock)
        old=board.sha(before/'manifest.json')
        req=board.read(before/'requirements.json')
        changed=self.job/'trial.json'
        dest=self.job/'candidate'
        args=['repair',before,DOC,dest,'--requirements',changed,*cases.CACHE,'--reason','测试手册依据']
        board.save(changed,req)
        self.assertIn('无变更',self.cli(*args,expected=1)['error'])
        req.setdefault('manual',{})['test']='假设待核'
        board.save(changed,req)
        self.assertTrue(self.cli(*args,expected=1)['needsReview'])
        log=board.read(dest/'delta.json')
        self.assertTrue(any('假设待核' in row['message'] for row in log['issues']))
        self.assertTrue(log['changedRequirements'])
        self.assertIn('保留原版',log['decision'])
        self.assertEqual(log['before'],old)
        self.cli(*args,expected=1)
        self.assertEqual(board.sha(before/'manifest.json'),old)

    def wrong_pin(self, *options):
        doc=board.read(DOC)
        doc['components']['SW1']['pins']['1']='KEY_NEXT'
        wrong,lock,before=[self.job/n for n in ('wrong.json','lock','before')]
        board.save(wrong,doc)
        self.cli('freeze',wrong,lock,'--requirements',REQ[1],*options)
        self.cli('plan',wrong,before,'--lock',lock,*options,expected=1)
        return wrong,lock,before

    def test_trial_cannot_drop_pin_requirement(self):
        wrong,_,before=self.wrong_pin(*cases.CACHE)
        req=board.read(REQ[1])
        del req['pins']['SW1.1']
        reduced=self.job/'reduced.json'
        board.save(reduced,req)
        trial=self.job/'rejected'
        result=self.cli('repair',before,wrong,trial,*cases.CACHE,'--requirements',reduced,
                        '--reason','反例，删除硬要求',expected=1)
        self.assertIn('保留原版',result['decision'])
        plan,lock=trial/'plan',trial/'lock.json'
        check=self.cli('check',plan,expected=1)
        self.assertFalse(check['eligible'])
        self.assertFalse(board.read(plan/'review.json')['eligible'])
        self.assertFalse(board.read(plan/'check.json')['eligible'])
        with self.assertRaises(ValueError):
            board.load_checked(plan,board.sha(plan/'manifest.json'),lock)
        with patch.object(board.native,'run') as run, patch.object(sys,'argv',list(map(str,[
                'board','write',plan,self.job/'no-write','--session','offline00','--lock',lock,
                '--name',board.read(plan/'plan.json')['name'],'--approved',board.sha(plan/'manifest.json')]))):
            with self.assertRaises(ValueError):board.main()
            run.assert_not_called()
        self.cli('plan',wrong,self.job/'replan','--lock',lock,*cases.CACHE,expected=1)
        self.cli('freeze',wrong,self.job/'derived','--lock',lock,*cases.CACHE,expected=1)

    def test_legacy_trial_is_read_only(self):
        wrong,lock,before=self.wrong_pin(*cases.CACHE)
        req=board.read(REQ[1])
        del req['pins']['SW1.1']
        short,outer,plan=self.job/'short.json',self.job/'legacy.json',self.job/'moved'
        board.save(short,req)
        self.cli('freeze',wrong,outer,'--requirements',short,*cases.CACHE)
        self.cli('plan',wrong,plan,'--lock',outer,*cases.CACHE)
        # Old repair sealed a normal-looking, eligible preview before comparing it.
        # Reproduce that format without a Git checkout, paths or a sibling delta file.
        parent,body=board.read(lock),board.read(outer)['body']
        chain=dict(parent=parent['digest'],reason='删除逐脚要求',
                   changes=contract.changes(parent,body),body=body)
        legacy=dict(format='lceda-v3/lock/1',digest=board.intake.digest(chain),**chain)
        board.save(outer,legacy)
        board.save(plan/'baseline.json',legacy)
        findings=board.read(plan/'findings.json')
        board.save(plan/'findings.json',dict(findings,changes=chain['changes']))
        manifest=board.read(plan/'manifest.json')
        for name in ('baseline.json','findings.json'):
            manifest['files'][name]=board.sha(plan/name)
        board.save(plan/'manifest.json',manifest)
        seal=board.sha(plan/'manifest.json')
        self.assertTrue(board.read(plan/'check.json')['eligible'])
        loaded=board.load_checked(plan,historical=True)
        result=self.cli('recheck',before,plan,self.job/'delta.json',expected=1)
        self.assertIn('保留原版',result['decision'])
        self.assertFalse(self.cli('check',plan,expected=1).get('eligible'))
        with self.assertRaises(ValueError):
            consent.write(loaded,'offline00',self.job/'no-write',loaded['name'],plan,seal,outer)
        self.cli('plan',wrong,self.job/'replan','--lock',outer,*cases.CACHE,expected=1)
        self.cli('freeze',wrong,self.job/'derived','--lock',outer,*cases.CACHE,expected=1)
        self.assertFalse((self.job/'derived').exists())
        self.assertEqual(board.sha(plan/'manifest.json'),seal)

    def test_explicit_circuit_change(self):
        _,lock,_=self.wrong_pin(*cases.CACHE)
        updated,plan=self.job/'updated',self.job/'preview'
        diff=self.cli('diff',DOC,'--lock',lock,*cases.CACHE,expected=1)
        self.cli('freeze',DOC,updated,'--lock',lock,*cases.CACHE,
                 '--change',diff['change'],'--reason','按原要求恢复按键接线')
        self.cli('plan',DOC,plan,'--lock',updated,*cases.CACHE)
        check=self.cli('check',plan)
        self.assertTrue(check['eligible'])
        board.load_checked(plan,check['review'],updated)
        changed=board.read(updated)
        changed['change']='0'*64
        with self.assertRaises(ValueError):contract.validate_lock(changed)

    def test_trial_report_bound_to_candidate(self):
        _,_,before=self.wrong_pin(*cases.CACHE)
        dest=self.job/'fixed'
        self.cli('autofix',before,dest,*cases.CACHE)
        trial=dest/'trial'
        plan,lock,delta=trial/'plan',trial/'lock.json',trial/'delta.json'
        check=self.cli('check',plan)
        self.assertTrue(check['eligible'])
        loaded=board.load_checked(plan,check['review'],lock)
        args=loaded,'offline00',self.job/'no-write',loaded['name'],plan,check['review'],lock
        self.assertEqual(consent.write(*args)['stage'],'write')
        original=board.read(delta)
        self.assertEqual(original['after'],check['review'])
        derived=self.job/'derived'
        self.cli('freeze',DOC,derived,'--lock',lock,*cases.CACHE,expected=1)
        self.assertFalse(derived.exists())
        edit=self.job/'edit.json'
        doc=board.read(DOC)
        doc['components']['R43']['value']='10000'
        board.save(edit,doc)
        diff=self.cli('diff',edit,'--lock',lock,*cases.CACHE,expected=1)
        opts=['--lock',lock,'--change',diff['change'],'--reason','同值不同写法',*cases.CACHE]
        for change in (dict(decision='修改过的结论'),dict(after='0'*64)):
            board.save(delta,dict(original,**change))
            with self.assertRaises(ValueError):consent.write(*args)
            self.cli('freeze',edit,derived,*opts,expected=1)
            self.assertFalse(derived.exists())
        delta.unlink()
        self.cli('check',plan,expected=1)
        with self.assertRaises(ValueError):consent.write(*args)
        self.cli('freeze',edit,derived,*opts,expected=1)
        self.assertFalse(derived.exists())
        board.save(delta,original)
        self.cli('freeze',edit,derived,*opts)
        self.assertEqual(board.read(derived)['parent'],board.read(lock)['digest'])

    def test_trial_no_improvement_and_stale_cache(self):
        _,lock=self.chain()
        base=self.job/'base'
        self.cli('plan',DOC,base,'--lock',lock,*cases.CACHE)
        doc=board.read(DOC)
        doc['components']['R43']['value']='10000'
        edit=self.job/'edit.json'
        board.save(edit,doc)
        out=self.job/'same'
        args=['repair',base,edit,out,'--requirements',REQ[1],'--reason','同值不同写法']
        cache=board.read(cases.CACHE[1])
        cache['rows']['C231643']['metadataSource']='legacy'
        cache['sha256']=board.intake.digest(cache['rows'])
        stale=self.job/'stale.json'
        board.save(stale,cache)
        result=self.cli(*args,'--cache',stale,expected=1)
        self.assertIn('丢失器件依据',result['error'])
        self.assertFalse(out.exists())
        result=self.cli(*args,*cases.CACHE,expected=1)
        self.assertIn('未证实改善',result['decision'])
        self.assertFalse(self.cli('check',out/'plan',expected=1)['eligible'])
        with self.assertRaises(ValueError):
            board.load_checked(out/'plan',board.sha(out/'plan/manifest.json'),out/'lock.json')

    def test_trial_conflicting_evidence(self):
        _,_,before=self.wrong_pin(*cases.CACHE)
        original=board.sha(before/'manifest.json')
        stale=self.job/'conflict.json'
        for key,value in (('Voltage Rating','16V'),('manufacturer','fixture'),
                          ('Tolerance','±10%')):
            with self.subTest(key=key):
                cache=board.read(cases.CACHE[1])
                row=cache['rows']['C86295']
                (row if key=='manufacturer' else row['ratings'])[key]=value
                cache['sha256']=board.intake.digest(cache['rows'])
                board.save(stale,cache)
                out=self.job/key
                result=self.cli('repair',before,DOC,out,'--cache',stale,'--requirements',REQ[1],
                                '--reason','仅修按键接线',expected=1)
                self.assertIn(key,result['error'])
                self.assertIn('C86295',result['error'])
                self.assertFalse(out.exists())
        # New evidence is fine when it does not replace an existing value.
        cache=board.read(cases.CACHE[1])
        cache['rows']['C86295']['ratings']['extra']='fixture'
        cache['sha256']=board.intake.digest(cache['rows'])
        board.save(stale,cache)
        trial=self.job/'added'
        self.cli('repair',before,DOC,trial,'--cache',stale,'--requirements',REQ[1],
                 '--reason','修复引脚并补充额定值')
        self.assertTrue(self.cli('check',trial/'plan')['eligible'])
        self.assertEqual(board.sha(before/'manifest.json'),original)

    def test_previous_trial_evidence(self):
        # Use the earlier lock format that only checked non-empty values.
        _,lock=self.chain()
        parent=board.read(lock)
        def legacy(body):
            chain=dict(parent=parent['digest'],reason='fixture',body=body,
                       changes=contract.changes(parent,body),
                       trial=dict(eligible=True,decision='fixture',delta='fixture',identityBy='lcsc'))
            return contract.validate_lock(dict(format=parent['format'],digest=board.intake.digest(chain),**chain))
        body=copy.deepcopy(parent['body'])
        parts=body['parts']
        parts['SW1']['pins']['1']='KEY_NEXT'
        self.assertFalse(contract.unverified_change(legacy(body)))
        parts['C1']['ratings']['Voltage Rating']='16V'
        unsafe=legacy(body)
        self.assertTrue(contract.unverified_change(unsafe))
        with self.assertRaisesRegex(ValueError,'旧版变更锁'):contract.freeze(body,unsafe)
        parts['C9']=parts.pop('C1')
        self.assertTrue(contract.unverified_change(legacy(body)))
        parts['C9']['ratings']['Voltage Rating']='10V'
        self.assertFalse(contract.unverified_change(legacy(body)))
        # A different part with a different catalogue code can have different ratings.
        parts['C1']=parts.pop('C9')
        parts['C1']['lcsc']='C999999'
        parts['C1']['ratings']['Voltage Rating']='16V'
        self.assertFalse(contract.unverified_change(legacy(body)))

    def test_recheck_conflicting_evidence(self):
        _,lock,before=self.wrong_pin(*cases.CACHE)
        cache=board.read(cases.CACHE[1])
        cache['rows']['C86295']['ratings']['Voltage Rating']='16V'
        cache['sha256']=board.intake.digest(cache['rows'])
        stale=self.job/'stale.json'
        board.save(stale,cache)
        after,updated=self.job/'after',self.job/'updated'
        args=['--cache',stale,'--lock',lock]
        diff=self.cli('diff',DOC,*args,expected=1)
        self.cli('freeze',DOC,updated,*args,'--change',diff['change'],'--reason','另行变更')
        self.cli('plan',DOC,after,'--cache',stale,'--lock',updated)
        out=self.job/'delta.json'
        result=self.cli('recheck',before,after,out,expected=1)
        self.assertIn('Voltage Rating',result['error'])
        self.assertFalse(out.exists())

    def test_trial_renumber_preserves_evidence(self):
        _,_,before=self.wrong_pin(*cases.CACHE)
        old=board.read(before/'input.json')['components']['C1']
        doc=board.read(DOC)
        doc['components']['C9']=doc['components'].pop('C1')
        edit,trial,stale=self.job/'edit.json',self.job/'trial',self.job/'stale.json'
        board.save(edit,doc)
        opts=['--requirements',REQ[1],'--reason','纠正按键并重排位号']
        for key in ('manufacturerPart','Voltage Rating','Tolerance'):
            with self.subTest(key=key):
                cache=board.read(cases.CACHE[1])
                row=cache['rows'][old['lcsc']]
                if key=='manufacturerPart':row['metadataSource']='legacy'
                elif key=='Tolerance':row['ratings'][key]='±10%'
                else:del row['ratings'][key]
                cache['sha256']=board.intake.digest(cache['rows'])
                board.save(stale,cache)
                out=self.job/key
                r=self.cli('repair',before,edit,out,*opts,'--cache',stale,expected=1)
                self.assertIn('C9',r['error'])
                self.assertIn(key,r['error'])
                self.assertFalse(out.exists())
        self.cli('repair',before,edit,trial,*opts,*cases.CACHE)
        new=board.read(trial/'plan/input.json')['components']['C9']
        for key in ('lcsc','pins','manufacturerPart','ratings'):
            self.assertEqual(new[key],old[key])
        check=self.cli('check',trial/'plan')
        self.assertTrue(check['eligible'])
        board.load_checked(trial/'plan',check['review'],trial/'lock.json')
        # Replaying a pre-fix trial cannot establish that the moved part was checked.
        legacy=board.read(trial/'lock.json')
        legacy['trial'].pop('identityBy',None)
        legacy['digest']=board.intake.digest({k:legacy[k] for k in ('parent','reason','changes','body','trial')})
        contract.validate_lock(legacy)
        self.assertTrue(contract.unverified_change(legacy))
        with self.assertRaisesRegex(ValueError,'旧版变更锁'):
            contract.freeze(legacy['body'],legacy)

    def test_trial_custom_layout(self):
        wrong,lock,base=self.wrong_pin(*cases.CACHE)
        for mode in ('ai','hybrid'):
            spec,before=self.job/(mode+'.json'),self.job/mode
            self.cli('layout-template',base,spec,'--mode',mode)
            if mode=='ai':
                manual=board.read(spec)
                for frame in manual['frames'].values():
                    for w in frame['wires']:
                        del w['text' if w['flag'] else 'flag']
                board.save(spec,manual)
            self.cli('plan',wrong,before,'--layout',spec,'--lock',lock,*cases.CACHE,expected=1)
            old=board.read(spec)
            for cmd in ('autofix','repair'):
                with self.subTest(mode=mode,cmd=cmd):
                    out=self.job/(cmd+mode)
                    if cmd=='autofix':
                        self.cli(cmd,before,out,*cases.CACHE)
                        out=out/'trial'
                    else:
                        self.cli(cmd,before,DOC,out,*REQ,'--reason','修复逐脚要求')
                    plan=out/'plan'
                    new=board.read(plan/'layout.json')
                    self.assertEqual(new['mode'],mode)
                    self.assertEqual(new['source'],board.intake.digest(board.read(plan/'input.json')))
                    self.assertNotEqual(new['source'],old['source'])
                    for name,frame in old['frames'].items():
                        for key in ('box','parts','notes','anchors'):
                            self.assertEqual(new['frames'][name].get(key),frame.get(key))
                        for w in frame.get('wires',[]):
                            if w['n'] not in ('KEY_NEXT','KEY_PREV'):
                                self.assertIn(w,new['frames'][name]['wires'])
                    self.assertEqual(board.read(plan/'circuit.json'),board.read(DOC))
                    self.assertTrue(self.cli('check',plan)['eligible'])
                    self.assertEqual(board.read(before/'layout.json'),old)

    def test_trial_refuses_incompatible_geometry(self):
        previous=board.intake.prepare(board.read(cases.DOC),cache=cases.CACHE[1])
        spec=board.read(DATA/'layout-ai.json')
        changed=copy.deepcopy(previous)
        changed['components']['SW1']['geom']['pins'][0]['x']+=5
        with self.assertRaisesRegex(ValueError,'符号几何'):
            board.directed.rebind(previous,changed,spec)
        self.assertEqual(spec,board.read(DATA/'layout-ai.json'))
        with self.assertRaisesRegex(ValueError,'分支'):
            board.directed.trim_branches([[0,0,0,10],[0,0,10,0]],{(0,0),(0,10)}, {(0,0)})

    def test_trial_evidence(self):
        # Synthetic archive for one legacy row. The rest of the fixture is unchanged.
        raw=board.read(cases.CACHE[1])
        row=raw['rows']['C231643']
        for key in ('metadataSource','manufacturerPart','manufacturer','ratings',
                    'libraryPartName','libraryName','libraryValue'):
            row.pop(key,None)
        raw['sha256']=board.intake.digest(raw['rows'])
        cache=self.job/'legacy.json'
        board.save(cache,raw)
        lines=[]
        def record(kind,uid,meta=None):
            lines.append('{"type":"DOCHEAD"}||'+json.dumps(dict(docType=kind,uuid=uid))+'|')
            if meta:lines.append('{"type":"META","id":"META"}||'+json.dumps(meta)+'|')
        record('SCH_PAGE','fixture')
        for key in ('Symbol','Footprint'):
            record(key.upper(),key,dict(source=row[key.lower()]+'|'+row['library']))
        record('DEVICE','mock',dict(title=row['model'],source=row['device']+'|'+row['library'],
            attributes={'Supplier Part':'C231643','Manufacturer Part':row['model'],
                        'Manufacturer':'test-fixture','Symbol':'Symbol','Footprint':'Footprint'}))
        evidence=self.job/'test.esch2'
        evidence.write_text('\n'.join(lines),encoding='utf8')
        params=['--cache',cache,'--evidence',evidence]
        _,_,before=self.wrong_pin(*params)
        original=board.read(before/'input.json')
        self.assertEqual(len(original['evidenceSHA256']),1)
        for cmd in ('autofix','repair'):
            with self.subTest(cmd=cmd):
                out=self.job/cmd
                args=[cmd,before,out] if cmd=='autofix' else [
                    cmd,before,DOC,out,'--requirements',REQ[1],'--reason','只改引脚']
                self.cli(*args,'--cache',cache,expected=1)
                self.assertFalse(out.exists())
                self.cli(*args,*params)
                trial=out/'trial' if cmd=='autofix' else out
                new=board.read(trial/'plan/input.json')
                self.assertEqual(new['evidenceSHA256'],original['evidenceSHA256'])
                self.assertEqual(new['components']['SW1']['manufacturerPart'],row['model'])
                self.assertEqual([c['field'] for c in board.read(trial/'lock.json')['changes']],
                                 ['parts.SW1.pins.1'])
        evidence.write_text('\n'.join(lines)+'\n',encoding='utf8')
        self.cli('repair',before,DOC,self.job/'drift','--requirements',REQ[1],
                 '--reason','档案变化',*params,expected=1)
        self.assertFalse((self.job/'drift/lock.json').exists())

    def test_autofix_locked_pins_only(self):
        doc=board.read(DOC)
        doc['components']['SW1']['pins']['1']='KEY_NEXT'
        wrong,lock,before,dest=[self.job/n for n in ('bad.json','lock','before','fixed')]
        board.save(wrong,doc)
        self.cli('freeze',wrong,lock,*REQ)
        self.cli('plan',wrong,before,*cases.CACHE,'--lock',lock,expected=1)
        digest=board.sha(before/'manifest.json')
        result=self.cli('autofix',before,dest,*cases.CACHE)
        self.assertIn('逐脚要求复测通过',result['decision'])
        after=dest/'trial/plan'
        self.assertEqual(board.read(after/'circuit.json'),board.read(DOC))
        self.assertEqual(board.read(after/'requirements.json'),board.read(before/'requirements.json'))
        self.assertEqual(board.sha(before/'manifest.json'),digest)
        again=self.job/'again'
        self.cli('autofix',after,again,*cases.CACHE)
        self.assertFalse((again/'trial').exists())
        self.cli('autofix',before,dest,*cases.CACHE,expected=1)

    def test_continuous_dropout_and_inrush(self):
        import electrical
        parts={'U3':dict(lcsc='C51118',pins={'1':'BAT','2':'GND','3':'BAT','4':None,'5':'OUT'}),
               'C1':dict(lcsc='test',pins={'1':'USB','2':'GND'},value='22uF')}
        for voltage,expected in [(3.4,True),(3.6,True),(3.7,False)]:
            r=electrical.Review(dict(components=parts),dict(battery=dict(minV=voltage),
                 usb=dict(vbusNet='USB'),rail=dict(continuousMa=300,peakMa=500)))
            r.battery.add('BAT')
            r.supply()
            r.type_c()
            self.assertEqual(any(x['code']=='LDO_DROPOUT' for x in r.report['errors']),expected)
            self.assertTrue(any(x['code']=='USB_INRUSH' for x in r.report['warnings']))

    def test_ap2112_limits(self):
        import electrical
        def errors(rail,voltage=4.0,usb=False):
            part=dict(lcsc='C51118',pins={'1':'IN','2':'GND','3':'IN','4':None,'5':'OUT'})
            parts={'U3':part}
            opts=dict(rail=rail)
            if usb:
                parts['D1']=dict(lcsc='C8678',pins={'1':'IN','2':'VBUS'})
                opts['usb']=dict(vbusNet='VBUS',voltageV=voltage,diodeDropV=0.4)
            else:opts['battery']=dict(minV=voltage)
            electrical.validate(opts)
            r=electrical.Review(dict(components=parts),opts)
            if not usb:r.battery.add('IN')
            r.supply()
            return [x['code'] for x in r.report['errors']]
        for load in [300,301,500]:
            self.assertIn('LDO_DROPOUT',errors(dict(continuousMa=load,peakMa=500),3.4))
        for load,bound in [(10,3.308),(11,3.5),(300,3.5),(301,3.7),(600,3.7)]:
            self.assertFalse(errors(dict(continuousMa=load),bound))
            self.assertIn('LDO_DROPOUT',errors(dict(continuousMa=load),bound-.001))
        for key in ('continuousMa','peakMa'):
            self.assertIn('LDO_CURRENT',errors({key:700}))
            self.assertIn('LDO_DROPOUT',errors({key:600},4.0,usb=True))
            self.assertFalse(errors({key:600},4.1,usb=True))

    def test_usb_diode_drop_unknown(self):
        import electrical
        def screen(drop=None,voltage=4.1,direct=False):
            parts={'U3':dict(lcsc='C51118',pins={'1':'IN','2':'GND','3':'IN','4':None,'5':'OUT'})}
            if not direct:parts['D1']=dict(lcsc='C8678',pins={'1':'IN','2':'VBUS'})
            usb=dict(vbusNet='IN' if direct else 'VBUS',voltageV=voltage)
            if drop is not None:usb['diodeDropV']=drop
            opts=dict(usb=usb,rail=dict(continuousMa=300,peakMa=600))
            report=electrical.evaluate(dict(components=parts),dict(electrical=opts))
            return {row['code']:row for key in ('warnings','errors') for row in report[key]}
        missing=screen()
        self.assertIn('LDO_INPUT_UNKNOWN',missing)
        self.assertIn('diodeDropV',missing['LDO_INPUT_UNKNOWN']['message'])
        self.assertIn('LDO_HEAT_UNKNOWN',missing)
        self.assertNotIn('LDO_HEAT',missing)
        self.assertNotIn('LDO_DROPOUT',missing)
        for known in (screen(0),screen(direct=True)):
            self.assertNotIn('LDO_INPUT_UNKNOWN',known)
            self.assertEqual(known['LDO_HEAT']['evidence']['dissipationW'],0.24)
        self.assertNotIn('LDO_DROPOUT',screen(0.4))
        self.assertIn('LDO_DROPOUT',screen(0.5))
        # An unknown drop cannot rescue an input already below the requirement.
        self.assertEqual(screen(voltage=3.6)['LDO_DROPOUT']['evidence']['maxV'],3.6)
        self.assertIn('USB_VOLTAGE',screen(voltage=3.2))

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
