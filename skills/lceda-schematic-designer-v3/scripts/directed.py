"""Geometry-only V3 proposals. Rebuild all electrical fields from intake data."""
from copy import deepcopy
from math import isfinite

import audit
import geometry as geo
import gpio_labels
from geometry import req
import intake
import layout
import routes


def fields(value, allowed, label):
    req(isinstance(value,dict), f'{label} 必须是对象')
    unknown=set(value)-set(allowed)
    req(not unknown, f'{label} 不支持字段或位号 {sorted(unknown)}')


def vector(row, n, label, grid=True):
    req(isinstance(row,list) and len(row)==n, f'{label} 需要 {n} 个坐标值')
    for x in row:
        req(type(x) in (int,float) and abs(x)<100000 and isfinite(x), f'{label} 坐标非法')
        if grid:
            req(type(x) is int and x%5==0, f'{label} 偏离 5 raw 栅格')
    return row


def template(data,plan,mode):
    spec=dict(mode=mode,source=intake.digest(data),sheet=plan['sheet'],frames={})
    for f in plan['frames']:
        def inside(rows):
            return [r for r in rows if r['frame']==f['id']]
        frame=dict(box=[f[k] for k in ('x','y','w','h')])
        if mode=='ai':
            frame['parts']={p['r']:[p['x'],p['y'],p['a'],p['cap']] for p in inside(plan['parts'])}
            frame['wires']=[{k:w[k] for k in ('n','path','flag','text','gpio') if k in w}
                            for w in inside(plan['wires'])]
            frame['notes']=[{k:a[k] for k in ('x','y','text')} for a in inside(plan['notes'])]
        spec['frames'][f['title']]=frame
    return spec


def validate(data,spec):
    fields(spec,('mode','source','sheet','frames'),'layout')
    req(spec.get('mode') in ('ai','hybrid'),'mode 必须为 ai 或 hybrid')
    if 'source' in spec:
        req(spec['source']==intake.digest(data),'排版模板与当前电路输入不匹配')
    if 'sheet' in spec:
        req(isinstance(spec['sheet'],str) and spec['sheet'] in layout.PAPERS,'不支持的图纸')
    modules={m['title']:m for m in data['modules']}
    frames=spec.get('frames')
    fields(frames,modules,'frames')
    req(frames and len(modules)==len(data['modules']),'模块标题必须唯一，至少指定一个模块')
    for name,f in frames.items():
        fields(f,('box','anchors','parts','wires','notes'),name)
        req(f and ('box' in f or f.get('anchors') or f.get('parts')),name+' 缺少几何约束')
        refs=modules[name]['refs']
        if 'box' in f:
            x,y,w,h=vector(f['box'],4,name)
            req(w>0 and h>0,name+' 框尺寸必须为正')
        if 'anchors' in f:
            fields(f['anchors'],refs,name)
            req(f['anchors'] and 'parts' not in f,name+' anchors 和 parts 不能混用或留空')
            for r,pt in f['anchors'].items():
                vector(pt,2,r)
        if 'parts' in f:
            fields(f['parts'],refs,name)
            req(set(f['parts'])==set(refs),name+' 缺少位号 '+str(sorted(set(refs)-set(f['parts']))))
            for ref,row in f['parts'].items():
                req(isinstance(row,list) and len(row) in (3,4),ref+' 需要 [x,y,角度,可选标注]')
                vector(row[:2],2,ref)
                req(type(row[2]) is int and row[2] in (0,90,180,270),ref+' 旋转无效')
                if len(row)==4:
                    cap=row[3]
                    req(isinstance(cap,list) and len(cap)==3 and cap[2] in ('start','end','middle'),ref+' 标注无效')
                    vector(cap[:2],2,ref,False)
        else:
            req(not {'wires','notes'}.intersection(f),name+' 自定义走线或说明须提供本框全部器件')
    if spec['mode']=='ai':
        req(set(modules)==set(frames) and all('parts' in f and 'box' in f for f in frames.values()),
            'AI 自主模式须指定所有框和所有器件')
    return frames


