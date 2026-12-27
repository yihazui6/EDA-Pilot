"""A series page search with aligned functional sections, then obstacle-checked direct links."""
from geometry import *
from copy import deepcopy
from functools import lru_cache
from itertools import combinations
PAPERS={'A3':(1654,1169),'A2':(2338,1652),'A1':(3307,2338),'A0':(4677,3307)}
def pack(tiles,h,order):
    gap=10
    # Free rectangle subdivision. Keep the cluster intact and avoid rotating IC text.
    space=[(0,0,100000,h+gap)];used=[];pos={};edge=0
    for i in order:
        w,k=tiles[i].w+gap,tiles[i].h+gap
        options=[(max(edge,x+w),x,y,x+w,y+k) for x,y,r,t in space if r>=x+w and t>=y+k]
        if not options:return None
        edge,x,y,r,t=min(options)
        pos[i]=(x,y)
        new=[]
        for a,b,c,d in space:
            if x>=c or r<=a or y>=d or t<=b:
                new.append((a,b,c,d));continue
            if x>a:new.append((a,b,x,d))
            if y>b:new.append((a,b,c,y))
            if r<c:new.append((r,b,c,d))
            if t<d:new.append((a,t,c,d))
        new=list(dict.fromkeys(new))
        space=[v for v in new if not any(u!=v and u[0]<=v[0] and u[1]<=v[1] and u[2]>=v[2] and u[3]>=v[3] for u in new)]
    return edge-gap,pos

def sortedorders(tiles):
    keys=[lambda t:-t.w,lambda t:-t.w*t.h,lambda t:-t.h,lambda t:(t.role!='core',-t.h,-t.w),lambda t:(t.role!='core',t.role!='driver',-t.w*t.h)]
    for order in dict.fromkeys(tuple(sorted(range(len(tiles)),key=lambda i:key(tiles[i]))) for key in keys):
        yield order

def choices(data,tiles):
    mods=data['modules']
    @lru_cache(None)
    def best(i,h):
        group=tiles[i];cand=[]
        if max(t.h for t in group)>h-70:return None
        keys=all(t.role=='key' for t in group)
        for order in sortedorders(group):
            result=pack(group,min(h-70,max(t.h for t in group)) if keys else h-70,order)
            if result:
                w,xy=result
                cand.append((w,xy))
        if not cand:return None
        w,xy=min(cand,key=lambda x:x[0])
        name=mods[i]['title'];info=mods[i].get('info','')
        width=up(max(42+tw(name,13)+tw(info,9.5)+52,w+35,205))
        return width,xy
    def band(ids,W,H):
        if sum(max(t.w for t in tiles[i])+35 for i in ids)+20*(len(ids)-1)>W:return None
        minimum=max(max(t.h for t in tiles[i]) for i in ids)+70
        lower=sum(sum(t.w*t.h for t in tiles[i]) for i in ids)//W+65
        for ht in range(up(max(minimum,lower)),H+1,10):
            opts=[];total=20*(len(ids)-1)
            for i in ids:
                v=best(i,ht)
                if not v:break
                total+=v[0]
                if total>W:break
                opts.append(v)
            if len(opts)==len(ids):
                return ht,opts
    n=len(mods); candidates=[]
    natural=tuple(range(n))
    area=lambda i:sum(t.w*t.h for t in tiles[i])
    largest=sorted(natural,key=lambda i:-area(i))
    orders=[natural,tuple(largest),tuple(largest[::2]+largest[1::2][::-1]),tuple(largest[::3]+largest[1::3]+largest[2::3])]
    orders.extend(tuple(largest[k:]+largest[:k]) for k in range(1,min(6,n)))
    for paper,(pw,ph) in PAPERS.items():
        W=(pw-60)//5*5;H=(ph-240)//5*5
        if sum(map(area,natural))>W*H:continue
        table={}
        def page_orders():
            yield from dict.fromkeys(orders)
            # Wider electrically coherent tiles sometimes defeat simple orderings.
            # Before increasing paper size, find a feasible split across all row
            # partitions of a small board. Cached bounds limit the search.
            if candidates or not 4<=n<=10:
                return
            @lru_cache(None)
            def partition(left):
                if not left:
                    return 0,()
                winner=(H+40,())
                for size in range(min(6,len(left))):
                    for others in combinations(left[1:],size):
                        key=(left[0],*others)
                        if key not in table:table[key]=band(key,W,H)
                        row=table[key]
                        if not row:continue
                        ht=row[0]
                        rest=tuple(i for i in left if i not in key)
                        if rest and ht+max(max(t.h for t in tiles[i]) for i in rest)+90>H:
                            continue
                        more,tail=partition(rest)
                        total=ht+more+(20 if rest else 0)
                        if total<winner[0]:winner=(total,key+tail)
                return winner
            ht,exact=partition(natural)
            if ht<=H and len(exact)==n:yield exact
        for order in page_orders():
            dp={0:[(0,0,[])]}
            for j in range(n):
                if j not in dp:continue
                for e in range(j+1,min(n,j+6)+1):
                    ids=order[j:e];key=tuple(sorted(ids))
                    if key not in table:table[key]=band(key,W,H)
                    bandfit=table[key]
                    if not bandfit:continue
                    ht,rows=bandfit
                    spill=W-sum(v[0] for v in rows)-20*(len(ids)-1)
                    for h,cost,seen in dp[j]:
                        yy=h+(20 if h else 0)+ht
                        if yy>H:continue
                        penalty=spill/W*ht+sum(max(0,v[0]/ht-4)*30 for v in rows)
                        dp.setdefault(e,[]).append((yy,cost+penalty,seen+[(key,ht,rows)]))
                if j+1 in dp:dp[j+1]=sorted(dp[j+1],key=lambda q:q[0]+.15*q[1])[:12]
            for occupied,cost,struct in dp.get(n,[]):
                layout={};spare=H-occupied;top=ph//5*5-30
                for ids,ht,row in struct:
                    height=ht+snap(ht*spare/occupied)
                    x=30;room=W-20*(len(ids)-1)
                    for j,(i,(width,where)) in enumerate(zip(ids,row)):
                        w=snap(width*room/sum(v[0] for v in row)) if j<len(ids)-1 else 30+W-x
                        layout[i]=(x,top,w,height,where)
                        x+=w+20
                    top-=height+20
                move_order=sum(abs(i-j) for i,j in enumerate(i for ids,h,rows in struct for i in ids))
                shape_cost=sum(max(0,ht/w-.96)*122+max(0,w/ht-2.8)*48 for x,y,w,ht,where in layout.values())
                candidates.append((occupied+cost*.25+move_order*1.6+shape_cost,paper,layout))
        if candidates:break
    req(candidates,'超过单页容量，请按功能拆分页面并核对所有跨页网络')
    return sorted(candidates,key=lambda v:v[0])

