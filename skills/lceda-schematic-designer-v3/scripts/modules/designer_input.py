"""Export the verified electrical definition only. Retain EPCM alongside it for geometry."""
from extract import read
from pathlib import Path
import sys,json
def export(m):
    display={a['parentId']:a['value'] for h,a in m['geometry'] if h['type']=='ATTR' and a['key'] in ('图面标注','Name') and a.get('valueVisible')}
    rails=set(m['flags'].values())
    if 'GND' not in rails or not all(isinstance(n,str) and n.strip() for n in rails) or not rails<=set(m['ports']):
        raise ValueError('模块电源与端口不匹配')
    v={'name':m['title']+str(len(m['parts'])//3),'power':['GND']+sorted(rails-{'GND'}),'ground':['GND'],'components':{},'nets':{k:p['internal'] for k,p in m['ports'].items()},'noConnect':[]}
    for k,p in m['parts'].items():
        c={t:p[t] for t in ['library','device','symbol','footprint','model']}
        c.update(lcsc=p['code'],display=display[p['id']],block=m['title'],pins={})
        for pin,net in p['pins'].items():
            if p['nc'][pin] != (net==''):raise ValueError('NC mismatch')
            if not net:v['noConnect'].append(k+'.'+pin)
            c['pins'][pin]=net or None
        v['components'][k]=c
    return v
def map_supply(v,target):
    # Explicit, same-voltage notation only. The source EPCM module is never edited.
    if len(v['power'])!=2:raise ValueError('仅单供电网允许显式改名')
    old=v['power'][1]
    groups=[{'3V3','V3V3','3.3V','VCC3V3','VCC_3V3','+3.3V'},{'5V','V5V','+5V'}]
    if not any({old,target}<=g for g in groups) or target in v['nets'] and old!=target:
        raise ValueError('禁止改电压、合并网络或推断特殊电源域')
    v['power'][1]=target
    v['nets'][target]=v['nets'].pop(old)
    for item in v['components'].values():
        item['pins']={k:target if n==old else n for k,n in item['pins'].items()}

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('input');parser.add_argument('output')
    parser.add_argument('--supply',choices=['+3.3V','+5V'])
    a=parser.parse_args()
    v=export(read(a.input))
    if a.supply:map_supply(v,a.supply)
    with Path(a.output).open('x',encoding='utf8') as f:json.dump(v,f,ensure_ascii=False,indent=2)
