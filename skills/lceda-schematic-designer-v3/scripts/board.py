"""One guarded entry point for library intake, offline design, native writing and review."""
import sys,json,hashlib,argparse,os,subprocess
from pathlib import Path
from collections import defaultdict
from itertools import combinations
from copy import deepcopy
import layout,geometry,routes,audit,native,preview,intake,directed

def read(f):
    return intake.read(f)
def save(f,obj):
    Path(f).write_text(json.dumps(obj,ensure_ascii=False,indent=1,allow_nan=False)+'\n',encoding='utf8')
def sha(f):return hashlib.sha256(Path(f).read_bytes()).hexdigest()
def need(ok,msg):
    if not ok:raise ValueError(msg)
def candidates(data):
    groups=[geometry.Groups(data,m).build() for m in data['modules']]
    opts=layout.choices(data,groups)
    # Compare actual placement options. A second frame arrangement keeps internal topology.
    variants=[opts[0]]
    if len(opts)>1:variants.extend(opts[1:4])
    cost,paper,opts0=opts[0]
    for i,j in combinations(opts0,2):
        x,y,w,h,g=opts0[i];u,v,t,l,a=opts0[j]
        if y!=v or u!=x+w+20:continue
        other=dict(opts0)
        other[i]=(x+t+20,y,w,h,g)
        other[j]=(x,y,t,l,a)
        variants.append((cost+4,paper,other))
        if len(variants)>=6:break
    seen=set()
    for score,paper,arr in variants:
        key=str(arr)
        if key in seen:continue
        seen.add(key)
        plan=layout.instantiate(data,deepcopy(groups),(score,paper,arr))
        routes.join(plan)
        verdict=audit.audit(data,plan)
        domains=set(data['power'])
        spans=defaultdict(set)
        for p in plan['parts']:
            for x,y,n in p['pins'].values():
                if n and n not in domains:spans[n].add(p['frame'])
        frames={f['id']:(f['x']+f['w']/2,f['y']-f['h']/2) for f in plan['frames']}
        span=sum(abs(frames[i][0]-frames[j][0])+abs(frames[i][1]-frames[j][1]) for q in spans.values() for i,j in combinations(q,2))
        st=verdict['stats'];penalty=score+span*.004+st['labels']*2+st['length']*.001
        yield (round(penalty,3),plan,verdict)

import contract,reports

LEGACY=('input.json','plan.json','check.json','candidates.json','preview.svg','preview.html')
FILES=LEGACY+('circuit.json','requirements.json','baseline.json','review.json','review.md','review.html')

def new_dir(out):
    need(not out.exists() or (out.is_dir() and not any(out.iterdir())),'使用新目录以保留旧版')
    out.mkdir(parents=True,exist_ok=True)

def exclusive(f,obj):
    f.parent.mkdir(parents=True,exist_ok=True)
    with f.open('x',encoding='utf8',newline='\n') as fp:
        json.dump(obj,fp,ensure_ascii=False,indent=2,allow_nan=False);fp.write('\n')

def review_files(out,doc,data,requirements,lock):
    new_dir(out)
    report=contract.summarize(data,doc,requirements,lock)
    import design_policy
    policy=design_policy.inspect(contract.capture(data,doc,requirements,'circuit'))
    save(out/'policy-review.json',policy)
    for name,obj in [('input',data),('circuit',doc),('requirements',requirements),('baseline',lock),('review',report)]:
        save(out/(name+'.json'),obj)
    (out/'review.md').write_text(contract.markdown(report),encoding='utf8')
    (out/'review.html').write_text(reports.page(report),encoding='utf8')
    if lock:
        try:
            from local_store import lookup
            codes=[p.get('lcsc') or p.get('code') for p in doc.get('components',doc.get('parts',{})).values()]
            context=lookup([],codes)
            report['localReminders']=context['memory']['items']
            report['localCircuits']=context['library']['items']
            report['localStores']={k:v['status'] for k,v in context.items()}
            for key in ('memory','library'):
                if context[key]['status']=='error':
                    report['local'+key.title()+'Error']=context[key]['error']
        except Exception as error:
            report['localMemoryError']=str(error)
        save(out/'local-reminders.json', {k:v for k,v in report.items() if k.startswith('local')})
    return report

def summary(r,out):
    return dict(ok=r['ok'],locked=r['locked'],eligible=r['eligible'],errors=r['errors'],
                warnings=len(r['warnings']),checks=len(r['checks']),report=str(out/'review.md'),
                **{k:v for k,v in r.items() if k.startswith('local')})

