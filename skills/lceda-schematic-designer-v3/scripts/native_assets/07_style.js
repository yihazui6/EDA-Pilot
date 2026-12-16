// Preserve the library's Name/Value bindings. The attribute API can place and
// modify existing labels but cannot append a custom property in this host.
// Patch only display metadata in the just-created page via FileManager. Its
// complete pre-edit snapshot is saved under 06_before_style.json.
await guard();
const source=await fm.getDocumentSource();
requireV2(signature(source)===data.signature,'标注前快照发生变化');
const records=source.trim().split(/\r?\n/).map(line=>{
    const i=line.indexOf('||');
    requireV2(i>0,'无法识别图页格式');
    return [JSON.parse(line.slice(0,i)),JSON.parse(line.slice(i+2).replace(/\|$/,''))];
});
const select=type=>records.filter(([h])=>h.type===type);
const heads=select('DOCHEAD');
requireV2(heads.length===1&&heads[0][1].uuid===page&&heads[0][1].docType==='SCH_PAGE'&&
          select('COMPONENT').length===cfg.parts+1&&!select('WIRE').length&&!select('LINE').length,
          '标注目标页快照不符');
const allIds=new Set(records.map(([h])=>h.id));
const properties=new Map();
for(const [h,r] of select('ATTR')){
    if(!properties.has(r.parentId))properties.set(r.parentId,new Map());
    properties.get(r.parentId).set(r.key,r);
}
const header=properties.get(cfg.sid);
requireV2(header?.has('Size')&&header?.has('Page Size'),'图框字段不全');
header.get('Size').value=cfg.size;
header.get('Page Size').value=cfg.size;
for(const k of ['Page Size','Version'])if(header.has(k))header.get(k).valueVisible=false;
let ticket=records.reduce((m,[h])=>Math.max(m,h.ticket||0),0),custom=0;
function style(r,attr,isRef){
    const [x,y,align]=r.cap;
    const color=isRef?'#124e7e':r.bom===false||['条件装配','DNP'].includes(r.fit)?'#ae4517':'#18344b';
    Object.assign(attr,{x,y:-y+(isRef?-6:6),rotation:0,color,fillColor:color,fontSize:isRef?10:9.5,
        fontWeight:isRef,align:{start:'LEFT_MIDDLE',middle:'CENTER_MIDDLE',end:'RIGHT_MIDDLE'}[align],
        keyVisible:false,valueVisible:true,italic:false,underline:false});
    delete attr.symbolPos;
}
for(const r of data.rows){
    const id=data.ids[r.r], props=properties.get(id);
    const ref=props?.get('Designator'),name=props?.get('Name');
    requireV2(ref&&ref.value===r.r,'已保存位号偏移 '+r.r+' '+ref?.value);
    style(r,ref,true);
    if(name&&name.value===r.v){
        style(r,name,false);
    }else{
        requireV2(!props.has('图面标注'),'意外同名属性 '+r.r);
        if(name)Object.assign(name,{keyVisible:false,valueVisible:false});
        const attr={...(name||ref),key:'图面标注',value:r.v,parentId:id};
        style(r,attr,false);
        const key='d2ce'+(++ticket).toString(16).padStart(12,'0');
        requireV2(!allIds.has(key),'属性 ID 冲突');
        allIds.add(key);
        records.push([{type:'ATTR',id:key,ticket},attr]);
        custom++;
    }
}
const result=records.map(([h,r])=>JSON.stringify(h)+'||'+JSON.stringify(r)).join('|\n');
await guard();
requireV2(await fm.setDocumentSource(result),'写入图面标注失败');
await wait(2200);
const saved=await saveV2();
await wait(1000);
const byRef=new Map((await pc.getAll('part',false)).map(c=>[c.getState_Designator(),c]));
requireV2(byRef.size===cfg.parts,'标注后器件数量变化');
for(const r of data.rows){
    const obj=byRef.get(r.r);
    requireV2(obj?.getState_PrimitiveId()===data.ids[r.r]&&obj.getState_SupplierId()===r.c,
              '标注后位号或器件身份变化 '+r.r);
    assertPins(await pins(data.ids[r.r]),r,true);
}
return {saved,custom};
