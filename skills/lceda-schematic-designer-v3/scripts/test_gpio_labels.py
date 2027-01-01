"""Behavioral tests for the IO name → short symbol → signal convention."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import board
import circuits
import directed
import gpio_labels
import verify


def example():
    # Geometry-only fixture, never written to an editor.
    ports = [('PA0','ADC_A'),('PA1','ADC_C'),('PB12','nFAULT'),('PB13','INLA'),
             ('PA8','INHA'),('NRST','RST'),('PA2',None),('PA3','PA3')]
    pins = {str(i):net for i,(_,net) in enumerate(ports,1)}
    geom = dict(bodyBBox=dict(minX=-40,minY=-30,maxX=40,maxY=30),
                pins=[dict(pinName=name,pinNumber=str(i+1),
                           x=-50 if i<2 else 50,y=20-(i if i<2 else i-2)*10,
                           side='left' if i<2 else 'right')
                      for i,(name,_) in enumerate(ports)])
    chip = dict(geom=geom,pins=pins,device='dummy',library='dummy',model='MCU',
                symbol='model',footprint='body',lcsc='dummy',value='MCU',bom=True,pcb=True)
    data = dict(name='IO fixture',components={'U1':chip},power=['GND'],ground=['GND'],
                modules=[dict(title='Control',info='',refs=['U1'])])
    return data


def sample(data=None):
    _,plan,result = next(board.candidates(data or example()))
    assert result['ok'],result['errors']
    return plan


def wire_snapshot(plan):
    snap=dict(symbols=[],wires=[],netLabelStyle='default')
    for w in gpio_labels.expand(plan['wires']):
        if 'short' in w:
            x,y=w['short']
            snap['symbols'].append(dict(X=x,Y=y,ComponentType='short_symbol',
                                        pins=[dict(X=x-10,Y=y),dict(X=x+10,Y=y)]))
        x,y,a=w.get('labelAnchor',w['text'][:3])
        attr=dict(Key='Name',Value=w['n'],ValueVisible=True,X=x,Y=y,AlignMode=a)
        snap['wires'].append(dict(Line=w['path'][0],Net=w['n'],attrs=[attr]))
    return snap


def reopened(plan):
    """Synthetic one-frame readback with a separate exported netlist."""
    p, = plan['parts']
    f, = plan['frames']
    info=dict(ComponentType='part',Designator='U1',SupplierId=p['c'],X=p['x'],Y=p['y'],
              Rotation=0,Mirror=False,AddIntoBom=True,AddIntoPcb=True)
    props={'Designator':'U1','Supplier Part':p['c'],'Add into BOM':'yes','Convert to PCB':'yes'}
    for api,key,field in [('Component','Device','d'),('Symbol','Symbol','s'),('Footprint','Footprint','f')]:
        info[api]=dict(uuid=p[field],libraryUuid=p['lib'])
        props[key]=p[field]
    pins=[dict(PinNumber=k,PinName=p['pinInfo'][k][0],X=x,Y=y,NoConnected=n is None)
          for k,(x,y,n) in p['pins'].items()]
    links={k:dict(net=n or '') for k,(x,y,n) in p['pins'].items()}
    attrs=[dict(Key=k,Value=v,X=p['cap'][0],Y=p['cap'][1]+dy,FontSize=size,AlignMode=5,ValueVisible=True)
           for k,v,dy,size in [('Designator','U1',6,10),('Name',p['v'],-6,9.5)]]
    part=dict(ref='U1',info=info,attrs=attrs,pins=pins,nc={q['PinNumber']:q['NoConnected'] for q in pins})
    sheet=dict(ComponentType='sheet',X=0,Y=0,props={'Width':plan['width'],'Height':plan['height'],
               'Size':plan['sheet'],'Page Size':plan['sheet']})
    x,y,w,h=[f[k] for k in ('x','y','w','h')]
    rects=[(32,185,6,143),(x,y,w,h),(x+1,y-1,w-2,34),(x,y,42,36)]
    texts=[(56,165,plan['name'],2),(x+21,y-18,'01',5),(x+55,y-18,f['title'],2)]
    texts.extend((57,124-i*28,t,2) for i,t in enumerate(plan['footer']))
    return dict(wire_snapshot(plan),saved=True,closed=True,svg='<svg/>',drc=[],activeTab='tab',
                doc=dict(uuid='page',parentProjectUuid='project',tabId='tab'),
                info=dict(page=[dict(uuid='page')],parentProjectUuid='project'),
                net=dict(projectId='project',components={'chip':dict(props=props,pinInfoMap=links)}),
                parts=[part],misc=[sheet],rectangles=[dict(TopLeftX=a,TopLeftY=b,Width=c,Height=d)
                                                     for a,b,c,d in rects],
                texts=[dict(X=a,Y=b,Content=c,AlignMode=d) for a,b,c,d in texts])


class TestGPIO(unittest.TestCase):
    def test_signal_and_exclusions(self):
        plan = sample()
        self.assertEqual(gpio_labels.aliases(plan),
                         dict(PA0='ADC_A',PA1='ADC_C',PB12='nFAULT',PB13='INLA',PA8='INHA'))
        self.assertEqual(len(gpio_labels.expand(plan['wires'])),12)
        for w in plan['wires']:
            if 'gpio' not in w:continue
            inner,outer = gpio_labels.split(w)
            x,y = inner['short']
            self.assertEqual({inner['path'][0][2],outer['path'][0][0]},{x-10,x+10})
            self.assertEqual(inner['path'][0][1],y)

    def test_name_conflict(self):
        plan=sample()
        plan['wires'].append(dict(n='pa8'))
        with self.assertRaises(ValueError):gpio_labels.aliases(plan)

    def test_missing_short_or_nondefault_type(self):
        plan=sample()
        snap=wire_snapshot(plan)
        def errors(s):
            out=[]
            verify._check_wires(plan,s,lambda ok,why,*args:None if ok else out.append(why),{})
            return out
        self.assertFalse(errors(snap))
        bad=deepcopy(snap)
        bad['symbols'].pop()
        self.assertTrue(errors(bad))
        bad=deepcopy(snap)
        bad['wires'][0]['attrs'][0]['Bold']=True
        self.assertTrue(errors(bad))
        bad=deepcopy(snap)
        bad['symbols'][0]['pins'][1]['X']+=5
        self.assertTrue(errors(bad))

    def test_template_roundtrip_and_rebind(self):
        data=example()
        plan=sample(data)
        spec=directed.template(data,plan,'ai')
        _,copy,result=next(directed.candidates(data,spec))
        self.assertTrue(result['ok'],result['errors'])
        self.assertEqual(gpio_labels.aliases(copy),gpio_labels.aliases(plan))
        changed=deepcopy(data)
        changed['components']['U1']['pins']['5']='INLA'
        updated=directed.rebind(data,changed,spec)
        _,copy,result=next(directed.candidates(changed,updated))
        self.assertTrue(result['ok'],result['errors'])
        self.assertEqual(gpio_labels.aliases(copy),dict(gpio_labels.aliases(plan),PA8='INLA'))
        spec['frames']['Control']['wires'][0]['gpio']='PA9'
        self.assertFalse(next(directed.candidates(data,spec))[2]['ok'])

    def test_pin_name_and_split_net(self):
        data=example()
        data['components']['U1']['pins']['6']='INHA'
        plan=sample(data)
        snap=reopened(plan)
        self.assertTrue(verify.compare(plan,snap)['ok'])
        links=snap['net']['components']['chip']['pinInfoMap']
        links['5']['net']='PA8'
        result=verify.compare(plan,snap)
        self.assertFalse(result['ok'])
        self.assertEqual(result['stats']['pinDifferences'],1)
        links['6']['net']='PA8'
        self.assertTrue(verify.compare(plan,snap)['ok'])
        snap['parts'][0]['pins'][4]['PinName']='PA9'
        result=verify.compare(plan,snap)
        self.assertTrue(any('U1.5 原生端口名不符' in e for e in result['categories']['electrical']))
        self.assertEqual(result['stats']['pinDifferences'],1)

    def test_archive_exported_port(self):
        plan=sample()
        snap=reopened(plan)
        snap['net']['components']['chip']['pinInfoMap']['5']['net']='PA8'
        report=verify.compare(plan,snap)
        self.assertTrue(report['ok'],report['errors'])
        report['origin']=dict(ok=True,page='page')
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            def collect():
                for name,obj in [('input',plan),('snapshot',snap),('verification',report),
                                 ('target',dict(pid='project',page='page')),('10_reopen',dict(ok=True,value=snap))]:
                    board.save(folder/(name+'.json'),obj)
                return circuits.collect(folder)
            _,_,parts,_,passed,wires=collect()
            self.assertTrue(passed)
            self.assertEqual(parts['U1']['pins']['5'],'INHA')
            self.assertEqual(parts['U1']['identity']['pins']['5'],'PA8')
            port=next(w for w in wires['Control'] if w['net']=='PA8')
            self.assertEqual(port['functionalNet'],'INHA')
            snap['symbols'].pop()
            with self.assertRaises(ValueError):collect()


if __name__=='__main__':
    unittest.main()
