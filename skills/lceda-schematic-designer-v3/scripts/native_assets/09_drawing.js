await guard();
const preCounts=[];
let ready=false;
for(let k=0;k<50;k++){
    await wait(650);await guard();
    const state=[(await wa.getAll()).length,(await pc.getAll('part',false)).length,(await pc.getAll('netflag',false)).length];
    preCounts.push(state);
    if(state[0]===cfg.wires&&state[1]===cfg.parts&&state[2]===cfg.flags){ready=true;break}
}
requireV2(ready,'绘制图框前对象计数异常 '+JSON.stringify(preCounts));
requireV2(!(await rect.getAll()).length&&!(await tx.getAll()).length,'页面已有图文');
const rects=[],texts=[];
const BLUE='#124e7e',TEAL='#08696b',INK='#18344b',MUTED='#476378',WARN='#ae4517';
const estimate=str=>Array.from(str).reduce((n,c)=>n+(c.codePointAt(0)>=0x2e80?1:'il.: '.includes(c)?.31:.64),0);
async function box(x,y,w,h,stroke,fill,sw=1){
    const obj=await rect.create(x,y,w,h,0,0,stroke,fill,sw,0,fill?'Solid':'None');
    requireV2(obj,'矩形创建失败');
    rects.push(obj.getState_PrimitiveId());
}
async function text(x,y,str,size,color,bold=false,align=2,limit=0){
    if(!str)return;
    str=String(str);
    if(limit>0)size=Math.min(size,limit/Math.max(1,estimate(str)));
    const obj=await tx.create(x,y,str,0,color,null,size,bold,false,false,align);
    requireV2(obj,'文字创建失败 '+str);
    texts.push(obj.getState_PrimitiveId());
}
for(const [i,f] of data.frames.entries()){
    const {x,y,w,h,title,info}=f;
    const energy=/供电|充电|稳压|电源|电流|电池|LDO|POWER|BUCK/i.test(title);
    const bg=energy?'#e9f5f2':'#edf4fa',cc=energy?TEAL:BLUE;
    await box(x,y,w,h,cc,null);
    await box(x+1,y-1,w-2,34,bg,bg,.5);
    await box(x,y,42,36,cc,cc);
    await text(x+21,y-18,String(i+1).padStart(2,'0'),14,'#ffffff',true,5);
    const room=Math.max(36,w-84);
    if(info&&estimate(title)*15+estimate(info)*10.5+12>room){
        await text(x+54,y-11,title,13.5,cc,true,2,room);
        await text(x+54,y-26,info,9.5,MUTED,false,2,room);
    }else{
        await text(x+55,y-18,title,15,cc,true,2,room);
        await text(x+w-15,y-18,info,10.5,MUTED,false,8);
    }
}
for(const n of data.notes)await text(n.x,n.y,n.text,10,n.style==='warn'?WARN:MUTED,false,5);
await box(32,185,6,143,TEAL,TEAL);
await text(56,165,cfg.layout,23,INK,true,2,cfg.w-833);
for(const [i,line] of data.footer.slice(0,3).entries())await text(57,124-i*28,line,13,MUTED,false,2,cfg.w-835);
const saved=await saveV2();
return {saved,rects,texts,preCounts};
