"""Plan one shared I2C bus on a fixed-frame host, before creating any project."""
import json,re
from itertools import permutations
from pathlib import Path

def require(ok,msg):
    if not ok:raise ValueError(msg)

def gpio(p,row,policy):
    pins={a['pinNumber']:a for a in row['geom']['pins']}
    allowed=set(policy['availableGPIO'])-set(policy.get('reservedGPIO',[]))
    choices=[]
    for n,pt in p['pinXY'].items():
        a=pins[n];match=re.fullmatch('IO([0-9]+)',a['pinName'])
        if not match or not p['nc'][n] or p['pins'][n] or int(match[1]) not in allowed:continue
        if a['side'] not in ('left','right'):continue
        choices.append(dict(pin=n,gpio=int(match[1]),xy=pt,side=a['side']))
    pairs=[(a,b) for a,b in permutations(choices,2) if a['side']==b['side'] and a['xy'][0]==b['xy'][0] and a['xy'][1]>b['xy'][1]]
    require(pairs,'no free routable GPIO pair')
    return min(pairs,key=lambda p:(p[0]['xy'][1]-p[1]['xy'][1],p[0]['gpio']))

def address(value,used):
    a=int(value,16)
    require(8<=a<=119 and a not in used,'reserved or duplicate I2C address '+value)
    used.add(a)

def resolve(spec,base,out):
    from discover import cards,search,retrieve
    from catalog import dump
    policy=spec['busPlan'];cat=spec['catalog']
    require(policy['bus']=='I2C' and policy['khz'] in (100,400),'unsupported bus')
    used=set()
    for a in policy.get('reserved',[]):address(a,used)
    report=dict(search=[],devices={},policy=policy)
    items=list(cards())
    for key,q in spec['requests'].items():
        require(key not in cat,'duplicate feature')
        r=search(q,items,policy);report['search'].append(r)
        if r['selected']:
            card=r['selected'];m=retrieve(card)
            target=out/(key+'.json')
            require(re.fullmatch('[A-Za-z0-9_]+',key),'bad feature id')
            dump(target,m)
            entry=dict(file=str(target.resolve()),provides=m['candidate'].get('provides',[]))
            dev={k:card[k] for k in ['volts','khz','address','source','slug','revision','digest']}
        else:
            require(r['decision']=='missing' and key in spec.get('designs',{}),'review needed '+q)
            entry=spec['designs'][key];dev=entry['interface']
        require(dev['volts']==policy['volts'] and dev['khz']==policy['khz'] and dev['source'],'incompatible device '+q)
        address(dev['address'],used)
        cat[key]=entry;spec['include'].append(key);report['devices'][key]=dev
    host=cat[policy['host']];ref=policy['ref']
    read=lambda f:json.loads((base/f).read_text('utf-8-sig'))
    p=read(host['file'])['parts'][ref];row=read(spec['cache'])['rows'][p['code']]
    require(p['model']==policy['model']==row['model'],'GPIO policy mismatch')
    pair=gpio(p,row,policy)
    patch=host.setdefault('draft',{})
    report['assignment']={}
    for line,choice in zip(('SDA','SCL'),pair):
        n=choice['pin'];x,y=choice['xy'];left=choice['side']=='left'
        patch.setdefault('bind',[]).append([ref,n,line])
        patch.setdefault('wires',[]).append([line,'L' if left else 'R',[ref+'.'+n,[x+(-25 if left else 25),y]]])
        host.setdefault('provides',[]).append(line)
        report['assignment'][line]=choice
    return report

def evaluate(values,policy):
    require(values and all(r>0 for r in values),'missing or invalid pull-up')
    eq=1/sum(1/r for r in values)
    tol=policy['tolerance'];cap=policy['capacitancePF']
    require(0<=tol<1 and 0<cap<=400 and policy['sinkMA']>0 and policy['volts']>0,'unknown bus limits')
    rise=.0008473*eq*(1+tol)*cap
    current=1000*policy['volts']/(eq*(1-tol))
    limit=1000 if policy['khz']==100 else 300
    require(rise<=limit and current<=policy['sinkMA'],'pull-up outside timing/current limits')
    return dict(equivalentOhms=round(eq,2),maxRiseNs=round(rise,2),maxLowMA=round(current,3),riseLimitNs=limit,
        action='retain parallel, no additional pair' if len(values)>1 else 'single pair')

def check_bus(spec,base,data,audit,report):
    policy=report['policy'];rail=policy['rail'];report['lines']={}
    rows=json.loads((base/spec['cache']).read_text('utf-8-sig'))['rows']
    for line in ('SDA','SCL'):
        pulls={};pins=data['ports'][line]['internal']
        require(policy['ref']+'.'+report['assignment'][line]['pin'] in pins,'host mismatch')
        for key,d in report['devices'].items():
            refs=audit['mapping'][key]['refs'].values()
            require(any(r in refs and line in p['pins'].values() and not r.startswith('R') for r,p in data['parts'].items()),'device absent '+line)
            for net in (rail,'GND'):
                require(any(net in data['parts'][r]['pins'].values() for r in refs),'device rail missing')
            if 'externalPullOhms' in d:pulls[key]=d['externalPullOhms'][line]
        for r,p in data['parts'].items():
            nets=set(p['pins'].values())
            if not p['bom'] or line not in nets or not re.fullmatch('R[0-9]+',r):continue
            require(nets=={line,rail},'unsupported bus resistor '+r)
            val=rows[p['code']]['libraryValue']
            m=re.fullmatch(r'([0-9.]+)([kK]?)Ω',val)
            require(m,'unknown pull-up '+r)
            pulls[r]=float(m[1])*(1000 if m[2] else 1)
        report['lines'][line]=dict(pins=pins,pulls=pulls,**evaluate(list(pulls.values()),policy))
    return report
