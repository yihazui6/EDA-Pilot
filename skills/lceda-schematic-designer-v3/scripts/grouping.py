"""Compose compact, prevalidated tile patterns from real pin geometry and nets.
An unknown topology falls through to the ordinary symbol/rail placement.
The same complete-sheet checks also run after the tiles have been packed.
"""
from copy import deepcopy
from types import SimpleNamespace
from geometry import (Tile, move, pin, shape, segs, tw, up, typ)


class NotApplicable(Exception):
    """A shape or topology is not one of the supported variants."""


def expect(ok):
    if not ok:
        raise NotApplicable()


def one(seq):
    values = list(seq)
    expect(len(values) == 1)
    return values[0]


def by_name(part, *names):
    ids = (i for i, (name, _) in part['pinInfo'].items()
           if name.upper().strip('#~') in names)
    return part['pins'][one(ids)]


def along(part, pt):
    j = one(i for i, p in part['pins'].items() if p == pt)
    return {'left':-1, 'right':1}.get(part['pinInfo'][j][1], 0)


def arm(tile, part, pt):
    s = along(part, pt)
    expect(s)
    x, y, net = pt
    end = (x+s*15, y)
    tile.end(net, end, segs(pt, end), 'left' if s < 0 else 'right')


def ends(tile, part, handled):
    """Draw residual stubs, including duplicate nets on distinct pins."""
    local = [p for p in part['pins'].values() if p[2] and p not in handled]
    involved = {p[2] for p in handled}
    for p in local:
        if p[2] in involved:
            arm(tile, part, p)
    tile.arms(part, involved)


def usable(t):
    """Audit a local copy, avoiding changes to the working pool on fallback."""
    import audit
    ctx = t.ctx
    ids = [p['r'] for p in t.parts]
    if len(ids) != len(set(ids)) or not set(ids) <= set(ctx.pool):
        return False
    try:
        t.place_flags()
    except ValueError:
        return False
    left, bottom, right, top = t.bounds()
    if right-left>2200 or top-bottom>1300:
        return False
    tile = SimpleNamespace(parts=deepcopy(t.parts), wires=deepcopy(t.wires), notes=deepcopy(t.notes))
    move(tile, 100+up(-left), 270+up(-bottom))
    for group in (tile.parts, tile.wires, tile.notes):
        for obj in group:
            obj.update(frame=1, role=t.role)
    frame = dict(id=1,x=30,y=1620,w=2275,h=1410,title='',info='')
    spec = dict(components={r:ctx.c[r] for r in ids},power=sorted(ctx.power),ground=sorted(ctx.gnd))
    plan = dict(**vars(tile),sheet='A2',width=2338,height=1652,frames=[frame],power=spec['power'],ground=spec['ground'])
    return audit.audit(spec,plan)['ok']


def rf(ctx, r):
    """Horizontal feed, series element and its two grounded shunts."""
    signal = one(ctx.nets[r] - ctx.power)
    series = one(k for k in ctx.pool if typ(k) in ('L','FB','R')
                 and signal in ctx.nets[k] and len(ctx.nets[k]) == 2
                 and not ctx.nets[k] & ctx.power)
    source = ctx.other(series, signal)
    left = ctx.find('C', source, ctx.gnd)
    right = ctx.find('C', signal, ctx.gnd)
    expect(left and right and left != right)
    low = ctx.other(left, source)
    expect(ctx.other(right,signal) == low)
    t = Tile(ctx, 'rf_match')
    x1 = -max(105,up(tw(source)+25))
    x2 = max(100,up(tw(signal)+20))
    feed = x2+100
    antenna = t.put(r,feed,50)
    pt = one(p for p in antenna['pins'].values() if p[2] == signal)
    expect(pt[0] == feed and pt[1] > 0)
    t.arms(antenna,[signal])
    inline = t.passive(series,0,0,source,'left')
    a = t.passive(left,x1,-50,source)
    b = t.passive(right,x2,-50,signal)
    t.end(source,(x1-25,0),segs((x1-25,0),(x1,0),pin(inline,source))
          +segs((x1,0),pin(a,source)),'left')
    t.wire(signal,segs(pin(inline,signal),(x2,0),(feed,0),pt)
           +segs((x2,0),pin(b,signal)),(x2,10),'mid')
    t.end(low,(0,-90),segs(pin(a,low),(x1,-90),(0,-90),(x2,-90),pin(b,low)),'bottom')
    return t


