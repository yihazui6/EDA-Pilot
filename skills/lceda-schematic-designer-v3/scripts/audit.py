"""Topology and clearance checks. Reject faults before creating any native project."""
from geometry import *
from itertools import combinations
from native import _preflight

def exits_own_pin(box,seg,ref,net,pins,directions):
    """Only a normal segment starting on this body's own edge may touch it."""
    x0,y0,x1,y1=box
    a,b,c,d=seg
    if (a==c)==(b==d):return False
    for pt,other in [((a,b),(c,d)),((c,d),(a,b))]:
        tag=pins.get(pt)
        if not tag or tag[:2]!=(net,ref) or not net:continue
        x,y=pt;u,v=other
        if not (x0<=x<=x1 and y0<=y<=y1):continue
        facing=directions.get(pt)
        if ((facing=='bottom' and y==y0 and v<y) or
            (facing=='top' and y==y1 and v>y) or
            (facing=='left' and x==x0 and u<x) or
            (facing=='right' and x==x1 and u>x)):
            return True
    return False

def audit(data,plan):
    _preflight(plan,'V3-Audit')
    trouble=[];issues=[]
    def test(cond,*why):
        if not cond:trouble.append(' '.join(map(str,why)))
    def within(b,f):
        return b[0]>=f['x']+2 and b[2]<=f['x']+f['w']-2 and b[1]>=f['y']-f['h']+2 and b[3]<=f['y']-37
    frames={f['id']:f for f in plan['frames']}
    labels=[];bodies=[];segs0=[]
    for i,f in frames.items():
        test(f['y']-f['h']>=185 and f['x']>=15 and f['x']+f['w']<=plan['width']-15 and f['y']<=plan['height']-15,'外框或图签',f['title'])
        test(tw(f['title'],13)+tw(f['info'],9.5)+76<=f['w'],'标题超宽',f['title'])
        for j,g in frames.items():
            if j<i:test(not hit([f['x'],f['y']-f['h'],f['x']+f['w'],f['y']],[g['x'],g['y']-g['h'],g['x']+g['w'],g['y']],5),'框碰撞',i,j)
    parts=data['components'];gnd=set(data.get('ground',['GND']))
    test(set(plan['power'])==set(data['power']) and set(plan.get('ground',['GND']))==gnd,'电源或地分类变化')
    test(gnd.intersection(w['n'] for w in plan['wires'])<=set(data['power']),'地网络未归入电源')
    test(set(p['r'] for p in plan['parts'])==set(parts),'位号集合变化')
    pins={};directions={};nc=0
    for p in plan['parts']:
        r=p['r']; c=parts[r]
        box,actual,info=shape(r,c,p['x'],p['y'],p['a'])
        test(actual==p['pins'] and all(abs(k-v)<1e-5 for k,v in zip(box,p['box'])) and info==p['pinInfo'],'脚位与引脚网络',r)
        test(all(p[k]==c[t] for k,t in [('d','device'),('c','lcsc'),('s','symbol'),('f','footprint'),('lib','library'),('bom','bom'),('pcb','pcb'),('model','model'),('val','value')]),'身份或装配',r)
        test(p['pcb'] or c.get('nonPcbReason'),'未说明排除 PCB 的理由',r)
        test(p['v']==component(r,c,p['x'],p['y'],p['a'],p['cap'])['v'],'显示值漂移',r)
        labels.append((r,cap_box(p),p['frame']))
        bodies.append((r,p['box'],p['frame']))
        for num,(x,y,n) in p['pins'].items():
            pins[x,y]=(n,r,num)
            directions[x,y]=info[num][1]
            nc+=n is None
            if n is None:bodies.append((r+'.'+num,[x-4,y-4,x+4,y+4],p['frame']))
    nets=Counter(n for n,r,j in pins.values() if n)
    visited=set();points={};arcs=set()
    for j,w in enumerate(plan['wires']):
        n=w['n'];tag=n+'#'+str(j);paths=w['path']
        test(bool(w['flag'])==(n in data['power']),'网络标注类型错误',tag)
        if w['flag']:
            test(n in data['power'] and ((n in gnd)==(w['flag'][2]=='ground')),'电源域不一致',n)
        labels.append((tag,mark_box(w),w['frame']))
        if w.get('gpio'):
            inner,outer=io_labels.split(w)
            sx,sy=inner['short']
            labels.append((tag+' IO',mark_box(inner),w['frame']))
            bodies.append((tag+' 短接符',[sx-6,sy-3,sx+6,sy+3],w['frame']))
        hits=0;graph=defaultdict(set)
        for a,b,c,d in paths:
            s=rect((a,b),(c,d))
            segs0.append((tag,s,w['frame']))
            test(within(s,frames[w['frame']]),'跨框线',n)
            dx=0 if a==c else (5 if c>a else -5)
            dy=0 if b==d else (5 if d>b else -5)
            arr=[(a+i*dx,b+i*dy) for i in range((abs(a-c)+abs(b-d))//5+1)]
            for q in arr:
                if q in pins:
                    hits+=1;visited.add(q)
                    test(pins[q][0]==n and q in [arr[0],arr[-1]],'异网或穿脚',n,pins[q],q)
                if q in points and points[q]!=j:test(False,'跨导线相交',j,points[q],q)
                points[q]=j
            for a1,b1 in pairwise(arr):
                edge=tuple(sorted((a1,b1)))
                test(edge not in arcs,'重复导线',n,edge)
                arcs.add(edge)
                graph[a1].add(b1);graph[b1].add(a1)
        seen=set();todo=[next(iter(graph))]
        while todo:
            here=todo.pop()
            if here not in seen:seen.add(here);todo.extend(graph[here]-seen)
        test(hits and len(seen)==len(graph),'孤立导线',tag)
        test(max(map(len,graph.values()))<=3,'四路交点',tag)
        if w['text']:
            b=mark_box(w)
            test(any(hit(rect(s[:2],s[2:]),b,12) for s in paths),'网名离线过远',tag)
    test(visited=={pt for pt,(n,r,j) in pins.items() if n},'缺失端点或 NC 接入')
    for k,s in enumerate(plan['notes']):
        labels.append(('说明'+str(k),text_box(s['text'],s['x'],s['y'],5,10),s['frame']))
    for group,sz in ((labels,.4),(bodies,.5)):
        for a,b,i in group:test(within(b,frames[i]),'越界',a)
        for (a,b,i),(n,k,j) in combinations(group,2):
            if group is bodies and (a.startswith(n+'.') or n.startswith(a+'.')):continue
            if i==j:test(not hit(b,k,sz),'几何重叠',a,n)
    for a,b,i in labels:
        for n,k,j in bodies:
            if i==j:test(not hit(b,k,.6),'文字碰符号',a,n)
        for n,k,j in segs0:
            if i==j and not (a==n and plan['wires'][int(a.rsplit('#',1)[1])]['flag']):
                test(not hit(b,k,.45),'文字压线',a,n)
    for a,b,i in bodies:
        for n,k,j in segs0:
            if a==n+' 短接符':continue  # Logical corridor is split before native writing.
            if i==j and hit(b,k,.1):
                test(exits_own_pin(b,k,a,n.rsplit('#',1)[0],pins,directions),'线穿器件',a,n)
    for net,x in nets.items():
        if x==1:issues.append('单端网络，请核实用途 '+net)
    local=Counter((w['frame'],w['n']) for w in plan['wires'] if w['n'] not in data['power'])
    for (frame,net),count in sorted(local.items()):
        if count>1:
            issues.append(f"同框信号分为 {count} 段，复核能否实体直连并说明分段原因 {frames[frame]['title']} {net}")
    flags=sum(bool(w['flag']) for w in plan['wires'])
    hist=Counter(p['a'] for p in plan['parts'])
    stats=dict(parts=len(parts),pins=len(pins),nets=len(nets),nc=nc,modules=len(frames),sheet=plan['sheet'],
               rotations=dict(sorted(hist.items())),flags=flags,labels=len(plan['wires'])-flags,
               powerLabels=sum(w['n'] in data['power'] and bool(w['text']) for w in plan['wires']),
               segments=len(segs0),wireGroups=len(plan['wires']),linked=sum(w['role']=='interconnect' for w in plan['wires']),
               railParts=sum(p['role']=='rail' for p in plan['parts']),textBoxes=len(labels),
               length=sum(b[2]-b[0]+b[3]-b[1] for _,b,_ in segs0))
    shorts=sum(bool(w.get('gpio')) for w in plan['wires'])
    if shorts:
        stats.update(shorts=shorts,wireGroups=len(plan['wires'])+shorts,labels=stats['labels']+shorts,
                     segments=stats['segments']+shorts,length=stats['length']-20*shorts)
    return dict(ok=not trouble,errors=list(dict.fromkeys(trouble)),warnings=issues,stats=stats)
