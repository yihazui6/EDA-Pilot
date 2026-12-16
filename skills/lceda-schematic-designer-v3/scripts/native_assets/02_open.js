const target=await d.getProjectInfo(pid),before=await d.getCurrentProjectInfo();
requireV2(target?.uuid===pid&&target.friendlyName===cfg.title&&(!before||before.uuid===pid),'新建工程身份不符');
if(!before)requireV2(await d.openProject(pid),'打开新建工程失败');
for(let i=0;i<40&&!(await d.getCurrentProjectInfo());i++)await wait(250);
const project=await projectV2();
let docs;
for(let i=0;i<50;i++){
    docs=(await s.getAllSchematicsInfo()).filter(item=>item.parentProjectUuid===pid);
    if(docs.length&&docs[0].page?.length)break;
    await wait(300);
}
requireV2(docs.length===1&&docs[0].page?.length===1,'新工程不是单图单页');
const first=docs[0], p=first.page[0];
requireV2(p.parentSchematicUuid===first.uuid&&first.uuid&&p.uuid,'图页归属异常');
const tab=await ec.openDocument(p.uuid);
requireV2(tab,'未能打开默认页');
await wait(1600);
return {sch:first.uuid,page:p.uuid,schName:first.name,pageName:p.name,base:project.teamUuid,projectPath:project.name};