def regulator(ctx,r):
    """Keep input/output banks beside a single-input, single-output IC."""
    t = Tile(ctx, 'regulator')
    p = t.put(r,0,0)
    a = by_name(p,'VIN','IN')
    b = by_name(p,'VOUT','OUT')
    expect(along(p,a) == -1 and along(p,b) == 1)
    hi,out = a[2],b[2]
    gnd = one(ctx.nets[r] & ctx.gnd)
    expect(hi in ctx.power and out in ctx.power and len({hi,out,gnd}) == 3)
    expect(set(ctx.nets[r]) == {hi,out,gnd})
    labels = [pt for pt in p['pins'].values() if pt[2] == hi]
    expect(len(labels) <= 2 and all(along(p,pt) == -1 for pt in labels))
    expect(len([pt for pt in p['pins'].values() if pt[2] == out]) == 1)
    ends(t,p,labels+[b])
    ground=[]
    for pt,s in ((a,-1),(b,1)):
        x,y,n = pt
        caps=[q for q in ctx.pool if typ(q)=='C' and ctx.nets[q]=={n,gnd} and len(ctx.c[q]['pins'])==2]
        expect(caps)
        y0=min(a[1],b[1])-60
        xx=x+s*65
        path=segs(pt,(xx,y))
        if s == -1 and len(labels) > 1:
            q=one(k for k in labels if k!=a)
            path+=segs((xx,y),(xx,q[1]),q)
        shared=any(k!=r and typ(k) in ('U','IC') and n in ctx.nets[k] for k in ctx.pool)
        for cap in caps[:1 if shared else 3]:
            x2=xx+s*80
            q=t.passive(cap,x2,y0,n)
            path+=segs((xx,y),(x2,y),pin(q,n))
            xx=x2
            ground.append(pin(q,gnd))
        tip=(xx,y+30)
        t.end(n,tip,path+segs((xx,y),tip),'top')
    g=sorted(ground)
    level=min(y for x,y in g)-20
    rail=sorted([(x,level) for x,y in g]+[(0,level)])
    path=segs(*rail)
    for x,y in g:
        path+=segs((x,y),(x,level))
    t.end(gnd,(0,level),path,'bottom')
    return t


def power_path(ctx,r):
    """Select a supply bypass diode by its actual overlap with the MOS switch."""
    t = Tile(ctx,'power_path')
    q = t.put(r,0,0,0,[30,0,'start'])
    gate = by_name(q,'G','GATE')
    s = by_name(q,'S','SOURCE')
    d = by_name(q,'D','DRAIN')
    vbus,sys,bat = gate[2],s[2],d[2]
    expect(len({vbus,sys,bat})==3 and {vbus,sys,bat} <= ctx.power-ctx.gnd)
    expect(gate[0]<0 and s[1]<0<d[1] and s[0]==d[0]==0)
    diode = one(k for k in ctx.pool if typ(k) in ('D','VD')
                and ctx.nets[k]=={vbus,sys} and len(ctx.c[k]['pins'])==2)
    pull = ctx.find('R',vbus,ctx.gnd)
    expect(pull)
    gnd = ctx.other(pull,vbus)
    bypass = t.passive(diode,-85,-100,vbus,'left')
    bias = t.passive(pull,-235,-50,vbus,cap=[-250,-50,'end'])
    hub = (-170,gate[1])
    t.end(vbus,(-235,55),segs(gate,hub,(-235,gate[1]),(-235,55))
          +segs((-235,gate[1]),pin(bias,vbus))
          +segs(hub,(-170,-100),pin(bypass,vbus)),'top')
    t.end(gnd,(-235,-95),segs(pin(bias,gnd),(-235,-95)),'bottom')
    t.end(sys,(65,-100),segs(pin(bypass,sys),(0,-100),(65,-100))
          +segs(s,(0,-100)),'right')
    line=segs(d,(0,75))
    taps = lambda n:[k for k in ctx.pool if typ(k)=='TP' and len(ctx.c[k]['pins'])==1 and ctx.nets[k]=={n}]
    tp=taps(bat)
    if len(tp)==1:
        pad=t.put(tp[0],155,55)
        line=segs(d,(0,55),(0,75))+segs((0,55),pin(pad,bat))
        g=taps(gnd)
        if len(g)==1:
            pad=t.put(g[0],155,-60)
            a=pin(pad,gnd)
            t.end(gnd,(a[0]-20,a[1]-25),segs(a,(a[0]-20,a[1]),(a[0]-20,a[1]-25)),'bottom')
    t.end(bat,(0,75),line,'top')
    return t


