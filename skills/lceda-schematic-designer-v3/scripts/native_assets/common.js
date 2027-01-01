const d=eda.dmt_Project, s=eda.dmt_Schematic, ec=eda.dmt_EditorControl, sel=eda.dmt_SelectControl;
const pc=eda.sch_PrimitiveComponent, wa=eda.sch_PrimitiveWire, at=eda.sch_PrimitiveAttribute;
const sd=eda.sch_Document, fm=eda.sys_FileManager, rect=eda.sch_PrimitiveRectangle, tx=eda.sch_PrimitiveText;
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const requireV2=(test,note)=>{if(!test)throw Error(note)};
const coordsEqual=(a,b)=>Number.isFinite(a)&&Number.isFinite(b)&&Math.abs(a-b)<.001;
const st=(item,keys)=>Object.fromEntries(keys.split(' ').map(k=>[k,item['getState_'+k]?.()]));
const attrs=async id=>(await at.getAll(id)).map(v=>st(v,'PrimitiveId Key Value X Y KeyVisible ValueVisible Rotation AlignMode FontSize Color Bold FontFamily'));
const pins=async id=>(await pc.getAllPinsByPrimitiveId(id)).map(v=>st(v,'PrimitiveId PinNumber PinName X Y Rotation NoConnected'));
const pid=cfg.pid, sch=cfg.sch, page=cfg.page;
// Change detector for the generated page body. The host updates DOCHEAD times.
function signature(source){
    const body=source.slice(source.indexOf('\n')+1);
    let x=0x811c9dc5,y=5381;
    for(let j=0;j<body.length;++j){
        x=Math.imul(x^body.charCodeAt(j),16777619);
        y=Math.imul(y,33)^body.charCodeAt(j);
    }
    return [body.length,x,y].join('/');
}
async function projectV2(){
    const z=await d.getCurrentProjectInfo();
    requireV2(pid&&z?.uuid===pid&&z.friendlyName===cfg.title,'当前工程不匹配');
    return z;
}
async function guard(checkSize=true){
    await projectV2();
    const info=await s.getSchematicInfo(sch), doc=await sel.getCurrentDocumentInfo();
    requireV2(info?.parentProjectUuid===pid&&info.page?.length===1&&info.page[0].uuid===page&&
              info.name===cfg.schName&&info.page[0].name===cfg.pageName,'工程树已变化');
    requireV2(page&&doc?.uuid===page&&doc.parentProjectUuid===pid,'活动页不匹配');
    if(checkSize){
        const sheet=await pc.get(cfg.sid), shape=sheet?.getState_OtherProperty();
        requireV2(sheet?.getState_ComponentType()==='sheet'&&sheet.getState_X()===0&&sheet.getState_Y()===0&&
                  +shape.Width===cfg.w&&+shape.Height===cfg.h,'图纸坐标或尺寸已变化');
    }
    return doc;
}
async function saveV2(){
    await guard();
    requireV2(await sd.save(),'保存失败');
    return true;
}
function assertPins(actual,r,checkNC){
    requireV2(actual.length===Object.keys(r.pins).length, r.r+' 引脚数量不符');
    const seen=new Set();
    for(const p of actual){
        const expected=r.pins[p.PinNumber];
        if(checkNC && Object.prototype.hasOwnProperty.call(r.gpioPins || {},p.PinNumber)){
            const port=r.gpioPins[p.PinNumber];
            requireV2(p.PinName===port,r.r+'.'+p.PinNumber+' 原生端口名不符 '+p.PinName+' / '+port);
        }
        requireV2(!seen.has(p.PinNumber)&&expected&&coordsEqual(p.X,expected[0])&&coordsEqual(p.Y,expected[1])&&
                  (!checkNC||!!p.NoConnected===(expected[2]===null)),
                  r.r+'.'+p.PinNumber+' 引脚端点或 NC 不符 '+JSON.stringify([expected,p.X,p.Y,p.NoConnected]));
        seen.add(p.PinNumber);
    }
}
