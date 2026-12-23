"""Extract declared candidates only from a successfully verified local assembly."""
import sys,sqlite3,json,re,hashlib
from pathlib import Path
from contextlib import closing
from catalog import dump,unpack,require
from module_verify import verify
from extract import read

def collect(spec,folder):
    doc=read(folder/'combined.json')
    audit=read(folder/'assembly.json')
    review=read(folder/'review/review.json')
    report=read(folder/'verification.json')
    result=read(folder/'native/result.json')['value']
    require(review['ok'] and not review['errors'],'review failed')
    require(report['libraryChecks']==3*len(doc['parts']),'library identity incomplete')
    actual=verify(doc,result,0,0)
    require(not actual['errors'] and all(report[k]==v for k,v in actual.items()),'reopen verification failed')
    frames=list(unpack(doc))
    for key,entry in spec['catalog'].items():
        if 'candidate' not in entry:continue
        request=entry['candidate'];slug=request['slug']
        require(re.fullmatch('[a-z0-9-]+',slug) and request['limits'] and request['source'],'candidate metadata')
        mapping=audit['mapping'][key]
        m=frames[mapping['number']-1]
        x,y=mapping['origin'];w,h=m['size']
        planned=sorted((r['value'],x+r['x'],y+r['y']) for hd,r in m['geometry']
            if r.get('key')=='NET' and r.get('valueVisible'))
        visible=sorted((a['Value'],a['X'],a['Y']) for wire in result['wires'] for a in wire['attrs']
            if a['Key']=='Name' and a['ValueVisible'] and x<=a['X']<=x+w and y-h<=a['Y']<=y)
        require(planned==visible,'visible wire labels changed on reopen')
        refs=set(m['parts'])
        require(refs==set(mapping['refs'].values()) and refs and m['ports'],'bad extraction')
        require('draft' in entry and m['title']==entry['draft']['title'],'expected new module')
        require(set(m['ports'])==set(entry['draft']['ports']),'interface drift')
        for ref,part in entry['draft']['parts'].items():
            p=m['parts'][mapping['refs'][ref]]
            require(p['code']==part['code'] and p['bom'] and p['pins']=={n:mapping['nets'][v] if v else '' for n,v in part['pins'].items()},'candidate mismatch '+ref)
        for warning in review['warnings']:
            if warning['code']=='UNLOCKED':continue
            require(warning.get('refs') and not refs.intersection(warning['refs']),'unresolved warning '+warning['code'])
        m['candidate']=dict(request,provides=entry.get('provides',[]),state='software-only')
        yield slug,m,dict(page=actual['page'],reviewWarnings=review['warnings'],drc=actual['drc'],
            errors=actual['errors'],saved=actual['saved'],closed=actual['closed'],refs=sorted(refs),
            identityChecks=len(refs)*3,sourceHash=hashlib.sha256((folder/'native/result.json').read_bytes()).hexdigest())

def archive(spec,folder):
    sys.path.append(str(Path(__file__).resolve().parent.parent))
    import pilot_library as library
    root=library.HOME
    pending=list(collect(spec,folder))
    require(pending,'no candidates declared')
    target=folder/'candidates';target.mkdir(exist_ok=True)
    with closing(sqlite3.connect((root/'library.sqlite').as_uri()+'?mode=rw',uri=True)) as db:
        db.execute('PRAGMA foreign_keys=ON')
        with db:
            db.execute('BEGIN IMMEDIATE')
            library.check(db)
            for slug,m,report in pending:
                path=target/(slug+'.json');proof=target/(slug+'.review.json')
                dump(path,m);dump(proof,report)
                k,_=library.doc(db,path,'circuit')
                if db.execute('SELECT 1 FROM circuits WHERE slug=? AND document_id=?',(slug,k)).fetchone():continue
                require(not db.execute('SELECT 1 FROM circuits WHERE slug=? AND review_state NOT LIKE ?',(slug,'候选%')).fetchone(),'existing non-candidate')
                evidence,_=library.doc(db,proof,'verification')
                library.insert(db,slug,k,m,report=evidence)
                db.execute('UPDATE circuits SET review_state=? WHERE slug=? AND document_id=?',('候选 · L1 软件检查通过，未实测',slug,k))
            library.check(db)
        library.catalog(db)

if __name__=='__main__':
    manifest,folder=map(Path,sys.argv[1:])
    archive(read(manifest),folder)
