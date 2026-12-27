"""V3 local archive. Python 3.10+, SQLite deserialize for restore."""
import argparse, json, sqlite3, hashlib, re, html
from pathlib import Path
from contextlib import closing

from pilot_paths import library_home
HOME = library_home()
DDL = """
CREATE TABLE archive_info (schema_version INTEGER PRIMARY KEY);
CREATE TABLE documents (
 digest TEXT PRIMARY KEY, kind TEXT NOT NULL, source_path TEXT NOT NULL, body TEXT NOT NULL
);
CREATE TABLE devices (
 library_id TEXT REFERENCES documents(digest), lcsc TEXT, model TEXT, details TEXT NOT NULL,
 PRIMARY KEY(library_id,lcsc)
);
CREATE TABLE circuits (
 slug TEXT, revision INTEGER CHECK(revision>0), title TEXT NOT NULL,
 document_id TEXT NOT NULL REFERENCES documents(digest), library_id TEXT REFERENCES documents(digest),
 evidence_id TEXT REFERENCES documents(digest), review_state TEXT NOT NULL,
 usage_scope TEXT NOT NULL, PRIMARY KEY(slug,revision), UNIQUE(slug,document_id)
);
CREATE TABLE parts (
 slug TEXT, revision INTEGER, ref TEXT, lcsc TEXT NOT NULL, details TEXT NOT NULL,
 PRIMARY KEY(slug,revision,ref), FOREIGN KEY(slug,revision) REFERENCES circuits(slug,revision)
);
CREATE TABLE pins (
 slug TEXT, revision INTEGER, ref TEXT, pin TEXT, net TEXT, nc INTEGER CHECK(nc IN (0,1)),
 PRIMARY KEY(slug,revision,ref,pin), FOREIGN KEY(slug,revision,ref) REFERENCES parts(slug,revision,ref)
);
CREATE INDEX by_net ON pins(net);
CREATE INDEX by_code ON parts(lcsc);
CREATE VIEW latest AS SELECT c.* FROM circuits c WHERE revision=(
 SELECT MAX(revision) FROM circuits b WHERE b.slug=c.slug);
"""
def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()

def pack(d):
    return json.dumps(d,ensure_ascii=False,allow_nan=False,separators=(',',':'))

def doc(db,path,kind):
    path=Path(path).resolve()
    body=path.read_bytes().decode('utf-8-sig')
    key=sha(body)
    source=path.relative_to(HOME.parent).as_posix() if path.is_relative_to(HOME.parent) else path.name
    db.execute("INSERT INTO documents VALUES(?,?,?,?) ON CONFLICT(digest) DO NOTHING",(key,kind,source,body))
    return key,json.loads(body)

def add(db,slug,path,lib=None,report=None):
    key,d=doc(db,path,'circuit')
    insert(db,slug,key,d,lib,report)

def insert(db,slug,key,d,lib=None,report=None,auto=False):
    if not re.fullmatch('[a-z0-9-]+',slug):
        raise ValueError('ID 仅支持小写字母、数字及短横线')
    if db.execute('SELECT 1 FROM circuits WHERE slug=? AND document_id=?',(slug,key)).fetchone():
        return
    rev=db.execute('SELECT COALESCE(MAX(revision),0)+1 FROM circuits WHERE slug=?',(slug,)).fetchone()[0]
    if auto:
        title,parts=d['title'],d['parts']
    elif lib:
        title,parts=d['name'],d['components']
    else:
        if d.get('schema')!='epcm-lceda4/0.1' or not d['geometry'] or not d['ports']:
            raise ValueError('仅接受完整 epcm-lceda4/0.1 模块')
        title,parts=d['title'],d['parts']
    if not parts:
        raise ValueError('空模块')
    status='附历史重绘报告' if report else ('设计示例' if lib else '未验证')
    if auto: status='L0 仅归档'
    db.execute('INSERT INTO circuits VALUES(?,?,?,?,?,?,?,?)',(slug,rev,title,key,lib,report,status,'内部使用，授权未审查'))
    for ref,p in parts.items():
        code=p['lcsc'] if lib else p['code']
        if lib and not db.execute('SELECT 1 FROM devices WHERE library_id=? AND lcsc=?',(lib,code)).fetchone():
            raise ValueError(code)
        db.execute('INSERT INTO parts VALUES(?,?,?,?,?)',(slug,rev,ref,code,pack(p)))
        if not p['pins']:
            raise ValueError(ref)
        for pin,net in p['pins'].items():
            nc=None if lib else int(p['nc'][pin])
            if not lib and bool(net)==bool(nc):
                raise ValueError((ref,pin))
            db.execute('INSERT INTO pins VALUES(?,?,?,?,?,?)',(slug,rev,ref,pin,net or None,nc))

