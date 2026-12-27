const before=await pc.getAll(),base=await fm.getDocumentSource();
if(before.length!==1||before[0].getState_ComponentType()!=='sheet'||(await wa.getAll()).length||/"type":"(TEXT|RECT|LINE|WIRE)"/.test(base))throw Error('not blank');
const shape=before[0].getState_OtherProperty();
const [X,Y]=(m.frames||m.pitch)?m.origin:[275,550],seed={};
if(m.frames){

 const set=Object.fromEntries(Object.entries({Size:'A3','Page Size':'A3',Width:1654,Height:1169}).map(([k,value])=>[k,{showTitle:false,showValue:false,value}]));
 await eda.dmt_Schematic.modifySchematicPageTitleBlock(true,set);await wait(1100);await guard();
 const sheet=(await pc.getAll())[0].getState_OtherProperty();if(+sheet.Width!==1654||+sheet.Height!==1169)throw Error("A3");
}
let index=0;
for(const [h,r] of m.geometry){
 if(h.type!=='COMPONENT')continue;
 if(++index%15===0){await guard();if(!await sd.save())throw Error("checkpoint")};const p=Object.values(m.parts).find(q=>q.id===h.id),n=m.flags[h.id];
 let c=p?await pc.create({libraryUuid:p.library,uuid:p.device},X+r.x,Y+r.y,undefined,0,false,p.bom!==false,true):await pc.createNetFlag(n==='GND'?'Ground':'Power',n,X+r.x,Y+r.y,0,false);
 if(!c)throw Error(h.id);
 const id=c.getState_PrimitiveId();seed[h.id]=id;
 if(p){
 if(c.getState_SupplierId()!==p.code)throw Error(p.ref);
 await pc.modify(id,{designator:p.ref,rotation:r.rotation});
 for(const pin of await pc.getAllPinsByPrimitiveId(id)){
 const xy=p.pinXY[pin.getState_PinNumber()];
 if(Math.abs(X+xy[0]-pin.getState_X())>1e-6||Math.abs(Y+xy[1]-pin.getState_Y())>1e-6)throw Error('geometry '+p.ref+' '+pin.getState_PinNumber()+' '+JSON.stringify([xy,pin.getState_X(),pin.getState_Y()]));
 }
 }
}
await wait(900);return {src:await fm.getDocumentSource(),seed,base,shape,X,Y};
