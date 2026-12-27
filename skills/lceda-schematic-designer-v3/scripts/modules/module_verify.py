from extract import rows,nets
import json,sys
from pathlib import Path
def verify(m,a,X,Y):
 errors=[]
 def check(ok,item):
  if not ok:errors.append(item)
 net=nets(a['net'])
 check(net=={k:p['pins'] for k,p in m['parts'].items()},'netlist')
 check(len(a['parts'])==len(m['parts']),'count')
 check(a['drc']==[],'DRC')
 check(a['saved'] is True and a['closed'] is True and bool(a['activeTab']),'reopen')
 for p in a['parts']:
  ref=p['ref'];old=m['parts'][ref];i=p['info']
  check(i['SupplierId']==old['code'] and i['ManufacturerId']==old['model'],ref+' identity')
  check(p['nc']==old['nc'],ref+' NC')
  for q in p['pins']:
   u,v=old['pinXY'][q['PinNumber']]
   check(abs(q['X']-X-u)<1e-6 and abs(q['Y']-Y-v)<1e-6,ref+' pin geometry')
 def geom(records,offset,native=False):
  shapes=[]
  for h,r in records:
   t=h['type']
   if t=='LINE':shapes.append((t,*[r[k]-offset[j%2] if not j%2 else (-r[k] if native else r[k])-offset[1] for j,k in enumerate(['startX','startY','endX','endY'])]))
  return sorted(shapes)
 lines=geom(m['geometry'],(0,0))
 check(lines==geom(rows(a['src']),(X,Y),True),'segments')
 pcount=sum(len(p['nc']) for p in a['parts'])
 nc=sum(sum(p['nc'].values()) for p in a['parts'])
 return dict(errors=errors,parts=len(a['parts']),pins=pcount,nc=nc,nets=sorted({u for ps in net.values() for u in ps.values() if u}),segments=len(lines),texts=len(a['texts']),rects=len(a['rectangles']),flags=len(a['symbols']),drc=a['drc'],saved=a['saved'],closed=a['closed'],page=a['doc']['uuid'])
if __name__=='__main__':
 def load(p):return json.loads(Path(p).read_text('utf-8-sig'))
 r=verify(load(sys.argv[1]),load(sys.argv[2])['value'],275,550)
 print(json.dumps(r,ensure_ascii=False,indent=2));sys.exit(bool(r['errors']))