def compile_board(data,out,doc=None,requirements=None,lock=None,proposal=None,*,optimize=False,repair=False,trial_before=None):
    need(not data.get('draft'),'草稿缺少真实库身份')
    doc=doc if doc is not None else data
    need(not lock or 'trial' not in lock,'试修锁仅用于原候选，重新排版请从原版试修')
    if trial_before is None:
        report=review_files(out,doc,data,requirements or {},lock)
    else:
        # No provisional, independently writable baseline or preview on disk.
        report=contract.summarize(data,doc,requirements,lock)
    if report['changes']:
        raise ValueError('锁定内容发生变化，停止排版。见 '+str(out/'review.md'))
    if proposal is None:
        rows=list(candidates(data))
        if optimize:
            import refine
            rows.extend(list(refine.improve(data,rows)))
    else:
        rows=list(directed.candidates(data,proposal))
        if repair:
            import refine
            fixed=refine.repair(data,proposal,rows)
            if fixed:
                save(out/'layout-original.json',proposal)
                save(out/'repair.json',dict(before=[v['errors'] for _,_,v in rows],action='四路分叉错开，另存几何方案，须重新审阅'))
                proposal,rows=fixed
    good=[i for i,t in enumerate(rows) if t[2]['ok']]
    best=min(good,key=lambda i:rows[i][0],default=None)
    if trial_before is not None:
        if best is None:
            errors=rows[0][2]['errors'][:6] if rows else []
            raise ValueError('原排版约束下试修失败，请保留原版并复核布局 '+str(errors))
        issues=collect_findings(rows[best][2],report,lock,requirements,lock['body'])
        delta=compare_trial(trial_before,lock,issues)
        lock=contract.bind_trial(lock,delta)
        report=review_files(out,doc,data,requirements,lock)
    if proposal is not None:save(out/'layout.json',proposal)
    save(out/'candidates.json',[dict(score=score,layout=[[f['title'],f['x'],f['y'],f['w'],f['h']] for f in p['frames']],**v) for score,p,v in rows])
    if best is None:
        errors=rows[0][2]['errors'][:6] if rows else []
        raise ValueError('无合格布局，保持选型与网络不变，查看 candidates.json '+str(errors))
    score,plan,verdict=rows[best]
    status='V3 · 离线审阅' if report['eligible'] else 'V3 · 仅供离线讨论，禁止写入'
    plan['reviewTitle']=status+f" · {len(report['errors'])} 项阻断，{len(report['warnings'])} 项提示"
    if not report['eligible']:plan['footer'][0]=plan['reviewTitle']
    save(out/'plan.json',plan)
    preview.render(plan,out)
    (out/'review.html').write_text(reports.page(report,plan),encoding='utf8')
    check=dict(candidate=best+1,compared=len(rows),layoutOK=verdict['ok'],**verdict)
    check.update(ok=report['ok'],eligible=report['eligible'],locked=report['locked'],
                 errors=verdict['errors']+[i['message'] for i in report['errors']],
                 warnings=verdict['warnings']+[i['message'] for i in report['warnings']])
    if proposal is not None:
        check.update(layoutMode=proposal['mode'],layoutDigest=sha(out/'layout.json'))
    if (out/'repair.json').is_file():check['repaired']=True
    if optimize and proposal is None:check['optimized']=True
    save(out/'check.json',check)
    combined=findings(out)
    save(out/'findings.json',combined)
    hashes={f:sha(out/f) for f in (*FILES,'findings.json')}
    if check.get('repaired'):
        for name in ('repair.json','layout-original.json'):hashes[name]=sha(out/name)
    if proposal is not None:
        hashes['layout.json']=check['layoutDigest']
    save(out/'manifest.json',dict(version=3,files=hashes))
    if trial_before is not None:
        exclusive(out.parent/'delta.json',dict(delta,after=sha(out/'manifest.json')))
        load_checked(out)
        exclusive(out.parent/'lock.json',lock)
    policy=read(out/'policy-review.json')
    return dict(summary(report,out),output=str(out),findings=str(out/'findings.json'),openIssues=combined['counts'],compared=len(rows),stats=verdict['stats'],
                review=sha(out/'manifest.json'),policy=policy,approvalRequired=False,
                ok=report['ok'] and not policy['errors'],eligible=report['eligible'] and not policy['errors'])

