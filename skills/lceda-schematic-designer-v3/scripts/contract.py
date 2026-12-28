"""Content-addressed requirements, parts and pin assignments, independent of layout."""
import re, json
from collections import Counter
import intake
from intake import need, digest, field

def mapping(obj,what):
    need(type(obj)==dict,what+' 应为对象')
    return obj

def requirements(req, mandatory=False):
    mapping(req,'需求')
    unknown=set(req)-{'summary','pins','parts','counts','packages','electrical','manual','sources','powerRoles','powerExceptions','capabilities'}
    need(not unknown,'未识别的需求字段 '+str(sorted(unknown)))
    lines=req.get('summary',[])
    need(type(lines)==list and (not mandatory or bool(lines)),'冻结前请逐条填写 summary 需求原文')
    for v in lines:field(v,'summary')
    for k in ('pins','parts','counts','packages','manual'):
        for key,value in mapping(req.get(k,{}),k).items():
            field(key,k)
            if k=='pins':
                need(re.fullmatch(r'[A-Za-z][\w-]*[0-9]\..+',key),f'{key} 请写成 位号.脚号')
                if value is not None:field(value,key)
            if k=='counts':
                need(re.fullmatch(r'[A-Za-z]+',key) and type(value)==int and value>=0,'counts 填位号前缀和非负整数')
            if k=='packages':
                need(re.fullmatch(r'[A-Za-z]+',key),'packages 填位号前缀')
                field(value,key)
            if k=='manual':
                if value is not None:field(value,key)
            if k=='parts':
                spec={'lcsc':value} if type(value)==str else mapping(value,key)
                need(bool(spec) and set(spec)<={'lcsc','model','package','fit','value','bom','pcb','manufacturerPart'},key+' 器件约束字段无效')
                for a,b in spec.items():
                    if a in ('pcb','bom'):need(type(b)==bool,key+' 装配项须为布尔值')
                    else:field(b,key+'.'+a)
    if 'electrical' in req:
        import electrical
        electrical.validate(mapping(req['electrical'],'electrical'))
    for key,row in mapping(req.get('sources',{}),'sources').items():
        field(key,'sources')
        group,_,name=key.partition('.')
        want=req.get('electrical',{}).get(group,{})
        need(isinstance(want,dict) and name in want and type(want[name]) in (int,float),key+' 无对应数值')
        mapping(row,key)
        need(row.get('kind') in ('user','datasheet','calculation','assumption') and
             row.get('value')==want[name] and type(row.get('value')) in (int,float),key+' 来源类型或数值不匹配')
        field(row.get('basis'),key+' 依据')
        need(row['basis'].strip() not in ('未知','待查','已确认','TODO'),key+' 依据不足')
    digest(req)
    return req

def specification(source, explicit, baseline):
    stored=source.get('requirements')
    if stored is not None and explicit is not None:
        need(digest(stored)==digest(explicit),'电路内嵌需求与需求文件冲突')
    req=explicit if explicit is not None else stored
    if req is None and baseline:req=baseline['body']['requirements']
    return requirements(req if req is not None else {})

def prefix(ref):
    return re.match(r'[A-Za-z]+',ref).group().upper()

