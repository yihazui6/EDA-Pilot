async function awaitCompleteSheet(){
    const stats=[];
    for(let i=0;i<50;i++){
        await wait(650);await guard();
        const counts=[(await wa.getAll()).length,(await pc.getAll('part',false)).length,(await pc.getAll('netflag',false)).length,(await rect.getAll()).length];
        stats.push(counts);
        if(counts[0]===cfg.wires&&counts[1]===cfg.parts&&counts[2]===cfg.flags&&counts[3]>0&&(!cfg.frames||counts[3]===cfg.frames*3+1))return;
    }
    throw Error('等待完整页面超时 '+JSON.stringify(stats.slice(-3)));
}
await awaitCompleteSheet();
const first=await guard();
requireV2(first.tabId,'找不到新工程标签页');
const closed=await ec.closeDocument(first.tabId);
requireV2(closed,'关闭已保存页面失败');
await wait(900);
await projectV2();
const activeTab=await ec.openDocument(page);
requireV2(activeTab,'重开页面失败');
await wait(2100);
await awaitCompleteSheet();
const doc=await guard();
const info=await s.getSchematicInfo(sch);
const parts=[],symbols=[],misc=[];
for(const c of await pc.getAll()){
    const id=c.getState_PrimitiveId(),typ=c.getState_ComponentType();
    const b=st(c,'PrimitiveId ComponentType Component Symbol Footprint Designator Name X Y Rotation Mirror AddIntoBom AddIntoPcb SupplierId ManufacturerId Net');
    if(typ==='part'){
        const ps=await pins(id);
        parts.push({ref:b.Designator,nc:Object.fromEntries(ps.map(p=>[p.PinNumber,!!p.NoConnected])),pins:ps,
                    info:b,attrs:(await attrs(id)).filter(v=>v.ValueVisible||v.KeyVisible||v.Key==='Value')});
    }else if(typ==='sheet')misc.push({...b,props:c.getState_OtherProperty()});
    else symbols.push({...b,...(typ==='short_symbol'?{pins:await pins(id)}:{}),attrs:(await attrs(id)).filter(v=>v.Key==='NET'||v.ValueVisible)});
}
const wires=[];
for(const w of await wa.getAll())wires.push({...st(w,'PrimitiveId Line Net Color'),attrs:await attrs(w.getState_PrimitiveId())});
const texts=(await tx.getAll()).map(o=>st(o,'PrimitiveId X Y Content AlignMode FontSize Rotation'));
const rectangles=(await rect.getAll()).map(o=>st(o,'PrimitiveId TopLeftX TopLeftY Width Height FillStyle'));
const net=await eda.sch_Netlist.getNetlist('JLCEDA');
let drc;
try{drc=await eda.sch_Drc.check(true,false,true)}catch(err){drc=String(err)}
await guard();
const svg=await eda.sch_ManufactureData.getSvgFile();
return {netLabelStyle:'default',saved:true,closed,activeTab,doc,info,parts,symbols,misc,wires,texts,rectangles,net,drc,svg:await svg?.text()};