def rebind(previous,data,spec):
    """Reuse verified layout constraints and reroute only nets touched by edits."""
    validate(previous,spec)
    updated=deepcopy(spec)
    updated['source']=intake.digest(data)
    frames=validate(data,updated)
    for module in data['modules']:
        frame=frames.get(module['title'],{})
        if 'parts' not in frame:continue
        tile=geo.Tile(geo.Groups(data,module),'manual')
        tile.notes=frame.get('notes',[])
        moved=set()
        terminals=set()
        for ref in module['refs']:
            old=previous['components'][ref]
            req(old['geom']==data['components'][ref]['geom'],ref+' 符号几何已变化，需重新提供布局')
            part=tile.put(ref,*frame['parts'][ref])
            for pin,(x,y,net) in part['pins'].items():
                terminals.add((x,y))
                if net!=old['pins'][pin]:moved.add((x,y))
        if not moved or not frame.get('wires'):continue
        # Preserve every unaffected island, including the rest of a shared bus.
        supplied={w['n'] for w in frame['wires']}
        fixed=[w for w in frame['wires'] if trim_branches(w['path'],terminals,moved)]
        # Optional null fields may be omitted in hand-authored layouts.
        tile.wires=[{'flag':None,'text':None,**w} for w in fixed]
        for p in tile.parts:
            for pin,(x,y,net) in p['pins'].items():
                # Unspecified nets are rebuilt by manual() as usual.
                if (x,y) not in moved or net not in supplied:continue
                if tile.gpio_arm(p,pin):continue
                side=p['pinInfo'][pin][1]
                dx,dy=geo.D[side]
                end=(x+15*dx,y+15*dy)
                tile.end(net,end,geo.segs((x,y),end),side)
        tile.place_flags()
        place_rebound_labels(tile,len(fixed))
        frame['wires']=fixed+tile.wires[len(fixed):]
    return updated


def trim_branches(path,terminals,moved):
    """Detach changed leaf pins up to the nearest branch, never split a trunk."""
    from refine import nodes
    graph=nodes(path)
    if not graph.keys()&moved:return True
    if not graph.keys()&(terminals-moved):return False
    remove=set()
    for point in sorted(graph.keys()&moved):
        req(len(graph[point])==1,'改接脚处于线段分支，需人工复核排版')
        while True:
            i,side=next(e for e in graph[point] if e[0] not in remove)
            remove.add(i)
            point=tuple(path[i][2-side:4-side])
            if point in terminals or len(graph[point])!=2:break
    path[:]=[seg for i,seg in enumerate(path) if i not in remove]
    return bool(path)


