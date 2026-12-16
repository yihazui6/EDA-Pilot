"""Read-only input adapter for EasyEDA Pro and native JLCEDA netlists."""
import argparse, json, subprocess, tempfile, shutil
from pathlib import Path

def read(p):
    return json.loads(Path(p).read_text(encoding='utf-8-sig'))

def save(p, data):
    Path(p).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')

def require(ok, message):
    if not ok:
        raise ValueError(message)

def canonical(raw):
    if 'ok' in raw:
        require(raw['ok'] is True, 'CLI result failed')
        raw = raw['value']
    if 'net' in raw and 'components' not in raw:
        raw = raw['net']
    if isinstance(raw,str):
        raw=json.loads(raw.lstrip('\ufeff'))
    out={}
    for v in raw['components'].values():
        p=v['props']
        ref=p['Designator']
        require(ref and ref not in out, f'duplicate or missing designator {ref}')
        pins={}
        for k,pin in v['pinInfoMap'].items():
            num=str(pin.get('number',k))
            require(num not in pins and isinstance(pin.get('net'),str),f'{ref}.{num} unsupported pin')
            pins[num]=pin['net'] or None
        require(pins, f'{ref} no pins')
        out[ref]={'pins':pins, **{k:p.get(k) for k in ('Supplier Part','Device','Symbol','Manufacturer Part','Footprint','Value')}}
    require(out,'empty netlist')
    return out

def compare(a,b):
    diffs=[]
    for ref in sorted(a.keys()|b.keys()):
        if ref not in a or ref not in b:
            diffs.append([ref,'added' if ref in b else 'missing'])
            continue
        for k,v in a[ref].items():
            w=b[ref][k]
            if k=='pins':
                for n in sorted(v.keys()|w.keys()):
                    if v.get(n,...)!=w.get(n,...):
                        diffs.append([ref+'.'+n,v.get(n,'<missing>'),w.get(n,'<missing>')])
            elif v!=w:
                diffs.append([ref,k,v,w])
    return diffs

def verify(parts,geometry,nets):
    refs=[p['ref'] for p in parts]
    require(len(refs)==len(set(refs)) and set(refs)==set(nets)==set(geometry),'inconsistent designators')
    for p in parts:
        r=p['ref']
        require(p.get('mirror',False) is False,r+' mirror unsupported')
        if 'nc' in p:
            require(set(p['nc'])==set(p['pins']) and all(p['nc'][k] is (net is None) for k,net in p['pins'].items()), r+' NC mismatch')
        require(all(g['bodyBBox']==geometry[r][0]['bodyBBox'] for g in geometry[r]),r+' body mismatch')
        nums=[str(x['pinNumber']) for x in geometry[r]]
        require(len(nums)==len(set(nums)) and set(nums)==set(p['pins']),f'{r} geometry mismatch')
        require(p['pins']==nets[r]['pins'],f'{r} net mismatch')
        require(p.get('code') and p['code']==nets[r]['Supplier Part'],f'{r} supplier mismatch')

def query(args):
    result=subprocess.run(args,capture_output=True,timeout=100,encoding='utf-8-sig')
    require(result.returncode==0, result.stderr or result.stdout[:800])
    return json.loads(result.stdout)