def trial_report(folder,lock):
    if 'trial' not in lock:return None
    path=folder.parent/'delta.json'
    need(path.is_file(),'试修对比报告缺失')
    delta=read(path)
    need(delta.pop('after',None)==sha(folder/'manifest.json'),'试修对比报告与预览不匹配')
    contract.check_trial(lock,delta)
    return delta

def load_checked(folder,approval=None,external=None,*,historical=False):
    seal=folder/'manifest.json'
    if approval is not None:need(len(approval)==64 and sha(seal)==approval,'确认版本与清单不匹配')
    manifest=read(seal)
    version=manifest.get('version')
    need(version==3 or (version==2 and historical and approval is None),'旧版清单只支持 verify 回读分析，重新生成第三版预览')
    for f in (FILES if version==3 else LEGACY):
        need(sha(folder/f)==manifest['files'][f],f+' 已变化，重新排版并审阅')
    data=read(folder/'input.json');plan=read(folder/'plan.json')
    result=audit.audit(data,plan)
    check=read(folder/'check.json')
    if 'findings.json' in manifest['files']:
        need(sha(folder/'findings.json')==manifest['files']['findings.json'],'综合审核报告已变化')
    if check.get('repaired'):
        for filename in ('repair.json','layout-original.json'):
            need(sha(folder/filename)==manifest['files'][filename],'纠错记录被改动')
    if 'layoutMode' in check or 'layout.json' in manifest['files']:
        need(version==3 and sha(folder/'layout.json')==check.get('layoutDigest')==manifest['files'].get('layout.json'),
             '排版约束已变化，须重新审阅')
        proposal=read(folder/'layout.json')
        need(proposal['mode']==check['layoutMode'],'排版模式不匹配')
        # Verify the selected geometry without trusting embedded pin or wire data.
        variants=list(directed.proposals(data,proposal))
        index=check['candidate']-1
        need(0<=index<len(variants),'未知候选方案')
        rebuilt=directed.build(data,proposal['frames'],*variants[index])
        for field in ('sheet','width','height','frames','parts','wires','notes'):
            need(rebuilt[field]==plan[field],'排版与约束不一致 '+field)
    # Historical read-only comparisons still report each wrong marker in verify.
    errors=[e for e in result['errors'] if not (historical and approval is None
            and e.startswith('网络标注类型错误 '))]
    need(not errors and check.get('layoutOK',check['ok']),'几何或网络验证失败 '+str(errors[:4]))
    need(plan['name']==data['name'],'工程名变化')
    if version==3:
        doc=read(folder/'circuit.json');lock=read(folder/'baseline.json')
        req=contract.requirements(read(folder/'requirements.json'))
        need(not doc.get('requirements') or doc['requirements']==req,'项目内嵌需求冲突')
        if doc!=data:need(intake.digest(doc)==data['sourceDigest'],'电路与排版输入不是同一版本')
        report=contract.summarize(data,doc,req,lock)
        if lock:trial_report(folder,lock)
        stored=read(folder/'review.json')
        need(check['ok']==stored['ok'] and check['eligible']==stored['eligible'],'审阅状态不一致')
        # Allow a rules change only for read-only comparison of a sealed historical snapshot.
        if not historical or approval is not None:
            need(not contract.unverified_change(lock),'旧版变更锁仅供复核，请从原版重新生成')
            need(intake.digest(report)==intake.digest(stored),'审核规则或检查结果已改变，请重新生成候选图')
        if approval is not None:
            need(report['eligible'] and not report['changes'],'未锁定电路或有阻断项。请查看 review.md')
            need(external is not None and contract.validate_lock(read(external))==lock,'外部电路锁不匹配')
    return plan

def findings(folder,native_result=None):
    # Recompute from sealed inputs, never count merged check.json warnings twice.
    data=read(folder/'input.json')
    layout_result=audit.audit(data,read(folder/'plan.json'))
    if (folder/'manifest.json').exists() and read(folder/'manifest.json')['version']==2:
        return collect_findings(layout_result,None,None,None,None,native_result)
    doc,req,lock=[read(folder/(k+'.json')) for k in ('circuit','requirements','baseline')]
    report=contract.summarize(data,doc,req,lock)
    body=contract.capture(data,doc,req,'circuit')
    return collect_findings(layout_result,report,lock,req,body,native_result,report!=read(folder/'review.json'))

