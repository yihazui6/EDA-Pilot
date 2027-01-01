"""Pure offline comparison of a V2/V3 plan and a 10_reopen snapshot.

No host calls, filesystem access or substitutions by position. Short cached
library IDs are checked for internal consistency, never expanded by guessing.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import gpio_labels
from decimal import Decimal
from itertools import pairwise
import json
import math
import re


def _eq(actual, expected):
    return type(actual) in (int, float) and abs(actual - expected) < 0.001


def _at(row, x, y):
    return _eq(row.get('X'), x) and _eq(row.get('Y'), y)


def _geometry(lines):
    """Canonical covered intervals. Preserve gaps and turns, ignore direction and splits."""
    if not lines:
        raise ValueError('空线岛')
    if not isinstance(lines[0], (list, tuple)):
        # lceda-pro Line is flat independent quads. Grouping all points as a
        # polyline here would invent spurious bridges between branch segments.
        if len(lines) % 4:
            raise ValueError('导线缺少完整的四坐标线段')
        lines = [lines[i:i+4] for i in range(0, len(lines), 4)]
    runs = defaultdict(list)
    count = 0
    for line in lines:
        if len(line) < 4 or len(line) % 2:
            raise ValueError('导线坐标个数无效')
        if any(type(z) not in (int, float) or not math.isfinite(z) or
               not _eq(z, round(z)) for z in line):
            raise ValueError('导线含非整数原生坐标')
        pts = list(zip(map(round, line[::2]), map(round, line[1::2])))
        for (x, y), (u, v) in pairwise(pts):
            if (x == u) == (y == v):
                raise ValueError(f'斜线或零长线 {(x, y, u, v)}')
            axis, fixed, a, b = ('V', x, y, v) if x == u else ('H', y, x, u)
            runs[axis, fixed].append((min(a, b), max(a, b)))
            count += 1
    out = []
    for key, spans in sorted(runs.items()):
        merged = []
        for a, b in sorted(spans):
            if merged and a < merged[-1][1]:
                raise ValueError(f'同一线岛存在重叠线段 {key}, {a}–{b}')
            if merged and a == merged[-1][1]:
                merged[-1] = merged[-1][0], b
            else:
                merged.append((a, b))
        out.extend((*key, a, b) for a, b in merged)
    return tuple(out), count


def _quantity(ref, raw):
    """Only parse a single, unambiguous rated quantity, never display prose."""
    unit = {'C':'F', 'R':'Ω', 'L':'H', 'Y':'Hz', 'X':'Hz'}.get(
        re.sub(r'\d.*$', '', ref).upper())
    if not unit or not isinstance(raw, str):
        return None
    text = raw.strip().replace('µ','u').replace('μ','u')
    match = re.fullmatch(r'(\d+(?:\.\d+)?)\s*([pnumkKMG]?)\s*(Ω|ohm|Ohm|R|H|F|Hz)?', text)
    if not match:
        return None
    suffix = match[3]
    if suffix in ('ohm','Ohm','R') or (not suffix and unit == 'Ω'):
        suffix = 'Ω'
    if suffix != unit:
        return None
    scale = {'p':-12, 'n':-9, 'u':-6, 'm':-3, '':0, 'k':3, 'K':3, 'M':6, 'G':9}
    return Decimal(match[1]).scaleb(scale[match[2]])


def _attr(row, value, x, y, align, size):
    return (row.get('Value') == value and row.get('ValueVisible') is True
            and not row.get('KeyVisible') and _at(row, x, y)
            and row.get('Rotation') in (0, None) and row.get('AlignMode') == align
            and _eq(row.get('FontSize'), size))


def _text_width(text):
    return sum(1 if ord(c) >= 0x2e80 else .31 if c in 'il.: ' else .64 for c in text)


def _check_sheet(plan, snapshot, check, stats):
    sheets = snapshot['misc']
    stats.update(rectangles=len(snapshot['rectangles']), texts=len(snapshot['texts']),
                 frames=len(plan['frames']))
    check(len(sheets) == 1, '原生图框数量不为一')
    if sheets:
        sheet = sheets[0]
        props = sheet['props']
        check(sheet.get('ComponentType') == 'sheet' and _at(sheet, 0, 0), '图框类型或原点不符')
        for key in ('Width', 'Height'):
            check(_eq(float(props[key]), plan[key.lower()]), '图框尺寸不符 ' + key)
        for key in ('Size', 'Page Size'):
            check(props.get(key) == plan['sheet'], '图签纸张不符 ' + key)

    # Independent expected objects for the native 09_drawing template.
    rects = [(32, 185, 6, 143)]
    texts = [(56, 165, plan['name'], 2)]
    for i, f in enumerate(plan['frames'], 1):
        x, y, w, h = f['x'], f['y'], f['w'], f['h']
        title, info = f['title'], f.get('info') or ''
        rects.extend([(x, y, w, h), (x+1, y-1, w-2, 34), (x, y, 42, 36)])
        texts.append((x+21, y-18, str(i).zfill(2), 5))
        if info and _text_width(title)*15 + _text_width(info)*10.5 + 12 > max(36, w-84):
            texts.extend([(x+54, y-11, title, 2), (x+54, y-26, info, 2)])
        else:
            texts.append((x+55, y-18, title, 2))
            if info:
                texts.append((x+w-15, y-18, info, 8))
    texts.extend((n['x'], n['y'], n['text'], 5) for n in plan.get('notes', []) if n['text'])
    texts.extend((57, 124-i*28, text, 2)
                 for i, text in enumerate(plan.get('footer', [])[:3]) if text)
    real_boxes = Counter((r['TopLeftX'], r['TopLeftY'], r['Width'], r['Height'])
                         for r in snapshot['rectangles'])
    real_text = Counter((r['X'], r['Y'], r['Content'], r['AlignMode']) for r in snapshot['texts'])
    for key, expected, got in [('矩形', Counter(rects), real_boxes), ('文字', Counter(texts), real_text)]:
        check(expected == got, f'{key}内容、位置或数量变化，缺失 {list(expected-got)[:3]}，额外 {list(got-expected)[:3]}')
    check(all(t.get('Rotation') in (None, 0) for t in snapshot['texts']), '标题或说明旋转角有变化')


def _check_wires(plan, snapshot, check, stats):
    actual, flags = {}, {}
    segs = labels = matched = power_labels = 0
    for w in snapshot['wires']:
        key, count = _geometry(w['Line'])
        segs += count
        check(key not in actual, f'原生重复线岛 {w["Net"]} {key[0]}')
        actual[key] = w
    for f in snapshot['symbols']:
        pt = f['X'], f['Y']
        check(pt not in flags, f'同一点有重复电源标记 {pt}')
        flags[pt] = f

    expected_wires = gpio_labels.expand(plan['wires'])
    shorts = 0
    for i, item in enumerate(expected_wires):
        if item.get('short'):
            x,y = item['short']
            short = flags.pop((x,y),None) or {}
            points = [(pin.get('X'),pin.get('Y')) for pin in short.get('pins', [])]
            check(short.get('ComponentType')=='short_symbol' and len(points)==2
                  and set(points)=={(x-10,y),(x+10,y)}, f"缺失或错位的短接符 {item['n']} {(x,y)}")
            shorts += int(short.get('ComponentType')=='short_symbol')
        name = item['n']
        key, _ = _geometry(item['path'])
        label = f'线岛 {i} {name} {key[0]}'
        got = actual.pop(key, None)
        check(got is not None, f'{label} 未匹配真实路径')
        if got is None:
            continue
        matched += 1
        check(got['Net'] == name, f'{label} 实际网名 {got["Net"]}')
        attrs = [a for a in got['attrs'] if a['Key'] in ('Name','NET')]
        check(len(attrs) == 1 and attrs[0]['Value'] == name, f'{label} 网名属性重复、缺失或不符')
        attr = attrs[0] if attrs else {}
        text, flag = item.get('text'), item.get('flag')
        check(bool(text) != bool(flag), f'{label} 计划缺少或重复指定网名与符号')
        expected = ('ground' if name in plan.get('ground',['GND']) else 'power') if name in plan['power'] else None
        check((flag[2] if flag else None) == expected, f'{label} 标注与网络类别不符')
        if text:
            if snapshot.get('netLabelStyle')=='default':
                x,y,align = item.get('labelAnchor',text[:3])
                valid = (attr.get('ValueVisible') is True and not attr.get('KeyVisible')
                         and _at(attr,x,y) and attr.get('AlignMode')==align and attr.get('Rotation') in (None,0)
                         and not any(attr.get(k) for k in ('FontSize','Color','Bold','FontFamily')))
            else:  # Preserve checks against historical snapshots.
                valid = _attr(attr, name, *text)
            check(valid, f'{label} 网名可见性、位置或样式不符', 'drawing')
            labels += int(attr.get('ValueVisible') is True and expected is None)
        power_labels += int(expected is not None and attr.get('ValueVisible') is True)
        if flag:
            check(attr.get('ValueVisible') is False and not attr.get('KeyVisible'),
                  f'{label} 电源线岛上有额外可见网名', 'drawing')
            x, y, kind = flag
            f = flags.pop((x, y), None)
            check(f is not None, f'{label} 缺电源符号 {(x, y)}')
            if not f:
                continue
            check(f.get('ComponentType') == 'netflag' and f.get('Name') == f.get('Net') == name,
                  f'{label} 电源符号名称或网名不符')
            typ = f.get('Symbol', {}).get('name', '').lower().split('-')[0]
            check(kind in ('power', 'ground') and typ == kind and f['Rotation'] % 360 == 0
                  and f['Mirror'] is False, f'{label} 电源符号类型、旋转或镜像不符')
            if kind == 'power':
                check(any(a.get('ValueVisible') and a['Key'] in ('Name', 'NET')
                          and a.get('Value') == name for a in f['attrs']), f'{label} 电源名称不可见', 'drawing')
    check(not actual, f'多余或路径不同的线岛 {len(actual)} 个，示例 {[w["Net"] for w in list(actual.values())[:5]]}')
    check(not flags, f'多余电源标记 {len(flags)} 个，示例 {list(flags)[:5]}')
    stats.update(wires=len(snapshot['wires']), segments=segs, comparedWires=matched,
                 flags=len(snapshot['symbols'])-shorts, shorts=shorts, signalLabels=labels, powerLabels=power_labels)


def _index(items, key, group, check):
    out = {}
    for row in items:
        k = key(row)
        check(isinstance(k, str) and bool(k.strip()) and k not in out, f'{group} 键缺失或重复 {k!r}')
        out[k] = row
    return out


def _same_keys(expected, got, group, check):
    missing, extra = expected.keys() - got.keys(), got.keys() - expected.keys()
    check(not missing and not extra, f'{group} 缺失 {sorted(missing)}，多余 {sorted(extra)}')


def _manufacturer(ref, expected, info, props, check, limits):
    """Reconcile supplier-qualified MPN values without converting library titles to MPNs."""
    api, net = info.get('ManufacturerId') or '', props.get('Manufacturer Part') or ''
    promised = expected.get('manufacturerPart') or ''
    if not api or not net:
        limits['missingManufacturer'].append(ref)
        check(not promised and not (api or net),
              f'{ref} 缺少制造商型号属性，计划 {promised!r}，原生 {api!r}，网表 {net!r}', 'attribute')
        return
    if api!=net:
        check(False,f'{ref} 原生和网表制造商型号不一致 {api!r} / {net!r}', 'material')
    elif promised:
        check(api==promised, f'{ref} 制造商型号变化 {api!r} / {promised!r}', 'material')
    elif expected.get('metadataSource','legacy')=='legacy':
        # V2 model is an opaque identifier. A disagreement requires review, not
        # an unsupported assertion that the old identifier was a manufacturer part.
        old = expected.get('model')
        check(not old or api==old,
              f'{ref} 制造商型号与旧版库标识不一致，请按料号核对 {api!r} / {old!r}', 'attribute')
    else:
        limits['unconfirmedManufacturer'].append(ref)


def _check_parts(plan, snapshot, net, check, stats, limits):
    expected = _index(plan['parts'], lambda p:p['r'], '计划位号', check)
    parts = _index(snapshot['parts'], lambda p:p['ref'], '原生位号', check)
    listing = _index(net['components'].values(), lambda p:p['props']['Designator'], '网表位号', check)
    check(bool(expected), '空设计')
    _same_keys(expected, parts, '原生位号', check)
    _same_keys(expected, listing, '网表位号', check)
    identifiers, nets = {}, set()
    bindings = gpio_labels.bindings(plan)
    aliases = dict(bindings.values())
    functions = set(aliases.values())
    representatives = {}
    pins = nc = marker_diff = pin_diff = shifted = omitted = checked = equivalent = 0
    for ref in sorted(expected.keys() & parts.keys() & listing.keys()):
        p, obj, entry = expected[ref], parts[ref], listing[ref]
        props, info = entry['props'], obj['info']
        check(info.get('ComponentType') == 'part' and info['Designator'] == ref, f'{ref} 类型或位号变化')
        check(info['SupplierId'] == props['Supplier Part'] == p['c'], f'{ref} 供应商料号变化')
        _manufacturer(ref,p,info,props,check,limits)
        check(_at(info, p['x'], p['y']) and info['Rotation'] % 360 == p['a']
              and info['Mirror'] is False, f'{ref} 位置、旋转或镜像有变化', 'drawing')
        for api, key, wanted in (('AddIntoBom','Add into BOM',p['bom']),
                                 ('AddIntoPcb','Convert to PCB',p.get('pcb',True))):
            check(info.get(api) is wanted and props.get(key) == ('yes' if wanted else 'no'),
                  f'{ref} {key} 设置不符')
        for api, field, target in [('Component','Device','d'),('Symbol','Symbol','s'),('Footprint','Footprint','f')]:
            item, original = info[api], p[target]
            uid = item['uuid']
            check(uid == props[field] and item['libraryUuid'] == p['lib'],
                  f'{ref} {field} 原生库或网表引用不一致')
            if uid == original:
                checked += 1
            elif re.fullmatch('[0-9a-fA-F]{16}', uid):
                cache = field, item['libraryUuid'], uid
                check(identifiers.setdefault(cache, original) == original, f'{ref} {field} 缓存标识混用')
                limits['cached'].append(f'{ref}.{field}')
            else:
                check(False, f'{ref} {field} 原生 UUID 不符')
        value = props.get('Value')
        official = p.get('libraryValue')
        if official and value!=official:
            actual, wanted = _quantity(ref,value), _quantity(ref,official)
            check(actual is not None and actual==wanted,
                  f'{ref} 库 Value 与原生值不一致 {official!r} / {value!r}',
                  'attribute' if not value else 'material')
        if value in ('', None):
            omitted += 1
        elif value != p.get('val'):
            target = _quantity(ref, p.get('val'))
            if target is None:
                limits['displayOnly'].append(ref)
            elif target != _quantity(ref, value):
                check(False, f'{ref} 原生 Value 与规格不同 {value} / {p.get("val")}')
            else:
                equivalent += 1

        x, y, mode = p['cap']
        align = {'start':2, 'middle':5, 'end':8}[mode]
        attrs = [a for a in obj['attrs'] if a.get('ValueVisible') or a.get('KeyVisible')]
        refs = [a for a in attrs if a['Key'] == 'Designator']
        titles = [a for a in attrs if a['Key'] in ('Name','图面标注')]
        check(len(attrs) == 2 and len(refs) == 1 and _attr(refs[0], ref, x, y+6, align, 10),
              f'{ref} 位号属性、位置有误或存在多余标注', 'drawing')
        check(len(titles) == 1 and _attr(titles[0], p['v'], x, y-6, align, 9.5),
              f'{ref} 原生名称或图面标注不符', 'drawing')

        def electrical(ok,reason):
            check(ok,reason,'electrical')
        actual = _index(obj['pins'], lambda t:str(t['PinNumber']), ref+' 原生引脚', electrical)
        pin_map = entry['pinInfoMap']
        mapped = {}
        for key, row in pin_map.items():
            num = str(row.get('number', key))
            electrical(bool(num) and num not in mapped, f'{ref} 网表脚号重复或缺失 {num}')
            mapped[num] = row
        wanted = p['pins']
        electrical(bool(wanted), f'{ref} 空引脚表')
        for group, rows in [('原生脚号',actual),('原生 NC 脚号',obj['nc']),('网表脚号',mapped)]:
            _same_keys(wanted, rows, ref+' '+group, electrical)
        for num, (px, py, name) in wanted.items():
            link = mapped.get(num, {})
            endpoint = actual.get(num, {})
            netname = link.get('net')
            pins += 1
            if not _at(endpoint, px, py):
                shifted += 1
                check(False, f'{ref}.{num} 端点坐标不符', 'drawing')
            if endpoint.get('NoConnected') is True:
                nc += 1
            if endpoint.get('NoConnected') is not (name is None) or obj['nc'].get(num) is not (name is None):
                marker_diff += 1
                electrical(False, f'{ref}.{num} 原生 NC 状态不符')
            if netname:
                nets.add(netname)
            mismatched = False
            if (ref,num) in bindings:
                port = bindings[ref,num][0]
                if endpoint.get('PinName') != port:
                    mismatched = True
                    electrical(False, f"{ref}.{num} 原生端口名不符 {endpoint.get('PinName')!r} / {port}")
            if name in functions and representatives.setdefault(name,netname)!=netname:
                mismatched = True
                electrical(False, f'{ref}.{num} {name} 短接符两侧没有合并至同一网络')
            if link.get('netUnresolved') or not isinstance(netname, str) or (aliases.get(netname,netname) or None) != name:
                mismatched = True
                electrical(False, f'{ref}.{num} 逐脚网名差异或未解析 {netname!r} / {name!r}')
            pin_diff += int(mismatched)
    stats.update(parts=len(parts), netlistParts=len(listing), pins=pins, nc=nc, nets=len(nets),
                 pinDifferences=pin_diff, markerDifferences=marker_diff, pinPositionDifferences=shifted,
                 directLibraryIDs=checked, untracedCacheIDs=len(limits['cached']),
                 absentValues=omitted, equivalentValues=equivalent, displayOnlyValues=len(limits['displayOnly']),
                 missingManufacturer=len(limits['missingManufacturer']))


def compare(plan: dict, snapshot: dict) -> dict:
    """Compare raw plan and native snapshot or CLI envelope without side effects."""
    errors, warnings, stats = [], [], {}
    limits = {'cached':[], 'displayOnly':[], 'missingManufacturer':[], 'unconfirmedManufacturer':[]}
    categories = {key:[] for key in ('electrical','material','attribute','drawing','drc','archive')}
    category = 'archive'
    drc_items = []

    def check(ok, reason, kind=None):
        if not ok:
            errors.append(reason)
            categories[kind or category].append(reason)

    try:
        if 'ok' in snapshot:
            check(snapshot['ok'] is True, '原生 CLI 回读失败')
            snapshot = snapshot['value']
        check(snapshot.get('saved') is True and snapshot.get('closed') is True, '缺少保存及关闭成功记录')
        check(snapshot.get('svg', '').lstrip().startswith('<svg'), '缺少重开后的原生 SVG')
        doc, info = snapshot['doc'], snapshot['info']
        check(bool(doc['uuid']) and len(info['page']) == 1 and doc['uuid'] == info['page'][0]['uuid']
              and doc['tabId'] == snapshot['activeTab'], '重开页面与活动文档不符')
        drc = snapshot.get('drc')
        stats['drc'] = len(drc) if isinstance(drc, list) else None
        if isinstance(drc,list):
            drc_items.extend(drc)
            for row in drc:
                rule = row.get('rule','') if isinstance(row,dict) else ''
                tip = '，请核对器件编号、型号与官方库属性' if rule=='ATTRMATCHCODE' else ''
                check(False, f'原生严格 DRC 未通过 {str(row)[:320]}{tip}', 'drc')
        else:
            check(False, f'原生严格 DRC 未返回有效结果 {str(drc)[:320]}','drc')
        net = snapshot['net']
        if isinstance(net, str):
            net = json.loads(net.lstrip('\ufeff'))
        check(bool(doc['parentProjectUuid']) and
              doc['parentProjectUuid'] == info['parentProjectUuid'] == net['projectId'],
              '图页、工程与网表的工程标识不一致')
        category='material'
        _check_parts(plan, snapshot, net, check, stats, limits)
        category='electrical'
        _check_wires(plan, snapshot, check, stats)
        category='drawing'
        _check_sheet(plan, snapshot, check, stats)
    except (KeyError, IndexError, AttributeError, ValueError, TypeError, ArithmeticError, RecursionError) as exc:
        check(False,f'验收数据不完整或格式错误 {type(exc).__name__} {str(exc)[:300]}','archive')
    if limits['missingManufacturer']:
        warnings.append('缺少厂商料号属性 '+', '.join(limits['missingManufacturer'])+
                        '。请核实原厂型号及贴片信息，库名称不能作为厂商料号的证明。')
    if limits['unconfirmedManufacturer']:
        warnings.append('计划中无独立厂商型号可比较 '+', '.join(limits['unconfirmedManufacturer'])+'。')
    if limits['cached']:
        warnings.append(f'{len(limits["cached"])} 项库对象使用原生缓存短 ID，仅比对页面与网表引用及所属库，未独立追溯源 UUID。')
    if stats.get('absentValues'):
        warnings.append(f'{stats["absentValues"]} 项网表无独立 Value，按料号、型号和可见标注核对。')
    if limits['displayOnly']:
        warnings.append(f'{len(limits["displayOnly"])} 项显示值含说明或型号，未将其解析为额定数值。')
    return dict(ok=not errors, errors=errors, warnings=warnings, stats=stats, limits=limits,
                categories=categories,drcItems=drc_items,
                scope='仅核对计划和重开快照中记录的原生字段。未独立打开工程或测量实际渲染字形，短 ID 来源与样机功能不在结论内。')

