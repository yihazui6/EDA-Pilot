"""Offline design evidence and owner-reviewed reminders. No network or EDA writes."""
import argparse
from collections import Counter
import hashlib
import json
from contextlib import closing
from pilot_paths import memory_home
from pathlib import Path
import sqlite3
import sys


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(rows, key):
    result = {}
    for row in rows:
        name = key(row)
        require(isinstance(name, str) and name.strip() and name not in result, f'标识缺失或重复 {name}')
        result[name] = row
    return result


def schematic(data):
    doc = data['doc']
    net = data['net']
    if isinstance(net, str):
        net = json.loads(net)
    identity = [doc['parentProjectUuid'], doc['uuid']]
    require(all(isinstance(x,str) and x.strip() for x in identity) and net.get('projectId', identity[0]) == identity[0], '网表工程不一致')
    parts = unique(data['parts'], lambda p: p['ref'])
    listing = unique(net['components'].values(), lambda p: p['props']['Designator'])
    require(parts and parts.keys() == listing.keys(), '单页与网表位号不一致')
    facts, issues, codes = {}, [], []
    for ref, part in parts.items():
        info, entry = part['info'], listing[ref]
        props = entry['props']
        listed, native_code = props.get('Supplier Part'), info.get('SupplierId')
        require(not listed or not native_code or listed == native_code,
                f'{ref} 网表料号 {listed} 与原生料号 {native_code} 不一致')
        code = listed or native_code
        if code:
            codes.append(code)
        facts['位置/'+ref] = [info['X'], info['Y'], info['Rotation'], info.get('Mirror')]
        facts['物料/'+ref] = [code, props.get('Value'), props.get('FootprintName'),
                            props.get('DeviceName'), props.get('Add into BOM'), props.get('Convert to PCB')]
        mapped = entry['pinInfoMap']
        pins = unique(mapped.items(), lambda item: str(item[1].get('number', item[0])))
        require(pins and pins.keys() == part['nc'].keys(), ref+' 脚号或 NC 信息不完整')
        for pin, (_, row) in pins.items():
            name, nc = row['net'], part['nc'][pin]
            require(isinstance(nc, bool) and isinstance(name, str), '未知连接状态')
            key = ref+'.'+pin
            facts['连接/'+key] = [name, nc]
            # Keep resolved pins compatible with existing two-field snapshots.
            if row.get('netUnresolved'):
                facts['连接/'+key].append({'netUnresolved': True})
                issues.append(key+' 网络未解析')
            if nc and name:
                issues.append(key+' 同时有网络和 NC 标记，核查原生网表')
            elif not nc and not name:
                issues.append(key+' 无网且未标 NC，核查引脚用途')
    drc = data.get('drc')
    if isinstance(drc, list):
        for item in drc:
            issues.append('DRC '+str(item.get('rule', '?'))+' '+encode(item.get('primitives', [])))
    else:
        issues.append('缺少有效 DRC 结果')
    for key, fields in [('wires', ('Net','Line')), ('texts', ('Content','X','Y','Rotation','FontSize')),
                        ('rectangles', ('TopLeftX','TopLeftY','Width','Height'))]:
        primitives = unique(data.get(key, []), lambda row: row.get('PrimitiveId'))
        for primitive_id, row in primitives.items():
            facts[key+'/'+primitive_id] = [row.get(k) for k in fields]
    return dict(kind='sch', identity=identity, facts=facts, issues=sorted(issues), codes=sorted(set(codes)))


def pcb(data, board):
    require(board and board.strip(), 'geom.json 无工程身份，必须指定 --board 稳定板号')
    parts = unique(data['comps'], lambda p: p['d'])
    require(parts, '空 PCB')
    facts, issues = {}, []
    for ref, part in parts.items():
        facts['位置/'+ref] = [part[k] for k in ('x','y','r','l')]
        pads = {}
        for pad in part['pads']:
            pads.setdefault(str(pad['n']), []).append(pad.get('net') or '')
        for num, names in pads.items():
            facts['焊盘/'+ref+'.'+num] = sorted(names)
            if len(set(names)) > 1:
                issues.append(ref+'.'+num+' 同号焊盘网络不同，需复核')
    for group in ('tracks','arcs','vias','pours'):
        for key, row in unique(data[group], lambda x: x['id']).items():
            facts[group+'/'+key] = {k:v for k,v in row.items() if k != 'id'}
            if group in ('tracks','arcs') and row['w'] <= 0:
                issues.append(group+'/'+key+' 线宽非正')
    return dict(kind='pcb', identity=[board], facts=facts, issues=sorted(issues), codes=[])


def normalize(data, board=None):
    require(board is None or 'comps' in data, '--board 仅用于 PCB geom.json')
    return pcb(data, board) if 'comps' in data else schematic(data)


