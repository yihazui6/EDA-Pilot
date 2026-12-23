import json,sys,argparse,hashlib
from pathlib import Path
from collections import Counter,defaultdict
def read(file):
 return json.loads(Path(file).read_text('utf-8-sig'))
def rows(src):
 for line in src.split('\n'):
  line=line.rstrip('\r')
  if not line.strip():continue
  h,b=line.removesuffix('|').split('||',1)
  yield json.loads(h),json.loads(b) if b else None
def page_data(file,uid):
 on=False; data={}
 for h,r in rows(file.read_text('utf-8-sig')):
  if h['type']=='DOCHEAD':on=r['uuid']==uid
  if on:
   k=h['type'],h.get('id')
   if r is None:data.pop(k,None)
   else:data[k]=(h,r)
 return list(data.values())
def nets(net):
 return {c['props']['Designator']:{n:x['net'] for n,x in c['pinInfoMap'].items()} for c in json.loads(net)['components'].values()}
def extract(root,title,refs=None):
 v=read(next((root/'04_工程/核查').glob('28*回读.json')))['value']
 [f]=(root/'04_工程').rglob('*.esch2')
 a=page_data(f,v['doc']['uuid'])
 plan=read(root/'03_排版/plan.json')
 byref={p['ref']:p for p in plan['parts']}
 net=nets(v['net'])
 [(tx,ty)]=[(r['x'],r['y']) for h,r in a if h['type']=='TEXT' and r['value']==title]
 boxes=[r for h,r in a if h['type']=='RECT' and r['dotX1']<=tx<=r['dotX2'] and r['dotY2']<=ty<=r['dotY1'] and r['fillStyle']=='NONE']
 b=min(boxes,key=lambda r:abs(r['dotX2']-r['dotX1']))
 x,y=b['dotX1'],b['dotY1'];right,bot=b['dotX2'],b['dotY2']
 def inside(u,w):return x<=u<=right and bot<=w<=y
 parts={p['ref']:p for p in v['parts'] if inside(p['info']['X'],p['info']['Y'])}
 if refs:
  if not set(refs)<=parts.keys():raise ValueError('unknown ref')
  # Select one complete, spatially isolated repeated column only.
  selected=[parts[k]['info']['X'] for k in refs]
  other=[p['info']['X'] for k,p in parts.items() if k not in refs]
  if any(min(selected)<=i<=max(selected) for i in other):raise ValueError('not an isolated column')
  left=max([i for i in other if i<min(selected)],default=None)
  end=min([i for i in other if i>max(selected)],default=None)
  if left:x=(left+min(selected))/2
  if end:right=(end+max(selected))/2
  parts={k:parts[k] for k in refs}
 if not parts:raise ValueError('empty')
 dev={};ids=set();internal=defaultdict(list)
 for k,p in parts.items():
  d=byref[k];i=p['info'];ids.add(i['PrimitiveId'])
  assert i['SupplierId']==d['code'] and {z['number']:z['net'] or '' for z in d['pins']}==net[k]
  assert p['nc']=={n:not u for n,u in net[k].items()}
  dev[k]=dict(ref=k,code=d['code'],device=d['device'],library=d['library'],symbol=d['symbol'],footprint=d['footprint'],pins=net[k],nc=p['nc'],id=i['PrimitiveId'],model=i['ManufacturerId'],pinXY={t['PinNumber']:[t['X']-x,t['Y']-y] for t in p['pins']})
  for n,u in net[k].items():
   if u:internal[u].append(k+'.'+n)
 ports={}
 for u in internal:
  outside=[k+'.'+n for k,m in net.items() if k not in parts for n,z in m.items() if z==u]
  if outside:ports[u]=dict(internal=internal[u],externalCount=len(outside))
 flags={s['PrimitiveId']:s['Net'] for s in v['symbols'] if inside(s['X'],s['Y'])}
 ids.update(flags)
 wires=set()
 for h,r in a:
  if h['type']=='LINE':
   q=[inside(r[t+'X'],r[t+'Y']) for t in ['start','end']]
   if any(q)!=all(q):raise ValueError('crossing wire, review boundary')
   if all(q):wires.add(r['lineGroup'])
 ids.update(wires)
 assert all(w['Net'] in internal for w in v['wires'] if w['PrimitiveId'] in wires)
 geo=[]
 for h,r in a:
  t=h['type'];id=h.get('id')
  if t=='COMPONENT' and inside(r['x'],r['y']) and id not in ids:raise ValueError('unclassified component')
  keep=(id in ids or t=='ATTR' and r['parentId'].split('-')[0] in ids or t=='LINE' and r['lineGroup'] in wires or t=='TEXT' and inside(r['x'],r['y']) and (not refs or r['y']<y-36) or t=='RECT' and not refs and inside(r['dotX1'],r['dotY1']) and inside(r['dotX2'],r['dotY2']))
  if not keep:continue
  for key in ('x','startX','endX','dotX1','dotX2','y','startY','endY','dotY1','dotY2'):
   if r.get(key)!=None:r[key]-=x if 'x' in key.lower() else y
  geo.append([dict(type=t,id=id),r])
 return dict(schema='epcm-lceda4/0.1',title=title,sourceSHA256=hashlib.sha256(f.read_bytes()).hexdigest(),origin=[x,y],size=[right-x,y-bot],unit='raw',axis='up',parts=dev,ports=ports,flags=flags,geometry=geo)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('title');p.add_argument('dest',type=Path);p.add_argument('--refs',nargs='+')
 z=p.parse_args();m=extract(z.root,z.title,z.refs);print(list(m['parts']),list(m['ports']),Counter(h['type'] for h,r in m['geometry']))
 z.dest.write_text(json.dumps(m,ensure_ascii=False,indent=1),'utf8')
