from copy import deepcopy
from extract import rows
import secrets,json
def build(m,seed,src):
 ids=seed['seed'].copy()
 existing=list(rows(src))
 comps={h['id']:r for h,r in existing if h['type']=='COMPONENT'}
 assert len(comps)==len(ids)+1 and set(ids.values())<=comps.keys()
 attrs={(r['parentId'],r['key']):r['value'] for h,r in existing if h['type']=='ATTR'}
 items=[(h,r) for h,r in existing if h.get('id') not in ids.values() and r.get('parentId') not in ids.values()]
 assert all(h['type'] in ['DOCHEAD','CANVAS','META','ATTR','COMPONENT'] for h,r in items)
 ticket=max(h.get('ticket',0) for h,r in existing)
 for h,r in m['geometry']:ids.setdefault(h['id'],secrets.token_hex(8))
 for h,r in deepcopy(m['geometry']):
  t=h['type'];h['id']=ids[h['id']];ticket+=1;h['ticket']=ticket
  r.pop('yAxisDirection',None)
  for k in ['x','startX','endX','dotX1','dotX2','y','startY','endY','dotY1','dotY2']:
   if r.get(k)!=None:r[k]=seed['X']+r[k] if 'x' in k.lower() else -(seed['Y']+r[k])
  if t=='COMPONENT':
   c=comps[h['id']]
   assert all(c[k]==r[k] for k in ['rotation','isMirror'])
   assert (c['x'],c['y'])==(r['x'],r['y'])
   r.update(partId=c['partId'],attrs=c['attrs'])
  if t=='LINE':r['lineGroup']=ids[r['lineGroup']]
  if t=='ATTR':
   p,sep,tail=r['parentId'].partition('-');r['parentId']=ids[p]+sep+tail
   if r['key'] in ('Device','Symbol','Footprint','Unique ID'):
    r['value']=attrs.get((r['parentId'],r['key']),'')
  items.append((h,r))
 return '|\n'.join('||'.join(json.dumps(x,ensure_ascii=False,separators=(',',':')) for x in pair) for pair in items)

def attach_native(m,seed,src):
 """Retain new library attributes for fresh parts and position their visible captions."""
 out=deepcopy(m)
 native=list(rows(src))
 for p in out['parts'].values():
  if 'caption' not in p:continue
  original=p['id'];parent=seed['seed'][original]
  x,y,align=p['caption']
  found=set()
  for h,a in native:
   if h['type']!='ATTR' or a['parentId']!=parent:continue
   r=deepcopy(a);r['parentId']=original
   r['x']=r['y']=None
   k=r['key'];found.add(k)
   r.update(keyVisible=False,valueVisible=False)
   if k in ('Designator','Name'):
    ref=k=='Designator'
    if not ref:
     out['geometry'].append([{'id':secrets.token_hex(8),'type':'ATTR'},deepcopy(r)])
     r['key']='图面标注';r['zIndex']=100
    color='#134e7b' if ref else '#143149'
    r.update(value=p['ref'] if ref else p['display'],x=x,y=y if ref else y-12,
             align=align,color=color,fillColor=color,rotation=0,fontSize=10 if ref else 9.5,fontWeight=ref,valueVisible=True)
   out['geometry'].append([{'id':h['id'],'type':'ATTR'},r])
  if not {'Symbol','Designator','Name','Device'}<=found:raise ValueError(p['ref']+' native attrs')
 return out
