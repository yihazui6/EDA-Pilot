/* Compare two native EPCM exports at equal scale without grid. Keep numbering separate. */
const fs=require('fs'),path=require('path'),sharp=require('sharp')
function load(dir){
 const get=f=>JSON.parse(fs.readFileSync(path.join(dir,f),'utf8').replace(/^\uFEFF/,''))
 const v=get(fs.existsSync(path.join(dir,'native','result.json'))?'native/result.json':'result.json').value
 const electrical=Object.values(JSON.parse(v.net).components).map(c=>[c.props.Designator,Object.entries(c.pinInfoMap).map(([p,b])=>[p,b.net]).sort()]).sort()
 const nc=v.parts.flatMap(p=>Object.keys(p.nc).filter(n=>p.nc[n]).map(n=>p.ref+'.'+n)).sort()
 return {electrical,nc,frames:get('combined.json').frames,svg:v.svg.replace('fill="url(#gridPattern)"','fill="#ffffff"')}
}
function crop(svg,[x,y],[w,h]){
 const s=svg.replace(/<svg [^>]+>/,r=>r.replace(/width="[^"]+"/,'width="'+2*w+'"').replace(/height="[^"]+"/,'height="'+2*h+'"').replace(/viewBox="[^"]+"/,'viewBox="'+[x,-y,w,h].join(' ')+'"'))
 return sharp(Buffer.from(s)).flatten({background:'#fff'})
}
async function check(){
 const [old,dir]=process.argv.slice(2),a=load(old),b=load(dir),same=(x,y)=>JSON.stringify(x)===JSON.stringify(y)
 const result={netsEqual:same(a.electrical,b.electrical),ncEqual:same(a.nc,b.nc),frames:[]}
 const delta=process.argv.includes('--delta')
 if(delta){
  const pins=d=>Object.fromEntries(d.electrical.flatMap(([ref,ns])=>ns.map(([n,v])=>[ref+'.'+n,v])))
  const x=pins(a),y=pins(b)
  result.changedPins=Object.keys(x).filter(k=>x[k]!==y[k]).map(k=>[k,x[k],y[k]])
  result.addedPins=Object.keys(y).filter(k=>!(k in x)).map(k=>[k,y[k]])
  result.ncRemoved=a.nc.filter(k=>!b.nc.includes(k))
  result.ncAdded=b.nc.filter(k=>!a.nc.includes(k))
  result.removedFrames=a.frames.filter(f=>!b.frames.some(p=>p.title===f.title))
 }
 await sharp(Buffer.from(b.svg),{density:144}).flatten({background:'#fff'}).png().toFile(path.join(dir,'page.png'))
 await sharp(path.join(dir,'page.png')).resize(1320).toFile(path.join(dir,'overview.png'))
 for(const f of b.frames){
  const src=a.frames.filter(p=>p.title===f.title)
  if(delta&&(!src.length||!same(f.size,src[0].size))){
    result.frames.push({title:f.title,status:src.length?'resized':'added'})
    continue
  }
  if(src.length!==1||!same(f.size,src[0].size))throw Error(f.title)
  const x=await crop(a.svg,src[0].origin,f.size).raw().toBuffer(),y=await crop(b.svg,f.origin,f.size).raw().toBuffer()
  let number=0,body=0
  for(let i=0;i<x.length;i+=3)if(x[i]!=y[i]||x[i+1]!=y[i+1]||x[i+2]!=y[i+2]){
   const px=i/3,w=f.size[0]*2
   if(px%w<84 && px<72*w)number++
   else body++
  }
  result.frames.push({title:f.title,numberPixelsChanged:number,otherPixelsChanged:body})
 }
 fs.writeFileSync(path.join(dir,'comparison.json'),JSON.stringify(result,null,2))
 console.log(result)
 if(delta)return
 if(!result.netsEqual||!result.ncEqual||a.frames.length!==b.frames.length||result.frames.some(f=>f.otherPixelsChanged))process.exitCode=1
}
check().catch(e=>{console.error(e);process.exitCode=1})
