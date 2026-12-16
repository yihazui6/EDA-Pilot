await guard(false);
requireV2((await pc.getAll()).length===1&&!(await wa.getAll()).length,'空白图页已更新');
const fields={Size:cfg.size,'Page Size':cfg.size,Width:cfg.w,Height:cfg.h,Version:'V3.0'};
const block=Object.fromEntries(Object.entries(fields).map(([k,value])=>[k,{showTitle:false,showValue:false,value}]));
requireV2(await s.modifySchematicPageTitleBlock(true,block),'设置图框失败');
await wait(1750);
const saved=await saveV2();
return {saved,properties:(await pc.get(cfg.sid)).getState_OtherProperty()};
