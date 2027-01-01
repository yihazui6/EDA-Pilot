"""Geometry in EDA raw units, absolute y-up. Every wire is one named physical tree."""
import math,re,unicodedata
import gpio_labels as io_labels
from functools import lru_cache
from collections import defaultdict,Counter
from itertools import pairwise

D={'left':(-1,0),'right':(1,0),'top':(0,1),'bottom':(0,-1)}
REV={v:k for k,v in D.items()}
def req(v,msg):
    if not v: raise ValueError(msg)
def up(x):return 5*math.ceil(x/5)
def snap(x):return 5*round(x/5)
def rot(x,y,a):
    req(a in (0,90,180,270),'rotation')
    return ((x,y),(-y,x),(-x,-y),(y,-x))[a//90]
def typ(ref):return re.match('[A-Za-z]+',ref).group().upper()
def shift(box,x,y):return [box[0]+x,box[1]+y,box[2]+x,box[3]+y]
def rect(p,q):return [min(p[0],q[0]),min(p[1],q[1]),max(p[0],q[0]),max(p[1],q[1])]
def pad(b,k):return [b[0]-k,b[1]-k,b[2]+k,b[3]+k]
def union(box):
    l,b,r,t=zip(*box)
    return [min(l),min(b),max(r),max(t)]
def hit(a,b,k=0):
    return a[0]<b[2]+k and b[0]<a[2]+k and a[1]<b[3]+k and b[1]<a[3]+k
def tw(s,h=9):
    def glyph(c):
        if unicodedata.east_asian_width(c) in 'WF':return 1.04
        if c in 'ilI1. ,|/':return .4
        if c in 'MW@%Ω':return .91
        if c.isupper():return .76
        return .625
    return math.ceil(sum(map(glyph,str(s)))*h)+2
def text_box(text,x,y,align,size):
    w=tw(text,size)
    l=x-{2:0,5:w/2,8:w}[align]
    return [l,y-size/2,l+w,y+size/2]
def cap_box(p):
    x,y,k=p['cap']
    a={'start':2,'end':8,'middle':5}[k]
    return union([text_box(p['r'],x,y+6,a,10),text_box(p['v'],x,y-6,a,9.5)])
def mark_box(w):
    if w['text']:return text_box(w['n'],*w['text'])
    x,y,t=w['flag']
    if t=='ground':return [x-12,y-16,x+12,y]
    return union([[x-8,y,x+8,y+12],text_box(w['n'],x,y+17,5,10)])
def shape(ref,c,x,y,a):
    g=c['geom'];b=g['bodyBBox']
    def xy(u,v):
        i,j=rot(u,v,a);return [i+x,j+y]
    box=rect(xy(b['minX'],b['minY']),xy(b['maxX'],b['maxY']))
    pins={};info={}
    for item in g['pins']:
        n=str(item['pinNumber'])
        dx,dy=xy(item['x'],item['y'])
        req(dx%5==dy%5==0,f'{ref}.{n} 端点偏离 5 单位栅格，需复核实际符号')
        pins[n]=[int(dx),int(dy),c['pins'][n]]
        side=item['side'].replace('up','top').replace('down','bottom')
        info[n]=[str(item.get('pinName',n)),REV[rot(*D[side],a)]]
    req(len(pins)==len(g['pins']) and pins.keys()==c['pins'].keys(),f'{ref} 脚号或单元不一致')
    return box,pins,info

def component(ref,c,x,y,a,cap):
    box,pins,info=shape(ref,c,x,y,a)
    v=c['value'];fit=c.get('fit','装配')
    suffix={'DNP':'  DNP','条件装配':'  *'}.get(fit,'')
    if suffix and not v.endswith(suffix):v+=suffix
    p=dict(r=ref,c=c['lcsc'],d=c.get('device',''),s=c.get('symbol',''),f=c.get('footprint',''),
           lib=c.get('library',''),model=c.get('model',''),x=x,y=y,a=a,v=v,val=c['value'],
           bom=c.get('bom',True),pcb=c.get('pcb',True),fit=fit,box=box,pins=pins,pinInfo=info)
    pts=[(u,v) for u,v,n in pins.values()]
    p['hull']=union([box]+[[u-1,v-1,u+1,v+1] for u,v in pts])
    if cap is None:cap=(x,up(p['hull'][3])+17,'middle')
    p['cap']=list(cap)
    p.update({k:c[k] for k in ('manufacturerPart','libraryName','libraryValue','metadataSource') if k in c})
    return p

def move(t,dx,dy):
    for p in t.parts:
        p['x']+=dx;p['y']+=dy
        p['cap'][0]+=dx;p['cap'][1]+=dy
        for tag in ('box','hull'):p[tag]=shift(p[tag],dx,dy)
        for k,v in p['pins'].items():v[0]+=dx;v[1]+=dy
    for w in t.wires:
        w['path']=[shift(s,dx,dy) for s in w['path']]
        z=w['flag'] or w['text'];z[0]+=dx;z[1]+=dy
    for z in t.notes:z['x']+=dx;z['y']+=dy

def segs(*points):
    arr=[]
    for u,v in pairwise(points):
        if tuple(u[:2])!=tuple(v[:2]):
            req(u[0]==v[0] or u[1]==v[1],f'斜线 {u} {v}')
            arr.append([*u[:2],*v[:2]])
    return arr

def pin(p,net):
    return next(tuple(t[:2]) for t in p['pins'].values() if t[2]==net)
@lru_cache(maxsize=32)
def flag_tracks(offset, facing):
    # Outward distance, lateral shift and final outward segment, on a 5-unit grid.
    options=[(l,0,0) for l in range(0,205,5)]
    options.extend((a,b,c) for a in range(0,115,5)
                   for b in range(-90,95,5) if b
                   for c in range(0,105,10))
    def cost(q):
        a,b,c=q
        return a+abs(b)+c+(25 if b else 0)+6*max(0,offset+b*facing)
    return sorted(options,key=cost)

class Tile:
    def __init__(self,ctx,role):
        self.pending=[];self.ctx=ctx;self.role=role;self.parts=[];self.wires=[];self.notes=[]
    def put(self,r,x,y,a=0,cap=None):
        p=component(r,self.ctx.c[r],x,y,a,cap);self.parts.append(p)
        return p
    def passive(self,r,x,y,net,side='top',cap=None):
        g=self.ctx.c[r]
        q=next(i for i in g['geom']['pins'] if g['pins'][str(i['pinNumber'])]==net)
        a=next(i for i in range(0,360,90) if rot(*D[q['side']],i)==D[side])
        if cap==None and side in ('top','bottom'):cap=[x+(25 if typ(r)=='LED' else 16),y,'start']
        return self.put(r,x,y,a,cap)
    def wire(self,n,path,pt,kind,size=8.6):
        req(n and path,'空网或空线')
        x,y=pt[:2];f=t=None
        if kind in ('power','ground'):f=[x,y,kind]
        else:
            dx,dy,align={'left':(-3,0,8),'right':(3,0,2),'top':(0,8,5),'bottom':(0,-8,5),'mid':(0,0,5)}[kind]
            t=[x+dx,y+dy,align,size]
        data=dict(n=n,path=path,flag=f,text=t)
        self.wires.append(data)
        return data
    def end(self,n,pt,path,side):
        kind='ground' if n in self.ctx.gnd and side=='bottom' else 'power' if n in self.ctx.power-self.ctx.gnd and side=='top' else side
        w=self.wire(n,path,pt,kind)
        if n in self.ctx.power and not w['flag']:
            self.pending.append((w,pt[:2],side))
        return w
    def gpio_arm(self,p,j):
        gpio=io_labels.gpio_name(p,j,self.ctx.power)
        if not gpio:return False
        x,y,n=p['pins'][j]
        sign=D[p['pinInfo'][j][1]][0]
        inner=io_labels.inner_length(gpio)
        size=io_labels.LABEL_HEIGHT
        outer=max(30,up(tw(n,size)+10))
        tip=x+sign*(inner+20+outer)
        self.wires.append(dict(n=n,gpio=gpio,path=[[x,y,tip,y]],flag=None,
                               text=[tip-sign*outer/2,y+5,5,size]))
        return True
    def arms(self,p,ignore=()):
        # Bundle adjacent supply pins on one side and give the label a single anchor.
        group=defaultdict(list)
        for j,(x,y,n) in p['pins'].items():
            if not n or n in ignore:continue
            side=p['pinInfo'][j][1]
            if self.gpio_arm(p,j):continue
            group[(side,n,x if side in ('left','right') else y)].append((x,y))
        for (side,n,_),points in group.items():
            dx,dy=D[side];chains=[]
            for q in sorted(points):
                if chains and sum(abs(i-j) for i,j in zip(chains[-1][-1],q))<=10:chains[-1].append(q)
                else:chains.append([q])
            for pts in chains:
                tips=[(x+dx*15,y+dy*15) for x,y in pts]
                path=[[*pt,*end] for pt,end in zip(pts,tips)]+segs(*tips)
                self.end(n,tips[0],path,side)
    def bounds(self):
        bb=[b for p in self.parts for b in (pad(p['hull'],4),cap_box(p))]
        for w in self.wires:
            bb.append(mark_box(w));bb.extend(rect(s[:2],s[2:]) for s in w['path'])
        for note in self.notes:bb.append(text_box(note['text'],note['x'],note['y'],5,10))
        return union(bb)
    def place_flags(self):
        # Reserve signal labels and all stubs before extending dense supply pins.
        if not self.pending:return
        for w,_,_ in self.pending:w['text']=None
        def order(row):
            w,(_,y),side=row
            return (side, y if w['n'] in self.ctx.gnd else -y)
        for w,(x,y),side in sorted(self.pending,key=order):
            kind='ground' if w['n'] in self.ctx.gnd else 'power'
            dx,dy=D[side]
            keep=[b for p in self.parts for b in (pad(p['hull'],5),cap_box(p))]
            keep.extend(text_box(t['text'],t['x'],t['y'],5,10) for t in self.notes)
            for other in self.wires:
                if other is w:continue
                if other['flag'] or other['text']:keep.append(mark_box(other))
                keep.extend(rect(s[:2],s[2:]) for s in other['path'])
            def clear(box):return not any(hit(box,b,1) for b in keep)
            # Leave escape space for the neighbouring pin facing the flag.
            direction=1 if kind=='power' else -1
            near=[direction*(py-y) for other,(px,py),s in self.pending
                  if s==side and px==x and 0<direction*(py-y)<=25 and not other['flag']]
            offset=(25 if kind=='power' else 20)-min(near) if near and dx else 0
            for a,b,c in flag_tracks(offset,dx*direction):
                elbow=(x+a*dx,y+a*dy)
                turn=(elbow[0]+b*dy,elbow[1]+b*dx)
                tip=(turn[0]+c*dx,turn[1]+c*dy)
                flag=[*tip,kind]
                box=mark_box(dict(w,flag=flag))
                if not clear(box):continue
                path=segs((x,y),elbow,turn,tip)
                if not all(clear(rect(s[:2],s[2:])) for s in path):continue
                if any(hit(box,rect(s[:2],s[2:])) for s in path+w['path']):continue
                w['flag']=flag
                # A flag may initially follow an existing bus between adjacent pins.
                seen={tuple(sorted((tuple(s[:2]),tuple(s[2:])))) for s in w['path']}
                w['path'].extend(s for s in path if tuple(sorted((tuple(s[:2]),tuple(s[2:])))) not in seen)
                break
            req(w['flag'],f"{w['n']} 在 {(x,y)} 无标识空间，请调整布局")
        self.pending.clear()
    def finish(self):
        self.place_flags()
        l,b,r,t=self.bounds();x=up(-l);y=up(-b)
        move(self,x,y);self.w=up(r)+x;self.h=up(t)+y
        return self

class Groups:
    def __init__(self,d,module):
        self.c=d['components'];self.power=set(d['power']);self.gnd=set(d.get('ground',['GND']))
        self.indices={r:i for i,r in enumerate(module['refs'])}
        self.pool=list(module['refs'])
        self.nets={r:set(c['pins'].values())-{None} for r,c in self.c.items()}
        self.inuse=Counter(n for r in self.pool for n in self.nets[r])
        self.external=set(n for r in self.c if r not in self.pool for n in self.nets[r])
        self.tiles=[]
    def find(self,k,n=None,other=None,skip=()):
        for r in self.pool:
            if r in skip or typ(r) not in k.split():continue
            nets=self.nets[r]
            if n is not None and n not in nets:continue
            if other is not None and not ((nets-{n})&other):continue
            if len(nets)==len(self.c[r]['pins'])==2:return r
    def add(self,t):
        for p in t.parts:self.pool.remove(p['r'])
        self.tiles.append(t.finish())
    def other(self,r,n):return next(iter(self.nets[r]-{n}))
    def bank(self,refs,hi,lo):
        t=Tile(self,'rail' if len(refs)>1 else 'bias')
        x=0;ends=[[],[]]
        for r in refs:
            p=t.passive(r,x,0,hi)
            ends[0].append(pin(p,hi));ends[1].append(pin(p,lo))
            x+=max(75,up(cap_box(p)[2]-x+21))
        for n,points,k,side in ((hi,ends[0],1,'top'),(lo,ends[1],-1,'bottom')):
            y=k*max(35,max(abs(a[1]) for a in points)+15)
            tips=[(u,y) for u,v in points]
            t.end(n,tips[0],[[*u,*v] for u,v in zip(points,tips)]+segs(*tips),side)
        self.add(t)
    def keys(self):
        for r in list(self.pool):
            if typ(r) not in ('SW','KEY','K','S') or len(self.nets[r])!=2 or not self.nets[r]&self.gnd:continue
            lo=next(iter(self.nets[r]&self.gnd));n=self.other(r,lo)
            upref=self.find('R',n,self.power-self.gnd);cf=self.find('C',n,self.gnd)
            if not upref or (cf and self.other(cf,n)!=lo):continue
            g=self.c[r]['geom']['pins'];pp=[k for k in g if self.c[r]['pins'][k['pinNumber']]]
            if len(pp)!=2:continue
            sig=next(k for k in pp if self.c[r]['pins'][k['pinNumber']]==n)
            if sig['side'] not in ['left','bottom']:continue
            t=Tile(self,'key');p=t.put(r,80,-sig['y'])
            a=pin(p,n);b=pin(p,lo)
            hi=self.other(upref,n);u=t.passive(upref,0,40,hi)
            if hit(cap_box(p),cap_box(u),1):
                u['cap']=[-16,40,'end']
            path=segs(pin(u,n),(0,0),a)+segs((0,0),(-15,0))
            if cf:
                v=t.passive(cf,0,-45,n)
                # Stagger the branch to eliminate a four-way junction.
                path=segs(pin(u,n),(0,5),(-15,5))+segs((0,5),(0,0),a)+segs((0,0),pin(v,n))
                t.end(lo,(0,-80),segs(pin(v,lo),(0,-80)),'bottom')
            t.end(n,(-15,5 if cf else 0),path,'left')
            t.end(hi,(0,75),segs(pin(u,hi),(0,75)),'top')
            z=(b[0]+(25 if sig['side']=='left' else 0),b[1])
            t.end(lo,(z[0],z[1]-15),segs(b,z,(z[0],z[1]-15)),'bottom')
            note=self.c[r].get('caption') or {'KEY_PREV':'上一项','KEY_NEXT':'下一项','KEY_OK':'确认'}.get(n)
            if note:t.notes.append(dict(x=80,y=-61,text=note))
            self.add(t)
    def crystal(self):
        for r in list(self.pool):
            if typ(r) not in ('Y','X','XTAL'):continue
            t=Tile(self,'clock');p=t.put(r,0,0)
            branches=[(j,n) for j,(x,y,n) in p['pins'].items() if n and n not in self.power]
            if len(branches)!=2 or set(p['pinInfo'][j][1] for j,n in branches)!={'left','right'}:continue
            t.arms(p,{n for _,n in branches})
            grounds=[];used=set()
            for j,n in branches:
                c=self.find('C',n,self.gnd)
                if not c or c in used:break
                used.add(c)
                lo=self.other(c,n)
                x,y,_=p['pins'][j];s=1 if x>0 else -1
                xx=x+60*s
                cap=t.passive(c,xx,-55,n,cap=[xx+s*16,-55,'start' if s>0 else 'end'])
                path=segs((x,y),(xx,y),pin(cap,n))
                series=self.find('L R',n)
                if series and not self.nets[series]&self.power and self.inuse[n]==3:
                    far=self.other(series,n)
                    pp=t.passive(series,xx+s*65,y,n,'left' if s>0 else 'right')
                    path+=segs((xx,y),pin(pp,n))
                    t.arms(pp,[n])
                t.wire(n,path,(xx,y+9),'mid')
                grounds.append((lo,pin(cap,lo)))
            else:
                (g1,a),(g2,b)=grounds
                if g1!=g2:continue
                t.end(g1,(0,-90),segs(a,(a[0],-90),(0,-90),(b[0],-90),b),'bottom')
                self.add(t)
    def transistors(self):
        for r in list(self.pool):
            if typ(r) not in ('Q','VT'):continue
            t=Tile(self,'driver');p=t.put(r,0,0,0,[32,0,'start'])
            if sorted(v[1] for v in p['pinInfo'].values())!=['bottom','left','top']:continue
            j=next(k for k,v in p['pinInfo'].items() if v[1]=='left')
            x,y,n=p['pins'][j]
            if not n:continue
            shunt=self.find('R',n,self.gnd);series=self.find('R',n,skip=[shunt])
            t.arms(p,[n])
            if not shunt and not series:continue
            z=(x-65,y);path=segs((x,y),z)
            if series:
                q=t.passive(series,x-125,y,n,'right')
                path+=segs(z,pin(q,n));t.arms(q,[n])
            if shunt:
                lo=self.other(shunt,n)
                q=t.passive(shunt,z[0],y-45,n,cap=[z[0]-15,y-45,'end'])
                path+=segs(z,pin(q,n))
                t.end(lo,(z[0],y-80),segs(pin(q,lo),(z[0],y-80)),'bottom')
            t.wire(n,path,(x-34,y+9),'mid',8.5)
            self.add(t)
    def bias(self):
        for n in sorted(self.inuse):
            if n in self.power:continue
            a=self.find('R',n,self.power-self.gnd)
            b=self.find('R',n,self.gnd) or self.find('C',n,self.gnd)
            if not a or not b:continue
            t=Tile(self,'divider' if typ(b)=='R' else 'RC')
            hi=self.other(a,n);lo=self.other(b,n)
            u=t.passive(a,0,40,hi);d=t.passive(b,0,-40,n)
            p=segs(pin(u,n),(0,0),pin(d,n))
            t.end(hi,(0,75),segs(pin(u,hi),(0,75)),'top')
            t.end(lo,(0,-75),segs(pin(d,lo),(0,-75)),'bottom')
            cf=self.find('C',n,{lo},[b])
            if cf:
                f=t.passive(cf,80,-40,n)
                p+=segs((0,0),(80,0),pin(f,n))
                t.end(lo,(80,-75),segs(pin(f,lo),(80,-75)),'bottom')
                t.wire(n,p,(40,9),'mid')
            else:
                t.end(n,(-20,0),p+segs((0,0),(-20,0)),'left')
            self.add(t)
        for r in list(self.pool):
            if r not in self.pool or typ(r) not in ('LED','D','RT','NTC') or len(self.nets[r])!=2:continue
            for n in sorted(self.nets[r]-self.power):
                if self.inuse[n]!=2 or n in self.external:continue
                a=self.find('R',n)
                if not a:continue
                t=Tile(self,'series');hi=self.other(a,n);lo=self.other(r,n)
                u=t.passive(a,0,45,hi);v=t.passive(r,0,-45,n)
                t.end(hi,(0,80),segs(pin(u,hi),(0,80)),'top')
                t.end(lo,(0,-80),segs(pin(v,lo),(0,-80)),'bottom')
                t.wire(n,segs(pin(u,n),pin(v,n)),(-3,0),'left')
                self.add(t);break
    def chips(self):
        for r in list(self.pool):
            if r not in self.pool or (typ(r) in ('R','C','L','D','LED','RT','FB') and len(self.nets[r])==2):continue
            t=Tile(self,'core' if len(self.nets[r])>=5 else 'device')
            c=self.c[r];g=c['geom']['pins']
            # Turn fully vertical banks into horizontal pin fields.
            turn=90 if len(g)>2 and all(q['side'] in ['top','bottom'] for q in g) else 0
            p=t.put(r,0,0,turn)
            if any(side=='top' for name,side in p['pinInfo'].values()):
                p['cap'][1]+=45
            occupied=defaultdict(list);joined=set();used=[]
            # A single coil between two same-side switch pins is one local loop.
            for coil in self.pool:
                ns=self.nets[coil]
                if typ(coil)!='L' or len(ns)!=2 or ns&self.power or not ns<=self.nets[r]:continue
                taps=sorted(((y,x,n,p['pinInfo'][j][1]) for j,(x,y,n) in p['pins'].items() if n in ns),reverse=True)
                if len(taps)!=2 or taps[0][3]!=taps[1][3] or taps[0][3] not in ('left','right'):continue
                side=taps[0][3];s=-1 if side=='left' else 1
                cy=snap((taps[0][0]+taps[1][0])/2);xx=taps[0][1]
                gap=up(max([tw(q[2],8.6)+30 for jj,q in p['pins'].items() if q[2] and p['pinInfo'][jj][1]==side]+[55]))
                mid=xx+s*gap;end=mid+s*85
                v=t.passive(coil,end,cy,taps[0][2],cap=[end+s*17,cy,'end' if s<0 else 'start'])
                for (y,x,n,_),direction in zip(taps,(1,-1)):
                    level=cy+direction*(45+abs(y-cy))
                    t.wire(n,segs((x,y),(mid,y),(mid,level),(end,level),pin(v,n)),((mid+end)//2,level+direction*9),'mid')
                    joined.add(n);occupied[side].append(y)
                used.append(coil);break
            for j,(x,y,n) in p['pins'].items():
                side=p['pinInfo'][j][1]
                if n is None or n in joined or n in self.power or n in self.external or self.inuse[n]!=2:continue
                if io_labels.gpio_name(p,j,self.power):continue
                if side not in ('left','right') or sum(q[2]==n for q in p['pins'].values())!=1:continue
                k=self.find('L R C FB',n,skip=used)
                if not k or any(abs(v-y)<45 for v in occupied[side]):continue
                if any(q[2] and q[2]!=n and abs(q[1]-y)<10 and p['pinInfo'][jj][1]==side for jj,q in p['pins'].items()):continue
                s=-1 if side=='left' else 1
                gate=up(max([tw(q[2],8.6)+25 for jj,q in p['pins'].items() if q[2] and p['pinInfo'][jj][1]==side]+[65]))
                gate+=up(tw(n,8.6)/2)
                xx=x+s*(gate+55)
                v=t.passive(k,xx,y,n,'right' if s<0 else 'left')
                t.arms(v,[n]);t.wire(n,segs((x,y),pin(v,n)),(x+s*(gate+2),y-9),'mid')
                joined.add(n);used.append(k);occupied[side].append(y)
            t.arms(p,joined)
            self.add(t)
    def banks(self):
        groups=defaultdict(list)
        for r in list(self.pool):
            if typ(r) not in ('R','C') or len(self.nets[r])!=2:continue
            n=self.nets[r]
            if not n&self.power:continue
            order=sorted(n,key=lambda a:(2 if a in self.gnd else 0 if a in self.power else 1,a))
            hi,lo=order
            groups[(hi,lo,typ(r))].append(r)
        for (hi,lo,_) ,refs in groups.items():
            while refs:
                k=min(4,len(refs))
                if len(refs) in (5,6):k=3
                self.bank(refs[:k],hi,lo)
                refs=refs[k:]
        for r in list(self.pool):
            t=Tile(self,'link');p=t.put(r,0,0);t.arms(p);self.add(t)
    def build(self):
        from grouping import compose
        self.keys();self.crystal()
        compose(self)
        self.transistors();self.bias();self.chips();self.banks()
        return self.tiles
