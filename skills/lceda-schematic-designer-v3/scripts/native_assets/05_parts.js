await guard();
requireV2((await pc.getAll('part',false)).length===data.offset&&!(await wa.getAll()).length,'器件或导线数已变化');
const ids={},rows=[];
for(const r of data.rows){
    if(rows.length%8===0)await guard();
    try{
        // create at 0°, then rotate via modify. Some hosts rotate new parts around
        // the pointer instead of the library anchor when created pre-rotated.
        const pcb=r.pcb??true;
        const c=await pc.create({libraryUuid:r.lib,uuid:r.d},r.x,r.y,undefined,0,false,r.bom,pcb);
        requireV2(c&&c.getState_SupplierId()===r.c,'库器件或料号不匹配');
        const id=c.getState_PrimitiveId();
        const part=await pc.modify(id,{designator:r.r,rotation:r.a,addIntoBom:r.bom,addIntoPcb:pcb});
        requireV2(part,'设置位号或方向失败');
        const all=await pc.getAllPinsByPrimitiveId(id);
        assertPins(all.map(t=>st(t,'PinNumber X Y')),r,false);
        for(const p of all){
            const nc=r.pins[p.getState_PinNumber()][2]===null;
            if(!!p.getState_NoConnected()!==nc){
                const obj=p.toAsync();
                obj.setState_NoConnected(nc);
                await obj.done();
            }
        }
        const actual=await pins(id);
        assertPins(actual,r,true);
        const fresh=await pc.get(id);
        requireV2(fresh&&fresh.getState_SupplierId()===r.c&&fresh.getState_Designator()===r.r&&
                  !!fresh.getState_AddIntoPcb()===pcb&&!!fresh.getState_AddIntoBom()===r.bom,
                  '原生位号、料号或 BOM/PCB 状态不一致');
        ids[r.r]=id;
        rows.push({ref:r.r,id,code:r.c,model:fresh.getState_ManufacturerId(),pins:actual.length,
                   nc:actual.filter(p=>p.NoConnected).length});
    }catch(err){
        throw Error('器件 '+r.r+' '+String(err));
    }
}
const saved=await saveV2();
return {saved,ids,rows};