def indicators(ctx,t,p,chosen,upwards):
    """Route two status lines into parallel LED/resistor strings."""
    pts=sorted(chosen,key=lambda k:-k[1])
    s=along(p,pts[0])
    expect(s and all(along(p,q)==s for q in pts))
    x0=pts[0][0]
    y0=pts[0][1]
    positions=[(0,90),(35,15)] if upwards else [(35,0),(0,-75)]
    hi=None
    line=[]
    for (x,y,n),(bend,dy) in zip(pts,positions):
        led=ctx.find('LED D',n)
        expect(led)
        bus=ctx.other(led,n)
        res=ctx.find('R',bus,ctx.power-ctx.gnd)
        expect(res)
        source=ctx.other(res,bus)
        expect(hi is None or hi==source)
        hi=source
        xx=x0+s*(80+bend)
        yy=y0+dy
        lamp=t.passive(led,x0+s*260,yy,n,'left' if s>0 else 'right')
        limit=t.passive(res,x0+s*410,yy,bus,'left' if s>0 else 'right')
        t.wire(n,segs((x,y),(xx,y),(xx,yy),pin(lamp,n)),(x0+s*175,yy-10),'mid')
        t.wire(bus,segs(pin(lamp,bus),pin(limit,bus)),(x0+s*335,yy-10),'mid')
        line.append(pin(limit,source))
    end=x0+s*480
    t.end(hi,(end,line[0][1]+25),segs(line[1],(end,line[1][1]),(end,line[0][1]),line[0])
          +segs((end,line[0][1]),(end,line[0][1]+25)),'top')


def charger(ctx,r):
    """Linear charger with a programming resistor, two rails and optional status LEDs."""
    t=Tile(ctx,'charger')
    p=t.put(r,0,0)
    a=by_name(p,'VCC','VIN','IN')
    b=by_name(p,'BAT','VBAT')
    prog=by_name(p,'PROG','ISET')
    expect(a[2] in ctx.power and b[2] in ctx.power and a[2]!=b[2])
    expect(along(p,a)==-1 and along(p,b)==1 and a[1]*b[1]>0)
    ground=one(ctx.nets[r]&ctx.gnd)
    bottom=a[1]<0
    k=ctx.find('R',prog[2],{ground})
    expect(k and len(ctx.nets[r])>=4)
    handled=[a,b,prog]
    for pt,s in ((a,-1),(b,1)):
        x,y,n=pt
        cap=ctx.find('C',n,{ground})
        expect(cap)
        xx=x+s*110
        rail=y-30 if bottom else y+80
        c=t.passive(cap,xx,rail-55,n,cap=[xx+s*16,rail-55,'end' if s<0 else 'start'])
        route=segs(pt,(x+s*70,y),(x+s*70,rail),(xx,rail),pin(c,n))
        if bottom:
            t.end(n,(xx+s*40,rail),route+segs((xx,rail),(xx+s*40,rail)),'left' if s<0 else 'right')
        else:
            t.end(n,(xx,rail+20),route+segs((xx,rail),(xx,rail+20)),'top')
        t.end(ground,(xx,rail-90),segs(pin(c,ground),(xx,rail-90)),'bottom')
    x,y,n=prog
    s=along(p,prog)
    expect(s)
    resistor=t.passive(k,x+s*160,y,n,'right' if s<0 else 'left')
    t.wire(n,segs(prog,pin(resistor,n)),(x+s*95,y-10),'mid')
    t.end(ground,(x+s*210,y-25),segs(pin(resistor,ground),(x+s*210,y),(x+s*210,y-25)),'bottom')
    status=[p['pins'][j] for j,(name,side) in p['pinInfo'].items()
            if name.strip('#~').upper() in ('CHRG','STDBY','CHG','CHARGE','DONE','PGOOD')
            and p['pins'][j][2]]
    if len(status)==2 and all(ctx.find('LED D',q[2]) for q in status):
        indicators(ctx,t,p,status,bottom)
        handled.extend(status)
    ends(t,p,handled)
    return t


