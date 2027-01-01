"""Offline schematic review. Coordinates in the plan are native, with +y upwards."""
from collections import defaultdict
from html import escape
import gpio_labels
from math import atan2, degrees, hypot
from pathlib import Path
import json
import re
import xml.etree.ElementTree as ET

BLUE, TEAL, INK, MUTED = '#124e7e', '#08696b', '#18344b', '#476378'
PIN, WIRE, PWR, WARN = '#b4252c', '#087447', '#993a30', '#ae4517'
ALIGN = {2: 'start', 5: 'middle', 8: 'end'}


def esc(s):
    return escape(str(s), quote=True)


def estimate(s):
    return sum(1 if ord(c) >= 0x2e80 else .31 if c in 'il.: ' else .64 for c in str(s))


class Page:
    def __init__(self, plan):
        self.p = plan
        self.w, self.h = plan['width'], plan['height']
        self.data = dict(parts=[], wires=[], frames=[], width=self.w, height=self.h)
        self.lines = []
        self.nodes = defaultdict(set)
        self.pins = defaultdict(int)
        self.power = set(plan.get('power') or ()) | {w['n'] for w in plan['wires'] if w.get('flag')}

    def put(self, s):
        self.lines.append(s)

    def rect(self, x, y, w, h, fill='none', stroke='none', sw=1):
        self.put(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')

    def text(self, x, y, value, size=10, color=INK, align='start', bold=False, limit=None):
        if value is None or value == '':
            return
        if limit:
            size = min(size, limit / max(1, estimate(value)))
        anchor = align if align in ('start', 'middle', 'end') else 'middle'
        self.put(f'<text x="{x:g}" y="{y+size*.336:.3f}" fill="{color}" text-anchor="{anchor}" '
                 f'font-size="{size:.3f}" font-weight="{700 if bold else 400}">{esc(value)}</text>')

    def line(self, x, y, u, v, c=PIN, sw=1):
        self.put(f'<path d="M{x:g} {y:g}L{u:g} {v:g}" fill="none" stroke="{c}" stroke-width="{sw}"/>')

    def dot(self, x, y, r=2.3, color='#c83426', stroke='none'):
        self.put(f'<circle cx="{x:g}" cy="{y:g}" r="{r}" fill="{color}" stroke="{stroke}"/>')

    def borders(self):
        w, h, q = self.w, self.h, self.p
        self.rect(0, 0, w, h, '#fff')
        self.rect(10, 10, w-20, h-20, 'none', '#688495', 1.2)
        for f in q['frames']:
            x, y, a, b = f['x'], h-f['y'], f['w'], f['h']
            title, info = f['title'], f.get('info', '')
            i = len(self.data['frames'])
            self.data['frames'].append([x,y,a,b,title])
            color, bg = (TEAL, '#e9f5f2') if re.search('供电|充电|稳压|电源|电流|电池|LDO|POWER|BUCK', title, re.I) else (BLUE, '#edf4fa')
            self.rect(x, y, a, b, '#fff', color, 1.2)
            self.rect(x+.7, y+.7, a-1.4, 35, bg)
            self.rect(x, y, 42, 36, color)
            self.text(x+21, y+18, f'{i+1:02}', 14, '#fff', 'middle', True)
            room = max(36, a-84)
            if info and estimate(title)*15 + estimate(info)*10.5 + 12 > room:
                self.text(x+54, y+11, title, 13.5, color, 'start', True, room)
                self.text(x+54, y+26, info, 9.5, MUTED, limit=room)
            else:
                self.text(x+55, y+18, title, 15, color, 'start', True, room)
                self.text(x+a-15, y+18, info, 10.5, MUTED, 'end')
        for note in q.get('notes', []):
            self.text(note['x'], h-note['y'], note['text'], 10, WARN if note.get('style')=='warn' else MUTED,'middle')
        y = h-185
        boundary = w-755
        self.rect(32,y,6,143,TEAL)
        self.text(56, y+20, q['name'], 23, INK, 'start', True, boundary-78)
        for i, t in enumerate(q.get('footer', [])[:3]):
            self.text(57, y+61+28*i, t, 13, MUTED, limit=boundary-80)
        self.rect(boundary, y, 724, 143, '#f6fafc', '#8da2b1')
        self.text(boundary+22, y+26, '原理图   /   离线审阅', 18, BLUE, 'start', True)
        self.text(w-54, y+26, str(q['sheet'])+'     1 / 1', 15, TEAL, 'end', True)
        self.line(boundary,y+50,w-31,y+50,'#b6c8d3')
        nets = len({a['n'] for a in q['wires']})
        nc = sum(pin[2] is None for p in q['parts'] for pin in p['pins'].values())
        self.text(boundary+22, y+74, f'{len(q["parts"])} 个位号     /     {nets} 个网络     /     {nc} 个 NC', 13, INK, bold=True)
        self.text(boundary+22, y+100, '红点表示连接，交叉处无点则不接通。绿色叉号表示明确未接。', 12, MUTED)
        self.text(boundary+22, y+124, '符号为几何示意，字形与内部图形请以立创 EDA 原生导出为准。', 12, WARN)

    def wire(self, w):
        net = w['n']
        idx = len(self.data['wires'])
        self.data['wires'].append(w.get('functionalNet',net))
        self.put(f'<g data-wire="{idx}"><title>{esc(net)}</title>')
        ends = set()
        for x,y,u,v in w['path']:
            self.line(x,self.h-y,u,self.h-v,WIRE)
            ends.update([(x,y),(u,v)])
        for x,y in ends:
            # Count distinct rays, including the two sides of an unsplit tee.
            rays = self.nodes[(net,x,y)]
            for a,b,c,d in w['path']:
                if min(a,c)<=x<=max(a,c) and min(b,d)<=y<=max(b,d):
                    for i,j in [(a,b),(c,d)]:
                        if (i,j)!=(x,y):
                            rays.add(((i>x)-(i<x),(j>y)-(j<y)))
        if w.get('flag'):
            x,y,kind = w['flag']
            y = self.h-y
            if kind=='ground':
                self.line(x,y,x,y+5)
                for i in range(3):
                    self.line(x-7+i*2.5,y+5+2.5*i,x+7-i*2.5,y+5+2.5*i)
                if net.upper() not in ('GND','0'):
                    self.text(x,y+17,net,8.5,PWR,'middle',True)
            elif kind=='power':
                self.line(x,y,x,y-10)
                self.line(x-6,y-10,x+6,y-10,PIN,1.4)
                self.text(x,y-17,net,10,'#1859b4','middle',True)
        if w.get('text'):
            x,y,a,s = w['text']
            self.text(x,self.h-y,net,gpio_labels.LABEL_HEIGHT,'#0000ff',ALIGN[a])
        if w.get('short'):
            x,y=w['short']
            y=self.h-y
            self.line(x-10,y,x-5,y)
            self.line(x+5,y,x+10,y)
            self.put(f'<path d="M{x-5} {y}l5 -3 5 3 -5 3Z" stroke="{PIN}" fill="none"/>')
        self.put('</g>')

    def passive(self, typ, pins):
        (x,y,*_), (u,v,*_) = pins
        d = hypot(u-x, v-y)/2
        vertical = x==u
        self.put(f'<g transform="translate({(x+u)/2:g} {(y+v)/2:g}) rotate({90 if vertical else 0})">')
        k = min(d*.75, {'C':2,'R':10,'RT':10,'L':16}[typ])
        self.line(-d,0,-k,0)
        self.line(k,0,d,0)
        if typ=='C':
            for i in (-k,k):
                self.line(i,-8,i,8,PIN,1.6)
        elif typ=='L':
            self.put(f'<path d="M{-k:g} 0'+f' a{k/4:g} 4 0 0 1 {k/2:g} 0'*4+f'" stroke="{PIN}" fill="none"/>')
        else:
            self.rect(-k,-4,2*k,8,'white',PIN)
            if typ=='RT':
                self.line(-k*.65,8,k*.7,-8)
        self.put('</g>')

    def diode(self, typ, pins):
        by_name = {a[4].upper():a[:2] for a in pins}
        if 'A' not in by_name or not {'K','C'}.intersection(by_name):
            return False
        (x,y), (u,v) = by_name['A'], by_name.get('K',by_name.get('C'))
        d = hypot(u-x,v-y)/2
        k = min(d*.6,5)
        self.put(f'<g transform="translate({(x+u)/2:g} {(y+v)/2:g}) rotate({degrees(atan2(v-y,u-x)):g})">')
        self.line(-d,0,-k,0)
        self.line(k,0,d,0)
        self.put(f'<path d="M{-k} -7L{k} 0L{-k} 7Z" stroke="{PIN}" fill="white"/>')
        self.line(k,-7,k,7,PIN,1.4)
        if typ=='LED':
            for a,b in [(0,-8),(5,-6)]:
                self.put(f'<path d="M{a} {b}l5 -6m-3 1l3 -1 -0.4 3" fill="none" stroke="{PIN}"/>')
        self.put('</g>')
        return True

    def crystal(self, pins):
        active=[p for p in pins if p[4].upper() not in ('GND','CASE','NC')]
        if len(active)!=2 or {p[-1] for p in active}!={'left','right'}:
            return False
        (x,y,*_), (u,v,*_) = sorted(active)
        m=(x+u)/2
        # Keep package ground pins independent of the two crystal nodes.
        for a,b,net,n,name,side in pins:
            sign=1 if side=='left' else -1
            if b==(y if side=='left' else v):
                line_x=m-sign*8
                self.line(a,b,line_x,b)
            else:
                self.line(a,b,a+sign*10,b)
                self.line(a+sign*10,b-3,a+sign*10,b+3)
            self.text(a+sign*5,b-4.5,n,7,INK,'middle')
        t,b=min(y,v)-3,max(y,v)+3
        self.line(m-8,t,m-8,b)
        self.line(m+8,t,m+8,b)
        self.rect(m-4,t,8,b-t,'white',PIN)
        return True

    def generic(self, typ, box, pins):
        l,t,r,b = box
        if typ in ('LED','D','VD') and len(pins)==2 and self.diode(typ,pins):
            return
        if typ in ('Y','X','XTAL') and len(pins) in (2,4) and self.crystal(pins):
            return
        if typ in ('SW', 'KEY') and len(pins) in (2,4):
            (x,y,*_), (u,v,*_) = sorted(pins, key=lambda p: p[3])[:2]
            if y==v and x!=u and {p[-1] for p in pins}=={'top','bottom'}:
                x,u=sorted((x,u))
                sign=1 if y>(t+b)/2 else -1
                v=y-20*sign
                for a in (x,u):
                    self.line(a,y,a,v)
                for a,b,_,n,name,side in pins:
                    self.text(a+4,b-5 if side=='bottom' else b+5,n,7,INK)
                    if b!=y:
                        self.line(a,b,a,b+5*sign)
                        self.line(a-3,b+5*sign,a+3,b+5*sign)
                y=v
                if sign<0:
                    self.line(x,y,x+7,y)
                    self.line(u,y,u-7,y)
                    self.dot(x+9,y,2,'white',PIN)
                    self.dot(u-9,y,2,'white',PIN)
                    self.line(x+9,y+2,u-9,y+8)
                    return
                pins=[]
            if y==v and x!=u:
                x,u = sorted((x,u))
                self.line(x,y,x+7,y)
                self.line(u,y,u-7,y)
                self.dot(x+9,y,2,'white',PIN)
                self.dot(u-9,y,2,'white',PIN)
                self.line(x+9,y-2,u-9,y-8)
                for X,Y,_,n,_,side in pins:
                    if Y!=y:
                        self.line(X,Y,X+(8 if side=='left' else -8),Y)
                    self.text(X+(4 if side=='left' else -4),Y-5,n,6.7,INK,'middle')
                return
        two_sided = {a[-1] for a in pins} >= {'left','right'}
        if typ in ('Q','VT') and len(pins)==3:
            for x,y,_,n,name,side in pins:
                if side in ('top','bottom'):
                    l,r = min(l,x-5),max(r,x+5)
                else:
                    t,b = min(t,y-5),max(b,y+5)
        self.rect(l,t,max(.1,r-l),max(.1,b-t),'#fff',PIN)
        for x,y,net,n,name,side in pins:
            hor = side in ('left','right')
            sign = 1 if side in ('left','top') else -1
            anchor = 'start' if sign>0 else 'end'
            label = name or n
            if hor:
                z = l if sign>0 else r
                self.line(x,y,z,y)
                if net is None:
                    self.text(x-sign*7,y,n,7,INK,'end' if sign>0 else 'start')
                else:
                    self.text((x+z)/2,y-4.3,n,7,INK,'middle',False,max(7,abs(z-x)+1))
                avail = (r-l-7)/2 if two_sided else r-l-6
                self.text(z+sign*3,y,label,8.6,INK,anchor,False,max(4,avail))
            else:
                z = t if sign>0 else b
                self.line(x,y,x,z)
                if typ in ('J','CN','P') and name==n:
                    self.text(x+4,(z+y)/2,n,7,INK,'start')
                    continue
                self.put(f'<g transform="translate({x:g} {z:g}) rotate(-90)">')
                self.text((z-y)/2,-4.3,n,7,INK,'middle',False,max(7,abs(z-y)+1))
                self.text(-sign*3,0,label,8,INK,'end' if sign>0 else 'start',False,max(6,min(36,b-t-5)))
                self.put('</g>')

    def part(self, p):
        ref = p['r']
        l,b,r,t = p['box']
        t,b = self.h-t,self.h-b
        ix = len(self.data['parts'])
        pin_list = []
        self.put(f'<g data-part="{ix}"><title>'+esc(' · '.join(str(p.get(k,'')) for k in ('r','v','c','model','fit')) )+'</title>')
        typ = re.split(r'\d',ref.upper())[0]
        for num,(x,y,net) in p['pins'].items():
            name, side = p['pinInfo'][num]
            pin_list.append([x,self.h-y,net,str(num),str(name or ''),side])
            if net is not None:
                self.pins[net,x,y]+=1
        if typ in ('R','RT','C','L') and len(pin_list)==2 and (pin_list[0][0]==pin_list[1][0] or pin_list[0][1]==pin_list[1][1]):
            self.passive(typ,pin_list)
        else:
            self.generic(typ,(l,t,r,b),pin_list)
        for x,y,net,*_ in pin_list:
            if net is None:
                for i in (-4,4):
                    self.line(x-i,y-4,x+i,y+4,'#239451',1.1)
        x,y,an = p['cap']
        self.text(x,self.h-y-6,ref,10,BLUE,an,True)
        self.text(x,self.h-y+6,p['v'],9.5,WARN if not p['bom'] or p.get('fit')=='条件装配' else INK,an)
        self.put('</g>')
        self.data['parts'].append(dict(ref=ref,value=p['v'],code=p.get('c'),fit=p.get('fit'),model=p.get('model'),
                                       box=[l,t,r,b],pins=pin_list,pcb=p['pcb'],bom=p['bom']))

    def draw(self):
        self.put(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" '
                 f'width="{self.w}" height="{self.h}" font-family="Arial, Microsoft YaHei, sans-serif" stroke-linejoin="round">')
        self.borders()
        for w in gpio_labels.expand(self.p['wires']):
            self.wire(w)
        for p in self.p['parts']:
            self.part(p)
        for k,dirs in self.nodes.items():
            if len(dirs)+self.pins[k]>=3:
                self.dot(k[1],self.h-k[2],2.45)
        self.put('</svg>')
        return '\n'.join(self.lines)

_VIEWER = r"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__NAME__ · 原理图审阅</title>
<style>
*{box-sizing:border-box}
body{margin:0;height:100vh;height:100dvh;display:flex;flex-direction:column;background:#e9eff3;color:#16354c;font:14px Arial,"Microsoft YaHei",sans-serif}
header,nav,footer{display:flex;align-items:center;gap:.6rem;flex-wrap:wrap;background:white;padding:12px 20px}
header{padding-bottom:0}header strong{font-size:19px}header em{margin-left:auto;color:#904513;font-size:12px;font-style:normal;background:#fff4e8;border-radius:4px;padding:5px 9px}
header span,nav span{font-size:12px;color:#51687a}nav span{margin-left:auto}
button,select,input{color:inherit;background:white;font:inherit;border:1px solid #b7cbd6;padding:.42rem .68rem;border-radius:5px}
button,select{cursor:pointer}button:hover,select:hover{background:#e8f3fa}
form{display:flex;gap:.36rem}input{width:195px}form button{background:#124e7e;color:white;border-color:#124e7e}form button:hover{background:#0e3d63}
main{flex:1;min-height:0;overflow:hidden;padding:10px;border-block:1px solid #ccdae4}
main svg{width:100%;height:100%;display:block;touch-action:none;user-select:none;cursor:grab}
main svg:active{cursor:grabbing}
[data-wire],[data-part]{cursor:pointer}
[data-wire].hot path{stroke:#f76b09;stroke-width:3}
[data-wire].hot text{fill:#c84a09}
footer{overflow:auto;max-height:22vh;line-height:1.5;font-size:13px}
footer strong{color:#9d4216}#links{display:flex;flex-wrap:wrap;gap:4px}#links button{padding:2px 6px;font-size:12px}
@media(max-width:850px){header,nav,footer{gap:4px;padding:6px 8px}nav span,header span{display:none}header strong{font-size:16px}input{width:145px}nav{font-size:12px}main{padding:2px}}
@media print{@page{size:__PAPER__ landscape;margin:0}body{background:white;width:100vw;height:100vh}header,nav,footer{display:none}main{padding:0;border:none}}
</style>
<header><strong>__NAME__</strong><span id="stats"></span><em>__STATUS__ · 符号为几何示意</em><a href="review.html" style="color:#124e7e">核查报告</a></header>
<nav><select aria-label="功能分区" id="frames"></select>
<button id="reset">重置</button><button aria-label="缩小" id="minus">−</button><button aria-label="放大" id="plus">＋</button>
<form id="finder"><input aria-label="位号或网络名" id="field" placeholder="输入位号或网络名" list="opts"><datalist id="opts"></datalist><button>查找</button></form>
<button id="clear">清除高亮</button><span>单击器件或连线 · 双击分区放大 · 滚轮缩放 · 拖动平移</span></nav>
<main>__SVG__</main><footer aria-live="polite"><strong id="title"></strong><span id="detail"></span><div id="links"></div></footer>
<script>
'use strict';
const data=__DATA__, $=id=>document.getElementById(id), svg=document.querySelector('main svg');
const whole=[0,0,data.width,data.height], menu=$('frames'), field=$('field'), ns=svg.namespaceURI;
let box=whole,start,prior,clickTimer;
const overlay=document.createElementNS(ns,'g');overlay.setAttribute('pointer-events','none');svg.append(overlay);
const parts=new Map(), nets=new Map(), frameOf=p=>{
 const [l,t,r,b]=p.box;
 return data.frames.findIndex(([x,y,w,h])=>x<=(l+r)/2&&(l+r)/2<=x+w&&y<=(t+b)/2&&(t+b)/2<=y+h)+1;
};
for(const p of data.parts){
 parts.set(p.ref,p);
 for(const [x,y,n,id] of p.pins)if(n!==null){
   if(!nets.has(n))nets.set(n,[]);
   nets.get(n).push([p,id,x,y]);
 }
}
const keys=[...new Set([...parts.keys(),...nets.keys()])].sort();
for(const k of keys)$('opts').append(new Option(k,k));
menu.add(new Option('全页 · '+data.frames.length+' 个分区','0'));
data.frames.forEach((f,i)=>menu.add(new Option(String(i+1).padStart(2,'0')+'　'+f[4],i+1)));
$('stats').textContent='__PAPER__　/　'+parts.size+' 个位号　/　'+nets.size+' 个网络';
function set(v){box=v;svg.setAttribute('viewBox',v.join(' '))}
function focusFrame(i){
 menu.value=i;
 if(!i)return set(whole);
 const [x,y,w,h]=data.frames[i-1];set([x-8,y-8,w+16,h+16]);
}
function at(e){return new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse())}
function zoom(scale,center){
 const [x,y,w,h]=box,p=center||{x:x+w/2,y:y+h/2};
 const k=Math.min(data.width*1.3/w,Math.max(75/w,scale));
 set([p.x+(x-p.x)*k,p.y+(y-p.y)*k,w*k,h*k]);
}
function mark(tag,attrs){
 const child=document.createElementNS(ns,tag);
 for(const [k,v] of Object.entries(attrs))child.setAttribute(k,v);
 overlay.append(child);
}
function promptText(t,msg){
 $('title').textContent=t;$('detail').textContent=msg;$('links').replaceChildren();
}
function link(t,fn){
 const b=document.createElement('button');b.textContent=t;b.onclick=fn;$('links').append(b);
}
function clear(){
 clearTimeout(clickTimer);field.value='';overlay.replaceChildren();
 svg.querySelectorAll('.hot').forEach(g=>g.classList.remove('hot'));
 promptText('审阅提示','选择分区或查找位号、网络名。按 Esc 返回全页。电气结果以保存重开后的原生回读为准。');
}
function part(ref){
 clear();field.value=ref;const p=parts.get(ref),[x,y,r,b]=p.box;focusFrame(frameOf(p));
 mark('rect',{x:x-5,y:y-5,width:r-x+10,height:b-y+10,rx:3,fill:'#ffc65c','fill-opacity':.22,stroke:'#e07921','stroke-width':2});
 const texts=[p.value,p.code,p.model,p.fit,p.bom?'计入 BOM':'不计 BOM',p.pcb?'转 PCB':'不转 PCB'];
 promptText(ref,[...new Set(texts.filter(Boolean))].join('　/　'));
 for(const [u,v,n,id,name] of p.pins){
   const label=id+(name&&name!==id?' '+name:'')+' → '+(n===null?'NC':n);
   if(n===null){const text=document.createElement('span');text.textContent=label;$('links').append(text)}
   else link(label,()=>net(n));
 }
}
function net(n){
 clear();field.value=n;const targets=nets.get(n)||[],frames=new Set(targets.map(a=>frameOf(a[0])));
 focusFrame(frames.size===1?[...frames][0]:0);
 promptText(n,targets.length+' 个端点　·　点击端点查看所在器件');
 svg.querySelectorAll('[data-wire]').forEach(g=>g.classList.toggle('hot',data.wires[+g.dataset.wire]===n));
 for(const [p,k,x,y] of targets){mark('circle',{cx:x,cy:y,r:3.5,fill:'#f36519'});link(p.ref+'.'+k,()=>part(p.ref))}
}
function search(){
 const q=field.value.trim(),found=keys.filter(k=>k.toUpperCase()===q.toUpperCase());
 if(q && (keys.includes(q)||found.length===1)){
   const k=keys.includes(q)?q:found[0];
   if(parts.has(k)&&nets.has(k)){
      clear();promptText(k,'位号和网名重名，请选择');link('器件',()=>part(k));link('网络',()=>net(k));return;
   }
   return parts.has(k)?part(k):net(k);
 }
 const options=keys.filter(k=>k.toUpperCase().includes(q.toUpperCase()));
 clear();field.value=q;
 promptText('查找',options.length?'请选择匹配项':'未找到匹配项');
 for(const k of options.slice(0,40))link(k,()=>{field.value=k;search()});
}
$('finder').onsubmit=e=>{e.preventDefault();search()};
menu.onchange=()=>focusFrame(+menu.value);
$('clear').onclick=clear;
$('reset').onclick=()=>{clear();focusFrame(0)};
$('plus').onclick=()=>zoom(.8);$('minus').onclick=()=>zoom(1.25);
svg.addEventListener('wheel',e=>{e.preventDefault();zoom(e.deltaY<0?.84:1/.84,at(e))},{passive:false});
svg.ondblclick=e=>{
 clearTimeout(clickTimer);const p=at(e);
 focusFrame(data.frames.findIndex(([x,y,w,h])=>x<=p.x&&p.x<=x+w&&y<=p.y&&p.y<=y+h)+1);
};
svg.onpointerdown=e=>{
 if(e.button!==0||!e.isPrimary)return;
 svg.setPointerCapture(e.pointerId);
 start=[e.clientX,e.clientY,box,svg.getScreenCTM().a,e.target.closest('[data-part],[data-wire]')];
};
svg.onpointermove=e=>{
 if(!start||!e.isPrimary)return;
 const [u,v,[x,y,w,h],s]=start;set([x-(e.clientX-u)/s,y-(e.clientY-v)/s,w,h]);
};
svg.onpointerup=e=>{
 if(start&&Math.hypot(e.clientX-start[0],e.clientY-start[1])<4&&start[4]){
   const g=start[4];clearTimeout(clickTimer);
   clickTimer=setTimeout(()=>g.hasAttribute('data-part')?part(data.parts[+g.dataset.part].ref):net(data.wires[+g.dataset.wire]),230);
 }
 start=null;
};
svg.onpointercancel=svg.onlostpointercapture=()=>{start=null};
window.onkeydown=e=>{if(e.key==='Escape')$('reset').click()};
window.onbeforeprint=()=>{prior=box;set(whole);overlay.style.display='none'};
window.onafterprint=()=>{if(prior)set(prior);overlay.style.display=''};
clear();
function jump(){const ref=new URLSearchParams(location.hash.slice(1)).get('part');if(parts.has(ref))part(ref)}
jump();window.addEventListener('hashchange',jump);
</script></html>"""


def render(plan, out):
    """Create a standalone SVG and a local, dependency-free HTML viewer."""
    page = Page(plan)
    svg = page.draw()
    ET.fromstring(svg)
    payload = json.dumps(page.data,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    values = {'SVG':svg,'DATA':payload.replace('<',r'\u003c'),'NAME':esc(plan['name']),
              'PAPER':plan['sheet'] if re.fullmatch(r'A[0-5]',str(plan['sheet'])) else 'A2'}
    values['STATUS']=esc(plan.get('reviewTitle','离线审阅'))
    html = re.sub('__(SVG|DATA|NAME|PAPER|STATUS)__',lambda m:values[m[1]],_VIEWER)
    out = Path(out)
    out.mkdir(exist_ok=True,parents=True)
    (out/'preview.svg').write_text(svg,encoding='utf8')
    (out/'preview.html').write_text(html,encoding='utf8')

