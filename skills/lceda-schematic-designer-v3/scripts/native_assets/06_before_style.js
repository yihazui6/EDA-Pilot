await guard();
requireV2((await pc.getAll('part',false)).length===cfg.parts&&!(await wa.getAll()).length,'标注前图页计数异常');
const source=await fm.getDocumentSource();
requireV2(source,'无法取得标注前原生备份');
return {source,signature:signature(source)};
