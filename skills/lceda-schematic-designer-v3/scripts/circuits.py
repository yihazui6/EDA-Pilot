"""V3 local circuit archive and guarded write wrapper."""
import argparse, json, sqlite3, re, subprocess, sys
from pathlib import Path
from contextlib import closing
import pilot_library as lib
import eda

def require(ok,msg):
    if not ok:
        raise ValueError(msg)

def encode(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)

def store(db,obj,kind,source):
    body=encode(obj)
    digest=lib.sha(body)
    db.execute('INSERT INTO documents VALUES(?,?,?,?) ON CONFLICT(digest) DO NOTHING',
               (digest,kind,source,body))
    return digest

def matches(db,terms,latest=False):
    hits=[]
    table='latest' if latest else 'circuits'
    for slug,rev,title,state,digest,body in db.execute(
        f'SELECT slug,revision,title,review_state,document_id,body FROM {table} JOIN documents ON digest=document_id'):
        require(lib.sha(body)==digest,"电路库文档摘要不符")
        obj=json.loads(body)
        parts=obj.get('parts',obj.get('components'))
        fields=[slug,title]+[str(p.get(k,'')) for p in parts.values() for k in ('code','lcsc','model','value','block')]
        fields.extend(str(n) for p in parts.values() for n in p['pins'].values() if n)
        text=' '.join(fields).casefold()
        score=sum(t.casefold() in text for t in set(terms))
        if score or not terms:
            match=re.match(r'(?:候选 · )?L([0-4])',state)
            level=int(match[1]) if match else 0
            hits.append((level,score,rev,slug,title,digest,state))
    return sorted(hits,reverse=True)


def search(db,terms):
    hits=matches(db,terms)
    for level,score,rev,slug,title,digest,state in hits[:30]:
        print(f'L{level}',slug,rev,title,digest,state)
    print('匹配版本',len(hits))

def refs(node):
    if isinstance(node,str): return [node]
    require(node[0] in ('H','V'),'未知分组')
    return [r for child in node[1:] for r in refs(child)]

def collect(folder,modules=None):
    read=lambda name: eda.read(folder/(name+'.json'))
    target=read('target')
    if modules:
        data=read('all_parts')
        geo=read('all_geometry')
        nets=eda.canonical(read('net'))
        eda.verify(data,geo,nets)
        groups=[(m['title'],refs(m['layout'])) for m in eda.read(modules)['modules']]
        parts={p['ref']:dict(p,geometry=geo[p['ref']],identity=nets[p['ref']]) for p in data}
        for p in parts.values(): p.pop('id',None)
        return target,groups,parts,{},False,{}
    a,b,v=read('input'),read('snapshot'),read('verification')
    reopening=read('10_reopen')
    require(reopening['ok'] is True and reopening['value']==b and b['saved'] is True and b['closed'] is True,'重开记录不匹配')
    require(target['pid']==b['doc']['parentProjectUuid'] and target['page']==b['doc']['uuid'],'工程页不符')
    nets=eda.canonical(b)
    aliases={}
    verified=True
    if (any(w.get('gpio') for w in a.get('wires',[])) or
            any(s.get('ComponentType')=='short_symbol' for s in b.get('symbols',[]))):
        import gpio_labels, verify
        # Never infer a short from two similar names or trust a stale report.
        current=verify.compare(a,b)
        errors=current['categories']['archive']+current['categories']['electrical']
        require(not errors,'GPIO 归档回读不符 '+str(errors[:3]))
        verified=current['ok']
        aliases=gpio_labels.aliases(a)
    rows={p['ref']:p for p in b['parts']}
    require(len(rows)==len(b['parts'])==len(a['parts']) and set(rows)==set(nets),'位号不符')
    groups=[(f['title'],[p['r'] for p in a['parts'] if p['frame']==f['id']]) for f in a['frames']]
    wires={title:[] for title,_ in groups}
    for w in b['wires']:
        line=w['Line']
        require(len(line)>=4 and len(line)%2==0,'导线点不完整')
        titles=[f['title'] for f in a['frames'] if all(
            f['x']<=x<=f['x']+f['w'] and f['y']-f['h']<=y<=f['y']
            for x,y in zip(line[::2],line[1::2]))]
        require(len(titles)==1,'跨框或归属不明确的导线')
        wire=dict(net=w['Net'],line=line)
        if w['Net'] in aliases:
            wire['functionalNet']=aliases[w['Net']]
        wires[titles[0]].append(wire)
    parts={}
    for p in a['parts']:
        r=p['r']
        x=rows[r]
        info=x['info']
        n=nets[r]
        logical={k:aliases.get(net,net) for k,net in n['pins'].items()}
        require(info['SupplierId']==p['c']==n['Supplier Part'] and p['c'] and {k:y[2] for k,y in p['pins'].items()}==logical,r+' 料号或连接不符')
        parts[r]=dict(ref=r,code=p['c'],pins=logical,nc=x['nc'],identity=n,
                      model=p['model'],library=p['lib'],device=p['d'],symbol=p['s'],footprint=p['f'],
                      value=p.get('val'),fit=p.get('fit'),x=info['X'],y=info['Y'],rotation=info['Rotation'],
                      mirror=info['Mirror'],pinXY={str(i['PinNumber']):[i['X'],i['Y']] for i in x['pins']})
    stats=v.get('stats',{})
    passed=(verified and v.get('ok') is True and v.get('errors')==[] and b.get('drc')==[] and
            stats.get('drc')==stats.get('pinDifferences')==0 and stats.get('parts')==len(parts)
            and v.get('origin',{}).get('page')==target['page'] and v['origin'].get('ok') is True)
    evidence=dict(project=target['pid'],page=target['page'],verification=v,
                  snapshotSHA256=lib.sha(encode(b)),inputSHA256=lib.sha(encode(a)))
    return dict(project=target['pid'],page=target['page']),groups,parts,evidence,passed,wires

