"""Detect independent, identical pull-up key columns in a trusted local EPCM frame."""
from collections import defaultdict,Counter
from copy import deepcopy
from pathlib import Path
import json,re,sys,hashlib
def require(test,why):
    if not test: raise ValueError(why)
def detect(m):
    ps=m['parts'];g=m['geometry']
    objects={h['id']:r for h,r in g}
    rails=set(m['flags'].values())
    require(len(rails)==2 and 'GND' in rails,'expected one supply and GND')
    supply=next(iter(rails-{'GND'}))
    require(isinstance(supply,str) and supply.strip() and supply!='OUT','invalid supply')
    groups=defaultdict(set)
    for ref,p in ps.items():
        signals=set(p['pins'].values())-rails-{''}
        require(len(signals)==1,'shared or floating device '+ref)
        groups[signals.pop()].add(ref)
    def x(k):return objects[ps[k]['id']]['x']
    keys=sorted(groups,key=lambda s:min(map(x,groups[s])))
    require(len(keys)>=2,'no repeated channels')
    starts=[min(map(x,groups[s])) for s in keys]
    pitch=starts[1]-starts[0]
    require(pitch>0 and all(v==starts[0]+i*pitch for i,v in enumerate(starts)),'unequal pitch')
    roles=[];fingerprints=[]
    for i,s in enumerate(keys):
        bytype={re.sub(r'\d+$','',k):k for k in sorted(groups[s])}
        require(len(groups[s])==3 and set(bytype)=={'R','C','SW'},'unexpected topology')
        roles.append(bytype)
        sig=[]
        for t,k in sorted(bytype.items()):
            p=ps[k];r=objects[p['id']]
            pin={n:('OUT' if v==s else v) for n,v in p['pins'].items()}
            expected={'R':{'1':supply,'2':'OUT'},'C':{'1':'OUT','2':'GND'},'SW':{'1':'OUT','2':'GND','3':'','4':''}}
            require(pin==expected[t] and p['nc']=={n:not v for n,v in pin.items()},'incorrect pins '+k)
            sig.append((t,p['code'],p['device'],p['symbol'],p['footprint'],p['model'],x(k)-starts[i],r['y'],r['rotation'],r['isMirror']))
        fingerprints.append(sig)
    require(all(f==fingerprints[0] for f in fingerprints),'nonidentical channels')
    columns=[[] for _ in keys];frame=[];owner={}
    def col(x):
        i=int(x//pitch);require(0<=i<len(keys),'outside column');return i
    for h,r in g:
        if h['type']=='COMPONENT':owner[h['id']]=col(r['x'])
        if h['type']=='LINE':
            i=col(r['startX'])
            require(i==col(r['endX'])==owner.setdefault(r['lineGroup'],i),'cross-column wire')
    for h,r in g:
        t=h['type']
        if t=='RECT' or t=='TEXT' and r['y']>-36:frame.append((h,r));continue
        if t=='TEXT':i=col(r['x'])
        elif t=='ATTR':i=owner[r['parentId'].split('-')[0]]
        elif t=='LINE':i=owner[r['lineGroup']]
        else:i=owner[h['id']]
        columns[i].append((h,r))
    paths=[]
    for i,c in enumerate(columns):
        require(all(owner[ps[k]['id']]==i for k in roles[i].values()),'cross-column parts')
        paths.append(sorted((r['startX']-i*pitch,r['startY'],r['endX']-i*pitch,r['endY']) for h,r in c if h['type']=='LINE'))
    require(all(v==paths[0] for v in paths) and len(paths[0])==8,'wire pattern differs')
    return keys,roles,pitch,columns,frame
def generate(m,n):
    keys,roles,pitch,cols,frame=detect(m)
    require(1<=n<=5,'A4 limit')
    width=max(360,m['size'][0]+(n-len(keys))*pitch)
    margin=(width-(m['size'][0]+(n-len(keys))*pitch))/2
    out={k:m[k] for k in ['schema','title','unit','axis','sourceSHA256']}
    out.update(parts={},flags={},ports={},geometry=[],size=[width,m['size'][1]],origin=[int((1170-width)/10)*5,550],pitch=pitch,margin=margin)
    for h,r in deepcopy(frame):
        delta=width-m['size'][0]
        if h['type']=='RECT' and r['dotX2']>100:r['dotX2']+=delta
        if h['type']=='TEXT' and r['align']=='RIGHT_MIDDLE':r['x']+=delta
        out['geometry'].append([h,r])
    for i in range(n):
        shift=margin+i*pitch
        names={keys[0]:keys[i] if i<len(keys) else 'KEY_'+str(i+1)}
        ids={h['id']:hashlib.sha256((str(i)+':'+h['id']).encode()).hexdigest()[:16] for h,r in cols[0]}
        for t,k in roles[0].items():
            ref=roles[i][t] if i<len(keys) else t+str(max(int(q[t][len(t):]) for q in roles)+i-len(keys)+1)
            names[k]=ref;p=deepcopy(m['parts'][k]);p.update(ref=ref,id=ids[p['id']])
            for xy in p['pinXY'].values():xy[0]+=shift
            for num,u in p['pins'].items():
                if u:
                    v=names.get(u,u);p['pins'][num]=v
                    out['ports'].setdefault(v,{'internal':[]})['internal'].append(ref+'.'+num)
            out['parts'][ref]=p
        for h,r in deepcopy(cols[0]):
            old=h['id'];h['id']=ids[old]
            if old in m['flags']:out['flags'][h['id']]=m['flags'][old]
            if 'parentId' in r:
                a,b,c=r['parentId'].partition('-');r['parentId']=ids[a]+b+c
            if 'lineGroup' in r:r['lineGroup']=ids[r['lineGroup']]
            for k in ['x','startX','endX']:
                if r.get(k)!=None:r[k]+=shift
            if h['type']=='ATTR' and r['key'] in ['Designator','NET','Name']:r['value']=names.get(r['value'],r['value'])
            if h['type']=='TEXT':r['value']=next(v['value'] for a,v in cols[i] if a['type']=='TEXT') if i<len(keys) else '按键'+str(i+1)
            if r.get('zIndex',0)>0:r['zIndex']+=i*1000
            out['geometry'].append([h,r])
    require(len(out['ports'])==n+2 and len(out['parts'])==3*n,'collision')
    return out
if __name__=='__main__':
    m=json.loads(Path(sys.argv[1]).read_text('utf-8-sig'))
    print(detect(m)[:3])
    for count in (1,5):
        a=generate(m,count);print(a['origin'],a['size'],list(a['parts']),a['ports'])
        (Path(sys.argv[2])/('keys%d.json'%count)).write_text(json.dumps(a,ensure_ascii=False,indent=1),'utf8')
