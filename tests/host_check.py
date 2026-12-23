"""Opt-in local Codex discovery and installed tools smoke test. Never starts an agent."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile

V3 = 'lceda-schematic-designer-v3'
NAMES = [V3,'eda-pilot-memory','lceda-circuit-library','lceda-pcb-automation',
         'lceda-schematic-designer','easyeda-agent','easyeda-api']


def check(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def discover(base):
    p = subprocess.Popen(['codex','app-server','--listen','stdio://'],cwd=base,
                         stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                         text=True,encoding='utf8')
    def send(method,params,i=None):
        msg = dict(method=method,params=params)
        if i:
            msg['id'] = i
        p.stdin.write(json.dumps(msg)+'\n')
        p.stdin.flush()
        if i:
            for line in p.stdout:
                item = json.loads(line)
                if item.get('id') == i:
                    return item['result']
            raise RuntimeError('Codex discovery failed')
    try:
        send('initialize',dict(clientInfo=dict(name='eda_host_check',title='local',version='1.0')),1)
        send('initialized',{})
        data = send('skills/list',dict(cwds=[str(base)],forceReload=True),2)['data'][0]
        check(not data.get('errors'), '宿主加载错误')
        result = {}
        for name in NAMES:
            matches = [x for x in data['skills'] if x['name']==name and x['enabled']]
            check(len(matches)==1 and matches[0]['scope']=='user',name+' 注册缺失、重复或被覆盖')
            result[name] = Path(matches[0]['path']).resolve().parent
        check(len({result[n].parent for n in NAMES[:3]})==1,'V3 和双库须同级')
        old = result['lceda-schematic-designer']/'agents/openai.yaml'
        check('allow_implicit_invocation: false' in old.read_text(encoding='utf8'),'旧版须手动调用')
        return result
    finally:
        p.stdin.close()
        try:
            p.wait(timeout=4)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


def exercise(folder, installed):
    v = installed[V3]
    def run(*args, script='pilot.py', isolated=False):
        env = dict(os.environ)
        if isolated:
            env.update(EDA_PILOT_MEMORY=str(folder/'mock-memory'),EDA_PILOT_LIBRARY=str(folder/'mock-library'))
        proc = subprocess.run([sys.executable,'-B','-X','utf8',v/'scripts'/script,*args],
                              env=env,cwd=folder,capture_output=True,encoding='utf8',timeout=45)
        check(proc.returncode==0, str(args)+' '+proc.stderr[-300:]+proc.stdout[-150:])
        data = json.loads(proc.stdout)
        check(data.get('ok'),str(args))
        return data.get('result',data)

    stores = run('status')
    for key in ('library','memory'):
        check(stores[key]['status']=='ok',key)
    context = run('context','按键','--code','C231643','--brief')
    check(context['library']['items'] and context['memory']['status']=='ok','联查失败')
    run('library','get','keys-3','1','keys.json')
    run('module','expand','keys.json','five.json','--count','5')
    run('module','convert','five.json','circuit.json')
    parts = json.loads((folder/'circuit.json').read_text(encoding='utf8'))['components']
    check(all('SW'+str(i) in parts for i in range(1,6)),'扩展失败')
    history = run('memory','history')
    pending = run('memory','pending')
    for mode in ['auto','ai','hybrid']:
        extra = [] if mode=='auto' else ['--layout',v/'assets'/('layout-'+mode+'.json')]
        run('demo',mode,*extra,script='board.py')
        report = run('check',mode,script='board.py')
        check(report['layoutOK'] and not report['eligible'],mode)
    run('compare-layouts','auto','ai','hybrid','--html','compare.html',script='board.py')
    check((folder/'compare.html').is_file(),'缺少对照页')
    pcb = (installed['lceda-pcb-automation']/'SKILL.md').read_text(encoding='utf8')
    check(all(x in pcb for x in ['context --board','memory capture','只读审核不采集']),'PCB 交付规则缺失')
    def mock(*args):
        return run(*args,isolated=True)
    mock('memory','init')
    mock('context','--board','board-A','--brief')
    check(not mock('memory','history'),'只读查库产生了记录')
    geom = dict(comps=[dict(d='R1',x=1,y=2,r=0,l=1,pads=[dict(n=1,net='A')])],
                tracks=[],arcs=[],vias=[],pours=[])
    (folder/'geom.json').write_text(json.dumps(geom),encoding='utf8')
    cap = mock('memory','capture','geom.json','--board','board-A')
    mock('memory','note',cap['case'],'仅测试')
    check(len(mock('memory','pending'))==1,'缺少待审记录')
    review = mock('memory','approve',cap['case'],'--advice','fixture','--evidence','mock')
    for board,expected in [('board-A',1),('board-B',0)]:
        result = mock('context','--board',board,'--brief')
        check(len(result['memory']['items'])==expected,'跨板建议范围异常')
    mock('memory','revoke',str(review['review']))
    check(not mock('memory','recall','--board','board-A'),'撤销失败')
    check(run('status')==stores,'正式库计数变化')
    return dict(candidates=len(context['library']['items']),parts=len(parts),history=len(history),
                pending=len(pending),layouts=3,pcb_fixture=True)


if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='EDA 独立目录 ') as tmp:
        work = Path(tmp).resolve()
        project = work/'新项目'
        project.mkdir()
        subprocess.run(['git','init','-q',str(project)],check=True)
        installed = discover(Path.cwd())
        for base in [work,project,*map(Path,sys.argv[1:])]:
            check(discover(base.resolve())==installed,'不同项目加载的入口不同')
        print(json.dumps(dict(locations=3+len(sys.argv[1:]),entries=len(installed),
                              **exercise(project,installed)),ensure_ascii=False))
