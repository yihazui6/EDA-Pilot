"""Local EDA-Pilot tools. The CLI is independent of agent/Skill loading."""
import argparse
from contextlib import closing, redirect_stdout
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def child(tool, args):
    command=[sys.executable, '-B', '-X', 'utf8', str(ROOT/tool), *args]
    proc=subprocess.run(command, capture_output=True, encoding='utf8', errors='replace')
    if proc.returncode:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or f'{tool} exit {proc.returncode}')
    return dict(output=proc.stdout.strip(), warnings=proc.stderr.strip())


def module(args):
    tools={'extract':'extract.py','split':'catalog.py','convert':'designer_input.py',
           'candidate':'candidate.py','assemble':'../assemble.py'}
    parser=argparse.ArgumentParser(prog='pilot module')
    parser.add_argument('action',choices=[*tools,'expand'])
    parser.add_argument('args',nargs=argparse.REMAINDER)
    a=parser.parse_args(args)
    if a.action=='expand':
        p=argparse.ArgumentParser(prog='pilot module expand')
        p.add_argument('source',type=Path)
        p.add_argument('output',type=Path)
        p.add_argument('--count',required=True,type=int,choices=range(1,6))
        o=p.parse_args(a.args)
        from modules.channels import generate
        from experience import load
        obj=generate(load(o.source),o.count)
        with o.output.open('x',encoding='utf8') as f:
            json.dump(obj,f,ensure_ascii=False,indent=1)
        return dict(file=str(o.output),parts=len(obj['parts']))
    if a.action=='split':
        if len(a.args)!=2:
            parser.error('split COMBINED_JSON NEW_DIRECTORY')
        Path(a.args[1]).mkdir(parents=True,exist_ok=False)
    if a.action=='extract':
        p=argparse.ArgumentParser(prog='pilot module extract')
        p.add_argument('root',type=Path)
        p.add_argument('title')
        p.add_argument('output',type=Path)
        p.add_argument('--refs',nargs='+')
        o=p.parse_args(a.args)
        from modules.extract import extract
        obj=extract(o.root,o.title,o.refs)
        with o.output.open('x',encoding='utf8') as f:
            json.dump(obj,f,ensure_ascii=False,indent=1)
        return dict(file=str(o.output),parts=len(obj['parts']))
    return child('modules/'+tools[a.action],a.args)


def context(args):
    from local_store import lookup
    p=argparse.ArgumentParser(prog='pilot context')
    p.add_argument('terms',nargs='*')
    p.add_argument('--brief',action='store_true',help='简列候选与建议，保留来源状态和省略数量')
    p.add_argument('--code',action='append',default=[])
    group=p.add_mutually_exclusive_group()
    group.add_argument('--page',nargs=2,metavar=('PROJECT','PAGE'))
    group.add_argument('--board')
    a=p.parse_args(args)
    if ((a.board is not None and not a.board.strip()) or
            (a.page and not all(x.strip() for x in a.page))):
        p.error('板号、工程和页面标识不能留空')
    if a.board and a.code:
        p.error('板号和原理图料号不可混用')
    if not any([a.terms,a.page,a.board,a.code]) or any(not x.strip() for x in a.terms+a.code):
        p.error('请提供功能词、料号、工程与页或板号')
    result=lookup(a.terms,a.code,a.page,a.board,limit=None if a.brief else 10)
    if a.brief:
        for kind,fields in [('library',('slug','revision','title','state')),
                            ('memory',('id','scope','advice'))]:
            entry=result[kind]
            rows=entry['items']
            entry['omitted']=max(0,len(rows)-5)
            entry['items']=[{key:row[key] for key in fields} for row in rows[:5]]
    return result


def store(kind,args):
    import local_store as local
    import experience
    import circuits
    shared=['status','backup','restore','init']
    actions={'library':['list','search','discover','get','inspect','finish','write-v3','grade','add','export','refresh'],
             'memory':['pending','capture','compare','observe','note','approve','recall','show','history','revoke']}
    p=argparse.ArgumentParser(prog='pilot '+kind)
    p.add_argument('action',choices=shared+actions[kind])
    p.add_argument('args',nargs=argparse.REMAINDER)
    a=p.parse_args(args)
    cmd,rest=a.action,a.args
    if cmd in shared:
        if cmd in ('backup','restore'):
            if len(rest)!=1:
                p.error(cmd+' DIRECTORY')
            return getattr(local,cmd)(kind,Path(rest[0]).resolve())
        if rest:
            p.error('unexpected arguments')
        if cmd=='init':
            if local.location(kind).exists():
                raise FileExistsError('数据库已存在，拒绝重新初始化')
            if kind=='memory':
                with closing(experience.database()):
                    pass
            else:
                child('pilot_library.py',['init'])
        return local.status(kind)
    if kind=='memory':
        if cmd in ('pending','recall','history','show','approve','note','revoke') and not local.location(kind).is_file():
            raise FileNotFoundError('尚未初始化经验库')
        return experience.main(args)
    if cmd in ('search','list'):
        if cmd=='list' and rest:
            p.error('list 不接受参数')
        return local.library_items(rest,latest=cmd=='list',limit=None if cmd=='list' else 30)
    if cmd=='discover':
        from modules.discover import cards,search
        items=list(cards())
        return [search(q,items,{}) for q in rest] if rest else items
    if cmd=='export':
        if len(rest)!=1:
            p.error('export NEW_DIRECTORY')
        with closing(local.reader(local.location(kind))) as db:
            circuits.lib.check(db)
            circuits.lib.export(db,Path(rest[0]))
        return dict(directory=rest[0])
    if cmd in ('add','refresh'):
        return child('pilot_library.py',args if cmd=='add' else ['list',*rest])
    # Keep stdout machine-readable even when the old CLI prints a catalog.
    from io import StringIO
    with redirect_stdout(StringIO()):
        return circuits.main(args,structured=True)


def main():
    p=argparse.ArgumentParser(description='EDA-Pilot 本地工具。各组支持 --help，输出 JSON。')
    p.add_argument('--library-dir',type=Path)
    p.add_argument('--memory-dir',type=Path)
    p.add_argument('group',choices=['library','memory','context','module','status'])
    p.add_argument('args',nargs=argparse.REMAINDER)
    a=p.parse_args()
    for key,path in [('EDA_PILOT_LIBRARY',a.library_dir),('EDA_PILOT_MEMORY',a.memory_dir)]:
        if path is not None:
            os.environ[key]=str(path.expanduser().resolve())
    if a.group=='context':
        return context(a.args)
    if a.group=='module':
        return module(a.args)
    if a.group=='status':
        if a.args:
            p.error('status 不接受参数')
        import local_store
        return {kind:local_store.status(kind) for kind in ('library','memory')}
    return store(a.group,a.args)


if __name__=='__main__':
    try:
        result=main()
        partial=isinstance(result,dict) and any(isinstance(result.get(k),dict) and
                result[k].get('status')=='error' for k in ('library','memory'))
        brief='--brief' in sys.argv[1:] and 'context' in sys.argv[1:]
        fmt={'separators':(',',':')} if brief else {'indent':2}
        print(json.dumps(dict(ok=not partial,result=result),ensure_ascii=False,**fmt))
        if partial:
            sys.exit(1)
    except Exception as exc:
        print(json.dumps(dict(ok=False,error=str(exc)),ensure_ascii=False))
        sys.exit(1)
