"""Offline review with direct navigation to the part in the schematic viewer."""
from html import escape
from urllib.parse import quote,urlsplit
import json

STYLE="""
*{box-sizing:border-box}body{margin:0;background:#f3f6f8;color:#1d3545;font:15px/1.65 "Microsoft YaHei",sans-serif}
main{max-width:1180px;padding:28px 3.5vw 60px;margin:auto}h1{font-size:clamp(22px,3vw,30px);margin:5px 0}h2,summary{font-size:18px;margin:0 0 10px;font-weight:bold}summary{cursor:pointer}
header{display:flex;gap:14px;align-items:center;justify-content:space-between;flex-wrap:wrap;margin-bottom:20px}
small,code{font:12px/1.5 ui-monospace,Consolas,monospace;letter-spacing:.04em;color:#536a7a;overflow-wrap:anywhere}
a{color:#075b86;text-decoration:none}a:hover{text-decoration:underline}a.primary{display:inline-block;background:#124e72;border-radius:6px;padding:10px 16px;color:white}
.status{padding:12px 18px;border-left:5px solid currentColor;font-weight:bold}.bad{color:#a22c21;background:#fff0ec}.safe{color:#006656;background:#e4f4ef}.pending{color:#805006;background:#fff5dc}
section,details{margin-top:18px;border:1px solid #dae3e9;border-radius:10px;padding:16px 20px;background:white}
ul{padding-left:1.4em;margin:0}li+li{margin-top:4px}.row{display:grid;grid-template-columns:minmax(130px,23%) 1fr;gap:16px;border-top:1px solid #e4ebef;padding:12px 0;overflow-wrap:anywhere}
.tag{border:1px solid #c5dae7;border-radius:4px;display:inline-block;background:#f3f9fc;padding:1px 7px;font-size:13px;margin:5px 4px 0 0}
p{margin:4px 0 0;color:#506a79;font-size:14px}.src{font-size:13px;padding-left:7px}nav{display:flex;gap:14px;flex-wrap:wrap;align-items:center}
@media(max-width:700px){.row{grid-template-columns:1fr;gap:4px}section,details{padding:13px}}
"""
def esc(v):return escape(str(v),quote=True)
def page(r,plan=None):
    ready=r['eligible'] and plan is not None
    warning=len(r['warnings']);bad=len(r['errors'])
    title=esc(r['project'])
    links='<a href="review.json">核查数据</a>'
    if plan:links+='<a class="primary" href="preview.html">查看原理图 ↗</a>'
    state='存在阻断项，禁止写入' if bad else ('可提交审阅，写入需用户授权' if ready else '仅供离线审阅')
    kind='bad' if bad else ('safe' if ready else 'pending')
    blocks=[f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} · V3 审核</title><style>{STYLE}</style><main>',
            f'<header><div><small>立创 EDA　/　V3　·　绘制前核查</small><h1>{title}</h1></div><nav>{links}</nav></header>',
            f'<div class="status {kind}">{state}　·　{bad} 项阻断　/　{warning} 项提醒　/　{len(r["checks"])} 项核查</div>']
    if plan:
        blocks.append(f'<p>{esc(plan["sheet"])}　·　{len(plan["frames"])} 区　·　{len(plan["parts"])} 件　·　点击位号跳到图中对应器件。</p>')
    ids={p['r'] for p in plan['parts']} if plan else set()
    if r['summary']:
        blocks.append('<section><h2>需求与工况</h2><ul>'+''.join('<li>'+esc(s)+'</li>' for s in r['summary'])+'</ul></section>')
    if r['changes']:
        blocks.append('<section><h2>锁定内容变化</h2>')
        for d in r['changes']:
            blocks.append('<div class="row"><code>'+esc(d['field'])+'</code><div>'+esc(d['old'])+' → '+esc(d['new'])+'</div></div>')
        blocks.append('</section>')
    for key,topic in [('errors','阻断项'),('warnings','风险与未核实项'),('checks','已执行检查')]:
        if not r[key]:continue
        blocks.append('<details'+(' open' if key!='checks' else '')+'><summary>'+topic+f' · {len(r[key])}</summary>')
        for item in r[key]:
            line=['<div class="row"><div><code>',esc(item['code']),'</code></div><div>',esc(item['message'])]
            refs=item.get('refs',[])
            if refs:
                line.append('<div>')
                for ref in refs:
                    if ref in ids:line.append(f'<a class="tag" href="preview.html#part={quote(ref,safe="")}">{esc(ref)}</a>')
                    else:line.append(f'<span class="tag">{esc(ref)}</span>')
                line.append('</div>')
            s=item.get('source')
            if s:
                if s.startswith(('https://','http://')) and not any(i.isspace() for i in s):
                    line.append(f'<a class="src" href="{esc(s)}" rel="noreferrer" target="_blank">依据 · {esc(urlsplit(s).hostname)}</a>')
                else:line.append('<p>'+esc(s)+'</p>')
            blocks.append(''.join(line)+'</div></div>')
        blocks.append('</details>')
    text=r.get('coverage',{}).get('assumptions','')
    blocks.append('<p>'+esc(text)+'　仅检查结构化条款，需求原文和未覆盖项须人工核实。</p></main></html>')
    return '\n'.join(blocks)+'\n'