def compare(old, new):
    require((old['kind'], old['identity']) == (new['kind'], new['identity']), '工程、页面或板号不匹配')
    a, b = old['facts'], new['facts']
    if old['kind'] == 'pcb':
        require(any(k.startswith('位置/') for k in a.keys() & b.keys()), '两板无共同位号')
    changes = []
    for key in sorted(a.keys() | b.keys()):
        if a.get(key) != b.get(key):
            changes.append(dict(item=key, before=a.get(key), after=b.get(key)))
    counts = Counter(c['item'].split('/')[0] for c in changes)
    before, after = Counter(old['issues']), Counter(new['issues'])
    summary = [f'{k}变化 {v} 项' for k,v in counts.items()]
    if counts.keys() & {'连接','焊盘','物料'}:
        summary.append('逐脚核对原始需求和锁定网表，不能从修改推断设计意图')
    if counts.keys() & {'位置','tracks','arcs','vias','pours'}:
        summary.append('复核相邻器件、间距与回流路径，不能照搬坐标')
    if after-before:
        summary.append('出现新检查项，优先排查回归')
    if before-after:
        summary.append('有检查项消失，核实是否修复或仅因删件、改名、规则变化')
    candidates = []
    for change in changes:
        item = change['item']
        if item.startswith(('连接/','焊盘/')):
            candidates.append(f"{item} 从 {encode(change['before'])} 变为 {encode(change['after'])}。"
                              "对照独立网表区分纠错、需求变化和误接，下次在锁定前复核此脚。")
    for issue in sorted(set(after)):
        candidates.append('复核 '+issue+'，对照需求、数据手册和原生检查结果，记录可复现条件。')
    return dict(summary=summary or ['跟踪项无变化'], changes=changes, candidates=candidates,
                added=list((after-before).elements()), disappeared=list((before-after).elements()),
                remaining=list((before & after).elements()))


