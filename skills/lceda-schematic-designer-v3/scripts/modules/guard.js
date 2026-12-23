
const pc=eda.sch_PrimitiveComponent,sd=eda.sch_Document,ec=eda.dmt_EditorControl,sel=eda.dmt_SelectControl,wa=eda.sch_PrimitiveWire,at=eda.sch_PrimitiveAttribute,fm=eda.sys_FileManager;
const wait=ms=>new Promise(r=>setTimeout(r,ms));
if((await eda.dmt_Project.getCurrentProjectInfo()).uuid!==pid)throw Error('project');
const guard=async()=>{const d=await sel.getCurrentDocumentInfo();if(d?.uuid!==page||d.parentProjectUuid!==pid)throw Error('page')};
const tab=await ec.openDocument(page);await wait(1100);await guard();
