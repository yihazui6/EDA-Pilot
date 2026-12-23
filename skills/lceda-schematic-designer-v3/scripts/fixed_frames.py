"""Compose isolated EPCM frames into one electrical definition and one drawing."""
from copy import deepcopy
from collections import defaultdict
def merge(frames,shared=()):
    out=dict(schema='epcm-lceda4/0.1',title='Composite',origin=[0,0],parts={},flags={},geometry=[],frames=[])
    graph=defaultdict(list);seen=set()
    for m,X,Y in frames:
        w,h=m['size']
        if not (X>=0 and Y<=1169 and X+w<=1654 and Y-h>=0):raise ValueError('outside A3')
        nets={u for p in m['parts'].values() for u in p['pins'].values() if u}
        unexpected=(nets & graph.keys())-set(shared)
        if unexpected:raise ValueError('undeclared shared nets '+str(sorted(unexpected)))
        for t in out['frames']:
            x,y=t['origin'];u,v=t['size']
            if X<x+u and x<X+w and Y>y-v and y>Y-h:raise ValueError('frame collision')
        out['frames'].append(dict(title=m['title'],origin=[X,Y],size=[w,h]))
        out['flags'].update(m['flags'])
        for k,p in deepcopy(m['parts']).items():
            if k in out['parts']:raise ValueError('duplicate ref '+k)
            p['block']=m['title']
            if 'caption' in p:p['caption'][0]+=X;p['caption'][1]+=Y
            for xy in p['pinXY'].values():xy[0]+=X;xy[1]+=Y
            for num,n in p['pins'].items():
                if bool(n)==p['nc'][num]:raise ValueError('ambiguous NC '+k)
                if n:graph[n].append(k+'.'+num)
            out['parts'][k]=p
        for hd,r in deepcopy(m['geometry']):
            if hd['id'] in seen:raise ValueError('duplicate primitive')
            seen.add(hd['id'])
            for key in ['x','startX','endX','dotX1','dotX2','y','startY','endY','dotY1','dotY2']:
                if r.get(key)!=None:r[key]+=X if 'x' in key.lower() else Y
            out['geometry'].append([hd,r])
    out['ports']={k:dict(internal=v) for k,v in graph.items()}
    return out
def circuit(out,power):
    attrs=defaultdict(dict)
    for h,r in out['geometry']:
        if h['type']=='ATTR':attrs[r['parentId']][r['key']]=r
    data=dict(name=out['title'],power=power,ground=['GND'],components={},nets={k:v['internal'] for k,v in out['ports'].items()},noConnect=[])
    for k,p in out['parts'].items():
        c={q:p[q] for q in ['library','device','symbol','footprint','model']}
        a=attrs[p['id']]
        d=p.get('display') or a.get('图面标注',a.get('Name',{})).get('value') or p['model']
        if d.startswith('='):d=p['model']
        p['bom']=a.get('Add into BOM',{}).get('value')!='no'
        c.update(lcsc=p['code'],block=p['block'],display=d,fit='装配' if p['bom'] else 'DNP',pins={n:v or None for n,v in p['pins'].items()})
        data['components'][k]=c
        data['noConnect'] += [k+'.'+n for n,b in p['nc'].items() if b]
    return data