def collect_findings(layout_result,report,lock,req,body,native_result=None,rules_changed=False):
    import design_policy
    rows=[]
    def add(stage,level,message,code='',refs=None):
        rows.append(dict(stage=stage,priority=level,code=code,refs=refs or [],
                         message=message,status='待处理'))
    result=dict(issues=rows,hardware='未实测',native='未比对',coverage=None)
    if report is None:
        add('设计','P1','V2 仅比对快照，缺少 V3 设计依据')
    else:
        result.update(coverage=report.get('coverage'),rulesChanged=rules_changed,
                      changes=lock.get('changes',[]) if lock else [],sources=req.get('sources',{}))
        for key in ('errors','warnings'):
            for row in report[key]:
                code=row['code']
                priority='P1' if row.get('section') in ('electrical','requirements') or code=='LIBRARY_VALUE_UNVERIFIED' else 'P2'
                add(row.get('section','设计'),'P0' if key=='errors' else priority,row['message'],code,row.get('refs'))
                rows[-1].update({k:row[k] for k in ('source','evidence') if k in row})
        policy=design_policy.inspect(body)
        for msg in policy['errors']:add('规则','P0',msg)
        for msg in policy['notices']:add('规则','P3',msg)
    for msg in layout_result['errors']:add('图面','P0',msg)
    for msg in layout_result['warnings']:add('图面','P2',msg)
    if native_result is not None:
        result['native']='快照一致' if native_result['ok'] else '比对失败'
        for msg in native_result['errors']:add('原生','P0',msg)
        for msg in native_result['warnings']:add('原生','P2',msg)
    result['counts']={k:sum(x['priority']==k for x in rows) for k in ('P0','P1','P2','P3')}
    return result

def check_evidence(args):
    previous=read(args.before/'input.json')
    required=set(previous.get('evidenceSHA256',[]))
    provided={sha(path) for path in args.evidence or []}
    need(required<=provided,'试修须用 --evidence 传入与原预览一致的全部器件档案')
    return previous

def check_identity(previous,data):
    need(set(previous.get('evidenceSHA256',[]))<=set(data.get('evidenceSHA256',[])),'试修器件档案已变化')
    # intake resolves a single library row per LCSC code, shared by every ref.
    by_code={part['lcsc']:part for part in previous['components'].values()}
    for ref,part in data['components'].items():
        old=by_code.get(part['lcsc'])
        if not old:continue
        conflicts=contract.evidence_changes(old,part)
        if old.get('metadataSource') in ('archive','official') and part.get('metadataSource') not in ('archive','official'):
            conflicts.append('metadataSource')
        need(not conflicts,f"{ref} {part['lcsc']} 试修丢失器件依据或原值冲突，请核对缓存或 --evidence "+
             '、'.join(conflicts))

def autofix(args):
    """Only restore explicit, locked pin targets. Never infer a net from a warning."""
    load_checked(args.before,historical=True)
    base=contract.validate_lock(read(args.before/'baseline.json'))
    body=base['body']
    audit_before=findings(args.before)
    need(body['stage']=='circuit' and not any(i['code']=='LOCK_CHANGED' for i in audit_before['issues']),'需要匹配的电路锁')
    doc=read(args.before/'circuit.json')
    parts=doc.get('components',doc.get('parts'))
    req=body['requirements']
    edits={}
    for key,target in req.get('pins',{}).items():
        ref,n=key.split('.',1)
        if ref not in parts:continue
        pins=intake.get_pins(parts[ref],ref)
        if n not in pins or pins[n]==target:continue
        edits[key]=dict(old=pins[n],new=target)
        if isinstance(parts[ref]['pins'],list):
            for pin in parts[ref]['pins']:
                if str(pin['number'])==n:pin['net']=target
        else:parts[ref]['pins'][n]=target
    previous=check_evidence(args) if edits else None
    args.out.mkdir(parents=True,exist_ok=False)
    actions=defaultdict(list)
    for i,row in enumerate(audit_before['issues']):
        if row['priority'] not in ('P0','P1'):continue
        action={'INPUT_REVIEW':'追溯参数与工况','MANUAL_REVIEW':'核验外部证据',
                'LIBRARY_VALUE_UNVERIFIED':'核对库属性','PIN_REQUIRED':'核对引脚约束'}.get(row['code'],
                '查手册并复算边界' if row['stage']=='electrical' else '核对约束')
        actions[action].append(i)
    exclusive(args.out/'audit.json',dict(audit_before,edits=edits,actions=actions))
    if not edits:
        return dict(ok=not audit_before['counts']['P0'],decision='无明确引脚偏差，保留原版',
                    openIssues=audit_before['counts'],audit=str(args.out/'audit.json'))
    nets=defaultdict(list)
    for ref,part in parts.items():
        for n,net in intake.get_pins(part,ref).items():nets[net].append(ref+'.'+n)
    nc=nets.pop(None,[])
    if 'nets' in doc:doc['nets']=dict(nets)
    if 'noConnect' in doc:doc['noConnect']=nc
    args.circuit=args.out/'candidate.json'
    exclusive(args.circuit,doc)
    args.requirements=args.before/'requirements.json'
    args.reason='按原锁明确的逐脚要求恢复 '+', '.join(edits)
    args.out=args.out/'trial'
    return repair(args,automatic=True,previous=previous)

