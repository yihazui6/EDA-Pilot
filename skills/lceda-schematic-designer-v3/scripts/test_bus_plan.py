"""Offline catalog and I2C regression tests. No database writes or native session."""
from pathlib import Path
import sys,unittest
tools = Path(__file__).resolve().parent/'modules'
if len(sys.argv)>1 and Path(sys.argv[1]).is_dir():
    tools = Path(sys.argv.pop(1)).resolve()/'scripts'
sys.path.insert(0,str(tools))
from discover import search
from bus_plan import evaluate,address,gpio

class Planning(unittest.TestCase):
    def setUp(self):
        self.card=dict(slug='demo',kind=['温湿度'],title='温湿度采集',models=[('C001','EX-01')],state='候选 L1',source='datasheet',
                       portable=True,volts=3.3,khz=100,address='0x44',ports=['SDA','SCL'])
        self.policy=dict(volts=3.3,khz=100,bus='I2C',tolerance=.05,sinkMA=3,capacitancePF=100)
    def test_find(self):
        for query in ('C001','EX-01','EX','温湿度检测','humidity'):
            self.assertEqual(search(query,[self.card],self.policy)['decision'],'reuse')
        self.assertEqual(search('OLED显示',[self.card],self.policy)['decision'],'missing')
    def test_ineligible(self):
        for kwargs in [dict(volts=5),dict(address=None),dict(volts=None),dict(source=None),dict(state='L0'),dict(ports=[])]:
            self.assertEqual(search('温湿度',[dict(self.card,**kwargs)],dict(self.policy,mode='auto'))['decision'],'review')
    def test_tie(self):
        options=[self.card,dict(self.card,slug='alternative')]
        pick=lambda **kw:search('温湿度',options,dict(self.policy,**kw))['selected']
        self.assertIsNone(pick())
        self.assertEqual(pick(mode='auto')['slug'],'alternative')
        self.assertEqual(pick(preferred=['demo'])['slug'],'demo')
        self.assertEqual(pick(ratings={'demo':{'stock':1,'source':'test'}})['slug'],'demo')
    def test_address(self):
        used=set()
        address('0x3D',used);address('0x44',used)
        for a in ('0x3d','0x78','0x00'):
            with self.assertRaises(ValueError):address(a,used)
    def test_pullups(self):
        self.assertEqual(evaluate([10000,2200],self.policy)['equivalentOhms'],1803.28)
        for values in ([],[0],[2200,2200,2200],[22000]):
            with self.assertRaises(ValueError):evaluate(values,self.policy)
    def test_pins(self):
        p=dict(pinXY={k:[100,-10*k] for k in range(4)},nc={0:False,1:True,2:True,3:True},pins={0:'key',1:'',2:'',3:''})
        row=dict(geom=dict(pins=[dict(pinNumber=k,pinName='IO'+str(k),side='left') for k in range(4)]))
        policy=dict(availableGPIO=list(range(4)),reservedGPIO=[1])
        self.assertEqual([c['gpio'] for c in gpio(p,row,policy)],[2,3])
        policy['reservedGPIO'].append(3)
        with self.assertRaises(ValueError):gpio(p,row,policy)
if __name__=='__main__':unittest.main()
