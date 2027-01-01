"""Bounded local layout search, using only copies of already generated geometry."""
from copy import deepcopy
from types import SimpleNamespace
from collections import defaultdict
import re
import geometry
import audit


def nodes(path):
    out=defaultdict(list)
    for i,s in enumerate(path):
        for side in (0,2):
            out[tuple(s[side:side+2])].append((i,side))
    return out


def closer(plan):
    """Bring a floating single-pin test pad to a short branch on its own signal."""
    for pi,p in enumerate(plan['parts']):
        if len(p['pins'])!=1 or not re.fullmatch(r'TP\d+',p['r'],re.I):
            continue
        px,py,net=next(iter(p['pins'].values()))
        if not net or net in plan['power']:continue
        group=[(i,w) for i,w in enumerate(plan['wires'])
               if w['n']==net and w['frame']==p['frame'] and w.get('text') and not w.get('gpio')]
        if len(group)!=2:continue
        for index,stub in group:
            if (px,py) not in nodes(stub['path']):continue
            if any(q is not p and q['frame']==p['frame'] and
                   any((u,v) in nodes(stub['path']) for u,v,n in q['pins'].values() if n==net)
                   for q in plan['parts']):continue
            other,w=next(pair for pair in group if pair[0]!=index)
            graph=nodes(w['path'])
            for j,(x,y,u,v) in enumerate(w['path']):
                if y!=v or len(graph[(x,y)])!=3 or len(graph[(u,v)])!=1:continue
                if abs(u-w['text'][0])+abs(v-w['text'][1])>12:continue
                if any((xx,yy)==(u,v) for q in plan['parts'] for xx,yy,_ in q['pins'].values()):continue
                for dx in (35,45,60,80,-45,-60):
                    if (x+dx-px)%5 or (y-py)%5:continue
                    for side in (1,-1):
                        cand=deepcopy(plan)
                        pad=cand['parts'][pi]
                        geometry.move(SimpleNamespace(parts=[pad],wires=[],notes=[]),x+dx-px,y-py)
                        target=cand['wires'][other]
                        target['path'][j]=[x,y,x+dx,y]
                        target['text']=[round(x+dx/2),y+side*9,5,w['text'][3]]
                        del cand['wires'][index]
                        yield cand
            for j,(x,y,u,v) in enumerate(w['path']):
                if x!=u or abs(y-v)<15:continue
                for y0 in sorted({min(y,v)+5,max(y,v)-5,5*round((y+v)/10)}):
                    if not min(y,v)<y0<max(y,v):continue
                    for dx in (45,60,80,-45,-60,-80):
                        if (x+dx-px)%5 or (y0-py)%5:continue
                        cand=deepcopy(plan)
                        pad=cand['parts'][pi]
                        geometry.move(SimpleNamespace(parts=[pad],wires=[],notes=[]),x+dx-px,y0-py)
                        target=cand['wires'][other]
                        target['path'][j:j+1]=[[x,y,x,y0],[x,y0,u,v],[x,y0,x+dx,y0]]
                        del cand['wires'][index]
                        yield cand


def align_ground(plan):
    # Only move an isolated ground test pad with its own short flag.
    for p in plan['parts']:
        if not re.fullmatch(r'TP\d+',p['r']) or len(p['pins'])!=1:continue
        x,y,n=next(iter(p['pins'].values()))
        if n not in plan.get('ground',[]):continue
        for wire in plan['wires']:
            if not wire.get('flag') or wire['n']!=n or (x,y) not in nodes(wire['path']):continue
            if len(wire['path'])>2 or wire['frame']!=p['frame']:continue
            for q in plan['parts']:
                if q['frame']!=p['frame'] or q is p or not re.fullmatch(r'TP\d+',q['r']):continue
                if any(net in plan['power'] for _,_,net in q['pins'].values()):continue
                cand=deepcopy(plan)
                obj=cand['parts'][plan['parts'].index(p)]
                flag=cand['wires'][plan['wires'].index(wire)]
                geometry.move(SimpleNamespace(parts=[obj],wires=[flag],notes=[]),q['x']-p['x'],q['y']-85-p['y'])
                return cand
    return None


def improve(data,rows):
    from itertools import islice
    good=[r for r in rows if r[2]['ok']]
    if not good:return
    score,plan,base=min(good,key=lambda r:r[0])
    st=base['stats']
    for candidate in islice(closer(plan),24):
        result=audit.audit(data,candidate)
        stats=result['stats']
        extra=stats['length']-st['length']
        # A short, readable physical connection may replace a redundant label.
        gain=st['labels']-stats['labels']
        if result['ok'] and (extra>100 or gain<=0 or len(result['warnings'])>len(base['warnings'])):
            continue
        value=round(score-2*gain+extra*.012+(stats['segments']-st['segments'])*.1,3)
        yield value,candidate,result
        if result['ok']:
            aligned=align_ground(candidate)
            if aligned:
                checked=audit.audit(data,aligned)
                if checked['ok'] and len(checked['warnings'])<=len(result['warnings']):
                    yield value-.15,aligned,checked


def split_label(spec):
    """Shift a dangling horizontal label stub, never a pin or a fixed anchor."""
    for name,frame in spec['frames'].items():
        for n,wire in enumerate(frame.get('wires',[])):
            if not wire.get('text'):continue
            path=wire['path']
            loc=nodes(path)
            for (x,y),edges in loc.items():
                if len(edges)!=4:continue
                for j,side in edges:
                    end=path[j][2-side:4-side]
                    if end[1]!=y or len(loc[tuple(end)])!=1:continue
                    if abs(end[0]-wire['text'][0])+abs(end[1]-wire['text'][1])>12:continue
                    for i,k in edges:
                        u,v=path[i][2-k:4-k]
                        if u!=x or abs(v-y)<15:continue
                        for dist in (10,15,20,5):
                            if dist>=abs(v-y):continue
                            offset=dist if v>y else -dist
                            result=deepcopy(spec)
                            w=result['frames'][name]['wires'][n]
                            w['path'][j][1]+=offset
                            w['path'][j][3]+=offset
                            w['path'][i][k+1]+=offset
                            w['path'].append([x,y,x,y+offset])
                            w['text'][1]+=offset
                            yield result


def repair(data,spec,rows):
    from itertools import islice
    import directed
    if any(v['ok'] for _,_,v in rows):return None
    if not any('四路交点' in e for _,_,v in rows for e in v['errors']):return None
    for candidate in islice(split_label(spec),12):
        attempt=list(directed.candidates(data,candidate))
        if any(v['ok'] for _,_,v in attempt):
            return candidate,attempt
    return None