def usb(ctx,r):
    """Pair the connector and bridge array by the two signal nets, not by a part code.
    Additional contacts of a reversible receptacle keep their own visible labels.
    """
    t=Tile(ctx,'usb_path')
    port=t.put(r,0,0)
    def signal(names):
        rows=[port['pins'][j] for j,(name,side) in port['pinInfo'].items()
              if name.upper().rstrip('0123456789') in names and side=='left']
        expect(rows and len({q[2] for q in rows})==1 and rows[0][2])
        return rows
    pos=signal(('DP','D+','USB_DP','USB_D+'))
    neg=signal(('DN','DM','D-','USB_DM','USB_D-'))
    pair={pos[0][2],neg[0][2]}
    expect(len(pair)==2 and not pair&ctx.power)
    a,b=min(((a,b) for a in pos for b in neg if a[1]>b[1]),
            key=lambda q:(q[0][1]-q[1][1],abs(q[0][1]+q[1][1])),default=(None,None))
    expect(a and b)
    center=(a[1]+b[1])//2
    expect(center%5==0)
    protector=one(k for k in ctx.pool if typ(k) in ('U','D','ESD','TVS')
                  and pair<=ctx.nets[k] and len(ctx.c[k]['pins'])<=10
                  and all(list(ctx.c[k]['pins'].values()).count(n)==2 for n in pair))
    edge=min(a[0],b[0])-320
    esd=t.put(protector,edge,center)
    t.arms(esd,pair)
    selected=[a,b]
    for pt,direction in ((a,1),(b,-1)):
        x,y,n=pt
        xx,yy,_=one(q for q in esd['pins'].values() if q[2]==n and q[0]>edge)
        x0,y0,_=one(q for q in esd['pins'].values() if q[2]==n and q[0]<edge)
        expect((yy-center)*direction>0 and (y0-center)*direction>0)
        mid=x-165
        t.wire(n,segs((xx,yy),(mid,yy),(mid,y),pt),((xx+mid)//2,yy+direction*10),'mid')
        resistor=ctx.find('R FB',n)
        expect(resistor and not ctx.nets[resistor]&ctx.power)
        far=ctx.other(resistor,n)
        height=center+direction*60
        part=t.passive(resistor,x0-155,height,n,'right')
        sx=x0-65
        t.wire(n,segs((x0,y0),(sx,y0),(sx,height),pin(part,n)),(sx-45,height-10),'mid')
        t.end(far,(x0-195,height),segs(pin(part,far),(x0-195,height)),'left')
    for j,(name,side) in port['pinInfo'].items():
        if name.upper() not in ('CC1','CC2') or side!='left':continue
        pt=port['pins'][j]
        x,y,n=pt
        if not n:continue
        res=ctx.find('R',n,ctx.gnd)
        if not res:continue
        sign=1 if y>center else -1
        height=center+sign*95
        k=t.passive(res,x-190,height,n,'right')
        ground=ctx.other(res,n)
        t.wire(n,segs(pt,(x-115,y),(x-115,height),pin(k,n)),(x-145,height-10),'mid')
        t.end(ground,(x-235,height-20),segs(pin(k,ground),(x-235,height),(x-235,height-20)),'bottom')
        selected.append(pt)
    ends(t,port,selected)
    return t


def compose(ctx):
    patterns=[(usb,('J','CN','USB')),(rf,('AE','ANT','A')),(power_path,('Q','VT')),
              (charger,('U','IC')),(regulator,('U','IC'))]
    for fn,kinds in patterns:
        for r in list(ctx.pool):
            if r not in ctx.pool or typ(r) not in kinds:
                continue
            try:
                tile=fn(ctx,r)
                if usable(tile):
                    ctx.add(tile)
            except (NotApplicable, ValueError, RuntimeError, StopIteration):
                # No partial commit: ordinary placement will still verify the full design.
                continue