def snapshot(args):
    folder=args.out
    require(not folder.exists(),'snapshot needs a new output folder')
    if args.session:
        # Fixed read-only payload. User-supplied identifiers are JSON literals.
        code='const wanted='+json.dumps([args.project,args.page])+';\n'+"""
const active=await eda.dmt_SelectControl.getCurrentDocumentInfo();
if(active.parentProjectUuid!==wanted[0]||active.uuid!==wanted[1])throw Error("project/page mismatch");
const net=await eda.sch_Netlist.getNetlist("JLCEDA");
const sch=(await eda.dmt_Schematic.getAllSchematicsInfo()).find(s=>s.page.some(p=>p.uuid===active.uuid));
const ctx={projectId:active.parentProjectUuid,schematicName:sch.name,pageName:sch.page.find(p=>p.uuid===active.uuid).name};
const geometry={},parts=[];
for(const c of await eda.sch_PrimitiveComponent.getAll()){
 const ref=c.getState_Designator();
 if(!ref)continue;
 const id=c.getState_PrimitiveId();
 const geo=await eda.sch_SourcePin.getGeometry({...ctx,primitiveId:id});
 if(!geo.ok||!geo.value.length||geometry[ref])throw Error('Unsupported geometry '+ref);
 geometry[ref]=geo.value;
 const nc={};
 for(const pin of await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(id)){
   nc[pin.getState_PinNumber()]=pin.getState_NoConnected();
 }
 parts.push({ref,id,x:c.getState_X(),y:c.getState_Y(),rotation:c.getState_Rotation(),mirror:c.getState_Mirror(),code:c.getState_SupplierId(),nc});
}
const now=await eda.dmt_SelectControl.getCurrentDocumentInfo();
if(now.uuid!==active.uuid||now.parentProjectUuid!==active.parentProjectUuid)throw Error("target changed");
return {net,geometry,parts,project:now.parentProjectUuid,page:now.uuid};
"""
        with tempfile.TemporaryDirectory() as td:
            js=Path(td)/'read.js'
            js.write_text(code,encoding='utf-8')
            raw=query([shutil.which('lceda-pro') or 'lceda-pro','invoke','--session',args.session,'--timeout','80000','--code-file',str(js)])
        data=raw['value']
        require(data['project']==args.project and data['page']==args.page,'identity mismatch')
        nets=canonical(raw)
        folder.mkdir(parents=True)
        save(folder/'net.json',json.loads(data['net']) if isinstance(data['net'],str) else data['net'])
        save(folder/'target.json',dict(project=args.project,page=args.page))
        for p in data['parts']:
            p['pins']=nets[p['ref']]['pins']
        save(folder/'all_parts.json',data['parts'])
        save(folder/'all_geometry.json',data['geometry'])
        verify(data['parts'],data['geometry'],nets)
        print('Read',len(nets),'parts')
    else:
        exe=shutil.which('easyeda') or 'easyeda'
        health=query([exe,'health'])
        require(health.get('status') not in ('not_found','failed','error'),'easyeda daemon unavailable')
        data=query([exe,'sch','list','--project',args.project,'--page',args.page,'--stay','--include-device-identity','--include-pins','--include-bbox','--include-wires','--include-page-primitives'])
        require(data and isinstance(data,(dict,list)) and not (isinstance(data,dict) and data.get('ok') is False),'invalid list')
        folder.mkdir(parents=True)
        save(folder/'page.json',data)
        save(folder/'connectivity.json',query([exe,'sch','connectivity','--all-pages','--project',args.project]))

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest='cmd',required=True)
    sub.add_parser('schema')
    p=sub.add_parser('preflight')
    p.add_argument('playbook',type=Path)
    p.add_argument('project')
    p.add_argument('page')
    p=sub.add_parser('snapshot')
    for n in ('project','page','out'):
        p.add_argument(n,type=Path if n=='out' else str)
    p.add_argument('--session')
    p=sub.add_parser('diff')
    p.add_argument('before')
    p.add_argument('after')
    args=parser.parse_args()
    if args.cmd=='schema':
        schema=query(['easyeda','sch','compose','schema'])['compositionSchema']
        print(json.dumps({k:schema[k] for k in ['required','type']}))
        print('module:',schema['properties']['modules']['items']['required'])
    elif args.cmd=='preflight':
        import hashlib
        data=read(args.playbook)
        require(isinstance(data,dict) and data.get('steps'),'expected a native playbook with steps')
        subprocess.run(['easyeda','sch','apply',str(args.playbook.resolve()),'--project',args.project,
                        '--doc',args.page,'--dry-run'],check=True)
        print('dry-run only',hashlib.sha256(args.playbook.read_bytes()).hexdigest())
    elif args.cmd=='snapshot':
        snapshot(args)
    else:
        a,b=[canonical(read(p)) for p in (args.before,args.after)]
        diff=compare(a,b)
        print(json.dumps(dict(parts=len(a),differences=diff),ensure_ascii=False))
        raise SystemExit(int(bool(diff)))