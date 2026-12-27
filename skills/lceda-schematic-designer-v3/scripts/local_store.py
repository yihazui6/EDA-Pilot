"""Read-only context, checks and lossless single-store SQLite snapshots."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile

import circuits
import experience
from pilot_paths import library_home, memory_home


def location(kind):
    if kind == 'library':
        return library_home() / 'library.sqlite'
    if kind == 'memory':
        return memory_home() / 'evidence.sqlite3'
    raise ValueError('unknown store')


def reader(path):
    db = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=10)
    db.execute('BEGIN')
    return db


def check(db, kind):
    if kind == 'library':
        circuits.lib.check(db)
        tables = ['circuits', 'latest', 'documents', 'parts', 'pins', 'devices']
    else:
        require = experience.require
        require(db.execute('PRAGMA integrity_check').fetchall() == [('ok',)], '经验库完整性异常')
        tables = ['samples', 'cases_log', 'reviews', 'hypotheses']
        for key, data in db.execute('SELECT id,data FROM samples'):
            require(experience.digest(json.loads(data)) == key, '快照摘要不符')
        for key, base, latest, summary in db.execute('SELECT id,base,latest,summary FROM cases_log'):
            require(experience.digest([base,latest]) == key, '案例摘要不符')
            require(isinstance(json.loads(summary),dict), '案例报告异常')
        for table, field, parent in [('cases_log','base','samples'),('cases_log','latest','samples'),
                                     ('reviews','case_id','cases_log'),('hypotheses','case_id','cases_log')]:
            sql = f'SELECT 1 FROM {table} t WHERE NOT EXISTS (SELECT 1 FROM {parent} p WHERE p.id=t.{field}) LIMIT 1'
            require(not db.execute(sql).fetchone(), '缺失经验关联记录')
        require(not db.execute('SELECT 1 FROM reviews WHERE active IS NULL OR active NOT IN (0,1)').fetchone(),
                '审核记录状态异常')
    return {table:db.execute(f'SELECT count(*) FROM {table}').fetchone()[0] for table in tables}


def status(kind):
    path = location(kind)
    result = dict(path=str(path), status='missing')
    if path.exists():
        with closing(reader(path)) as db:
            result.update(status='ok', counts=check(db,kind))
    return result


def library_items(terms, latest=True, limit=30):
    with closing(reader(location('library'))) as db:
        hits = circuits.matches(db, terms, latest)
    return [dict(slug=slug, revision=rev, title=title, digest=digest, level=f'L{level}',
                 state=state, matches=score)
            for level,score,rev,slug,title,digest,state in hits[:limit]]


def lookup(terms, codes, page=None, board=None, limit=10):
    """Keep both sources separate. Never silently treat a broken store as empty."""
    result = {}
    codes = sorted(set(c for c in codes if c))
    for kind in ('library','memory'):
        entry = result[kind] = dict(status='missing',items=[])
        try:
            if not location(kind).exists():
                continue
            if kind == 'library':
                keys = list(terms)+codes
                items = library_items(keys,limit=limit) if keys else []
            else:
                with closing(experience.database(readonly=True)) as db:
                    items = experience.recall(db,'pcb' if board else 'sch',codes,[board] if board else page)
            entry.update(status='ok',items=items)
        except (ValueError, OSError, sqlite3.Error, KeyError, TypeError, AttributeError) as exc:
            entry.update(status='error',error=str(exc))
    return result


def checksum(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def backup(kind, folder):
    source=location(kind)
    with closing(reader(source)) as db:
        check(db,kind)
        folder.mkdir(parents=True,exist_ok=False)
        dest=folder/source.name
        with closing(sqlite3.connect(dest)) as copy:
            db.backup(copy)
            counts=check(copy,kind)
    manifest=dict(format='eda-pilot-local/1',kind=kind,file=source.name,
                  sha256=checksum(dest),counts=counts)
    (folder/'manifest.json').write_text(json.dumps(manifest,indent=2), encoding='utf8')
    return manifest


def restore(kind, folder):
    """Check the actual bytes being restored, then publish without replacing a file."""
    dest=location(kind)
    info=experience.load(folder/'manifest.json')
    if (info['format'], info['kind'], info['file']) != ('eda-pilot-local/1',kind,dest.name):
        raise ValueError('备份类型或版本不匹配')
    if any(os.path.lexists(str(dest)+suffix) for suffix in ('','-wal','-shm','-journal')):
        raise FileExistsError('目标已有数据库或日志，拒绝覆盖')
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        import shutil
        staging=Path(tmp)/dest.name
        shutil.copyfile(folder/dest.name,staging)
        if checksum(staging)!=info['sha256']:
            raise ValueError('备份摘要不匹配')
        with closing(reader(staging)) as db:
            if check(db,kind)!=info['counts']:
                raise ValueError('备份记录数异常')
        # Same volume. link() fails atomically if another process already initialized it.
        os.link(staging,dest)
    return status(kind)
