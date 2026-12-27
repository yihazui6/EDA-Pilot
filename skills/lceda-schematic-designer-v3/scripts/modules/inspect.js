const st=(item,keys)=>Object.fromEntries(keys.split(' ').map(k=>[k,item['getState_'+k]?.()]));
const A=async id=>(await at.getAll(id)).map(v=>st(v,"PrimitiveId Key Value X Y KeyVisible ValueVisible Rotation AlignMode FontSize Color"));
const C=async c=>({...st(c,"PrimitiveId ComponentType Component Symbol Footprint Designator Name X Y Rotation Mirror AddIntoBom AddIntoPcb SupplierId ManufacturerId OtherProperty"),attrs:await A(c.getState_PrimitiveId())});
const PIN=async id=>(await pc.getAllPinsByPrimitiveId(id)).map(v=>st(v,"PrimitiveId PinNumber PinName X Y Rotation NoConnected"));
const parts=[],symbols=[],misc=[];
for(const c of await pc.getAll()){
 const id=c.getState_PrimitiveId(),typ=c.getState_ComponentType();
 const b=st(c,"PrimitiveId ComponentType Component Symbol Footprint Designator Name X Y Rotation Mirror AddIntoBom AddIntoPcb SupplierId ManufacturerId Net");
 if(typ==='part'){
  const pins=await PIN(id);
  parts.push({ref:b.Designator,nc:Object.fromEntries(pins.map(p=>[p.PinNumber,!!p.NoConnected])),pins,info:b,attrs:(await A(id)).filter(v=>v.ValueVisible||v.KeyVisible||v.Key==='Value')});
 }else if(typ==='sheet')misc.push({...b,props:c.getState_OtherProperty()});else symbols.push({...b,attrs:(await A(id)).filter(v=>v.Key==='NET'||v.ValueVisible)});
}
const wires=[];
for (const w of await wa.getAll())wires.push({...st(w,'PrimitiveId Line Net Color'),attrs:await A(w.getState_PrimitiveId())});
const texts=(await eda.sch_PrimitiveText.getAll()).map(o=>st(o,"PrimitiveId X Y Content AlignMode FontSize Rotation"));
const rectangles=(await eda.sch_PrimitiveRectangle.getAll()).map(o=>st(o,"PrimitiveId TopLeftX TopLeftY Width Height FillStyle"));
const net=await eda.sch_Netlist.getNetlist("JLCEDA");
let drc;
try{drc=await eda.sch_Drc.check(true,false,true)}catch(err){drc=String(err)}
const svg=await eda.sch_ManufactureData.getSvgFile();return {saved,closed,activeTab,src:await fm.getDocumentSource(),doc:await sel.getCurrentDocumentInfo(),parts,symbols,misc,wires,texts,rectangles,net,drc,svg:await svg?.text()};