def empty_page(data,paper):
    pw,ph=PAPERS[paper]
    plan=dict(name=data['name'],width=pw,height=ph,sheet=paper,frames=[],parts=[],wires=[],notes=[],
         power=data['power'],ground=data.get('ground',['GND']),footer=['供电与接口   ·   核对允许电压、电流和插接方向','装配提示   ·   DNP 默认不装，* 为条件装配','读图提示   ·   同名网络相连，交叉无点不连接'])
    return plan

def instantiate(data,groups,alt):
    _,paper,layout=alt
    plan=empty_page(data,paper)
    for idx,(i,(x,y,w,h,coords)) in enumerate(sorted(layout.items(),key=lambda it:(-it[1][1],it[1][0])),1):
        m=data['modules'][i]
        plan['frames'].append(dict(id=idx,title=m['title'],info=m.get('info',''),x=x,y=y,w=w,h=h))
        group=groups[i]
        usedW=max(u+group[j].w for j,(u,v) in coords.items())
        usedH=max(v+group[j].h for j,(u,v) in coords.items())
        # Distribute spare space without changing the original electrical grid.
        for j,(u,v) in coords.items():
            t=group[j]
            dx=snap(15+(w-30-usedW)*(u+t.w*.5)/usedW)
            dy=snap(50+(h-65-usedH)*(v+t.h*.5)/usedH)
            # Center a solitary row or column only when its projection has no
            # neighbors. Limit adjustments to one axis per frame, so staggered
            # arrangements retain the separating axis selected by the packer.
            one_row=len(set(b for a,b in coords.values()))==1
            if one_row:dy=snap((h+36-t.h)/2)
            elif all(k==j or b>=v+t.h or b+group[k].h<=v for k,(a,b) in coords.items()):
                dx=snap((w-t.w)/2)-u
            move(t,x+u+dx,y-v-t.h-dy)
            for items,tag in [(t.parts,'parts'),(t.wires,'wires'),(t.notes,'notes')]:
                for e in items:e.update(frame=idx,role=t.role)
                plan[tag]+=items
    return plan
