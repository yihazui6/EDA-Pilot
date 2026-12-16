const doc=await guard(false);
const all=await pc.getAll();
requireV2(all.length===1&&all[0].getState_ComponentType()==='sheet'&&
          all[0].getState_X()===0&&all[0].getState_Y()===0&&
          !(await wa.getAll()).length&&!(await rect.getAll()).length&&!(await tx.getAll()).length,
          '目标页面不是默认空白图纸');
const sid=all[0].getState_PrimitiveId(),source=await fm.getDocumentSource();
requireV2(source&&sid,'无法取得空白图纸备份');
return {sid,doc,source,info:await s.getSchematicInfo(sch)};
