"""读取已审定的电路表并从立创 EDA 官方库按精确料号核对器件和几何。"""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import origin

def need(ok,message):
    if not ok:
        raise ValueError(message)

def unique(pairs):
    obj={}
    for k,v in pairs:
        need(k not in obj, f"JSON 中键名重复 {k!r}")
        obj[k]=v
    return obj

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'),object_pairs_hook=unique)

def digest(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf8')).hexdigest()

def write(path,data):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    payload=json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n'
    if path.is_file() and path.read_text(encoding='utf-8-sig')==payload:
        return
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',newline='\n',delete=False,dir=path.parent) as f:
            tmp=Path(f.name)
            f.write(payload)
        tmp.replace(path)
    finally:
        if tmp is not None and tmp.is_file():
            tmp.unlink()

# 只读官方器件、符号、封装。权威几何为原符号的连接端点，禁用封装尺寸替代。
FETCH=r"""
const requests=__REQUESTS__, results=[];
for (const c of requests) {
  try {
    const code=c.lcsc;
    let list=await eda.lib_Device.getByLcscIds([code],c.library||undefined,true);
    if (!Array.isArray(list)) list=list?[list]:[];
    const filter = d => (d.supplierId || d.otherProperty?.['Supplier Part'])===code &&
        (!c.library || d.libraryUuid===c.library) && (!c.device || d.uuid===c.device);
    let matches=list.filter(filter);
    if (!matches.length) matches=(await eda.lib_Device.search(code,c.library||undefined,undefined,undefined,20,1)).filter(filter);
    if (matches.length!==1) throw Error('精确匹配数 '+matches.length);
    const d=matches[0],p=d.otherProperty||{},library=d.libraryUuid,device=d.uuid,
        symbol=d.symbol?.uuid || p.Symbol, footprint=d.footprint?.uuid || p.Footprint,
        manufacturerPart=String(p['Manufacturer Part']||'').trim(),
        libraryName=String(d.name||'').trim(),model=manufacturerPart||libraryName;
    // Keep supplier/model fields separate. A library title never certifies an MPN.
    const ratings=Object.fromEntries(__RATINGS__.filter(k=>p[k]).map(k=>[k,String(p[k]).trim()]));
    if (manufacturerPart && d.manufacturerId && String(d.manufacturerId).trim()!==manufacturerPart)
        throw Error('官方库 Manufacturer Part 和 ManufacturerId 不一致');
    if(!library||!device||!symbol||!footprint||!model) throw Error('库字段不全');
    const g=await eda.lib_Symbol.getGeometry(symbol,library),land=await eda.lib_Footprint.getGeometry(footprint,library);
    if(!g?.pins?.length||!land?.pads?.length||g.uuid!==symbol||land.uuid!==footprint)
        throw Error('官方符号或封装几何不匹配');
    const geom={uuid:g.uuid,bodyBBox:g.bodyBBox,fullBBox:g.fullBBox,
        pins:g.pins.map(({pinNumber,pinName,x,y,side,rotation,length,direction,pinId})=>
             ({pinNumber:String(pinNumber),pinName:pinName??'',x,y,side,rotation,length,direction,pinId}))};
    results.push({lcsc:code,library,device,symbol,footprint,model,geom,ratings,
        manufacturerPart,libraryName,metadataSource:'official',
        manufacturer:String(p.Manufacturer||'').trim(),
        libraryValue:String(p.Value||'').trim(),libraryPartName:String(p['LCSC Part Name']||'').trim(),
        package:p['Supplier Footprint']||d.footprintName||'',padNumbers:land.pads.map(x=>String(x.padNumber))});
  } catch (e) {results.push({lcsc:c.lcsc,error:String(e)});}
}
return results;
"""

def get_rows(requests,session):
    need(re.fullmatch(r'[0-9a-fA-F-]{32,40}',session or ''),"请指定立创 EDA 有效的 --session")
    need(all(re.fullmatch(r'C[0-9]+',q['lcsc']) for q in requests),'只支持 C 数字形式的料号')
    with tempfile.TemporaryDirectory(prefix='schematic-v3-') as tmp:
        js=Path(tmp)/"query.js"
        body=FETCH.replace('__RATINGS__',json.dumps(origin.RATINGS))
        js.write_text(body.replace('__REQUESTS__',json.dumps(requests,ensure_ascii=True)),encoding='utf8')
        cp=subprocess.run(['lceda-pro','invoke','--session',session,'--timeout','420000','--code-file',str(js)],
                          capture_output=True,timeout=440)
    if cp.returncode:
        raise RuntimeError(f"CLI 返回 {cp.returncode} "+(cp.stderr or cp.stdout)[:480].decode('utf-8-sig','replace'))
    ans=json.loads(cp.stdout.decode('utf-8-sig'))
    need(ans.get('ok'),f"官方库读取失败 {ans.get('error')}")
    values=ans['value']
    need([q['lcsc'] for q in requests]==[r['lcsc'] for r in values],'官方库返回顺序异常')
    issues=[f"{r['lcsc']} {r['error']}" for r in values if r.get('error')]
    need(not issues,'官方库查询异常。'+'，'.join(issues))
    for row in values:
        row['lifecycle']=origin.lifecycle(row['libraryPartName'],'official')
    return {r['lcsc']:r for r in values}

def fetch(requests,cache=None,session=None,refresh=False):
    rows={}
    if cache and Path(cache).is_file():
        saved=read(cache)
        need(saved.get('format') in ('lceda-v2/library/1','lceda-v3/library/1') and saved.get('sha256')==digest(saved.get('rows')),
             '官方库快照摘要不匹配，请换新文件重新采集')
        rows=saved['rows']
    todo=[requests[k] for k in sorted(requests) if refresh or k not in rows]
    if todo:
        need(session, '缺少官方库快照，请添加 --session。未采集 '+', '.join(q['lcsc'] for q in todo))
        for start in range(0,len(todo),24):
            batch=get_rows(todo[start:start+24],session)
            rows.update(batch)
            if cache:write(cache,dict(format='lceda-v3/library/1',sha256=digest(rows),rows=dict(sorted(rows.items()))))
    return {k:rows[k] for k in sorted(requests)}

def field(x,where,empty=False):
    need(isinstance(x,str) and (empty or x) and x==x.strip() and all(ord(t)>=32 for t in x),
         f"{where} 应为无首尾空白的单行字符串，实际为 {x!r}")
    return x

def get_pins(p,ref):
    pp=p['pins']
    if type(pp)==list:
        pp=unique([(str(t['number']),t['net']) for t in pp])
    need(type(pp)==dict and pp,f'{ref} 缺少逐脚表')
    for key,net in pp.items():
        field(key,f'{ref} 脚号')
        if net is not None:field(net,f'{ref}.{key} 网名，明确 NC 请用 null')
    return pp.copy()

def check_geometry(row,ref,pins,ident):
    for key in ('library','device','symbol','footprint'):
        need(re.fullmatch(r'[0-9a-fA-F]{32}',row[key] or ''),f'{ref} {key} 不是官方库 UUID')
    for key,want in ident.items():
        need(not want or row[key]==want,f'{ref} {key} 与选型不符，预期 {want}，返回 {row[key]}')
    field(row['model'],f'{ref} 器件型号')
    g=row['geom']
    need(g['uuid']==row['symbol'],f'{ref} 符号身份与几何不符')
    need(Counter(t['pinNumber'] for t in g['pins'])==Counter(pins.keys()),f'{ref} 符号脚号与逐脚表不相符或有重复号')
    expected_pads=Counter(pins.keys())
    # Espressif WROOM-1 v1.8, table 3: EPAD 41 is GND. This land pattern splits it 3x3.
    if (row.get('lcsc')=='C2913198' and row['model']=='ESP32-S3-WROOM-1-N8'
            and row['footprint']=='15ed5b9f5e944f29a5779c6dbf832e2c'
            and row['symbol']=='9792bbed94e84863b3dc6e8a27179bd2'
            and row['padNumbers'].count('41')==9):
        need(pins.get('41')=='GND' and {t['pinName'] for t in g['pins'] if t['pinNumber']=='41'}=={'EP'},
             f'{ref} EP 41 分片焊盘必须全部接 GND')
        expected_pads['41']=9
    need(Counter(row['padNumbers'])==expected_pads,f'{ref} 封装焊盘不一一对应，需单独复核')
    box=g['bodyBBox']
    for axis in ('X','Y'):
        lower,upper=box['min'+axis],box['max'+axis]
        need(math.isfinite(lower) and math.isfinite(upper) and lower<=upper,f'{ref} 本体边界无效')
    for pin in g['pins']:
        need(pin['side'] in ('left','right','top','bottom'),f"{ref}.{pin['pinNumber']} 引脚朝向未知")
        need(all(math.isfinite(pin[k]) and pin[k]%5==0 for k in ('x','y')),
             f"{ref}.{pin['pinNumber']} 端点不在 5 单位网格，不允许自动取整")

def groups(data,parts):
    mods=data.get('modules')
    if mods is None:
        buckets=defaultdict(list)
        for ref,p in parts.items():
            title=p.get('block',p.get('group','主电路'))
            buckets[title].append(ref)
        mods=[dict(title=k,refs=v) for k,v in buckets.items()]
    need(type(mods)==list and mods,'modules 必须是非空分组列表')
    out=[];seen=[]
    for m in mods:
        refs=m['refs']
        need(type(refs)==list and refs,'每个分组需要非空 refs 数组')
        seen.extend(refs)
        out.append(dict(title=field(m['title'],'分组名'),info=field(m.get('info',''),'分组说明',True),refs=refs.copy()))
    counts=Counter(seen)
    bad=[k for k in set(parts)|set(counts) if k not in parts or counts[k]!=1]
    need(not bad,f'以下位号缺少分组、重复分组或不存在 {sorted(bad)}')
    return out

def _identity(row):
    """Keep legacy model as an opaque search key until independent metadata exists."""
    source = row.get('metadataSource','legacy')
    need(source in ('legacy','official','archive'),'未知的库属性证据类型')
    details = {key:field(row.get(key,'') or '',row['lcsc']+' '+key,True)
               for key in ('package','manufacturer','manufacturerPart','libraryName',
                           'libraryValue','libraryPartName')}
    if source=='legacy':
        # V2 snapshots deliberately do not promote model to Manufacturer Part.
        details = {k:(v if k=='package' else '') for k,v in details.items()}
    else:
        need(row['model'] in (details['manufacturerPart'],details['libraryName']),
             f'{row["lcsc"]} 库标识与型号和名称不一致')
    ratings = row.get('ratings',{}) if source!='legacy' else {}
    need(isinstance(ratings,dict) and all(isinstance(v,str) for v in ratings.values()),
         row['lcsc']+' 额定值记录异常')
    details.update(metadataSource=source,ratings=ratings,
                   lifecycle=origin.lifecycle(details['libraryPartName'],source))
    return details


def _nominal(ref,s):
    """Allow a single leading value, optionally followed by a voltage or tolerance."""
    from verify import _quantity
    raw=str(s or '').strip()
    num=_quantity(ref,raw)
    if num is not None:return num
    m=re.fullmatch(r'(\S+)(?:\s+(?:±?\d+(?:\.\d+)?(?:%|V|A|ppm|pF)|C0G|X[57]R))+',raw)
    return _quantity(ref,m[1]) if m else None


def _voltage(s):
    match=re.search(r'(?:^|\s)(\d+(?:\.\d+)?)\s*V(?:\s|$)',str(s or ''))
    return float(match[1]) if match else None


def _identity_report(components,parts):
    report={'errors':[],'warnings':[],'checks':[]}
    def note(level,code,text,refs):
        report[level].append(dict(code=code,message=text,refs=sorted(refs)))
    groups=defaultdict(list)
    for ref,c in components.items():
        spec=parts[ref]
        if c['metadataSource']=='legacy':
            groups['legacy'].append(ref)
        elif not c['manufacturerPart']:
            groups['missing'].append(ref)
        if c['lifecycle']=='flagged':
            groups['flagged'].append(ref)
        if c['fit']=='条件装配' and c['bom']:
            groups['condition'].append(ref)
        pkg=spec.get('package','')
        if pkg and c['package'] and pkg!=c['package']:
            if all(re.fullmatch('[0-9]{4}',t) for t in (pkg,c['package'])):
                note('errors','PACKAGE_MISMATCH',f'{ref} 声明封装 {pkg}，官方封装 {c["package"]}',[ref])
            else:
                groups['package'].append(ref)
        if not re.fullmatch('[RCLXY][0-9]+',ref,re.I):
            continue
        # Inspect both engineering value and display text. A convenient alias must not
        # hide a conflicting electrical value.
        quantities={t:_nominal(ref,t) for t in (c['value'],spec.get('value')) if t}
        nums={v for v in quantities.values() if v is not None}
        raw=c['libraryValue']
        if not raw and c['metadataSource']=='official' and ref.upper().startswith('L'):
            raw=c.get('libraryPartName','')
        actual=_nominal(ref,raw)
        if len(nums)>1 or (actual is not None and nums and actual not in nums):
            note('errors','VALUE_MISMATCH',
                 f'{ref} {c["lcsc"]} 标注和电路值 {list(quantities)} 与库值 {raw or "未提供"} 存在冲突',[ref])
        elif nums and actual is not None:
            groups['matched'].append(ref)
        elif c['metadataSource']!='legacy':
            groups['unparsed'].append(ref)
        if ref.upper().startswith('C'):
            rated=_voltage(c['ratings'].get('Voltage Rating'))
            values={_voltage(s) for s in quantities}-{None}
            if len(values)>1 or (values and rated is not None and rated<max(values)):
                note('errors','RATING_MISMATCH',
                     f'{ref} 标注耐压 {sorted(values)} V，库额定电压 {rated} V，请核对料号与规格',[ref])
            elif values and rated and rated>max(values):
                note('warnings','RATING_TEXT',f'{ref} 标注 {max(values):g} V，库额定值为 {rated:g} V',[ref])
    for key,code,description in (
        ('legacy','LEGACY_METADATA','旧缓存无独立厂商料号或额定值来源，请用新版查库或同源 .esch2 补充证据。'),
        ('missing','MANUFACTURER_MISSING','库缺少 Manufacturer Part，请按准确立创编号核实厂商型号和贴片信息，不得用库名称代填。'),
        ('flagged','LIFECYCLE_FLAGGED','库商品描述有停产或不推荐选用等标记，请复核在售状态和可替代性。'),
        ('condition','CONDITIONAL_BOM','条件装配仍在 BOM，需确认首板是否装配。'),
        ('package','PACKAGE_TEXT','输入与库封装文字不同，请核对封装尺寸及焊盘，不能仅凭名称判定不兼容。'),
        ('unparsed','LIBRARY_VALUE_UNVERIFIED','库值或显示值无法独立量化，请对照具体型号和手册。'),
        ('matched','LIBRARY_VALUE_MATCH','主标称值与官方库或同源存档一致。')):
        refs=groups[key]
        if refs:
            note('checks' if key=='matched' else 'warnings',code,str(len(refs))+' 项'+description,refs)
    return report


def prepare(source,cache=None,session=None,refresh=False,evidence=None):
    """返回规范化输入。支持紧凑 JSON 和完整归档的电路表，拒绝冲突的副本。"""
    data=source
    name=field(data.get('name') or data.get('target') or data.get('project'),'工程名称')
    need(('parts' in data) != ('components' in data),'提供且仅提供 components 或 parts 之一')
    parts=data.get('parts',data.get('components'))
    need(type(parts)==dict and parts,'器件表为空')
    modules=groups(data,parts)
    nc=[];nets=defaultdict(list)
    requests={};identities={};byref={}
    for ref,p in parts.items():
        field(ref,'位号')
        need(re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]*[0-9]+',ref) and p.get('ref',ref)==ref,f'位号 {ref} 无效或不一致')
        lcsc=p.get('lcsc') or p.get('code')
        need(isinstance(lcsc,str) and re.fullmatch(r'C[0-9]+',lcsc) and p.get('code',lcsc)==lcsc,f'{ref} 需填写唯一立创料号')
        d=data.get('devices',{}).get(lcsc,{})
        ident={'lcsc':lcsc}
        for key in ('device','library','symbol','footprint','model'):
            values={val for val in (d.get(key),p.get(key),p.get(key+'Uuid')) if val}
            need(len(values)<=1,f'{ref} 重复声明的 {key} 不一致')
            if values:ident[key]=values.pop()
        req=requests.setdefault(lcsc,dict(lcsc=lcsc))
        for k in ('library','device'):
            if k in ident:
                need(req.get(k,ident[k])==ident[k],f'{ref} 同料号 {lcsc} 有不同 {k}')
                req[k]=ident[k]
        identities[ref]=ident
        pins=get_pins(p,ref);byref[ref]=pins
        for n,k in pins.items():
            (nc if k is None else nets[k]).append(ref+'.'+n)
    if 'nets' in data:
        need({k:sorted(v) for k,v in nets.items()}=={k:sorted(v) for k,v in data['nets'].items()},'网络索引与逐脚表不一致')
    if 'noConnect' in data:need(sorted(nc)==sorted(data['noConnect']),'NC 索引与逐脚表不一致')
    power=data.get('power')
    grounds={k for k in nets if k.upper() in ('GND','AGND','DGND','PGND','SGND','GNDA','GNDD')}
    ground=data.get('ground',sorted(grounds))
    need(type(ground)==list and all(isinstance(k,str) for k in ground) and
         len(ground)==len(set(ground)) and grounds<=set(ground)<=set(nets),'ground 必须完整列出地网络')
    required=set(ground)|{k for k in nets if k.upper() in
        ('VCC','VDD','VDDA','VDDIO','VDD_SPI','VBUS','VSYS','VBAT','BAT+','USB_5V')
        or re.fullmatch(r'[+-]?V?\d+V\d*',k.upper())}
    if power is None:power=sorted(required)
    need(type(power)==list and len(power)==len(set(power)) and set(power)<=set(nets),'power 必须是已有网名组成的无重复数组')
    need(required<=set(power),'power 缺少电源或地网络 '+str(sorted(required-set(power))))
    rows=fetch(requests,cache,session,refresh)
    raw_digest=digest(rows)
    hashes=[]
    if evidence:
        rows,hashes=origin.enrich(rows,evidence)
    final={}
    for ref,p in parts.items():
        ident=identities[ref]
        row=rows[ident['lcsc']]
        check_geometry(row,ref,byref[ref],ident)
        if type(p['pins'])==list:
            gnames={q['pinNumber']:q['pinName'] for q in row['geom']['pins']}
            for pin in p['pins']:
                n=str(pin['number'])
                if 'libraryName' in pin:need(pin['libraryName']==gnames[n],f'{ref}.{n} 官方脚名已变化')
        fit=field(p.get('fit','装配'),f'{ref} 装配')
        bom=p.get('bom',fit not in ('DNP','仅焊盘'))
        pcb=p.get('pcb',True)
        need(type(bom)==type(pcb)==bool,f'{ref} bom 和 pcb 须使用 JSON 布尔值')
        value=field(p.get('display',p.get('value',row['model'])),f'{ref} 图面标注')
        final[ref]={k:row[k] for k in ('lcsc','model','library','device','symbol','footprint','geom')}
        final[ref].update(value=value,pins=byref[ref],fit=fit,bom=bom,pcb=pcb,**_identity(row))
        for selection in (data.get('devices',{}).get(ident['lcsc'],{}),p):
            for attr in ('manufacturerPart','libraryName','libraryValue'):
                if selection.get(attr):
                    need(selection[attr]==final[ref][attr],
                         f'{ref} {attr} 与声明不符或无可核对属性，请刷新库或提供对应 .esch2 存档')
        if not pcb:final[ref]['nonPcbReason']=field(p.get('nonPcbReason'),f'{ref} 需填写不转 PCB 的理由')
        if 'caption' in p:final[ref]['caption']=field(p['caption'],f'{ref} 图面备注')
    return dict(name=name,power=power,ground=ground,modules=modules,components=final,
                sourceDigest=digest(data),libraryDigest=raw_digest,identityDigest=digest(rows),
                evidenceSHA256=hashes,identityReport=_identity_report(final,parts))

def main():
    parser=argparse.ArgumentParser(description='从已核实电路表和官方库生成几何与位号严格对应的输入')
    parser.add_argument('source',type=Path,help='输入电路 JSON')
    parser.add_argument('output',type=Path,help='输出规范化 JSON')
    parser.add_argument('--cache',type=Path,help='官方库缓存。已有缓存且器件齐全时可离线执行')
    parser.add_argument('--evidence',type=Path,action='append',help='只读引用同源原生 .esch2 的器件属性，可重复传入')
    parser.add_argument('--session',help='立创 EDA CLI 会话 ID，仅用于查询官方库')
    parser.add_argument('--refresh',action='store_true',help='重新读取本次使用的全部器件')
    args=parser.parse_args()
    try:
        paths=[p.resolve() for p in (args.source,args.output,args.cache,*(args.evidence or [])) if p]
        need(len(paths)==len(set(paths)),'电路、缓存、输出必须是三个独立文件')
        out=prepare(read(args.source),args.cache,args.session,args.refresh,args.evidence)
        write(args.output,out)
        c=out['components']
        ok=not out['identityReport']['errors']
        print(json.dumps(dict(ok=ok,parts=len(c),pins=sum(len(p['pins']) for p in c.values()),modules=len(out['modules']),
                              output=str(args.output),identityReport=out['identityReport']),ensure_ascii=False))
        return 0 if ok else 1
    except (ValueError,KeyError,TypeError,AttributeError,RuntimeError,subprocess.SubprocessError,OSError) as error:
        print(json.dumps(dict(ok=False,error=str(error)),ensure_ascii=False),file=sys.stderr)
        return 1

if __name__=='__main__':
    raise SystemExit(main())