def place_rebound_labels(tile,fixed):
    """Keep existing labels fixed. The full layout audit still decides feasibility."""
    occupied=[box for p in tile.parts for box in (p['hull'],geo.cap_box(p))]
    occupied.extend(geo.text_box(t['text'],t['x'],t['y'],5,10) for t in tile.notes)
    occupied.extend(geo.rect(s[:2],s[2:]) for w in tile.wires for s in w['path'])
    for i,w in enumerate(tile.wires):
        if i<fixed or w['flag'] or w.get('gpio'):
            occupied.extend(geo.mark_box(row) for row in gpio_labels.split(w))
    for wire in tile.wires[fixed:]:
        if not wire['text'] or wire.get('gpio'):continue
        size=wire['text'][3]
        offset=min(15,geo.tw(wire['n'],size)//3)
        choices=[wire['text']]
        for x,y,u,v in wire['path']:
            for a,b in ((u,v),(x,y)):
                choices.extend(([a-4,b,8,size],[a+4,b,2,size]))
                choices.extend([a+dx,b+dy,5,size] for dx in (0,-offset,offset) for dy in (8,-8))
        for text in choices:
            box=geo.text_box(wire['n'],*text)
            if not any(geo.hit(box,other,1) for other in occupied):
                wire['text']=text
                occupied.append(box)
                break
        else:raise ValueError(wire['n']+' 无可用标注位置，保留原布局并复核改接脚')


def manual(data,module,f):
    ctx=geo.Groups(data,module)
    tile=geo.Tile(ctx,'manual')
    for ref in module['refs']:
        tile.put(ref,*f['parts'][ref])
    notes=f.get('notes',[])
    req(isinstance(notes,list),'notes 必须是数组')
    for item in notes:
        fields(item,('x','y','text'),'note')
        vector([item.get('x'),item.get('y')],2,'note',False)
        text=item.get('text')
        req(isinstance(text,str) and text.strip() and text.isprintable(),'说明文字无效')
        tile.notes.append(dict(item))
    nets={n for p in tile.parts for x,y,n in p['pins'].values() if n}
    supplied=set()
    wires=f.get('wires',[])
    req(isinstance(wires,list),'wires 必须是数组')
    for w in wires:
        fields(w,('n','path','text','flag','gpio'),'wire')
        n=w.get('n')
        req(isinstance(n,str) and n in nets,f'本框未知网络 {n}')
        path=w.get('path')
        req(isinstance(path,list) and path,n+' 缺少线段')
        for seg in path:
            vector(seg,4,n)
        flag,text=w.get('flag'),w.get('text')
        if n in ctx.power:
            kind='ground' if n in ctx.gnd else 'power'
            req(text is None and isinstance(flag,list) and len(flag)==3 and flag[2]==kind,n+' 电源标识类别不符')
            vector(flag[:2],2,n)
        else:
            req(flag is None and isinstance(text,list),n+' 需要信号标签')
            vector(text,4,n,False)
            req(text[2] in (2,5,8) and 0<text[3]<=80,n+' 标签无效')
        wire=dict(n=n,path=deepcopy(path),text=deepcopy(text),flag=deepcopy(flag),role='manual')
        if 'gpio' in w:
            req(isinstance(w['gpio'],str) and w['gpio'] and text,n+' GPIO 标注无效')
            wire['gpio']=w['gpio']
            _,outer=gpio_labels.split(wire)
            x,_,u,_=outer['path'][0]
            req(abs(u-x)>=geo.tw(n,gpio_labels.LABEL_HEIGHT)+10,n+' 功能标签空间不足')
        tile.wires.append(wire)
        supplied.add(n)
    # A specified net owns every island of that net in this frame. Reuse physical
    # wiring only for clusters whose entire pin geometry moved as one unit.
    reused=set()
    if supplied!=nets:
        placed={p['r']:p for p in tile.parts}
        try:
            clusters=geo.Groups(data,module).build()
        except ValueError:
            clusters=[]  # Custom geometry can fit even when a canned cluster cannot.
        for cluster in clusters:
            offsets={(placed[p['r']]['x']-p['x'],placed[p['r']]['y']-p['y'],
                      placed[p['r']]['a']-p['a']) for p in cluster.parts}
            if len(offsets)!=1:
                continue
            dx,dy,angle=offsets.pop()
            if angle:
                continue
            geo.move(cluster,dx,dy)
            tile.wires.extend(w for w in cluster.wires if w['n'] not in supplied)
            if 'notes' not in f:
                tile.notes.extend(cluster.notes)
            reused.update(p['r'] for p in cluster.parts)
    for p in tile.parts:
        if p['r'] not in reused:
            tile.arms(p,supplied)
    tile.place_flags()
    return tile


def anchored(tiles,anchors,box):
    """Reserve complete electrical clusters, pack the remainder in free rectangles."""
    x,y,w,h=box
    left,bottom,right,top=x+10,y-h+10,x+w-10,y-45
    occupied=[]
    free=[]
    def fits(a,b,t):
        return (left<=a and bottom<=b and a+t.w<=right and b+t.h<=top
                and not any(geo.hit((a,b,a+t.w,b+t.h),prev,10) for prev in occupied))
    def put(t,a,b):
        geo.move(t,a,b)
        occupied.append((a,b,a+t.w,b+t.h))
    for t in tiles:
        offsets={(anchors[p['r']][0]-p['x'],anchors[p['r']][1]-p['y'])
                 for p in t.parts if p['r'] in anchors}
        if not offsets:
            free.append(t)
            continue
        req(len(offsets)==1,'同组锚点矛盾 '+str([p['r'] for p in t.parts]))
        a,b=offsets.pop()
        req(fits(a,b,t),'锚点越界或碰撞 '+str([p['r'] for p in t.parts]))
        put(t,a,b)
    for t in sorted(free,key=lambda t:-t.w*t.h):
        xs={left,right-t.w,geo.snap((left+right-t.w)/2)}
        ys={bottom,top-t.h,geo.snap((top+bottom-t.h)/2)}
        for a,b,c,d in occupied:
            xs.update((a-t.w-10,c+10))
            ys.update((b-t.h-10,d+10))
        choices=[(a,b) for a in xs for b in ys if fits(a,b,t)]
        req(choices,'锚点周围空间不足，请移动锚点或放大图框')
        def rank(pos):
            a,b=pos
            return (abs(2*b+t.h-top-bottom),abs(2*a+t.w-left-right),-b,a)
        put(t,*min(choices,key=rank))
    return tiles


def automatic(data,i,box,paper,anchors):
    tiles=geo.Groups(data,data['modules'][i]).build()
    if anchors:
        return anchored(tiles,anchors,box)
    x,y,w,h=box
    height=h-65
    if all(t.role=='key' for t in tiles):
        height=min(height,max(t.h for t in tiles))
    options=[r for order in layout.sortedorders(tiles)
             if (r:=layout.pack(tiles,height,order)) and r[0]<=w-30]
    req(options,data['modules'][i]['title']+' 图框不足以容纳自动分组')
    coords=min(options,key=lambda r:r[0])[1]
    # instantiate moves these tile objects in place, using the default spacing rules.
    layout.instantiate(data,{i:tiles},(0,paper,{i:(x,y,w,h,coords)}))
    return tiles


def build(data,frames,paper,boxes):
    plan=layout.empty_page(data,paper)
    for idx,i in enumerate(sorted(boxes,key=lambda k:(-boxes[k][1],boxes[k][0])),1):
        module=data['modules'][i]
        title=module['title']
        f=frames.get(title,{})
        x,y,w,h=boxes[i]
        plan['frames'].append(dict(id=idx,title=title,info=module.get('info',''),x=x,y=y,w=w,h=h))
        if 'parts' in f:
            tiles=[manual(data,module,f)]
        else:
            tiles=automatic(data,i,boxes[i],paper,f.get('anchors'))
        for tile in tiles:
            for key in ('parts','wires','notes'):
                for item in getattr(tile,key):
                    item.update(frame=idx)
                    item.setdefault('role',tile.role if key!='wires' else 'auto')
                    plan[key].append(item)
    routes.join(plan)
    return plan


def proposals(data,spec):
    frames=validate(data,spec)
    boxes={i:frames[m['title']]['box'] for i,m in enumerate(data['modules'])
           if 'box' in frames.get(m['title'],{})}
    if len(boxes)==len(data['modules']):
        yield spec.get('sheet','A3'),boxes
        return
    groups=[geo.Groups(data,m).build() for m in data['modules']]
    seen=set()
    for _,paper,arr in layout.choices(data,groups):
        candidate={i:boxes.get(i,list(row[:4])) for i,row in arr.items()}
        key=intake.digest(candidate)
        if key not in seen:
            yield spec.get('sheet',paper),candidate
            seen.add(key)
        if len(seen)>=6:
            break


def candidates(data,spec):
    for paper,boxes in proposals(data,spec):
        try:
            plan=build(data,spec['frames'],paper,boxes)
            verdict=audit.audit(data,plan)
            stats=verdict['stats']
            penalty=round(stats['length']*.001+stats['labels']*2,3)
        except (ValueError,RuntimeError) as exc:
            plan=dict(frames=[])
            verdict=dict(ok=False,errors=[str(exc)],warnings=[],stats={})
            penalty=None
        yield penalty,plan,verdict


def gallery(entries,out):
    """Self-contained offline comparison. SVGs render as images, never as scripts."""
    from html import escape
    from base64 import b64encode
    from pathlib import Path
    modes={'auto':'自动排版','hybrid':'混合排版','ai':'AI 自主排版'}
    buttons=[]
    panels=[]
    for i,e in enumerate(entries):
        stats=e['stats']
        mode=modes[e['mode']]
        image=b64encode((Path(e['folder'])/'preview.svg').read_bytes()).decode('ascii')
        warnings=' · '.join(map(escape,e['warnings'])) or '未发现图面提示'
        state='具备申请写入条件' if e['eligible'] else '仅供离线审阅'
        buttons.append(f'<button type="button" onclick="selectPlan({i})">{i+1:02}　{mode}</button>')
        panels.append(f"""<section><div class="metrics"><b>{stats['sheet']}</b>
        <span>{stats['parts']} 个器件</span><span>{stats['pins']} 个引脚</span>
        <span>{stats['nets']} 个网络</span><span>{stats['wireGroups']} 组导线</span>
        <span>{stats['segments']} 段</span><span>线长 {stats['length']} raw</span></div>
        <div class="view"><img alt="{mode}" src="data:image/svg+xml;base64,{image}"></div>
        <p>{state}　·　{warnings}</p></section>""")
    page="""<!doctype html><html lang="zh"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>原理图方案对照</title><style>
    body{background:#eef3f6;color:#163554;font:15px system-ui;margin:0 auto;padding:2vw;max-width:1440px}
    header,nav,.metrics{display:flex;align-items:center;gap:16px;flex-wrap:wrap}
    header{justify-content:space-between}h1{font-size:22px}button{background:white;border:1px solid #bccdda;
    padding:10px 16px;cursor:pointer;border-radius:6px;color:inherit;font:inherit}
    button[aria-pressed=true]{background:#10486d;color:white}section{background:white;margin-top:16px;
    border:1px solid #d5dfe7;border-radius:8px;padding:16px}b{color:#087a75}.view{overflow:auto;
    max-height:68vh;margin-top:14px;border-top:1px solid #d5dfe7}img{display:block;width:100%}
    p{font-size:14px;margin-bottom:0;color:#705629}input{vertical-align:middle}
    </style><header><h1>"""+escape(entries[0]['name'])+"""　/　方案对照</h1>
    <label>缩放 <input id="zoom" type="range" min="100" max="350" step="10" value="100"></label>
    </header><nav>"""+''.join(buttons)+'</nav>'+''.join(panels)+"""
    <script>
    const panels=[...document.querySelectorAll('section')],buttons=[...document.querySelectorAll('button')];
    let current=0;
    function selectPlan(i){
      const view=panels[current].querySelector('.view'),x=view.scrollLeft,y=view.scrollTop;
      panels.forEach((s,j)=>{s.hidden=i!==j;buttons[j].setAttribute('aria-pressed',i===j)});
      current=i;panels[i].querySelector('.view').scrollTo(x,y)
    }
    document.querySelector('#zoom').oninput=e=>document.querySelectorAll('img').forEach(img=>img.style.width=e.target.value+'%');
    selectPlan(0);
    </script></html>"""
    with out.open('x',encoding='utf8') as fp:
        fp.write(page)
