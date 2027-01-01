"""Behavioral tests for the IO name → short symbol → signal convention."""
from copy import deepcopy
import unittest

import board
import gpio_labels
import verify


def sample():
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
    _,plan,result = next(board.candidates(data))
    assert result['ok'],result['errors']
    return plan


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
        snap=dict(symbols=[],wires=[],netLabelStyle='default')
        for w in gpio_labels.expand(plan['wires']):
            if 'short' in w:
                x,y=w['short']
                snap['symbols'].append(dict(X=x,Y=y,ComponentType='short_symbol',
                                            pins=[dict(X=x-10,Y=y),dict(X=x+10,Y=y)]))
            x,y,a=w.get('labelAnchor',w['text'][:3])
            attr=dict(Key='Name',Value=w['n'],ValueVisible=True,X=x,Y=y,AlignMode=a)
            snap['wires'].append(dict(Line=w['path'],Net=w['n'],attrs=[attr]))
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


if __name__=='__main__':
    unittest.main()
