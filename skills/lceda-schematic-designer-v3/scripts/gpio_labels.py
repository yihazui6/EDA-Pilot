"""GPIO fanout keeps a logical function net in the circuit lock.
The straight clearance corridor expands to two real wires and one short symbol.
"""
import re

# Estimated glyph dimensions for clearance / preview only. Native text inherits
# the current EDA defaults. Horizontal short-symbol pins are at x +/- 10.
LABEL_HEIGHT = 8.8

def gpio_name(part, number, power):
    name, side = part['pinInfo'][number]
    net = part['pins'][number][2]
    if (not net or net in power or side not in ('left', 'right')
            or not re.fullmatch(r'(?:U|IC)\d+', part['r'], re.I)
            or not re.fullmatch(r'(?:P[A-Z]\d{1,2}|GPIO_?\d{1,3}|IO\d{1,3})', name)
            or name.casefold() == net.casefold()):
        return None
    return name

def inner_length(name):
    return max(35, 5 * (len(name) + 4))

def split(wire):
    name = wire.get('gpio')
    if not name:
        return [wire]
    (x, y, u, v), = wire['path']
    length = inner_length(name)
    if y != v or abs(u-x) < length+35 or wire.get('flag'):
        raise ValueError(f'{name} 短接符的两侧引线空间不足')
    sign = 1 if u > x else -1
    a = x + sign*length
    b = a + sign*20
    if wire.get('text') != [(b+u)/2,y+5,5,LABEL_HEIGHT]:
        raise ValueError(f'{name} 功能标签位置与短接符外侧引线不符')
    inner = dict(n=name, path=[[x,y,a,y]], flag=None,
                 text=[(x+a)/2,y+5,5,LABEL_HEIGHT], short=[(a+b)//2,y])
    outer = dict(n=wire['n'], path=[[b,y,u,y]], flag=None, text=wire['text'])
    # Match the editor's left-bottom anchor on each GPIO segment. Keep the
    # estimated center separately for graphic clearance and offline review.
    inner['functionalNet'] = wire['n']
    for row in (inner,outer):
        l,_,r,_=row['path'][0]
        row['labelAnchor']=[min(l,r)+5,y,3]
    return [inner,outer]

def expand(wires):
    return [row for w in wires for row in split(w)]

def bindings(plan):
    """Bind each port to a unique physical pin before accepting its net alias."""
    named = {w['n'].casefold() for w in plan['wires']} | {n.casefold() for n in plan['power']}
    terminals = {}
    for p in plan['parts']:
        for k,pt in p['pins'].items():
            terminals.setdefault(tuple(pt),[]).append((p,k))
    result = {}
    for w in plan['wires']:
        name = w.get('gpio')
        if not name:
            continue
        inner, outer = split(w)
        x,y = inner['path'][0][:2]
        n = outer['n']
        pins = terminals.get((x,y,n),[])
        if len(pins)!=1 or gpio_name(*pins[0], plan['power'])!=name:
            raise ValueError(f'{name} 不匹配引脚或功能网络 {n}')
        p,k = pins[0]
        if (p['pinInfo'][k][1]=='right') != (inner['short'][0]>x):
            raise ValueError(f'{name} 短接符引出方向不符')
        if name.casefold() in named:
            raise ValueError(f'{name} 端口名重复或与现有网络冲突，先核查不同主控的命名')
        named.add(name.casefold())
        result[p['r'],k]=(name,n)
    return result

def aliases(plan):
    return dict(bindings(plan).values())
