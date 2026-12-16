requireV2(eda.sys_Environment.isHalfOfflineMode()&&!(await d.getCurrentProjectInfo())&&
          !(await sel.getCurrentDocumentInfo()),'需要独立的半离线空白 CLI 会话');
const existing=await d.getAllProjectsUuid();
requireV2(Array.isArray(existing),'读取已有工程清单失败');
const same=name=>String(name).replaceAll('\\','/').split('/').pop().replace(/\.eprj[23]?$/i,'').toLowerCase()===cfg.title.toLowerCase();
for(const key of existing){
    requireV2(!same(key),'已存在同名工程');
    const old=await d.getProjectInfo(key);
    requireV2(!same(old?.friendlyName)&&!same(old?.name),'已存在同名工程');
}
requireV2(!(await d.getCurrentProjectInfo())&&!(await sel.getCurrentDocumentInfo()),'会话已被占用');
const id=await d.createProject(cfg.title,undefined,undefined,undefined,'Schematic V3 · '+cfg.source.slice(0,12),undefined,'eprj3');
requireV2(typeof id==='string'&&id&&!existing.includes(id),'工程未创建或返回了已有工程');
return {id,title:cfg.title};