def database(readonly=False):
    folder = memory_home()
    if readonly:
        path = folder/'evidence.sqlite3'
        db = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=10)
        db.row_factory = sqlite3.Row
        return db
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder/'evidence.sqlite3', timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS samples(id TEXT PRIMARY KEY, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS cases_log(id TEXT PRIMARY KEY, base TEXT, latest TEXT,
            summary TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY, case_id TEXT, kind TEXT,
            scope TEXT, advice TEXT, evidence TEXT, active INTEGER DEFAULT 1,
            created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS hypotheses(case_id TEXT, note TEXT, PRIMARY KEY(case_id,note));
    """)
    return db


def capture(db, sample, base=None):
    key = digest(sample)
    previous = sample
    if base:
        row = db.execute('SELECT data FROM samples WHERE id=?', (base,)).fetchone()
        require(row, '基线不存在')
        previous = json.loads(row[0])
    report = compare(previous, sample)
    case = digest([base or key, key])
    with db:
        db.execute('INSERT OR IGNORE INTO samples VALUES (?,?)', (key,encode(sample)))
        db.execute('INSERT OR IGNORE INTO cases_log(id,base,latest,summary) VALUES (?,?,?,?)',
                   (case,base or key,key,encode(report)))
    return dict(sample=key, case=case, **report)


def approve(db, case, advice, evidence, code=None):
    row = db.execute('SELECT data FROM samples JOIN cases_log ON samples.id=latest WHERE cases_log.id=?',
                     (case,)).fetchone()
    require(row and advice.strip() and evidence.strip(), '需存在的案例、审核意见与验证依据')
    sample = json.loads(row[0])
    require(code is None or code in sample['codes'], '引用料号必须出现在当前原理图中')
    scope = 'code:'+code if code else 'project:'+digest(sample['identity'])
    with db:
        cur = db.execute('INSERT INTO reviews(case_id,kind,scope,advice,evidence) VALUES (?,?,?,?,?)',
                         (case,sample['kind'],scope,advice,evidence))
    return dict(review=cur.lastrowid, scope=scope)


def recall(db, kind, codes=(), identity=None):
    scopes = {'code:'+c for c in codes if c}
    if identity:
        scopes.add('project:'+digest(identity))
    return [dict(r) for r in db.execute('SELECT * FROM reviews WHERE active=1 AND kind=? ORDER BY id DESC',
                                        (kind,)) if r['scope'] in scopes]


def live_snapshot(folder, session, out):
    import native
    import shutil
    import re
    exe = shutil.which('lceda-pro')
    require(exe and re.fullmatch('[A-Za-z0-9_-]{8,100}',session), 'CLI 或会话无效')
    ctx = load(folder/'target.json')
    original = normalize(load(folder/'snapshot.json'))
    require(original['identity'] == [ctx['pid'],ctx['page']], '目标记录与基线不一致')
    out.mkdir(parents=True, exist_ok=False)
    js = (native.ASSETS/'observe.js').read_text(encoding='utf8')
    script = out/'observe.js'
    script.write_text('const cfg=JSON.parse('+json.dumps(encode(ctx))+');\n'+js,encoding='utf8')
    result = native._cli(exe,['invoke','--session',session,'--timeout','120000',
                              '--code-file',str(script)],150)
    require(result.get('ok') is True, str(result.get('error','回读失败')))
    snap = result['value']
    current = normalize(snap)
    require(current['identity'] == original['identity'], '回读目标不一致')
    (out/'snapshot.json').write_text(encode(snap),encoding='utf8')
    return current


def main(argv=None):
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('capture')
    p.add_argument('file')
    p.add_argument('--board')
    p.add_argument('--base')
    p = sub.add_parser('compare')
    p.add_argument('before', type=Path)
    p.add_argument('after', type=Path)
    p.add_argument('--board')
    p = sub.add_parser('observe')
    p.add_argument('folder', type=Path)
    p.add_argument('session')
    p.add_argument('out', type=Path)
    p = sub.add_parser('note')
    p.add_argument('case')
    p.add_argument('hypothesis')
    p = sub.add_parser('approve')
    p.add_argument('case')
    p.add_argument('--advice', required=True)
    p.add_argument('--evidence', required=True)
    p.add_argument('--code')
    p = sub.add_parser('recall')
    p.add_argument('--code', action='append', default=[])
    p.add_argument('--board')
    p.add_argument('--page', nargs=2, metavar=('PROJECT','PAGE'))
    p = sub.add_parser('revoke')
    p.add_argument('id', type=int)
    p = sub.add_parser('show')
    p.add_argument('case')
    sub.add_parser('history')
    sub.add_parser('pending', help='只读列出有待审线索且从未审核的案例')
    args = parser.parse_args(argv)
    for field in ('board','page','code'):
        value = getattr(args,field,None)
        if value is not None:
            require(all(x.strip() for x in (value if isinstance(value,list) else [value])),
                    '板号、工程、页面和料号不可留空')
    require(not (getattr(args,'board',None) and (getattr(args,'page',None) or getattr(args,'code',None))),
            'PCB 板号不能与原理图页面或料号混用')
    readonly = args.cmd in ('pending','recall','history','show')
    if readonly and not (memory_home()/'evidence.sqlite3').exists() and args.cmd != 'show':
        return []
    with closing(database(readonly)) as db:
        return execute(db, args)


def execute(db, args):
    if args.cmd in ('compare','observe'):
        if args.cmd == 'observe':
            before = normalize(load(args.folder/'snapshot.json'))
            after = live_snapshot(args.folder,args.session,args.out)
        else:
            before = normalize(load(args.before),args.board)
            after = normalize(load(args.after),args.board)
        compare(before,after)
        base = capture(db,before)['sample']
        return capture(db,after,base)
    if args.cmd == 'note':
        require(args.hypothesis.strip() and db.execute('SELECT 1 FROM cases_log WHERE id=?',
                (args.case,)).fetchone(), '案例或假设无效')
        with db:
            db.execute('INSERT OR IGNORE INTO hypotheses VALUES (?,?)',(args.case,args.hypothesis))
        return dict(case=args.case, status='待验证')
    if args.cmd == 'capture':
        return capture(db,normalize(load(args.file),args.board),args.base)
    if args.cmd == 'approve':
        return approve(db,args.case,args.advice,args.evidence,args.code)
    if args.cmd == 'recall':
        return recall(db,'pcb' if args.board else 'sch',args.code,[args.board] if args.board else args.page)
    if args.cmd == 'revoke':
        with db:
            require(db.execute('UPDATE reviews SET active=0 WHERE id=? AND active=1',(args.id,)).rowcount,
                    '找不到有效审核记录')
        return dict(revoked=args.id)
    if args.cmd == 'pending':
        result = []
        for row in db.execute("""
          SELECT c.id, c.created, c.summary, s.data,
            (SELECT count(*) FROM hypotheses h WHERE h.case_id=c.id) AS notes
          FROM cases_log c JOIN samples s ON c.latest=s.id
          WHERE NOT EXISTS (SELECT 1 FROM reviews r WHERE r.case_id=c.id)
          ORDER BY c.rowid DESC"""):
            report = json.loads(row['summary'])
            sample = json.loads(row['data'])
            count = len(report.get('candidates',[]))
            if count or row['notes'] or report.get('changes') or sample.get('issues'):
                result.append(dict(case=row['id'],kind=sample['kind'],created=row['created'],
                                   notes=row['notes'],candidates=count,summary=report['summary']))
        return result
    if args.cmd == 'history':
        return [dict(r) for r in db.execute('SELECT id,base,latest,created FROM cases_log ORDER BY rowid DESC')]
    row = db.execute('SELECT summary FROM cases_log WHERE id=?',(args.case,)).fetchone()
    require(row, '案例不存在')
    notes = db.execute('SELECT note FROM hypotheses WHERE case_id=?',(args.case,))
    reviews = db.execute('SELECT * FROM reviews WHERE case_id=?',(args.case,))
    return dict(**json.loads(row[0]), hypotheses=[r[0] for r in notes], reviews=[dict(r) for r in reviews])


if __name__ == '__main__':
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except Exception as exc:
        sys.exit(str(exc))
