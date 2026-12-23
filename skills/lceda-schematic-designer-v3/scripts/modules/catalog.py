"""Portable local frame records. Never evaluate code from a record."""
from copy import deepcopy
from collections import defaultdict
from pathlib import Path
import json,re,hashlib

def require(ok,msg):
    if not ok:raise ValueError(msg)

def dump(file,obj):
    file.write_text(json.dumps(obj,ensure_ascii=False,indent=1),'utf8')

def translate(r,x,y):
    for k in ('x','y','startX','startY','endX','endY','dotX1','dotX2','dotY1','dotY2'):
        if r.get(k)!=None:r[k]+=x if 'x' in k.lower() else y

def unpack(doc):
    """Convert previously composed EPCM geometry back to local frames, dropping footer."""
    for f in doc['frames']:
        x,y=f['origin'];w,h=f['size']
        def inside(u,v):return x<=u<=x+w and y-h<=v<=y
        parts={k:deepcopy(p) for k,p in doc['parts'].items() if p['block']==f['title']}
        for p in parts.values():
            if 'caption' in p:p['caption'][0]-=x;p['caption'][1]-=y
            for pt in p['pinXY'].values():pt[0]-=x;pt[1]-=y
        ids={p['id'] for p in parts.values()};flags={};lines=set()
        for hd,r in doc['geometry']:
            t=hd['type'];uid=hd['id']
            if t=='COMPONENT' and inside(r['x'],r['y']):
                if uid in doc['flags']:flags[uid]=doc['flags'][uid];ids.add(uid)
                require(uid in ids,'component outside declared block')
            if t=='LINE' and inside(r['startX'],r['startY']):
                require(inside(r['endX'],r['endY']),'cross-frame segment')
                ids.add(r['lineGroup']);lines.add(uid)
        geo=[]
        for hd,r in deepcopy(doc['geometry']):
            t=hd['type'];uid=hd['id']
            keep=uid in ids or uid in lines or r.get('parentId','').split('-')[0] in ids
            if t=='TEXT':keep=inside(r['x'],r['y'])
            if t=='RECT':keep=inside(r['dotX1'],r['dotY1']) and inside(r['dotX2'],r['dotY2'])
            if keep:translate(r,-x,-y);geo.append([hd,r])
        nets={u for p in parts.values() for u in p['pins'].values() if u}
        ports={n for n in nets if any(k not in parts and n in p['pins'].values() for k,p in doc['parts'].items())}
        yield dict(title=f['title'],schema=doc['schema'],size=f['size'],parts=parts,geometry=geo,flags=flags,ports=sorted(ports))

def load_modules(spec,base):
    catalog=spec['catalog'];pending=list(spec['include']);added=[];blocks={}
    while pending:
        key=pending.pop(0)
        if key in blocks:continue
        entry=catalog[key]
        m=json.loads((base/entry['file']).read_text('utf-8-sig')) if 'file' in entry else None
        if 'draft' in entry:
            from local_frame import compose
            style=json.loads((base/spec['style']).read_text('utf-8-sig'))
            rows=json.loads((base/spec['cache']).read_text('utf-8-sig'))['rows']
            m=compose(entry['draft'],style,rows,m)
        if 'channels' in entry:
            from channels import generate
            m=generate(m,entry['channels'])
        nets={u for p in m['parts'].values() for u in p['pins'].values() if u}
        supply=set(entry.get('provides',[]))
        boundary=set(m.get('ports',[]))-set(spec.get('common',[]))
        use=boundary-supply-set(entry.get('optional',[]))
        use.update(entry.get('needs',[]))
        entry['needs']=sorted(use)
        require((use|supply)<=nets and not use&supply,'unknown/ambiguous port '+key)
        blocks[key]=m
        for n in sorted(use):
            choices=[k for k,c in catalog.items() if n in c.get('provides',[])]
            active=[k for k in choices if k in blocks or k in pending]
            if active:choices=active
            require(len(choices)==1,'missing or ambiguous provider '+n+' '+str(choices))
            if choices[0] not in blocks and choices[0] not in pending:
                pending.append(choices[0]);added.append([key,n,choices[0]])
    drivers=defaultdict(list);consumers=defaultdict(list)
    for k in blocks:
        for n in catalog[k].get('provides',[]):drivers[n].append(k)
        for n in catalog[k].get('needs',[]):consumers[n].append(k)
    for n,d in drivers.items():require(len(d)==1,'multiple providers '+n)
    return {k:blocks[k] for k in catalog if k in blocks},dict(added=added,providers=drivers,consumers=consumers)