def repair(args,automatic=False,previous=None):
    """Run an agent-proposed edit offline. Never write EDA or overwrite a baseline."""
    import consent
    load_checked(args.before,historical=True)
    parent=contract.validate_lock(read(args.before/'baseline.json'))
    doc=read(args.circuit)
    req=contract.specification(doc,read(args.requirements),parent)
    if previous is None:previous=check_evidence(args)
    data=intake.prepare(doc,cache=args.cache,evidence=args.evidence)
    check_identity(previous,data)
    body=contract.capture(data,doc,req,'circuit')
    need(parent['body']['stage']=='circuit','试修需要完整电路锁')
    need(parent['body']['project']==body['project'],'候选工程与原项目不符')
    changes=contract.changes(parent,body)
    need(changes,'无变更，停止重复试修')
    if automatic:
        need(all(x['field'].startswith('parts.') and '.pins.' in x['field']
                 for x in changes),'库或其他字段发生变化，保留原版')
    lock=contract.freeze(body,parent,args.reason,contract.ticket(parent,body),
                         trial_report=trial_report(args.before,parent))
    consent.verify_lock(lock)
    plan=args.out/'plan'
    layout_file=args.before/'layout.json'
    proposal=None
    if 'layout.json' in read(args.before/'manifest.json')['files']:
        proposal=directed.rebind(previous,data,read(layout_file))
    args.out.mkdir(parents=True,exist_ok=False)
    compile_board(data,plan,doc,req,lock,proposal,optimize=True,trial_before=args.before)
    out=args.out/'delta.json'
    return trial_summary(read(out),out)

def recheck(before,after,out):
    """Re-audit both versions. Never declare success just because a rule stopped firing."""
    trial=read(after/'baseline.json')
    load_checked(after,historical=contract.unverified_change(trial))
    result=compare_trial(before,trial,findings(after))
    if result['eligible']:
        # A separate diff/freeze can also produce the second preview.
        check_identity(read(before/'input.json'),read(after/'input.json'))
    result['after']=sha(after/'manifest.json')
    exclusive(out,result)
    return trial_summary(result,out)

def compare_trial(before,trial,new):
    load_checked(before,historical=True)
    base=read(before/'baseline.json')
    need(base and trial and base['body']['stage']==trial['body']['stage']=='circuit'
         and base['body']['project']==trial['body']['project']
         and (base==trial or (trial['parent']==base['digest'] and
              trial['changes']==contract.changes(base,trial['body']))),'须使用同一电路锁或直接派生版本')
    old=findings(before)
    def index(report):
        return {intake.digest(row):row for row in report['issues']}
    a,b=index(old),index(new)
    lost=sorted(set(old['coverage']['profiles'])-set(new['coverage']['profiles']))
    rows=[dict(x,delta='仍存在' if k in a else '新增或变化') for k,x in b.items()]
    for k,x in a.items():
        if k not in b:rows.append(dict(x,delta='消失或变化，核实依据'))
    changed=[x['field'] for x in contract.changes(base,trial['body']) if x['field'].startswith('requirements.')]
    added=[b[k] for k in b.keys()-a.keys()]
    risk=any(x['priority'] in ('P0','P1') for x in added)
    blocked=bool(lost or changed or risk or new['counts']['P0'])
    pins_fixed=any(x['code']=='PIN_REQUIRED' for x in a.values()) and not any(
        x['code']=='PIN_REQUIRED' for x in b.values())
    improved=not blocked and (pins_fixed or a.keys()>b.keys())
    decision='保留原版，候选待核' if blocked else '未证实改善，保留原版'
    if improved:decision='候选有改善，复核消失项'
    if improved and pins_fixed:
        decision='逐脚要求复测通过，其他项另核'
    return dict(decision=decision,eligible=improved,changedRequirements=changed,newRisk=risk,
                before=sha(before/'manifest.json'),lostProfiles=lost,issues=rows,counts=new['counts'],
                hardware='未实测',blockers=[x for x in new['issues'] if x['priority']=='P0'],
                removedOrChanged=len(a.keys()-b.keys()),newOrChanged=len(b.keys()-a.keys()))