def finish(db,folder,modules,series):
    target,groups,parts,evidence,passed,wires=collect(folder,modules)
    require(target['project'] and target['page'],'缺工程页')
    allrefs=[r for _,rs in groups for r in rs]
    require(sorted(allrefs)==sorted(parts) and len({t for t,_ in groups})==len(groups) and groups,'分组重复或缺失')
    for r,p in parts.items():
        require(set(p['nc'])==set(p['pins']) and all(p['nc'][k] is (v is None) for k,v in p['pins'].items()),r+' NC不明确')
    messages=[]
    for title,rs in groups:
        require(title.strip() and rs,'空模块')
        slug=series+'-'+lib.sha(title)[:16]
        ports={}
        for r in rs:
            for pin,net in parts[r]['pins'].items():
                if net: ports.setdefault(net,[]).append(r+'.'+pin)
        obj=dict(schema='eda-readback/1',title=title,parts={r:parts[r] for r in rs},
                 nets={n:sorted(p) for n,p in ports.items()})
        if wires: obj['wires']=sorted(wires[title],key=encode)
        key=store(db,obj,'circuit','readback/'+series)
        old=db.execute('SELECT revision,document_id,review_state FROM latest WHERE slug=?',(slug,)).fetchone()
        if old and old[1] in (key,lib.sha(encode(dict(obj,restoredAfter=old[0]-1)))):
            messages.append(('重复',slug,old[0],title,old[2]))
            continue
        if old and db.execute('SELECT 1 FROM circuits WHERE slug=? AND document_id=?',(slug,key)).fetchone():
            obj['restoredAfter']=old[0]
            key=store(db,obj,'circuit','readback/'+series)
        lib.insert(db,slug,key,obj,auto=True)
        rev=old[0]+1 if old else 1
        proof=store(db,dict(target=target,report=evidence,document=key,revision=rev),'evidence','readback/'+series)
        state='L1 软件检查通过' if passed else 'L0 仅归档'
        db.execute('UPDATE circuits SET evidence_id=?,review_state=? WHERE slug=? AND revision=?',(proof,state,slug,rev))
        messages.append(('更新' if old else '新增',slug,rev,title,state))
    return messages

def grade(db,slug,rev,file):
    proof=eda.read(file)
    key,state,prev=db.execute('SELECT document_id,review_state,evidence_id FROM circuits WHERE slug=? AND revision=?',(slug,rev)).fetchone()
    match=re.match(r'(?:候选 · )?L([0-4])',state)
    current=int(match[1]) if match else 0
    level=proof['level']
    require(proof['document']==key and proof['slug']==slug and proof['revision']==rev and
            type(level)==int and level==current+1 and level<=4,'证据版本不符或跳级')
    require(proof['reviewer'].strip() and proof['evidence'].strip(),'缺审核人或依据')
    if level==1: require(proof['connectivity'] is True and proof['drc']==[],'检查未通过')
    if level>=2: require(proof['approved'] is True,'缺人工批准')
    if level>=3:
        tests=proof.get('hardwareTests',[])
        require(isinstance(tests,list) and len({x.strip() for x in tests if isinstance(x,str) and x.strip()})>=level-2,'缺独立实测记录')
    digest=store(db,dict(previous=prev,proof=proof),'review','quality/'+slug)
    state=['','L1 软件检查通过','L2 人工审核','L3 实板通过','L4 多次应用验证'][level]
    db.execute('UPDATE circuits SET evidence_id=?,review_state=? WHERE slug=? AND revision=?',(digest,state,slug,rev))
    print(slug,rev,state)
    return dict(slug=slug,revision=rev,state=state)