def assertions(data,req):
    c=data['components']
    result=dict(errors=[],checks=[],warnings=[])
    def test(cond,code,message,refs=None):
        result['checks' if cond else 'errors'].append(dict(code=code,message=message,refs=refs or []))
    for ref,rule in req.get('parts',{}).items():
        if ref not in c:
            test(False,'PART_MISSING','缺少指定器件 '+ref,[ref]);continue
        for key,want in ({'lcsc':rule} if type(rule)==str else rule).items():
            got=c[ref].get(key)
            test(want==got,'PART_REQUIRED',f'{ref} {key} 要求 {want}，实际 {got}',[ref])
    for term,want in req.get('pins',{}).items():
        ref,n=term.split('.',1)
        got=c.get(ref,{}).get('pins',{}).get(n,'<未找到>')
        test(ref in c and n in c[ref]['pins'] and got==want,'PIN_REQUIRED',
             f'{term} 要求 {want if want is not None else "NC"}，实际 {got if got is not None else "NC"}',[ref])
    counts=Counter(prefix(r) for r in c)
    for k,v in req.get('counts',{}).items():
        test(counts[k.upper()]==v,'COUNT_REQUIRED',f'{k} 要求 {v} 个，实际 {counts[k.upper()]} 个')
    for k,package in req.get('packages',{}).items():
        refs=[r for r in c if prefix(r)==k.upper()]
        bad=[r for r in refs if str(c[r].get('package','')).casefold()!=package.casefold()]
        if refs:
            test(not bad,'PACKAGE_REQUIRED',f'{k} 组 {len(refs)} 件，指定 {package}，不符或无证明 {len(bad)} 件',bad)
        else:
            result['warnings'].append(dict(code='EMPTY_GROUP',message=f'无 {k} 前缀的器件，未检验 {package}'))
    for item,evidence in req.get('manual',{}).items():
        if evidence:
            result['warnings'].append(dict(code='MANUAL_REVIEW',message=item+' · '+evidence))
        else:test(False,'MANUAL_EVIDENCE',item+' · 待提供核验依据')
    for group,values in req.get('electrical',{}).items():
        if not isinstance(values,dict):continue
        for name,v in values.items():
            if type(v) not in (int,float):continue
            key=group+'.'+name
            src=req.get('sources',{}).get(key)
            if not src or src['kind']=='assumption':
                why='缺少来源' if not src else '假设 · '+src['basis']
                result['warnings'].append(dict(code='INPUT_REVIEW',message=f'{key}={v} · {why}'))
            else:test(True,'INPUT_SOURCE',f"{key}={v} · {src['kind']} · {src['basis']}")
    return result

def pins_for_selection(doc,cache,session):
    """Resolve identity only. No placeholders from this step enter a schematic."""
    parts=mapping(doc.get('components',doc.get('parts')),'选型器件表')
    simple={};queries={}
    for r,v in parts.items():
        entry=dict(v) if type(v)==dict else {'lcsc':v}
        code=entry.get('lcsc') or entry.get('code')
        need(isinstance(code,str) and re.fullmatch('C[0-9]+',code),r+' 立创料号无效')
        simple[r]=entry
        queries[code]=dict(lcsc=code,**{k:entry[k] for k in ('library','device') if k in entry})
    rows=intake.fetch(queries,cache,session)
    for r,t in simple.items():
        row=rows[t.get('lcsc') or t.get('code')]
        t['pins']={str(x['pinNumber']):None for x in row['geom']['pins']}
    return dict(name=doc.get('name') or doc.get('target') or doc.get('project'),components=simple,
                devices=doc.get('devices',{}),power=[])

def capture(data,doc,req,stage):
    need(stage in ('selection','circuit'),'锁阶段错误')
    source=doc.get('components',doc.get('parts'))
    rows={}
    for ref,c in sorted(data['components'].items()):
        raw=source[ref] if isinstance(source[ref],dict) else {}
        row={k:c.get(k) for k in ('lcsc','device','library','symbol','footprint','package','model','fit','bom','pcb')}
        for key in ('manufacturerPart','manufacturer','libraryValue','ratings'):
            if c.get(key):row[key]=c[key]
        row['spec']=raw.get('value')
        row['display']=c['value'] if stage=='circuit' or 'display' in raw else None
        row['pinNames']={str(p['pinNumber']):p.get('pinName','') for p in c['geom']['pins']}
        if stage=='circuit':
            row['pins']=c['pins']
            row['nonPcbReason']=c.get('nonPcbReason')
        rows[ref]=row
    payload=dict(stage=stage,project=data['name'],requirements=req,parts=rows)
    if stage=='circuit':
        payload['power']=sorted(data['power'])
        ground=sorted(data.get('ground',['GND']))
        if ground!=sorted({'GND'}&set(data['power'])):payload['ground']=ground
    return payload

IDENTITY_FIELDS=('manufacturerPart','manufacturer','libraryName','libraryPartName','libraryValue',
                 'model','package','library','device','symbol','footprint')

def evidence_changes(old,new):
    """A retained catalogue code may gain evidence, but must keep every known value."""
    fields=[k for k in IDENTITY_FIELDS if old.get(k) and old[k]!=new.get(k)]
    fields.extend('ratings.'+k for k,v in old.get('ratings',{}).items()
                  if v and v!=new.get('ratings',{}).get(k))
    return fields

