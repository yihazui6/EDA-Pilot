"""Compile declarative local symbols, orthogonal wires and unused-pin bindings."""
from copy import deepcopy
from catalog import require

def compose(d,style,rows,base=None):
    m=deepcopy(base) if base else dict(schema='epcm-lceda4/0.1',title=d['title'],size=d['size'],ports=d['ports'],parts={},geometry=[],flags={})
    geo=m['geometry']
    w,h=m['size']
    def template(t,test=lambda r:True):
        return deepcopy(next(r for hd,r in style['geometry'] if hd['type']==t and test(r)))
    def add(t,r,**kw):
        uid='local'+str(len(geo))
        r.update(**kw,zIndex=10000+len(geo))
        geo.append([dict(type=t,id=uid),r])
        return uid
    def check(x,y):
        require(0<=x<=w and -h<=y<=0,'outside frame '+m['title'])
    if not base:
        for hd,r in deepcopy(style['geometry']):
            if hd['type']=='RECT':
                if r['dotX2']>100:r['dotX2']+=w-style['size'][0]
                if r['dotY2']==-style['size'][1]:r['dotY2']=-h
                add('RECT',r)
            elif hd['type']=='TEXT' and r['y']==-18:
                v='00' if r['x']<45 else d['title'] if r['x']<100 else d.get('subtitle','')
                if v:add('TEXT',r,value=v,x=w-17 if r['x']>100 else r['x'])
    for label,x,y in d.get('notes',[]):
        check(x,y)
        add('TEXT',template('TEXT',lambda r:r['align']=='RIGHT_MIDDLE'),value=label,x=x,y=y,align='LEFT_MIDDLE')
    for ref,part in d.get('parts',{}).items():
        x,y,rot=part['at'];check(x,y)
        require(ref not in m['parts'] and rot in (0,90,180,270),'bad part '+ref)
        row=rows[part['code']]
        uid=add('COMPONENT',{},x=x,y=y,rotation=rot,isMirror=False)
        p={k:row[k] for k in ('library','device','symbol','footprint','model')}
        p.update(ref=ref,id=uid,code=row['lcsc'],display=part['display'],caption=part['caption'],pins={},nc={},pinXY={})
        check(*part['caption'][:2])
        for pin in row['geom']['pins']:
            n=pin['pinNumber'];net=part['pins'][n]
            require(net is None or isinstance(net,str) and net,'explicit NC required')
            u,v=pin['x'],pin['y']
            for _ in range(rot//90):u,v=-v,u
            check(x+u,y+v)
            p['pinXY'][n]=[x+u,y+v];p['pins'][n]=net or '';p['nc'][n]=net is None
            if net is None:add('ATTR',{},parentId=uid+'-'+pin['pinId'],key='NO_CONNECT',value='yes',x=x+u,y=y+v)
        require(set(p['pins'])==set(part['pins']),'extra pin '+ref)
        m['parts'][ref]=p
    for ref,n,net in d.get('bind',[]):
        p=m['parts'][ref]
        require(p['nc'][n] and not p['pins'][n] and net,'occupied '+ref+'.'+n)
        pin=next(pin for pin in rows[p['code']]['geom']['pins'] if pin['pinNumber']==n)
        marks=[a for a in geo if a[1].get('key')=='NO_CONNECT' and a[1]['parentId']==p['id']+'-'+pin['pinId']]
        require(len(marks)==1,'missing NC')
        geo.remove(marks[0]);p['pins'][n]=net;p['nc'][n]=False
        if net not in m['ports']:m['ports'].append(net)
    def point(pt,net):
        if isinstance(pt,str):
            ref,n=pt.split('.');p=m['parts'][ref]
            require(p['pins'][n]==net,'wire mismatch '+pt)
            return p['pinXY'][n]
        check(*pt)
        return pt
    ends=set()
    groups={}
    for net,mode,path in d['wires']:
        pts=[point(pt,net) for pt in path]
        manual=isinstance(mode,list)
        require(len(pts)>1 and (manual or mode in ('','L','R','Power','Ground')),'wire')
        # A separate named branch can regain its label when the editor reopens it.
        joined={groups[(net,*pt)] for pt in pts if (net,*pt) in groups} if not mode else set()
        require(len(joined)<=1,'ambiguous wire group')
        uid=next(iter(joined)) if joined else add('WIRE',{})
        for pt in pts:groups[(net,*pt)]=uid
        for (x,y),(u,v) in zip(pts,pts[1:]):
            require((x==u)^(y==v),'non-orthogonal '+net)
            ends.update(((net,x,y),(net,u,v)))
            add('LINE',template('LINE'),lineGroup=uid,startX=x,startY=y,endX=u,endY=v)
        if joined:continue
        x,y=pts[-1]
        r=template('ATTR',lambda r:r['key']=='NET' and r.get('valueVisible'))
        tx,ty,align=mode if manual else (x+(-3 if mode=='L' else 3),y,'RIGHT_MIDDLE' if mode=='L' else 'LEFT_MIDDLE')
        if manual:check(tx,ty)
        add('ATTR',r,parentId=uid,value=net,x=tx,y=ty,align=align,valueVisible=manual or mode in ('L','R'),fontSize=8.3)
        if mode in ('Power','Ground'):
            fid=next(k for k,v in style['flags'].items() if v==net)
            r=deepcopy(next(r for hd,r in style['geometry'] if hd['id']==fid))
            dx=x-r['x'];dy=y-r['y']
            flag=add('COMPONENT',r,x=x,y=y);m['flags'][flag]=net
            for hd,a in deepcopy(style['geometry']):
                if a.get('parentId')!=fid:continue
                if a.get('x') is not None:a['x']+=dx;a['y']+=dy
                add('ATTR',a,parentId=flag)
    for ref,p in m['parts'].items():
        for n,net in p['pins'].items():
            if net and (ref in d.get('parts',{}) or [ref,n,net] in d.get('bind',[])):
                require((net,*p['pinXY'][n]) in ends,'unwired '+ref+'.'+n)
    return m