def check(db):
    if db.execute('SELECT * FROM archive_info').fetchall()!=[(1,)] or db.execute('PRAGMA foreign_key_check').fetchall() or db.execute('PRAGMA integrity_check').fetchone()!=('ok',):
        raise ValueError('数据库检查失败')
    for digest,body in db.execute('SELECT digest,body FROM documents'):
        if sha(body)!=digest:
            raise ValueError(digest)

def literal(x):
    if x is None: return 'NULL'
    if isinstance(x,int): return str(x)
    return "'"+x.replace("'","''")+"'"

def export(db,out):
    out.mkdir(parents=True,exist_ok=False)
    with closing(sqlite3.connect(out/'library.sqlite')) as copy:
        db.backup(copy)
        check(copy)
    sql=["BEGIN;","SET LOCAL standard_conforming_strings = on;",DDL]
    for t in ['archive_info','documents','devices','circuits','parts','pins']:
        for row in db.execute('SELECT * FROM '+t+' ORDER BY 1,2' if t!='archive_info' else 'SELECT * FROM archive_info'):
            sql.append('INSERT INTO '+t+' VALUES('+','.join(map(literal,row))+');')
    sql.append('COMMIT;')
    (out/'postgres.sql').write_bytes(('\n'.join(sql)+'\n').encode())
    for slug,rev,body in db.execute('SELECT slug,revision,body FROM circuits JOIN documents ON document_id=digest'):
        (out/f'{slug}-v{rev}.json').write_bytes(body.encode())
    manifest={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in out.iterdir()}
    (out/'sha256.json').write_text(pack(manifest),encoding='utf8')

def catalog(db):
    page="""<!doctype html><meta charset="utf-8"><title>电路库</title>
<style>body{background:#f4f7f8;color:#153342;font:16px/1.7 system-ui;margin:4% auto;width:90%;max-width:960px}
section{background:white;border-left:4px solid teal;padding:12px 24px;margin:20px 0}summary{cursor:pointer;color:teal}
td{padding:4px 18px 4px 0;border-bottom:1px solid #eee}small{color:#536874}</style>
<h1>EDA · 本地电路库</h1>当前版本清单　/　仅内部使用　/　未标级记录按 L0 处理"""
    esc=html.escape
    for slug,rev,title,status,source in db.execute('SELECT slug,revision,title,review_state,source_path FROM latest JOIN documents ON digest=document_id ORDER BY slug'):
        print(slug,rev,title,status)
        rows=list(db.execute('SELECT ref,lcsc,pin,net,nc FROM parts JOIN pins USING(slug,revision,ref) WHERE slug=? AND revision=? ORDER BY ref,pin',(slug,rev)))
        page+=f'<section><small>{slug} · v{rev}　{esc(status)}</small><h2>{esc(title)}</h2><small>{esc(source)}</small><details><summary>{len(set(r[0] for r in rows))} 个器件 · {len(rows)} 个引脚</summary><table><tr><th>位号<th>料号<th>引脚<th>网络'
        for ref,code,pin,net,nc in rows:
            page+='<tr>'+''.join('<td>'+esc(str(v)) for v in (ref,code,pin,net or ('NC' if nc else '未指定')))
        page+='</table></details></section>'
    (HOME/'电路目录.html').write_text(page,encoding='utf8')

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest='action',required=True)
    sub.add_parser('init')
    sub.add_parser('restore').add_argument('folder',type=Path)
    sub.add_parser('list')
    a=sub.add_parser('add')
    a.add_argument('slug')
    a.add_argument('file')
    sub.add_parser('export').add_argument('folder',type=Path)
    args=parser.parse_args()
    path=HOME/'library.sqlite'
    if args.action=='restore':
        manifest=json.loads((args.folder/'sha256.json').read_text('utf8'))
        data=(args.folder/'library.sqlite').read_bytes()
        if hashlib.sha256(data).hexdigest()!=manifest['library.sqlite']:
            raise ValueError('备份校验失败')
        with closing(sqlite3.connect(':memory:')) as tmp:
            if hasattr(tmp, "deserialize"):
                tmp.deserialize(data)
                check(tmp)
            else:
                raise RuntimeError("恢复备份需要支持 SQLite deserialize 的 Python 3.11+")
        HOME.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as f:
            f.write(data)
    if args.action=='init':
        HOME.mkdir(parents=True,exist_ok=True)
        path.touch(exist_ok=False)
    with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db:
        db.execute('PRAGMA foreign_keys=ON')
        with db:
            if args.action=='init':
                db.executescript('BEGIN;'+DDL)
                db.execute('INSERT INTO archive_info VALUES(1)')
            if args.action=='add':
                add(db,args.slug,args.file)
            check(db)
        db.execute('BEGIN')
        if args.action=='export':
            export(db,args.folder)
        catalog(db)