def unverified_change(lock):
    if not lock or lock['body']['stage']!='circuit' or not lock['parent'] or not lock['changes']:
        return False
    # Older repair and ordinary freeze produced identical changed circuit locks.
    if 'trial' not in lock:return 'change' not in lock
    # Older trials checked only unchanged references, then only presence by code.
    trial=lock['trial']
    if not trial['eligible'] or trial.get('identityBy')=='lcsc-values':return False
    retained={part['lcsc']:part for part in lock['body']['parts'].values()}
    replaced={c['field'].split('.')[1] for c in lock['changes']
              if re.fullmatch(r'parts\.[^.]+\.lcsc',c['field'])}
    for change in lock['changes']:
        path=change['field'].split('.',3)
        if path[0]!='parts':continue
        old=change['old']
        if len(path)==2 and isinstance(old,dict) and old['lcsc'] in retained:
            if trial.get('identityBy')!='lcsc' or evidence_changes(old,retained[old['lcsc']]):return True
        if len(path)==3 and path[2]=='lcsc' and old in retained:return True
        if len(path)>=3 and path[1] in replaced:continue
        if len(path)>=3 and path[2] in (*IDENTITY_FIELDS,'ratings') and old and old!='<缺少>':
            return True
    return False

def check_trial(lock,delta):
    trial=lock['trial']
    need(delta and digest(delta)==trial['delta'] and delta['eligible']==trial['eligible']
         and delta['decision']==trial['decision'],'试修对比报告与候选不匹配')

def freeze(payload,parent=None,reason=None,approval=None,*,trial_report=None):
    need(payload['requirements'].get('summary'),'冻结前请列出需求 summary')
    delta=changes(parent,payload) if parent else []
    chain=dict(parent=parent['digest'] if parent else None,reason=reason,changes=delta,body=payload)
    if not delta:
        need(not approval,'无对应变更，请核对父锁和已确认的变更摘要')
    if delta:
        need(reason and reason.strip() and approval==ticket(parent,payload),
            '请先执行 diff，传入匹配的变更摘要和变更理由')
        chain['change']=approval
    if parent:
        need(not unverified_change(parent),'旧版变更锁无法核实试修结论，请从原版重新生成')
        if 'trial' in parent:
            need(parent['trial']['eligible'],'试修未通过，须从保留的原版继续')
            need(delta,'无变更请继续使用原试修候选及对比报告')
            check_trial(parent,trial_report)
        req=payload['requirements']
        previous=parent['body']['requirements'].get('electrical',{})
        for group,values in req.get('electrical',{}).items():
            if not isinstance(values,dict):continue
            for name,value in values.items():
                if type(value) in (int,float) and value!=previous.get(group,{}).get(name):
                    key=group+'.'+name
                    need(key in req.get('sources',{}),key+' 变更须记录新数值与依据')
        need(not (parent['body']['stage']=='circuit' and payload['stage']=='selection'),'不能退回选型锁以解除电路锁')
    return dict(format='lceda-v3/lock/1',digest=digest(chain),**chain)

def bind_trial(lock,delta):
    """Bind the comparison before hashing the manifest that will contain this lock."""
    validate_lock(lock)
    need(lock['parent'] and 'trial' not in lock,'试修必须直接派生新锁')
    # A trial must carry the comparison instead of an ordinary change ticket.
    chain={k:lock[k] for k in ('parent','reason','changes','body')}
    chain['trial']=dict(delta=digest(delta),eligible=delta['eligible'],decision=delta['decision'],
                        identityBy='lcsc-values')
    return dict(format=lock['format'],digest=digest(chain),**chain)

def validate_lock(lock):
    need(type(lock)==dict and lock.get('format')=='lceda-v3/lock/1','选择了无效的基线文件')
    fields=('parent','reason','changes','body')
    if 'change' in lock:
        need(lock['parent'] and lock['changes'] and 'trial' not in lock
             and lock['change']==digest([lock['parent'],lock['body']]),'变更摘要与电路不匹配')
        fields+=('change',)
    if 'trial' in lock:
        fields+=('trial',)
        trial=mapping(lock['trial'],'试修记录')
        need(type(trial.get('eligible')) is bool and trial.get('delta') and trial.get('decision'),
             '试修记录不完整')
    need(lock.get('digest')==digest({k:lock[k] for k in fields}),'基线摘要不匹配，禁止覆盖原锁')
    b=lock['body']
    need(b['stage'] in ('circuit','selection') and b['parts'],'缺少已锁定的器件表')
    requirements(b['requirements'],True)
    return lock