def main(argv=None, *, structured=False):
    ap=argparse.ArgumentParser()
    sub=ap.add_subparsers(dest='action',required=True)
    sub.add_parser('search').add_argument('terms',nargs='*')
    for cmd in ('finish','inspect','write-v3'):
        p=sub.add_parser(cmd)
        p.add_argument('series')
        if cmd in ('finish','inspect'):
            p.add_argument('folder',type=Path)
            p.add_argument('--modules',type=Path)
        else:
            p.add_argument('preview')
            p.add_argument('output',type=Path)
            p.add_argument('options',nargs=argparse.REMAINDER)
    for cmd in ('grade','get'):
        p=sub.add_parser(cmd)
        p.add_argument('slug')
        p.add_argument('revision',type=int)
        p.add_argument('file',type=Path)
    args=ap.parse_args(argv)
    path=lib.HOME/'library.sqlite'
    require(path.is_file(),f'本地电路库不存在 {path}，请核对 EDA_PILOT_LIBRARY 或使用 pilot_library.py init 初始化空库')
    ro=args.action in ('search','get','inspect')
    with closing(sqlite3.connect(path.as_uri()+('?mode=ro' if ro else '?mode=rw'),uri=True,timeout=15)) as db:
        db.execute('PRAGMA foreign_keys=ON')
        if args.action=='search': return search(db,args.terms)
        if args.action=='get':
            row=db.execute('SELECT body,digest FROM circuits JOIN documents ON document_id=digest WHERE slug=? AND revision=?',(args.slug,args.revision)).fetchone()
            require(row,'版本不存在')
            require(lib.sha(row[0])==row[1],'模块内容摘要不符')
            with args.file.open('xb') as f: f.write(row[0].encode())
            return dict(file=str(args.file),digest=row[1])
        if args.action in ('write-v3','finish','inspect'):
            require(re.fullmatch('[a-z0-9-]+',args.series),'系列 ID 仅支持小写字母、数字和短横线')
        if args.action=='inspect':
            # Run exactly the same grouping, NC, evidence and revision checks in RAM.
            with closing(sqlite3.connect(':memory:')) as trial:
                db.backup(trial)
                trial.execute('PRAGMA foreign_keys=ON')
                messages=finish(trial,args.folder,args.modules,args.series)
                lib.check(trial)
                result=archive_summary(messages)
                result['dryRun']=True
                print(json.dumps(result,ensure_ascii=False))
                return result
        if args.action=='write-v3':
            require(not args.output.exists(),'输出目录已存在，先核查实机状态，已有完整记录只用 finish 补录')
            data=eda.read(Path(args.preview)/'input.json')
            search(db,[args.series]+[str(p['lcsc']) for p in data['components'].values()])
            lib.check(db)
            board=Path(__file__).resolve().with_name('board.py')
            try:
                subprocess.run([sys.executable,'-B','-X','utf8',str(board),'write',
                                args.preview,str(args.output),*args.options],check=True,
                               **({'stdout':sys.stderr} if structured else {}))
            except (subprocess.SubprocessError,OSError) as error:
                raise RuntimeError('原生调用未确认完成，先核对会话、工程与日志，禁止盲目重试') from error
            args.folder,args.modules=args.output,None
        try:
            return commit_archive(db,args)
        except Exception as error:
            if args.action=='write-v3':
                raise RuntimeError(f'原生写入已完成，归档或目录刷新失败。禁止重复写图，仅用 finish {args.series} "{args.folder}" 补录') from error
            raise


def archive_summary(messages):
    counts={k:sum(row[0]==k for row in messages) for k in ['新增','更新','重复']}
    return dict(counts=counts,modules=[dict(action=a,slug=b,revision=c,title=d,state=e)
                                      for a,b,c,d,e in messages])


def commit_archive(db,args):
    with db:
        db.execute('BEGIN IMMEDIATE')
        if args.action=='grade': result=grade(db,args.slug,args.revision,args.file)
        else: messages=finish(db,args.folder,args.modules,args.series)
        lib.check(db)
    if args.action!='grade':
        for row in messages: print(*row)
        result=archive_summary(messages)
        print(result['counts'])
    try:
        lib.catalog(db)
    except Exception as error:
        result['catalogWarning']=str(error)
        print('数据已提交，目录刷新失败，请仅刷新目录',error,file=sys.stderr)
    return result

if __name__=='__main__':
    main()
