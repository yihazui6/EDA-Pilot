"""Join a pair of facing signal stubs only when the new wire and its label fit."""
from geometry import *
from itertools import combinations
def legal_tip(w,pins):
    ends=Counter(tuple(z) for a in w['path'] for z in [a[:2],a[2:]])
    for a in w['path']:
        for u,v in ((a[:2],a[2:]),(a[2:],a[:2])):
            if ends[tuple(u)]==1 and tuple(u) not in pins:
                yield tuple(u),tuple(v)

def blockage(plan,frame):
    keep=[]
    for p in plan['parts']:
        if p['frame']!=frame:continue
        keep.extend([pad(p['hull'],4),pad(cap_box(p),2)])
    for t in plan['notes']:
        if t['frame']==frame:keep.append(pad(text_box(t['text'],t['x'],t['y'],5,10),2))
    return keep

def join(plan):
    wires=plan['wires'];pins={tuple(v[:2]):p['r'] for p in plan['parts'] for v in p['pins'].values()}
    def owners(w):
        return {pins[tuple(z)] for s in w['path'] for z in (s[:2],s[2:]) if tuple(z) in pins}
    for f in plan['frames']:
        group=[w for w in wires if w['frame']==f['id']]
        keep=blockage(plan,f['id']);candidates=[]
        for a,b in combinations(group,2):
            if a.get('gpio') or b.get('gpio') or 'manual' in (a['role'],b['role']):continue
            if a['n']!=b['n'] or a['flag'] or b['flag'] or owners(a)&owners(b):continue
            for (u,x) in legal_tip(a,pins):
                for v,y in legal_tip(b,pins):
                    dist=abs(u[0]-v[0])+abs(u[1]-v[1])
                    if 15<=dist<=(125 if a['n'] in plan['power'] else 390):
                        candidates.append((dist,a,b,u,x,v,y))
        def tryjoin(dist,a,b,u,x,v,y):
            ax,ay=u;bx,by=v
            marks=[pad(mark_box(w),2) for w in group if w!=a and w!=b]
            solids=keep+marks
            old=[(s,rect(s[:2],s[2:])) for w in group for s in w['path']]
            options=[(u,(ax,by),v),(u,(bx,ay),v)]
            for t in [.5,.25,.75,.1,.9]:
                mx=snap(ax+(bx-ax)*t);my=snap(ay+(by-ay)*t)
                options.extend([(u,(ax,my),(bx,my),v),(u,(mx,ay),(mx,by),v)])
            if a['n'] not in plan['power']:
                for k in (10,25,40,55,75):
                    for mx in (min(ax,bx)-k,max(ax,bx)+k):
                        options.append((u,(mx,ay),(mx,by),v))
                    for my in (min(ay,by)-k,max(ay,by)+k):
                        options.append((u,(ax,my),(bx,my),v))
            for pts in options:
                path=segs(*pts)
                if not path or (a['n'] in plan['power'] and len(path)>1):continue
                if any((z[0]-s[0])*(z[0]-p[0])+(z[1]-s[1])*(z[1]-p[1])>0
                       for z,s,p in [(u,x,path[0][2:]),(v,y,path[-1][:2])]):continue
                if any((s[0]==s[2])==(l[0]==l[2]) for s,l in pairwise(path)):continue
                boxes=[rect(q[:2],q[2:]) for q in path]
                if any(z[0]<f['x']+8 or z[2]>f['x']+f['w']-8 or z[1]<f['y']-f['h']+8 or z[3]>f['y']-44 for z in boxes):continue
                if any(hit(z,k,2) for z in boxes for k in solids):continue
                if any(hit(z,bx0,2) and not ({tuple(s[:2]),tuple(s[2:])}&{tuple(q[:2]),tuple(q[2:])}&{u,v})
                       for z,q in zip(boxes,path) for s,bx0 in old):continue
                for l,bt,r,t in sorted(boxes,key=lambda b:b[0]-b[2]+b[1]-b[3]):
                    sz=8.6;wid=tw(a['n'],sz)
                    for frac in [.5,.3,.7]:
                        xx=round(l+(r-l)*frac);yy=round(bt+(t-bt)*frac)
                        for text in ([[xx,yy+8,5,sz],[xx,yy-8,5,sz]] if l!=r else [[xx+4,yy,2,sz],[xx-4,yy,8,sz]]):
                            box=text_box(a['n'],*text)
                            if box[0]<f['x']+8 or box[2]>f['x']+f['w']-8 or box[1]<f['y']-f['h']+7 or box[3]>f['y']-43:continue
                            if any(hit(box,k,1) for k in solids+boxes+[z for s,z in old]):continue
                            return dict(n=a['n'],path=a['path']+path+b['path'],flag=None,text=text,frame=f['id'],role='interconnect')
        for args in sorted(candidates,key=lambda q:q[0]):
            a,b=args[1:3]
            if a not in group or b not in group:continue
            combined=tryjoin(*args)
            if combined:
                wires.remove(a);wires.remove(b);group.remove(a);group.remove(b)
                wires.append(combined);group.append(combined)
    return plan
