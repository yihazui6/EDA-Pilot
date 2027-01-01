await guard();
let preCounts=[];
for(let k=0;k<50;k++){
    const [nw,np]=[(await wa.getAll()).length,(await pc.getAll('part',false)).length];
    preCounts.push([nw,np]);
    if(nw===data.offset && np===cfg.parts)break;
    await wait(550);await guard();
}
const [beforeW,beforeP]=preCounts[preCounts.length-1];
requireV2(beforeW===data.offset&&beforeP===cfg.parts,'开始布线前计数异常 '+JSON.stringify(preCounts));
if(data.previous){
    const present=new Set((await wa.getAll()).map(w=>w.getState_PrimitiveId()));
    requireV2(data.previous.length===present.size&&data.previous.every(id=>present.has(id)),'中间状态已变更');
}
const rows=[];
for(const w of data.rows){
    const i=rows.length+data.offset;
    if(rows.length%15===0)await guard();
    try{
        if(w.short){
            const [x,y]=w.short;
            const mark=await pc.createShortCircuitFlag(x,y,0,false);
            requireV2(mark?.getState_ComponentType()==='short_symbol','未创建原生短接符');
            const pp=await pins(mark.getState_PrimitiveId());
            requireV2(pp.length===2&&[x-10,x+10].every(u=>pp.some(pin=>pin.X===u&&pin.Y===y)),'短接符端点不匹配');
        }
        const wire=await wa.create(w.path,w.n,'#087447',1,0);
        // Some versions uppercase the initial wire name (e.g. nFAULT).
        requireV2(wire&&wire.getState_Net()?.toUpperCase()===w.n.toUpperCase(),'导线或网名未创建');
        const id=wire.getState_PrimitiveId();
        const attr=(await attrs(id)).find(t=>['Name','NET'].includes(t.Key)&&t.Value===wire.getState_Net());
        requireV2(attr,'找不到线岛网名属性');
        const val={value:w.n,keyVisible:false,valueVisible:!!w.text};
        if(w.text){
            const [x,y,alignMode]=w.labelAnchor || w.text; // plan size estimates clearance only
            Object.assign(val,{x,y,alignMode,rotation:0});
        }
        requireV2(await at.modify(attr.PrimitiveId,val),'设置网名样式失败');
        let flagid;
        if(w.flag){
            const [x,y,kind]=w.flag;
            const flag=await pc.createNetFlag(kind==='power'?'Power':'Ground',w.n,x,y,0,false);
            requireV2(flag,'创建电源符号失败');
            flagid=flag.getState_PrimitiveId();
        }
        rows.push({i,id,n:w.n,flagid});
    }catch(err){throw Error('线岛 '+i+' '+w.n+' '+String(err))}
}
const saved=await saveV2();
await wait(1700);
return {saved,rows,preCounts};
