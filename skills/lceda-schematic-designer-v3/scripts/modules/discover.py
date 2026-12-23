"""Read-only SQLite discovery. Only materialize the selected module."""
import json,sqlite3,hashlib,re
from contextlib import closing
from pathlib import Path

import sys
sys.path.append(str(Path(__file__).resolve().parent.parent))
from pilot_paths import library_home
DB=library_home()/'library.sqlite'
ALIASES={'温湿度':['温湿度','温度和湿度','湿度和温度','温湿度计','humidity'],'OLED':['oled','有机发光显示'],'按键':['按键','按钮','button'],'复位':['复位','reset']}
def connect():
    return sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True)

def tags(q):
    return {k for k,v in ALIASES.items() if any(t in q.lower() for t in v)}

def cards():
    with closing(connect()) as db:
        for slug,rev,title,state,sha,schema,meta,ports in db.execute("""
            SELECT slug,revision,title,review_state,document_id,json_extract(body,'$.schema'),
            json_extract(body,'$.candidate'),json_extract(body,'$.ports')
            FROM latest JOIN documents ON document_id=digest ORDER BY slug"""):
            info=json.loads(meta or '{}')
            models=db.execute("SELECT DISTINCT lcsc,json_extract(details,'$.model') FROM parts WHERE slug=? AND revision=? ORDER BY lcsc",(slug,rev)).fetchall()
            limits=info.get('limits','')
            def field(pattern,cast):
                values=set(re.findall(pattern,limits,re.I))
                return cast(values.pop()) if len(values)==1 else None
            yield dict(slug=slug,revision=rev,title=title,state=state,digest=sha,kind=sorted(tags(title)),models=models,
                ports=sorted(json.loads(ports or '[]')),source=info.get('source'),limits=limits,
                volts=info.get('volts',field(r'([0-9]+(?:[.][0-9]+)?)\s*V\b',float)),
                khz=info.get('khz',field(r'(\d+)\s*kHz\b',int)),address=info.get('address',field(r'0x[0-9a-f]{2}\b',str)),
                portable=schema=='epcm-lceda4/0.1')

def rank(card,exact,policy):
    # Ratings supplied with evidence by the caller, never assume missing price or stock.
    level=int((re.search(r'L([1-4])',card['state']) or ['','0'])[1])
    weights=dict(match=60,validation=20,preference=5,cost=5,stock=5,adaptation=5)
    weights.update(policy.get('weights',{}))
    ratings=policy.get('ratings',{}).get(card['slug'],{})
    metrics=dict(match=1 if exact else .75,validation=level/4,
                 preference=int(card['slug'] in policy.get('preferred',[])))
    for key in ('stock','cost','adaptation'):
        if key in ratings and ratings.get('source'):metrics[key]=ratings[key]
    if any(w<0 for w in weights.values()) or any(not 0<=v<=1 for v in metrics.values()):
        raise ValueError('invalid weight or rating')
    return {k:weights[k]*v for k,v in metrics.items()}

def search(q,items,policy):
    if not q.strip():raise ValueError('empty function')
    matches=[]
    for c in items:
        exact=q.lower() in [s.lower() for row in c['models'] for s in row if s]+[c['slug'].lower(),c['title'].lower()]
        if not (exact or tags(q)&set(c['kind']) or q.lower() in c['title'].lower()
                or any(model and model.lower().startswith(q.lower()+'-') for _,model in c['models'])):continue
        reasons=[]
        if not c['portable']:reasons.append('no transferable geometry')
        if not c['source'] or not re.search('L[1-4]',c['state']):reasons.append('needs evidence')
        for field in ['volts','khz']:
            if field in policy and c[field]!=policy[field]:reasons.append('incompatible or unknown '+field)
        if policy.get('bus')=='I2C' and (not {'SDA','SCL'}<=set(c['ports']) or not c['address']):reasons.append('I2C interface incomplete')
        if str(c['address']).lower() in [s.lower() for s in policy.get('reserved',[])]:reasons.append('address occupied')
        points=rank(c,exact,policy)
        matches.append(dict(c,score=sum(points.values()),points=points,blocked=reasons))
    matches.sort(key=lambda x:(bool(x['blocked']),-x['score'],x['slug']))
    ok=[c for c in matches if not c['blocked']]
    tie=len(ok)>1 and ok[0]['score']==ok[1]['score']
    pick=ok[0] if ok and (not tie or policy.get('mode')=='auto') else None
    return dict(query=q,matches=matches,selected=pick,decision='reuse' if pick else 'review' if matches else 'missing')

def retrieve(card):
    with closing(connect()) as db:
        row=db.execute('SELECT body FROM latest JOIN documents ON document_id=digest WHERE slug=? AND revision=? AND digest=?',(card['slug'],card['revision'],card['digest'])).fetchone()
    if not row or hashlib.sha256(row[0].encode()).hexdigest()!=card['digest']:raise ValueError('stale module')
    return json.loads(row[0])

def main():
    items=list(cards())
    print(json.dumps([search(q,items,{}) for q in sys.argv[1:]] if sys.argv[1:] else items,ensure_ascii=False,indent=1))

if __name__=='__main__':
    main()