def ticket(parent,new):
    return digest([parent['digest'],new])

def changes(parent,new):
    old=validate_lock(parent)['body']
    out=[]
    def walk(a,b,k):
        if type(a)==type(b)==dict:
            for n in sorted(set(a)|set(b)):
                path=k+'.'+n if k else n
                if n not in a or n not in b:
                    out.append(dict(field=path,old=a.get(n,'<缺少>'),new=b.get(n,'<缺少>')))
                else:walk(a[n],b[n],path)
        elif type(a)!=type(b) or a!=b:out.append(dict(field=k,old=a,new=b))
    if old['stage']=='selection':
        import copy
        new=copy.deepcopy(new)
        new['stage']='selection';new.pop('power',None);new.pop('ground',None)
        for r,v in new['parts'].items():
            for key in ('pins','nonPcbReason'):v.pop(key,None)
            if r not in old['parts']:continue
            prev=old['parts'][r]
            for key in ('spec','display'):
                if prev.get(key) is None:v[key]=None
            for key in ('manufacturerPart','manufacturer','libraryValue','ratings'):
                if key not in prev:v.pop(key,None)
    walk(old,new,'')
    return out

def summarize(data,doc,req,baseline):
    from electrical import evaluate
    body=capture(data,doc,req,'circuit')
    diff=changes(baseline,body) if baseline else []
    report=dict(locked=bool(baseline and baseline['body']['stage']=='circuit' and not diff),
                changes=diff,errors=[],warnings=[],checks=[],project=data['name'],summary=req.get('summary',[]))
    if not report['locked']:
        report['warnings'].append(dict(code='UNLOCKED',message='没有匹配的电路锁，只能离线审阅'))
    if diff:
        report['errors'].append(dict(code='LOCK_CHANGED',message=f'已锁定字段发生 {len(diff)} 处变化，需独立审核'))
    if unverified_change(baseline):
        report['errors'].append(dict(code='LOCK_UNVERIFIED',message='旧版变更锁无法核实试修结论，请从原版重新生成'))
    if baseline and 'trial' in baseline and not baseline['trial']['eligible']:
        report['errors'].append(dict(code='TRIAL_REJECTED',message=baseline['trial']['decision']+'，禁止写入'))
    for section,value in [('requirements',assertions(data,req)),('identity',data.get('identityReport',{})),
                          ('electrical',evaluate(data,req))]:
        if 'coverage' in value:report['coverage']=value['coverage']
        for k in ('errors','warnings','checks'):
            for v in value.get(k,[]):
                row=dict(v,section=section) if isinstance(v,dict) else dict(code=section.upper(),message=str(v),section=section)
                target='errors' if row.get('code')=='MANUFACTURER_MISSING' else k
                report[target].append(row)
    report['ok']=not report['errors']
    report['eligible']=report['ok'] and report['locked']
    return report

def markdown(report):
    def show(s):return str(s).replace('\n',' ').replace('<','&lt;').replace('>','&gt;')
    r=report
    lines=['# '+show(r['project'])+' · 绘制前核查','',
           ('可进入写入预检。' if r['eligible'] else '仅供离线讨论，禁止写入。')+
           '仍需逐项审阅风险、未覆盖的约束和资料依据。','',
           '## 已声明需求','']+['- '+show(t) for t in r['summary']]
    if r['changes']:
        lines+=['','## 锁定字段变化','']
        for x in r['changes']:
            lines.append('- '+show(x['field'])+'　'+show(x['old'])+' → '+show(x['new']))
    for key,title in [('errors','阻断项'),('warnings','风险与未核实项'),('checks','已执行检查')]:
        lines+=['',f'## {title}（{len(r[key])}）','']
        for row in r[key]:
            refs=', '.join(map(str,row.get('refs',[]) or []))
            lines.append('- **'+show(row['code'])+'** '+show(row['message'])+('　'+show(refs) if refs else ''))
            if row.get('source'):lines.append('  - 依据　'+show(row['source']))
            if row.get('evidence'):lines.append('  - 计算参数　'+show(json.dumps(row['evidence'],ensure_ascii=False)))
    if r.get('coverage'):
        lines+=['','## 覆盖范围','',show(json.dumps(r['coverage'],ensure_ascii=False))]
    lines+=['','自动核查只覆盖已配置的规则。原文条款和实物验证由设计者另行核对。']
    return '\n'.join(lines)+'\n'