def instantiate(key,m,rename,names,index):
    m=deepcopy(m)
    ids={h['id']:hashlib.sha256((key+'|'+h['id']).encode()).hexdigest()[:16] for h,r in m['geometry']}
    require(len(ids)==len(m['geometry']),'duplicate primitive')
    for p in m['parts'].values():
        p['ref']=rename[p['ref']];p['id']=ids[p['id']]
        p['pins']={n:names.get(u,u) for n,u in p['pins'].items()}
    m['parts']={p['ref']:p for p in m['parts'].values()}
    m['flags']={ids[k]:names[u] for k,u in m['flags'].items()}
    numbers=0
    for h,r in m['geometry']:
        h['id']=ids[h['id']]
        if 'lineGroup' in r:r['lineGroup']=ids[r['lineGroup']]
        if 'parentId' in r:
            a,b,c=r['parentId'].partition('-');r['parentId']=ids[a]+b+c
        if r.get('key')=='Designator':r['value']=rename[r['value']]
        if r.get('key') in ('NET','Global Net Name') or r.get('key')=='Name' and r['parentId'] in m['flags']:
            r['value']=names[r['value']]
        if h['type']=='TEXT':
            if r['x']<45 and -36<=r['y']<=0 and str(r['value']).isdigit():
                r['value']=f'{index:02d}';numbers+=1
            else:
                r['value']=re.sub(r'(?<![A-Za-z0-9_])[A-Za-z][A-Za-z0-9_]*(?![A-Za-z0-9_])',lambda z:rename.get(z[0],names.get(z[0],z[0])),r['value'])
    require(numbers==1,'missing or duplicate frame number '+key)
    m.pop('ports',None)
    return m

def assign(blocks,spec):
    used=set();refs={k for m in blocks.values() for k in m['parts']}
    shared=set(spec.get('common',[]))
    for k in blocks:
        for field in ['needs','provides']:shared.update(spec['catalog'][k].get(field,[]))
    taken=set(shared);mapping={}
    for key,m in blocks.items():
        ren={};names={}
        for ref in m['parts']:
            prefix=re.fullmatch(r'([A-Za-z]+)\d+',ref)
            require(prefix,'invalid ref '+ref)
            dst=ref;i=1
            if dst in used:
                while prefix[1]+str(i) in used|refs:i+=1
                dst=prefix[1]+str(i)
            ren[ref]=dst;used.add(dst)
        c=spec['catalog'][key]
        ports=set(c.get('needs',[])+c.get('provides',[])+spec.get('common',[]))
        for n in sorted({n for p in m['parts'].values() for n in p['pins'].values() if n}):
            dst=n
            if n not in ports:
                suffix=1
                while dst in taken:dst=f'{n}_{suffix}';suffix+=1
                taken.add(dst)
            names[n]=dst
        require(len(names)==len(set(names.values())),'net alias '+key)
        mapping[key]=dict(refs=ren,nets=names)
    return mapping,shared

if __name__=='__main__':
    import sys
    for num,m in enumerate(unpack(json.loads(Path(sys.argv[1]).read_text('utf8'))),1):
        print(num,m['title'],m['ports'])
        dump(Path(sys.argv[2])/f'frame{num}.json',m)
