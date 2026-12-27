"""Deterministic shelf packing and one-shot assembly for trusted A3 module catalogs."""
import sys,re,subprocess,json,argparse,hashlib,zipfile
from pathlib import Path
from copy import deepcopy
from functools import lru_cache
from itertools import combinations
from fixed_frames import merge,circuit

def place(blocks):
    # Partition whole groups into rows, minimizing height and then ragged edges.
    keys=list(blocks);width=1595;gap=20;top=1130;bottom=195
    if not 1<=len(keys)<=12:raise ValueError('A3 row search supports 1..12 frames')
    dims=[b['size'] for b in blocks.values()]
    @lru_cache(None)
    def solve(mask):
        if not mask:return (0,0,())
        todo=[i for i in range(len(keys)) if mask>>i&1]
        best=None
        for k in range(len(todo)):
            for tail in combinations(todo[1:],k):
                row=(todo[0],)+tail
                w=sum(dims[i][0] for i in row)+gap*k
                if w>width:continue
                h=max(dims[i][1] for i in row)
                residual=solve(mask-sum(1<<i for i in row))
                if residual is None:continue
                option=(h+residual[0]+(gap if residual[2] else 0),residual[1]+(width-w)**2,(row,)+residual[2])
                if best is None or option<best:best=option
        return best
    answer=solve((1<<len(keys))-1)
    if answer is None or answer[0]>top-bottom:raise ValueError('does not fit reserved A3 area')
    y=top;result=[]
    for row in answer[2]:
        x=30
        for i in row:
            result.append((keys[i],x,y));x+=dims[i][0]+gap
        y-=max(dims[i][1] for i in row)+gap
    return result

def plan(spec,base):
    from catalog import load_modules,assign,instantiate
    blocks,audit=load_modules(spec,base)
    mapping,shared=assign(blocks,spec)
    try:
        positions=place(blocks)
    except ValueError:
        # A short frame can share the footer with concise notes, clear of the title block.
        if len(blocks)>12 or any(len(x)>29 for x in [spec['name']]+spec.get('notes',[])):raise
        for key in reversed(blocks):
            w,h=blocks[key]['size']
            if w<=465 and h<=145:
                try:positions=place({k:v for k,v in blocks.items() if k!=key})+[(key,900-w,175)]
                except ValueError:continue
                break
        else:raise
    frames=[]
    for i,(key,x,y) in enumerate(positions,1):
        item=mapping[key]
        local=instantiate(key,blocks[key],item['refs'],item['nets'],i)
        frames.append((local,x,y))
        item.update(number=i,origin=[x,y])
    out=merge(frames,shared)
    out['title']=spec['name'];out['project']=spec['project']
    if not re.fullmatch('[A-Za-z0-9_]{1,36}',out['project']):raise ValueError('project name')
    audit.update(mapping=mapping)
    for n in audit['consumers']:
        if n not in out['ports'] or len(out['ports'][n]['internal'])<2:raise ValueError('unresolved '+n)
    # Keep all annotations above the lower border and to the left of the A3 cartouche.
    notes=spec.get('notes',[])
    if len(notes)>3:raise ValueError('too many footer notes')
    for i,v in enumerate([spec['name']]+notes):
        if len(v)>(30 if not i else 55):raise ValueError('long footer')
        out['geometry'].append([dict(type='TEXT',id=f'footer{i}'),dict(x=40,y=145-i*32,rotation=0,color='#143149' if not i else '#415c70',fillColor='#143149',fontSize=23 if not i else 12,fontWeight=not i,align='LEFT_MIDDLE',value=v,zIndex=20000+i)])
    doc=circuit(out,spec['power'])
    return out,doc,audit

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('manifest',type=Path);parser.add_argument('output',type=Path)
    parser.add_argument('--library',type=Path);parser.add_argument('--create-new-project',action='store_true')
    parser.add_argument('--archive-candidates',action='store_true',help='archive explicitly marked local candidates after native verification')
    args=parser.parse_args()
    if args.archive_candidates and not args.create_new_project:parser.error('candidate archive requires native verification')
    v=Path(__file__).resolve().parent
    tools=args.library.resolve()/'scripts' if args.library else v/'modules'
    if not (tools/'catalog.py').is_file():parser.error('missing module tools')
    sys.path.insert(0,str(tools))
    from catalog import dump
    from extract import read
    spec=read(args.manifest);base=args.manifest.resolve().parent;out=args.output.resolve()
    out.mkdir(parents=True,exist_ok=False)
    if 'busPlan' in spec:
        from bus_plan import resolve,check_bus
        report=resolve(spec,base,out)
    data,doc,audit=plan(spec,base)
    if 'busPlan' in spec:
        dump(out/'decisions.json',check_bus(spec,base,data,audit,report))
    for name,obj in [('combined',data),('circuit',doc),('assembly',audit)]:dump(out/(name+'.json'),obj)
    print(audit['added'],[(x['title'],x['origin']) for x in data['frames']],flush=True)
    subprocess.run([sys.executable,'-B','-X','utf8',str(v/'board.py'),'review',str(out/'circuit.json'),str(out/'review'),'--cache',str(base/spec['cache'])],check=True)
    if not args.create_new_project:return
    health=json.loads(subprocess.check_output(['lceda-pro','doctor']))
    if not health['ok'] or not all(health['value'].get(k) for k in ('connected','versionMatch','resultChannel')):raise ValueError('endpoint')
    from replay import run
    log=out/'native'
    run(out/'combined.json',log,out/'circuit.json')
    p=read(log/'tree.json')['value'][0]
    folder=Path(p['teamUuid'])/p['friendlyName']
    if not (folder/(folder.name+'.eprj3')).is_file():raise ValueError('project location')
    r=read(log/'result.json')['value']
    (out/'page.svg').write_text(r['svg'],'utf8')
    from extract import rows
    meta={}
    for f in folder.rglob('*.esch2'):
        for h,row in rows('\n'.join(l for l in f.read_text('utf-8-sig').split('\n') if l.startswith(('{"type":"DOCHEAD"','{"type":"META"')))):
            if h['type']=='DOCHEAD':uid=row['uuid']
            if h['type']=='META' and row:meta[uid]=row.get('source','').split('|')[0]
    for c in r['parts']:
        b=c['info'];part=data['parts'][c['ref']]
        if b['AddIntoBom']!=part['bom'] or not b['AddIntoPcb']:raise ValueError('assembly '+c['ref'])
        for k,j in [('Component','device'),('Symbol','symbol'),('Footprint','footprint')]:
            if meta.get(b[k]['uuid'])!=part[j]:raise ValueError('identity '+c['ref'])
    report=read(log/'verify.json')
    report.update(project=str(folder),libraryChecks=len(r['parts'])*3,dnp=sorted(k for k,p in data['parts'].items() if not p['bom']))
    dump(out/'verification.json',report)
    with zipfile.ZipFile(out/'project.zip','w',zipfile.ZIP_DEFLATED) as z:
        for f in folder.rglob('*'):
            if f.is_file():z.write(f,f.relative_to(folder.parent))
    with zipfile.ZipFile(out/'project.zip') as z:
        if z.testzip():raise ValueError('archive error')
    print(folder)
    if args.archive_candidates:
        from candidate import archive
        try:
            archive(spec,out)
        except Exception as error:
            raise RuntimeError('独立工程已生成，候选入库失败。核查原生记录后仅运行 candidate.py 补录，不重复创建工程') from error
if __name__=='__main__':main()
