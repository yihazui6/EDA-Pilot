from pathlib import Path
import sys,json,subprocess,time,argparse
from extract import read
from build import build,attach_native
from module_verify import verify
here=Path(__file__).parent
def js(n):return (here/(n+'.js')).read_text('utf-8-sig')
def source_literal(src):
 # Escape as data. A single-quoted JS literal avoids expanding every JSON delimiter.
 return "'"+json.dumps(src,ensure_ascii=False)[1:-1].replace('\\"','"').replace("'","\\'").replace('\u2028','\\u2028').replace('\u2029','\\u2029')+"'"
def run(module,log,circuit=None):
 m=read(module)
 mixed=bool(m.get('frames'))
 if m['schema']!='epcm-lceda4/0.1':raise ValueError('unsupported schema')
 if mixed:
  if not circuit or m['origin']!=[0,0]:raise ValueError('missing circuit or sheet origin')
  doc=read(circuit)
  if set(doc['components'])!=set(m['parts']):raise ValueError('ref drift')
  for k,p in m['parts'].items():
   c=doc['components'][k]
   if (c['lcsc']!=p['code'] or any(c[j]!=p[j] for j in ['library','device','symbol','footprint','model'])
       or c['pins']!={n:u or None for n,u in p['pins'].items()} or p['bom']!=(c['fit']=='装配')):
    raise ValueError('circuit drift '+k)
 elif m['title']!='侧边按键' or len(m['parts']) not in (3,9,15):raise ValueError('unsupported standalone module')
 sys.path.insert(0,str(here.resolve().parent))
 import consent
 title='KeyLab_'+str(len(m['parts'])//3)+'CH_'+time.strftime('%Y%m%d_%H%M%S')
 if mixed:title=m.get("project","FrameLab")+"_"+time.strftime("%Y%m%d_%H%M%S")
 payload=dict(module=m,title=title,folder=str(log.resolve()))
 detail='只新建独立实验工程，不覆盖原图。请核对模块及物料。\n'+title+'\n'+str(module.resolve())+'\n'+str(log.resolve())+'\n'+json.dumps(m['parts'],ensure_ascii=False,indent=1)
 receipt=consent.confirm('experiment',payload,detail)
 log.mkdir(parents=True,exist_ok=False)
 (log/'user-approval.json').write_text(json.dumps(receipt),'utf8')
 def cli(*args):
  p=subprocess.run(['lceda-pro',*args],capture_output=True)
  z=json.loads(p.stdout)
  if not z['ok']:raise RuntimeError(z)
  return z['value']
 session=cli('open','--headless')['sessionId']
 def invoke(n,code):
  f=log/(n+'.js');f.write_text(code,'utf8')
  a=cli('invoke','--session',session,'--code-file',str(f),'--timeout','480000')
  f.with_suffix('.json').write_text(json.dumps({'ok':True,'value':a},ensure_ascii=False),'utf8')
  return a
 print(session,title,flush=True)
 pid=invoke('new',"""const d=eda.dmt_Project;
 if(!eda.sys_Environment.isHalfOfflineMode()||await d.getCurrentProjectInfo())throw Error("not blank");
 const ids=await d.getAllProjectsUuid();
 const id=await d.createProject("""+json.dumps(title)+""",undefined,undefined,undefined,'Isolated module experiment',undefined,'eprj3');
 if(!id||ids.includes(id))throw Error("not fresh");return id""")
 invoke('open','return await eda.dmt_Project.openProject('+json.dumps(pid)+')')
 time.sleep(2)
 p,ss=invoke('tree','return [await eda.dmt_Project.getCurrentProjectInfo(),await eda.dmt_Schematic.getAllSchematicsInfo()]')
 if not (p['uuid']==pid and p['friendlyName']==title and len(ss)==1 and len(ss[0]['page'])==1):raise ValueError('target')
 page=ss[0]['page'][0]['uuid']
 head='const pid='+json.dumps(pid)+',page='+json.dumps(page)+';'+js('guard')
 a=invoke('seed',head+'const m='+json.dumps(m,ensure_ascii=False,separators=(',',':'))+';'+js('seed'))
 b=invoke('seedSaved',head+"const saved=await sd.save();await wait(1500);return {saved,src:await fm.getDocumentSource()}")
 if b['saved'] is not True:raise ValueError('save')
 src=build(attach_native(m,a,b['src']) if mixed else m,a,b['src'])
 result=invoke('result',head+'const expected='+json.dumps(list(a['seed'].values()))+""";
 const objects=await pc.getAll();
 if(objects.length!==expected.length+1||expected.some(id=>!objects.some(c=>c.getState_PrimitiveId()===id))||(await wa.getAll()).length)throw Error("changed");
 const written=await fm.setDocumentSource("""+source_literal(src)+""");if(!written)throw Error("write");await wait(1700);
 """+js('reopen')+js('inspect'))
 report=verify(m,result,a['X'],a['Y'])
 (log/'verify.json').write_text(json.dumps(report,indent=2),'utf8')
 print(report)
 if report['errors']:raise RuntimeError(report)
 cli('session','close','--session',session)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('module',type=Path);p.add_argument('new_log_dir',type=Path);p.add_argument('--create-new-project',action='store_true',required=True)
 p.add_argument('--circuit',type=Path)
 a=p.parse_args();run(a.module,a.new_log_dir,a.circuit)
