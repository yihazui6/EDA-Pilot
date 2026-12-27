requireV2(eda.sys_Environment.isHalfOfflineMode()&&!(await d.getCurrentProjectInfo())&&
          !(await sel.getCurrentDocumentInfo()),'需要独立的半离线空白 CLI 会话');
const existing=await d.getAllProjectsUuid();
requireV2(Array.isArray(existing),'读取已有工程清单失败');
const names=new Set();
const remember=name=>names.add(String(name).replaceAll('\\','/').split('/').pop().replace(/\.eprj[23]?$/i,'').toLowerCase());
for(const key of existing){
    remember(key);
    const old=await d.getProjectInfo(key);
    if(old?.friendlyName)remember(old.friendlyName);
    if(old?.name)remember(old.name);
}
const base=cfg.title;
for(let i=2;names.has(cfg.title.toLowerCase());i++){
    requireV2(cfg.versioned&&i<=999,'已存在同名工程');
    cfg.title=base+'_V'+String(i).padStart(3,'0');
    requireV2(cfg.title.length<=90,'带版本的工程名过长');
}
requireV2(!(await d.getCurrentProjectInfo())&&!(await sel.getCurrentDocumentInfo()),'会话已被占用');
const id=await d.createProject(cfg.title,undefined,undefined,undefined,'Schematic V3 · '+cfg.source.slice(0,12),undefined,'eprj3');
requireV2(typeof id==='string'&&id&&!existing.includes(id),'工程未创建或返回了已有工程');
return {id,title:cfg.title};
