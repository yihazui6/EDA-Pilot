// Read only the explicitly selected single page. Never save, switch or close.
const guard = async () => {
    const project = await eda.dmt_Project.getCurrentProjectInfo();
    const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
    const info = await eda.dmt_Schematic.getSchematicInfo(cfg.sch);
    if (!cfg.pid || !cfg.page || project?.uuid !== cfg.pid || project.friendlyName !== cfg.title ||
        doc?.uuid !== cfg.page || doc.parentProjectUuid !== cfg.pid ||
        info?.parentProjectUuid !== cfg.pid || info.page?.length !== 1 || info.page[0].uuid !== cfg.page)
        throw Error('当前工程或页面与基线不一致');
    return doc;
};
const doc = await guard();
const state = (obj, fields) => Object.fromEntries(fields.split(' ').map(k => [k,obj['getState_'+k]?.()]));
const pc = eda.sch_PrimitiveComponent;
const parts = [];
for (const part of await pc.getAll('part',false)) {
    const info = state(part,'PrimitiveId Designator SupplierId X Y Rotation Mirror');
    const pins = await pc.getAllPinsByPrimitiveId(info.PrimitiveId);
    const nc = Object.fromEntries(pins.map(p=>[p.getState_PinNumber(),!!p.getState_NoConnected()]));
    if (Object.keys(nc).length !== pins.length) throw Error('重复脚号');
    parts.push({ref:info.Designator, info, nc});
}
const wires = (await eda.sch_PrimitiveWire.getAll()).map(p=>state(p,'PrimitiveId Net Line'));
const texts = (await eda.sch_PrimitiveText.getAll()).map(p=>state(p,'PrimitiveId Content X Y Rotation FontSize'));
const rectangles = (await eda.sch_PrimitiveRectangle.getAll()).map(p=>state(p,'PrimitiveId TopLeftX TopLeftY Width Height'));
const net = await eda.sch_Netlist.getNetlist('JLCEDA');
let drc = null;
try { drc = await eda.sch_Drc.check(true,false,true); } catch {}
await guard();
return {doc,parts,wires,texts,rectangles,net,drc};