def trial_summary(delta,out):
    return dict(ok=delta['eligible'],eligible=delta['eligible'],decision=delta['decision'],
                needsReview=bool(not delta['eligible'] or delta['issues']),openIssues=delta['counts'],
                lostProfiles=delta['lostProfiles'],blockers=delta['blockers'],compare=str(out),
                removedOrChanged=delta['removedOrChanged'],newOrChanged=delta['newOrChanged'])

def verify_file(plan,snap,out,source=None,folder=None):
    from verify import compare
    result=compare(plan,snap)
    if source:
        import origin
        tr=origin.trace(plan,snap,source)
        result['origin']=tr
        if not tr['ok']:
            result['ok']=False
            msg='原生缓存的真实库来源核验失败'
            result['errors'].append(msg)
            result.setdefault('categories',{}).setdefault('material',[]).append(msg)
        else:
            result['warnings']=[s for s in result['warnings'] if '短 ID' not in s]
            result['limits']['cached']=[]
            result['stats'].update(untracedCacheIDs=0,sourceMatches=tr['matched'])
            result['scope']='已比较保存快照及对应工程页的库来源。未测量实际渲染字形，未进行样机试验。'
    combined=findings(folder,result) if folder else {}
    result['findings']=combined
    exclusive(out,result)
    return dict(ok=result['ok'],stats=result['stats'],errors=result['errors'],warnings=result['warnings'],
                openIssues=combined.get('counts'),report=str(out))

