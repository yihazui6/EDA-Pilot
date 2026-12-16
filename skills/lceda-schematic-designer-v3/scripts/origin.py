"""Read EPRJ3 metadata without trusting cached device names as manufacturer parts."""
from pathlib import Path
import hashlib
import json
import re

RATINGS = ('Tolerance','Voltage Rating','Power(Watts)','Temperature Coefficient',
           'Voltage - Supply','Current Rating','Charge Current - Max',
           'Charging Saturation Voltage','DC Resistance(DCR)','Operating Temperature')


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError('工程对象字段重复 '+key)
        out[key] = value
    return out


def _archive(src):
    raw = Path(src).read_bytes()
    index, docs, pages = {}, set(), []
    current = None
    for line in raw.decode('utf-8-sig').splitlines():
        if not line:
            continue
        left,right = line.split('||',1)
        header = json.loads(left,object_pairs_hook=_unique)
        right = right.removesuffix('|')
        if header['type']=='DOCHEAD':
            h = json.loads(right,object_pairs_hook=_unique)
            current = h['docType'],h['uuid']
            if current in docs:
                raise ValueError('存在重复的工程文档编号')
            docs.add(current)
            if current[0]=='SCH_PAGE':
                pages.append(current[1])
        elif header['type']=='META' and header.get('id')=='META' and current:
            if right:
                index[current] = json.loads(right,object_pairs_hook=_unique)
            else:
                index.pop(current,None)
    if len(pages)!=1 or not pages[0]:
        raise ValueError('需要一份可独立辨识的原理图页 .esch2')
    return pages[0],index,hashlib.sha256(raw).hexdigest()


def _src(index, kind, cache):
    return index.get((kind,cache),{}).get('source')


def lifecycle(name,source):
    if re.search(r'停产|已下架|不推荐.*新设计|\b(?:EOL|NRND|obsolete|discontinued)\b',name,re.I):
        return 'flagged'
    return 'unknown' if source=='legacy' or not name else 'unreported'


def _str(value):
    return str(value).strip() if value is not None else ''


def _properties(meta):
    attrs = meta['attributes']
    out = {'libraryName':_str(meta.get('title')),
           'metadataSource':'archive',
           'ratings':{k:_str(attrs[k]) for k in RATINGS if attrs.get(k)}}
    for dest,attr in (('manufacturerPart','Manufacturer Part'),('manufacturer','Manufacturer'),
                      ('libraryPartName','LCSC Part Name'),('libraryValue','Value'),
                      ('package','Supplier Footprint')):
        out[dest] = _str(attrs.get(attr))
    out['lifecycle'] = lifecycle(out['libraryPartName'],'archive')
    return out


def enrich(rows,evidence):
    """Return a fresh mapping and SHA-256 list. Never overwrite an official snapshot."""
    if isinstance(evidence,(str,Path)):
        evidence = [evidence]
    if not isinstance(evidence,(list,tuple)) or not evidence:
        raise ValueError('库属性佐证需要非空的 .esch2 路径或路径数组')
    updated, hashes = dict(rows), []
    by_source = {row['device']+'|'+row['library']:k for k,row in rows.items()}
    if len(by_source)!=len(rows):
        raise ValueError('同一原始器件对应多个料号，无法合并属性')
    matched = set()
    for src in evidence:
        _,index,sha = _archive(src)
        hashes.append(sha)
        for (kind,uid), meta in index.items():
            if kind!='DEVICE':
                continue
            attrs = meta.get('attributes') or {}
            code = attrs.get('Supplier Part')
            origin = meta.get('source')
            if code not in rows and origin not in by_source:
                continue
            if not code or by_source.get(origin)!=code:
                raise ValueError(f'{code} 存档器件来源与官方库料号不一致，停止合并')
            row = updated[code]
            for field in ('Symbol','Footprint'):
                source = _src(index,field.upper(),attrs.get(field))
                if source!=row[field.lower()]+'|'+row['library']:
                    raise ValueError(f'{code} 存档 {field} 及所属库与官方缓存不一致')
            part = _properties(meta)
            names = {part['manufacturerPart'],part['libraryName']} - {''}
            if row['model'] not in names:
                raise ValueError(f'{code} 原库标识 {row["model"]} 与存档不符，核实对应版本')
            if row.get('package') and part['package'] and row['package']!=part['package']:
                raise ValueError(f'{code} 存档封装与缓存不一致')
            if row.get('metadataSource') in ('official','archive'):
                for key in ('manufacturer','manufacturerPart','libraryName','libraryValue',
                            'libraryPartName','ratings'):
                    if row.get(key)!=part.get(key):
                        raise ValueError(f'{code} 存档 {key} 与已有证据有差异，需分别审核')
            else:
                if not part['package']:
                    part['package'] = row.get('package','')
                updated[code] = {**row,**part}
            matched.add(code)
    if rows and not matched:
        raise ValueError('给定存档和所查器件没有共同的官方身份')
    return updated,sorted(set(hashes))


def trace(plan,snapshot,source):
    """Always return a diagnostic record, including malformed or mismatched archives."""
    result = dict(ok=False,matched=0,errors=[],page=None,sha256=None)
    try:
        page,index,sha = _archive(source)
        result.update(page=page,sha256=sha)
        snap=snapshot.get('value',snapshot)
        if page!=snap['doc']['uuid']:
            raise ValueError('页面 UUID 不匹配')
        net=snap['net']
        if isinstance(net,str):
            net=json.loads(net.lstrip('\ufeff'),object_pairs_hook=_unique)
        props={c['props']['Designator']:c['props'] for c in net['components'].values()}
        if (not props or len(props)!=len(net['components']) or len(props)!=len(plan['parts'])
                or set(props)!={j['r'] for j in plan['parts']}):
            raise ValueError('回读位号与原图不符')
        for p in plan['parts']:
            r=p['r']
            for key,short in (('Symbol','s'),('Device','d'),('Footprint','f')):
                cache=props[r][key]
                actual=_src(index,key.upper(),cache)
                expected=p[short]+'|'+p['lib']
                if actual==expected:
                    result['matched']+=1
                else:
                    result['errors'].append(dict(ref=r,kind=key,id=cache,actual=actual,expected=expected))
        result['ok']=not result['errors']
    except (KeyError,IndexError,AttributeError,ValueError,TypeError,UnicodeError,
            OSError,RecursionError,ArithmeticError) as e:
        result['errors'].append(dict(kind='archive',message=f'{type(e).__name__} {str(e)[:240]}'))
    return result
