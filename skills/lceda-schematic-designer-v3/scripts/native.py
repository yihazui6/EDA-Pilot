"""Guarded lceda-pro backend. Call run() from the skill's validated entry point.

Coordinates are raw, y up. Only creates a new local half-offline project in a
dedicated, empty headless session. Never cleans a page, replays a failed stage,
or shuts down the host. A failure leaves evidence and a quarantined draft.
"""
from __future__ import annotations

import hashlib
import gpio_labels
import json
from pathlib import Path
import re
import shutil
import subprocess

ASSETS = Path(__file__).resolve().with_name('native_assets')


def _dump(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def _require(test, detail):
    if not test:
        raise RuntimeError(detail)


def _preflight(plan, title):
    _require(isinstance(title, str) and title.strip(' .') == title and
             1 <= len(title) <= 90 and not re.search(r'[<>:"/\\|?*\x00-\x1f]', title)
             and not re.fullmatch(r'(?i:CON|PRN|AUX|NUL|COM\d|LPT\d)(\..*)?', title),
             '工程名称无效')
    _require(plan['sheet'] in ('A0','A1','A2','A3','A4'), '不支持的纸张')
    W,H = plan['width'], plan['height']
    _require(1000 <= W <= 6000 and 800 <= H <= 5000, '图框尺寸无效')
    parts, wires = plan['parts'], plan['wires']
    refs = {p['r'] for p in parts}
    _require(len(refs)==len(parts)>0, '位号缺失或重复')

    def point(x,y,what):
        _require(0 < x < W and 0 < y < H and
                 all(abs(c/5-round(c/5))<1e-5 for c in (x,y)),
                 f'{what} 超出图纸或偏离 5 raw 栅格 {(x,y)}')

    def text(x,y,size):
        _require(0<x<W and 0<y<H and 0<size<=80,'文字位置或字号无效')

    terminals = {}
    for p in parts:
        key = p['r']
        _require(key and p['c'] and p['lib'] and p['d'] and p['v'] and
                 p['a'] in (0,90,180,270) and p['pins'] and
                 type(p['bom']) is bool and type(p.get('pcb',True)) is bool, f'{key} 器件字段无效')
        point(p['x'],p['y'],key)
        tx,ty,anchor = p['cap']
        _require(anchor in ('start','middle','end'),f'{key} 标注对齐方式无效')
        text(tx,ty,10)
        for num,(x,y,n) in p['pins'].items():
            point(x,y,key+'.'+str(num))
            _require((x,y) not in terminals, f'{key}.{num} 和其他脚重叠')
            terminals[x,y]=n
    bindings=gpio_labels.bindings(plan)
    touched = set()
    for i,w in enumerate(wires):
        flag, label = w.get('flag'), w.get('text')
        net=w['n']
        _require(net and bool(flag)!=bool(label) and w['path'],f'线岛 {i} 应有且仅有一个电源符号或网名坐标')
        if label:
            x,y,align,sz=label
            _require(align in (2,5,8),f'{net} 标签对齐无效')
            text(x,y,sz)
        nodes = set()
        for x,y,u,v in w['path']:
            point(x,y,net)
            point(u,v,net)
            _require((x==u)!=(y==v), f'{net} 含零长线或斜线')
            nodes.update([(x,y),(u,v)])
        if flag:
            a,b,k = flag
            _require(k in ('ground','power') and (a,b) in nodes, f'{net} 的电源符号没有接在端点上')
        for pt in nodes.intersection(terminals):
            _require(terminals[pt]==net,f'{net} 与 {pt} 的引脚冲突')
            touched.add(pt)
    missing = [pt for pt,n in terminals.items() if n is not None and pt not in touched]
    _require(not missing, f'接脚不是线段端点 {missing[:5]}')
    for f in plan['frames']:
        _require(0<=f['x']<f['x']+f['w']<=W and 0<=f['y']-f['h']<f['y']<=H,
                 f"模块框越界 {f['title']}")
    _dump(plan)
    return bindings


def _cli(exe, args, timeout):
    try:
        p = subprocess.run([exe,*args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           stdin=subprocess.DEVNULL, timeout=timeout, shell=False,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(f'CLI 超时 {args[0]}，先只读检查草稿状态，禁止重放') from e
    try:
        reply=json.loads(p.stdout.decode('utf-8-sig'))
    except (UnicodeError,ValueError) as e:
        raise RuntimeError(f'CLI 返回格式异常 {args[0]}，退出码 {p.returncode}，'
                           f'{p.stderr.decode("utf8","replace")[:350]}') from e
    if p.returncode and reply.get('ok'):
        raise RuntimeError(f'CLI {args[0]} 退出码 {p.returncode}')
    return reply


def _invoke(exe, session, out, step, ctx, data=None, template=None):
    listed = _cli(exe,['session','list'],45).get('value',[])
    candidates=[s for s in listed if s.get('sessionId')==session and
                s.get('status')=='alive' and s.get('origin')=='cli' and s.get('headless') is True]
    _require(len(candidates)==1,'必须使用 CLI 创建的独立存活 headless 会话')
    def js(key):
        return (ASSETS/(key+'.js')).read_text(encoding='utf8')
    # JSON is double-encoded and parsed, never interpolated as executable text.
    code='const cfg=JSON.parse('+json.dumps(_dump(ctx))+'), data=JSON.parse('+json.dumps(_dump(data))+');\n'
    code+=js('common')+'\n'+js(template or step)+'\n'
    path=out/(step+'.js')
    path.write_text(code,encoding='utf8')
    print('[lceda-pro]',step,flush=True)
    reply=_cli(exe,['invoke','--session',session,'--timeout','420000','--code-file',str(path)],470)
    (out/(step+'.json')).write_text(_dump(reply),encoding='utf8')
    _require(reply.get('ok') is True, f"{step} 失败，详情见 {step}.json\n{str(reply.get('error'))[:700]}")
    val=reply.get('value')
    _require(isinstance(val,dict),f'{step} 没有返回结构化结果')
    if 'saved' in val:
        _require(val['saved'] is True, f'{step} 保存失败')
    print('[lceda-pro]',step,'OK',reply.get('durationMs'),'ms',flush=True)
    return val


def run(plan:dict, session:str, out:Path, project_name:str, *,folder=None,manifest=None,external=None,versioned=False) -> dict:
    """Execute in a fresh CLI session after the caller verifies plan and manifest.

    Writes native.svg and snapshot.json (unwrapped). The caller evaluates
    snapshot['drc'], the pin-by-pin netlist and geometry; success here only means
    the guarded operations and re-read ran. Reusing an output folder is forbidden.
    """
    bindings=_preflight(plan, project_name)
    _require(isinstance(session,str) and re.fullmatch('[A-Za-z0-9_-]{8,100}',session),
             '会话标识不合法')
    exe=shutil.which('lceda-pro')
    _require(exe,'找不到 lceda-pro')
    out=Path(out).resolve()
    import consent
    _require(not out.exists() or not any(out.iterdir()),'记录目录必须为空')
    preflight=consent.write(plan,session,out,project_name,folder,manifest,external)
    out.mkdir(parents=True,exist_ok=True)
    _require(not any(out.iterdir()),'记录目录必须为空，禁止覆盖历史验收记录')
    with (out/'preflight.json').open('x',encoding='utf8') as record:
        json.dump(preflight,record)
    parts=plan['parts']
    wires=gpio_labels.expand(plan['wires'])
    ctx=dict(title=project_name,versioned=versioned, layout=plan['name'], size=plan['sheet'], w=plan['width'],
             h=plan['height'], parts=len(parts), wires=len(wires),
             power=sorted(set(plan.get('power',[]))|{w['n'] for w in wires if w.get('flag')}),
             flags=sum(bool(w.get('flag')) for w in wires),frames=len(plan['frames']),
             source=hashlib.sha256(_dump(plan).encode('utf8')).hexdigest())
    (out/'input.json').write_text(_dump(plan),encoding='utf8')
    def invoke(step,data=None,template=None):
        return _invoke(exe,session,out,step,ctx,data,template)
    try:
        created=invoke('01_create')
        ctx.update(pid=created['id'],title=created['title'])
        ctx.update(invoke('02_open'))
        blank=invoke('03_blank')
        ctx['sid']=blank['sid']
        (out/'target.json').write_text(_dump(ctx),encoding='utf8')
        invoke('04_sheet')
        # Natural order also makes auto-numbering agree for consecutive designs.
        def ref_order(p):
            return tuple((0,int(a)) if a.isdigit() else (1,a) for a in re.split(r'(\d+)',p['r']))
        ports={}
        for (ref,num),(port,_) in bindings.items():
            ports.setdefault(ref,{})[num]=port
        rows=sorted((dict(p,gpioPins=ports.get(p['r'],{})) for p in parts),key=ref_order)
        ids={}
        for i in range(0,len(rows),48):
            value=invoke('05_parts_%04d'%i,dict(offset=i,rows=rows[i:i+48]),'05_parts')
            ids.update(value['ids'])
        _require(len(ids)==len(parts),'器件返回记录数不符')
        backup=invoke('06_before_style')
        invoke('07_style',dict(rows=rows,ids=ids,signature=backup['signature']))
        for i in range(0,len(wires),100):
            invoke('08_wires_%04d'%i,dict(offset=i,rows=wires[i:i+100]),'08_wires')
        invoke('09_drawing',dict(frames=plan['frames'],notes=plan.get('notes',[]),
                                 footer=plan.get('footer',[])))
        snapshot=invoke('10_reopen')
        (out/'snapshot.json').write_text(_dump(snapshot),encoding='utf8')
        _require(snapshot.get('svg','').lstrip().startswith('<svg'), '未获取有效的原生 SVG')
        (out/'native.svg').write_text(snapshot['svg'],encoding='utf8')
        return snapshot
    except Exception as exc:
        (out/'failure.json').write_text(_dump(dict(context=ctx,error=str(exc),
             action='请先核实草稿实际状态，禁止重放脚本或清页。')),encoding='utf8')
        raise