def parser():
    ap=argparse.ArgumentParser(description='立创 EDA 专业版原理图设计 V3')
    commands=ap.add_subparsers(dest='cmd',required=True)
    p=commands.add_parser('demo',help='运行随附离线示例，不写工程')
    p.add_argument('out',type=Path)
    p.add_argument('--layout',type=Path,help='AI 或混合排版 JSON，省略时沿用自动算法')
    p=commands.add_parser('layout-template',help='从通过检查的预览导出几何模板')
    p.add_argument('folder',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--mode',choices=['ai','hybrid'],default='ai')
    p=commands.add_parser('compare-layouts',help='比较同一电路不同布局，不写工程')
    p.add_argument('folders',type=Path,nargs='+')
    p.add_argument('--html',type=Path,help='导出可离线打开的方案对照页')
    for cmd,description in [('select','冻结选型，支持只有器件和料号的清单'),
                            ('freeze','冻结已确认的电路、需求、装配和逐脚连接'),
                            ('diff','按原锁比较变更，输出变化明细及版本摘要'),
                            ('review','仅做电路与约束审查'),('plan','审查电路并生成离线可视化方案')]:
        p=commands.add_parser(cmd,help=description)
        p.add_argument('circuit',type=Path)
        if cmd=='plan':p.add_argument('--layout',type=Path,help='AI 或混合排版 JSON')
        if cmd!='diff':p.add_argument('out',type=Path,help=('新的基线文件' if cmd in ('select','freeze') else '新目录'))
        p.add_argument('--cache',type=Path);p.add_argument('--session')
        p.add_argument('--evidence',type=Path,action='append',help='用同一料号来源的 .esch2 复核库属性')
        p.add_argument('--requirements',type=Path,help='需求和约束 JSON，已有锁时默认继承')
        p.add_argument('--lock',type=Path,required=cmd=='diff',help='先前已保存的选型锁或电路锁')
        if cmd in ('select','freeze'):
            p.add_argument('--confirm-window',action='store_true',help=argparse.SUPPRESS)
            p.add_argument('--mode',choices=['core','all','recommend'],help='兼容旧命令，不触发交互')
            p.add_argument('--change',help='传入 diff 返回的摘要')
            p.add_argument('--reason',help='记录变更缘由')
        if cmd=='diff':p.add_argument('--selection',action='store_true',help='仅比较两份选型清单')
    p=commands.add_parser('autofix',help='离线复查并按锁定需求纠正引脚，保留原版')
    for name in ('before','out'):p.add_argument(name,type=Path)
    p.add_argument('--cache',type=Path,required=True)
    p=commands.add_parser('repair',help='离线试修，沿原预览派生基线并复测候选电路')
    for name in ('before','circuit','out'):p.add_argument(name,type=Path)
    for name in ('--cache','--requirements'):p.add_argument(name,type=Path,required=True)
    p.add_argument('--reason',required=True)
    for cmd in ('autofix','repair'):
        commands.choices[cmd].add_argument('--evidence',type=Path,action='append',
            help='沿用原预览的同源 .esch2 档案，每份分别指定')
    p=commands.add_parser('recheck',help='对比修复前后，追踪新增、残留与覆盖丢失')
    for name in ('before','after','out'):p.add_argument(name,type=Path)
    p=commands.add_parser('check',help='复核清单、材料、需求、电路和几何')
    p.add_argument('folder',type=Path)
    p=commands.add_parser('write',help='按已校验版本在独立空白会话中新建工程')
    p.add_argument('folder',type=Path);p.add_argument('out',type=Path)
    p.add_argument('--session',required=True);p.add_argument('--name',required=True)
    p.add_argument('--versioned',action='store_true',help='同名时在创建前选择新版本名')
    p.add_argument('--lock',type=Path,required=True,help='与预览一致的外部电路锁文件')
    p.add_argument('--confirm-window',action='store_true',help=argparse.SUPPRESS)
    p.add_argument('--approved',required=True,help='check 输出的预览清单 SHA-256')
    p=commands.add_parser('verify',help='复核原生保存快照，可读 V2 存档')
    p.add_argument('folder',type=Path);p.add_argument('snapshot',type=Path);p.add_argument('out',type=Path)
    p.add_argument('--source',type=Path,help='同一次保存的 .esch2 文件，核对官方库来源')
    for key in ('demo','plan'):
        c=commands.choices[key]
        group=c.add_mutually_exclusive_group()
        group.add_argument('--optimize',action='store_true',help='额外比较测试点局部直连')
        group.add_argument('--classic',action='store_true',help='仅原算法')
        group.add_argument('--repair',action='store_true',help='允许另存四路标签分叉修正候选')
    return ap

def prepare_args(args):
    doc=read(args.circuit)
    lock=contract.validate_lock(read(args.lock)) if args.lock else None
    req=contract.specification(doc,read(args.requirements) if args.requirements else None,lock)
    selection=args.cmd=='select' or getattr(args,'selection',False)
    protected=[args.circuit,args.lock,args.requirements,*list(args.evidence or []),getattr(args,'out',None)]
    if getattr(args,'layout',None):
        protected.append(args.layout)
    if args.cache:
        need(all(args.cache.resolve()!=p.resolve() for p in protected if p),'缓存不能覆盖输入、锁、证据或输出')
    if args.cmd in ('select','freeze'):
        need(not args.out.exists(),'禁止覆盖已有基线')
        contract.requirements(req,True)
    if selection:
        need(args.cache is not None,'选型锁需要 --cache，供后续按同一官方库确认逐脚表')
        incoming=contract.pins_for_selection(doc,args.cache,args.session)
    else:incoming=doc
    kw={'evidence':args.evidence} if args.evidence else {}
    data=intake.prepare(incoming,cache=args.cache,session=args.session,**kw)
    if args.cmd in ('select','freeze','diff'):
        payload=contract.capture(data,doc,req,'selection' if selection else 'circuit')
        if args.cmd=='diff':
            delta=contract.changes(lock,payload)
            return dict(ok=not delta,changes=delta,change=contract.ticket(lock,payload) if delta else None)
        report=None
        if lock and 'trial' in lock:
            folder=args.lock.parent if args.lock.name=='baseline.json' else args.lock.parent/'plan'
            load_checked(folder,sha(folder/'manifest.json'),args.lock)
            report=trial_report(folder,lock)
        result=contract.freeze(payload,lock,args.reason,args.change,trial_report=report)
        import consent
        consent.verify_lock(result)
        exclusive(args.out,result)
        return dict(lock=str(args.out),digest=result['digest'],stage=payload['stage'],parts=len(payload['parts']),
                    changes=result['changes'],notice='仅保存基准，须另行执行电路审查和排版检查')
    if args.cmd=='review':
        rep=review_files(args.out,doc,data,req,lock)
        policy=read(args.out/'policy-review.json')
        return dict(summary(rep,args.out),policy=policy,ok=rep['ok'] and not policy['errors'],
                    eligible=rep['eligible'] and not policy['errors'])
    return compile_board(data,args.out,doc,req,lock,read_proposal(args),optimize=args.optimize or bool(not args.classic and not args.layout and lock),repair=args.repair)


def read_proposal(args):
    need(not args.repair or args.layout,'--repair 只适用于 --layout')
    need(not args.layout or not (args.optimize or args.classic),'自动模式选项不适用于指定布局')
    if args.layout is None:return None
    obj=read(args.layout)
    need(isinstance(obj,dict),'排版文件必须是 JSON 对象')
    return obj


def compare_layouts(folders):
    need(len(folders)>=2,'至少两个预览目录')
    entries=[]
    for folder in folders:
        plan=load_checked(folder)
        key=[intake.digest(read(folder/name)) for name in ('input.json','requirements.json','baseline.json')]
        if not entries:base=key
        need(key==base,'只比较相同电路、需求和锁的方案')
        check=read(folder/'check.json')
        verdict=audit.audit(read(folder/'input.json'),plan)
        entries.append(dict(folder=str(folder),name=plan['name'],mode=check.get('layoutMode','auto'),eligible=check['eligible'],
                            stats=verdict['stats'],warnings=verdict['warnings'],preview=str(folder/'preview.html')))
    return dict(layouts=entries)

def main():
    args=parser().parse_args()
    if args.cmd=='autofix':return autofix(args)
    if args.cmd=='repair':return repair(args)
    if args.cmd=='recheck':return recheck(args.before,args.after,args.out)
    if args.cmd=='compare-layouts':
        comparison=compare_layouts(args.folders)
        if args.html:
            directed.gallery(comparison['layouts'],args.html)
            comparison['html']=str(args.html)
        return comparison
    if args.cmd=='layout-template':
        plan=load_checked(args.folder)
        exclusive(args.out,directed.template(read(args.folder/'input.json'),plan,args.mode))
        return dict(mode=args.mode,output=str(args.out))
    if args.cmd=='demo':
        base=Path(__file__).resolve().parent.parent/'assets'
        doc=read(base/'example.json')
        return compile_board(intake.prepare(doc,cache=base/'library.json'),args.out,doc,read(base/'requirements.json'),proposal=read_proposal(args),optimize=args.optimize,repair=args.repair)
    if args.cmd in ('select','freeze','diff','review','plan'):return prepare_args(args)
    plan=load_checked(args.folder,getattr(args,'approved',None),getattr(args,'lock',None),historical=args.cmd=='verify')
    if args.cmd=='check':
        import design_policy
        check=read(args.folder/'check.json')
        lock=read(args.folder/'baseline.json')
        if not lock or lock['body']['stage']!='circuit':
            import contract
            body=contract.capture(read(args.folder/'input.json'),read(args.folder/'circuit.json'),
                                  read(args.folder/'requirements.json'),'circuit')
        else:body=lock['body']
        policy=design_policy.inspect(body)
        return dict(check,openIssues=findings(args.folder)['counts'],review=sha(args.folder/'manifest.json'),policy=policy,approvalRequired=False,
                    ok=check['ok'] and not policy['errors'],eligible=check['eligible'] and not policy['errors'])
    if args.cmd=='write':
        need(args.name==plan['name'] or args.name.startswith(plan['name']+'_'),'测试副本以核准名和下划线开头')
        snap=native.run(plan,args.session,args.out,args.name,folder=args.folder,manifest=args.approved,external=args.lock,versioned=args.versioned)
        target=read(args.out/'target.json')
        paths=list((Path(target['base'])/target['title']/'sch').glob('*/*.esch2'))
        result=verify_file(plan,snap,args.out/'verification.json',paths[0] if len(paths)==1 else None,args.folder)
        try:
            import experience
            with experience.database() as db:
                record=experience.capture(db,experience.normalize(snap))
            result['localCase']=record['case']
        except Exception as error:
            result['localMemoryError']=str(error)
        return result
    need(not args.out.exists(),'核查结果不能覆盖已有文件')
    return verify_file(plan,read(args.snapshot),args.out,args.source,args.folder)

if __name__=='__main__':
    try:
        verdict={'ok':True,**main()}
        print(json.dumps(verdict,ensure_ascii=False))
        if not verdict['ok']:sys.exit(1)
    except Exception as err:
        print(json.dumps(dict(ok=False,error=str(err)),ensure_ascii=False),file=sys.stderr)
        sys.exit(1)
