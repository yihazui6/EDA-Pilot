"""Read-only electrical screening on the normalized physical pin map.

Explicit part numbers and operating scenarios bound the evidence. No CAD, no
inferred approvals, no invented battery or LED specifications.
"""
import math
import re
from collections import defaultdict

SOURCES = {
    'UMW': 'https://www.umw-ic.com/static/pdf/fc94ef2c75a185f3e66737ebb4fd777c.pdf',
    'TOP': 'https://www.toppwr.com/uploadfile/file/20240125/65b1c5246d0a0.pdf',
    'AP': 'https://www.diodes.com/assets/Datasheets/AP2112.pdf#page=8',
    'ESP': 'https://docs.espressif.com/projects/esp-hardware-design-guidelines/zh_CN/latest/esp32s3/schematic-checklist.html',
    'CC': 'https://www.ti.com/lit/ds/symlink/tps25852-q1.pdf',
    'BC': 'https://www.ti.com/lit/an/slvae17a/slvae17a.pdf',
    'BQ': 'https://www.ti.com/lit/ds/symlink/bq24392.pdf',
}
# Nominal Rprog (ohms) -> mA. Discrete table only. Never extrapolate.
TP = {
    'C725790': ('UMW', {1200:1000,2400:500,3000:400,4000:300,6000:200,12000:100}),
    'C16581': ('TOP', {1100:1000,1200:900,1400:780,1600:690,2000:580,
                       3000:400,4000:300,5000:250,10000:130,20000:70,30000:50}),
}
SPEC = {
    'usb': 'noChargeOnPC usbOnlyBoot nativeFlash reversible voltageV pcLimitMa chargerLimitMa systemMa diodeDropV vbusNet',
    'battery': 'chargeMa chargeV minV ccMinV maxChargeMa requireTemp',
    'rail': 'voltageV peakMa continuousMa net',
    'tft': 'ref vfV maxMa supplyV ledaPin ledkPin',
}
LDO = 'ref source vinPin voutPin vinMinV vinMaxV voutV ratedMa dropoutV peakMa limitW'
BOOL = 'requireTemp noChargeOnPC usbOnlyBoot nativeFlash reversible'.split()
STR = 'ref net source vinPin voutPin vbusNet ledaPin ledkPin'.split()


def _need(ok, msg):
    if not ok:
        raise ValueError('electrical.' + msg)


def _group(path, options, fields):
    _need(type(options) is dict, path + ' 必须为对象')
    for key, val in options.items():
        label = path + '.' + str(key)
        _need(key in fields.split(), label + ' 字段未知')
        if key in BOOL:
            _need(type(val) is bool, label + ' 须为布尔值')
        elif key in STR:
            _need(type(val) is str and val.strip() == val and val, label + ' 须为非空字符串')
        else:
            _need(type(val) in (int, float) and 0 <= val <= 1e9 and math.isfinite(val)
                  and (val > 0 or key in ('systemMa','diodeDropV','dropoutV')),
                  label + ' 须为有限正数，未知时省略')
    for k, v in [('vinMinV','vinMaxV'), ('continuousMa','peakMa')]:
        if k in options and v in options:
            _need(options[k] <= options[v], path + '.' + k + ' 大于 ' + v)


def validate(options):
    """Validate the electrical sub-object, including all optional profiles."""
    _need(type(options) is dict, '配置须为对象')
    for key, obj in options.items():
        if key == 'ldos':
            _need(type(obj) is list, 'ldos 须为数组')
            seen = set()
            for i, row in enumerate(obj):
                path = f'ldos[{i}]'
                _group(path, row, LDO)
                _need(not (set(LDO.split()) - row.keys()), path + ' 缺少参数，请参照 electrical.md')
                _need(row['ref'] not in seen and row['vinPin'] != row['voutPin'], path + ' 重复位号或输入输出同脚')
                seen.add(row['ref'])
        elif key == 'rf':
            _need(type(obj) is bool, 'rf 须为布尔值')
        else:
            _need(key in SPEC, str(key) + ' 字段未知')
            _group(key, obj, SPEC[key])
    t = options.get('tft', {})
    if t:
        _need(bool(t.get('ref')), 'tft 缺少连接器 ref')
        _need(t.get('ledaPin','3') != t.get('ledkPin','2'), 'tft 的 LEDA 与 LEDK 不能同脚')


def _quantity(part, cap=False):
    """Only recognize unambiguous resistance and capacitance, never a bare part ID."""
    raw = str(part.get('libraryValue') or part.get('value') or '').strip()
    raw = raw.replace('µ','u').replace('μ','u').replace('Ω','Ω')
    pattern = (r'([0-9.]+)\s*([pnu]?)F' if cap else
               r'([0-9.]+)\s*([kKM]?)(?:R|Ω|[Oo]hm)?')
    match = re.fullmatch(pattern + r'(?:\s+.*)?', raw)
    if not match:
        return None
    try:
        n = float(match[1]) * {'':1,'M':1e6,'K':1000,'k':1000,'n':1e-9,'p':1e-12,'u':1e-6}[match[2]]
    except ValueError:
        return None
    return n if math.isfinite(n) else None


class Review:
    def __init__(self, data, options):
        self.opts = options
        self.usb = options.get('usb', {})
        self.bat = options.get('battery', {})
        self.rail = options.get('rail', {})
        self.ground = set(data.get('ground') or ['GND'])
        self.power = set(data.get('power', [])) - self.ground
        self.parts = {r:c for r,c in sorted(data['components'].items()) if c.get('fit') != 'DNP'}
        self.report = {'errors':[], 'warnings':[], 'checks':[]}
        self.applied = set()
        self.by_code = defaultdict(list)
        self.pairs = defaultdict(list)
        self.ports = []
        self.vbus = set()
        self.five = set()
        self.nominal = {}
        self.data_nodes = defaultdict(set)
        self.battery = set()
        self.direct_pc = []
        for r, p in self.parts.items():
            self.by_code[p['lcsc']].append(r)
            pins = p['pins']
            if all(n in pins for n in ('A5','B5','A6','A7','B6','B7')):
                self.ports.append(r)
                self.vbus.update(pins.get(k) for k in ('A4B9','B4A9','A4','A9','B4','B9'))
            if r.startswith(('R','L','C')) and len(pins) == 2 and all(pins.values()):
                a,b = pins.values()
                if a != b:
                    self.pairs[a].append((r,b))
                    self.pairs[b].append((r,a))
                    value = _quantity(p)
                    if r.startswith('R') and value is not None and value <= 100 and p.get('fit') != '条件装配':
                        self.bridge(a,b)
            if p['lcsc'] == 'C128408':  # BQ24392 data switch, when enabled
                for x,y in [('2','8'),('3','7')]:
                    self.bridge(pins.get(x),pins.get(y))
            if p['lcsc'] == 'C51118':
                self.nominal[pins.get('5')] = 3.3
            if p['lcsc'] in TP:
                self.battery.add(pins.get('5'))
        if self.usb.get('vbusNet'):
            self.vbus.add(self.usb['vbusNet'])
        self.vbus.discard(None)
        self.battery.discard(None)
        self.connector_vbus=self.vbus.copy()
        for r,c in self.parts.items():
            if c.get('manufacturerPart')!='TPS22918DBVR' or c.get('fit')=='条件装配':continue
            vi,g,en,vo=(self.pin(r,i) for i in (1,2,3,6))
            if vi in self.connector_vbus and vi==en and g in self.ground and vo and vo not in self.ground:
                self.vbus.add(vo)
                self.warn('USB_RAMP',f'{r} 按常开负载开关追踪，须实测浪涌、压降和掉电切换',r)
        self.five.update(self.vbus)
        # Only promote a known, populated forward supply path, never an inferred net name.
        for diode in self.by_code['C8678']:
            if self.parts[diode].get('fit')!='条件装配' and self.pin(diode,2) in self.vbus:
                k=self.pin(diode,1)
                if k and k not in self.ground:self.five.add(k)
        self.on_usb=set(self.five)
        for reg in self.by_code['C51118']:
            vi,en,vo=(self.pin(reg,x) for x in (1,3,5))
            if (self.parts[reg].get('fit')!='条件装配' and vi in self.five and
                    en==vi and vo and vo not in self.ground and self.pin(reg,2) in self.ground):
                self.on_usb.add(vo)
        if self.rail.get('net') and 'voltageV' in self.rail:
            self.nominal.setdefault(self.rail['net'],self.rail['voltageV'])
        self.esp = self.by_code['C2913196']
        self.tp = [r for c in TP for r in self.by_code[c]]
        self.ap = self.by_code['C51118']

    def bridge(self, a, b):
        if a and b and a not in self.power | self.ground and b not in self.power | self.ground:
            self.data_nodes[a].add(b)
            self.data_nodes[b].add(a)

    def reaches(self, a, b):
        if not a or not b:
            return False
        seen, todo = set(), [a]
        while todo:
            node = todo.pop()
            if node == b:
                return True
            seen.add(node)
            todo.extend(self.data_nodes[node] - seen)
        return False

    def emit(self, kind, code, msg, *refs, source='', **details):
        refs = [r for r in refs if r]
        row = dict(code=code, message=msg, refs=refs)
        if source:
            row['source'] = SOURCES.get(source, source)
        if details:
            row['evidence'] = details
        if kind == 'warnings':
            row['review'] = True
        self.report[kind].append(row)

    def error(self, *args, **kw):
        self.emit('errors', *args, **kw)

    def warn(self, *args, **kw):
        self.emit('warnings', *args, **kw)

    def check(self, *args, **kw):
        self.emit('checks', *args, **kw)

    def pull(self, n, prefix='R', rails=None):
        targets = self.ground if rails is None else rails
        return [(r,_quantity(self.parts[r], prefix=='C')) for r,x in self.pairs[n]
                if r.startswith(prefix) and x in targets and self.parts[r].get('fit') != '条件装配']

    def pin(self, r, n):
        return self.parts[r]['pins'].get(str(n))

    def present(self, r, pins, grounds=()):
        bad = [str(i) for i in pins if not self.pin(r,i) or self.pin(r,i) in self.ground]
        if bad:
            self.error('PIN_REQUIRED', f'{r} 关键脚未接或接地 {", ".join(bad)}', r, pins=bad)
        for i in grounds:
            if self.pin(r,i) not in self.ground:
                self.error('PIN_GROUND', f'{r}.{i} 必须接地，核实地网定义', r)

    def type_c(self):
        if self.ports:
            self.applied.add('USB-C')
        for net in sorted(self.connector_vbus):
            caps=self.pull(net,'C')
            total=round(sum(v or 0 for _,v in caps)*1e6,5)
            if total>=10 or any(v is None for _,v in caps):
                self.warn('USB_INRUSH',f'{net} 已识别直连电容共 {total:g} µF，核查容差与插入浪涌',*[r for r,_ in caps])
        for r in self.ports:
            p = self.parts[r]['pins']
            cc = (p['A5'],p['B5'])
            if self.usb.get('reversible') or self.usb.get('nativeFlash'):
                if all(i in p for i in ('A4B9','B4A9','A1B12','B1A12')):
                    if any(not p[i] or p[i] in self.ground for i in ('A4B9','B4A9')):
                        self.error('USB_POWER', f'{r} 的 VBUS 缺接或接地', r)
                    if any(p[i] not in self.ground for i in ('A1B12','B1A12')):
                        self.error('USB_GND', f'{r} 双面的接地端未连接到地网', r)
                    if p['A4B9']!=p['B4A9']:
                        self.warn('USB_SPLIT', f'{r} 的两组 VBUS 不同网，需复核电源分路',r)
                else:
                    self.warn('USB_POWER_MAP', f'{r} 的供电脚编号未覆盖，核实正反插供电',r)
            if None in cc or cc[0] == cc[1] or any(x in self.ground for x in cc):
                self.error('USB_CC', f'{r} 的 CC1/CC2 须独立有效，检查正反插', r, source='CC')
            elif all(any(v == 5100 for _,v in self.pull(n)) for n in cc):
                self.check('USB_RD', f'{r} 两个 CC 各有 5.1 kΩ 下拉，仅证明接入配置', r, source='CC')
            else:
                self.warn('USB_RD_REVIEW', f'{r} 未找到两路独立 5.1 kΩ 下拉，核实端口角色及控制器', r, source='CC')
            if self.usb.get('reversible') or self.usb.get('nativeFlash'):
                a,b,c,d = (p[k] for k in ('A6','B6','A7','B7'))
                if not all((a,b,c,d)) or set((a,b)) & set((c,d)) or set((a,b,c,d)) & (self.ground | self.vbus):
                    self.error('USB_DM_DP', f'{r} 双面 D± 缺接或两种极性同网', r)
                elif not (a == b and c == d):
                    self.warn('USB_MUX', f'{r} 正反 D± 未直接合并，需检查切换器及方向', r)
                else:
                    self.check('USB_REVERSIBLE', f'{r} A6/B6 与 A7/B7 分别并联', r)
        if not self.ports and (self.usb.get('reversible') or self.usb.get('nativeFlash')):
            self.warn('USB_PORT_UNKNOWN', '未识别含 A5/B5 和双面数据脚的 USB-C 插座，需单独核对接口')
        if self.usb.get('vbusNet') in self.ground:
            self.error('USB_NET', '指定的 vbusNet 与地同网')
        if self.usb.get('vbusNet') and self.usb['vbusNet'] not in {x for c in self.parts.values() for x in c['pins'].values()}:
            self.error('USB_NET', '指定的 vbusNet 未出现在装配网络中')
        if self.usb.get('nativeFlash') and not self.esp:
            self.warn('USB_NATIVE_UNKNOWN', '未识别受支持的原生 USB 主控，须核对下载路径')

    def chargers(self):
        if self.tp:
            self.applied.add('TP4056')
        u,b = self.usb, self.bat
        if not self.tp and (b or u.get('noChargeOnPC')):
            self.warn('CHARGER_REVIEW', '未识别支持的充电器。充电电压、电流、端口识别与使能逻辑须按实际型号复核')
        if len(self.tp) > 1:
            self.warn('CHARGER_MULTI', '多个充电器须分通道核对电芯设置及上游总电流，未叠加计算')
        for r in self.tp:
            code = self.parts[r]['lcsc']
            source, table = TP[code]
            self.present(r,[2,4,5],[3,9])
            vin,bat,ce = [self.pin(r,i) for i in (4,5,8)]
            if vin and vin == bat:
                self.error('CHARGE_SHORT', f'{r} VCC 与 BAT 同网',r)
            if 'ccMinV' in b and b['ccMinV'] >= 4.2:
                self.error('TP4056_SCENARIO', f'{r} 恒流低端电芯电压须低于 4.2 V 恒压目标', r,source=source)
            if vin in self.vbus and 'voltageV' in u and u['voltageV'] <= 4.2:
                self.error('TP4056_VIN',f'{r} 线性充电输入不足以达到 4.2 V 目标', r,source=source)
            if ce in self.ground:
                self.error('CHARGE_DISABLED', f'{r}.8 恒低，充电关闭', r, source=source)
            elif ce is None:
                self.warn('CHARGE_FLOAT', f'{r}.8 使能悬空，核实默认电平', r, source=source)
            if self.pin(r,1) in self.ground:
                report = self.error if b.get('requireTemp') else self.warn
                report('TP4056_TEMP', f'{r}.1 接地，芯片未监测电芯温度，需核实电池保护方案', r, source=source)
            elif not self.pin(r,1):
                self.warn('TP4056_TEMP_UNKNOWN', f'{r}.1 悬空，未确认电芯测温',r,source=source)
            stats = self.pull(self.pin(r,2))
            resistance = stats[0][1] if len(stats)==1 and len(self.pairs[self.pin(r,2)])==1 else None
            current = table.get(resistance)
            prog = self.pin(r,2)
            if current is not None and any(other != r and other != stats[0][0] and prog in c['pins'].values()
                                           for other,c in self.parts.items()):
                current = None
            if resistance == 0:
                self.error('TP4056_PROG_SHORT', f'{r} PROG 通过 0 Ω 接地，阻值超出设定表', r)
            if current is None:
                self.warn('TP4056_PROG', f'{r} 未匹配单一已知 PROG 电阻及对应厂商表，需核对恒流设置',r,source=source)
            else:
                self.check('TP4056_SET', f'{r} 按 {source} 表 {resistance:g} Ω 对应典型 {current} mA，恒压 4.2 V',
                           r,stats[0][0],source=source,chargeMa=current,resistanceOhm=resistance)
                if source == 'TOP':
                    self.warn('TP4056_REVISION',f'{r} TOP POWER ASIC 手册与部分旧表有差异，按实际批次核实电阻和设定电流',r,source=source)
                if 'chargeMa' in b and current != b['chargeMa']:
                    report = self.warn if source == 'TOP' else self.error
                    report('CHARGE_CURRENT',f'{r} 查表 {current} mA 与目标 {b["chargeMa"]:g} mA 不同',r,source=source)
                if 'maxChargeMa' not in b:
                    self.warn('CELL_LIMIT_UNKNOWN',f'{r} 电芯最大充电电流未提供，不能确认兼容',r)
                elif current > b['maxChargeMa']:
                    self.error('CELL_LIMIT',f'{r} 设定 {current} mA 高于电芯上限 {b["maxChargeMa"]:g} mA',r)
            if 'chargeV' in b and not math.isclose(b['chargeV'],4.2):
                self.error('CHARGE_VOLTAGE',f'{r} 恒压 4.2 V 与电池目标 {b["chargeV"]:g} V 不同', r,source=source)
            if vin in self.five and ce and (ce in self.on_usb or ce==bat) and ce not in self.ground:
                self.direct_pc.append((r,current))
                report = self.error if u.get('noChargeOnPC') else self.warn
                report('PC_CHARGE_ENABLED',f'{r}.4 经 USB 供电且 CE 接 {ce}，电脑供电时也能使能充电，未区分数据口与专用充电口',
                       r,source=source,enableNet=ce,inputNet=vin)
            elif u.get('noChargeOnPC') or (ce and ce not in self.ground and vin in self.five):
                self.warn('PC_ENABLE_REVIEW',f'{r} 需验证输入开关、CE 控制和 SDP/CDP 禁充真值表',r,source='BC')
            if vin in self.vbus and current and 'ccMinV' in b and 'voltageV' in u and u['voltageV'] > b['ccMinV']:
                power = round((u['voltageV'] - b['ccMinV'])*current / 1000,6)
                msg = f'{r} 在 {u["voltageV"]:g} V 输入、{b["ccMinV"]:g} V 电芯及 {current} mA 恒流时估算 {power:g} W'
                if source=='UMW' and power>1.5:
                    self.error('TP4056_THERMAL',msg+'，高于手册最大耗散 1.5 W，须改工况或方案',r,source=source,dissipationW=power)
                else:
                    self.warn('TP4056_THERMAL_REVIEW',msg+'，须核算结温、散热与降流',r,source=source,dissipationW=power)
            else:
                self.warn('TP4056_THERMAL_UNKNOWN',f'{r} 未能建立恒流低端热工况，核对输入、ccMinV 和实际电流',r,source=source)
        if 'maxChargeMa' in b and b.get('chargeMa',0)>b['maxChargeMa']:
            self.error('CELL_TARGET','目标充电电流超过给定电芯上限')
        for key,code,title in [('pcLimitMa','USB_PC_BUDGET','电脑口'),('chargerLimitMa','USB_SOURCE_BUDGET','充电器')]:
            if key not in u and not self.direct_pc:
                continue
            if len(self.direct_pc)!=1 or self.direct_pc[0][1] is None or 'systemMa' not in u or key not in u:
                self.warn(code+'_UNKNOWN',title+'未确定同时工作的电流预算，核对电源能力、系统输入电流和充电控制')
            else:
                ref,ma = self.direct_pc[0]
                total = round(ma + u['systemMa'],5)
                overload = total > u[key]
                method = self.error if overload else self.check
                method(code, f'{title}同时工作预估 {total:g} mA，预算 {u[key]:g} mA'+('，超出预算' if overload else '，未计容差'),
                       ref,source='BC',demandMa=total,limitMa=u[key])

    def ap_headroom(self, ref, path, voltage, load, *, upper_bound=False):
        # AP2112-3.3, DS39724 p.8. Use the next listed maximum as a
        # conservative screen, not an interpolated device specification.
        if load is None or load>600:
            if voltage<3.3:
                self.error('LDO_DROPOUT',f'{ref} {path}输入 {voltage:g} V 低于 3.3 V',ref,source='AP')
            return
        point,drop=next((ma,dv) for ma,dv in ((10,.008),(300,.2),(600,.4)) if load<=ma)
        required=round(3.3+drop,4)
        basis='手册点' if load==point else '向上取档保守筛查'
        label='输入上限' if upper_bound else '输入'
        detail=f'{ref} {path}{label} {voltage:g} V，负载 {load:g} mA，{basis} {point} mA，压差 {drop:g} V，需 {required:g} V'
        values=dict(source='AP',requiredV=required,loadMa=load,tableMa=point)
        values['maxV' if upper_bound else 'minV']=voltage
        if voltage<required:
            self.error('LDO_DROPOUT',detail+'，余量不足，复核工况或方案',ref,**values)
        elif not upper_bound and (path=='电池' or point!=load):
            self.warn('LDO_DROPOUT_REVIEW',detail+'，仍需核对实际负载、串联损失与瞬态',ref,**values)

    def supply(self):
        # Check known unidirectional diode and PMOS topologies by real pin number.
        bat_side, diode_side = set(), set()
        for d in self.by_code['C8678']:
            if self.parts[d].get('fit')=='条件装配':
                self.warn('PATH_UNKNOWN',f'{d} 条件装配，未确认供电路径',d)
                continue
            k,a = self.pin(d,1),self.pin(d,2)
            if a in self.vbus and k:
                diode_side.add(k)
        for q,part in self.parts.items():
            # Match polarity and terminal names independently of the catalogue code.
            pins=part.get('geom',{}).get('pins',[])
            roles={str(x.get('pinName','')).strip().upper():str(x['pinNumber']) for x in pins}
            known=part['lcsc']=='C15127'
            ptype=re.search(r'P[ -]?(?:沟道|CHANNEL|MOS)\b|P沟道',part.get('libraryPartName') or '',re.I)
            if not (known or ptype or {'G','S','D'}<=roles.keys()):continue
            if len(pins)==3 and {'G','S','D'}==roles.keys():
                g,s,d=(part['pins'].get(roles[k]) for k in 'GSD')
            elif known and not pins:
                g,s,d=(self.pin(q,i) for i in (1,2,3))
            else:
                if known or ptype:self.warn('PATH_UNKNOWN',f'{q} 未识别完整 G/S/D，核对供电路径和体二极管',q)
                continue
            if not (known or ptype) or part.get('fit')=='条件装配':
                if g in self.vbus and {s,d}&self.battery:self.warn('PATH_UNKNOWN',f'{q} 极性或装配不确定，未确认供电路径',q)
                continue
            if g in self.vbus and {s,d}&self.battery and not {s,d}&diode_side:
                self.warn('PATH_UNKNOWN',f'{q} 未识别配套供电支路，重新核对体二极管和切换路径',q)
            if g in self.vbus and s in diode_side and d in self.battery:
                bat_side.add(s)
                self.warn('SUPPLY_HANDOVER',f'{q} 栅极接 USB 供电路径，需实测低电量插拔时的系统电压和复位', q)
            if g in self.vbus and d in diode_side and s in self.battery:
                self.error('PMOS_REVERSE', f'{q} 的 S 接电芯、D 接二极管输出，体二极管可能把系统电压引入电池',q)
        self.five.update(diode_side)
        if self.ap:
            self.applied.add('AP2112K-3.3')
        u,b,rail = self.usb,self.bat,self.rail
        boot = False
        for r in self.ap:
            self.present(r,[1,3,5],[2])
            vin,en,vout = (self.pin(r,i) for i in (1,3,5))
            if vin and vin == vout:
                self.error('LDO_SHORT',f'{r} 输入输出同网',r)
            if vin in self.five and en == vin and vout and vout not in self.ground and any(self.pin(m,20)==vout for m in self.esp):
                boot = True
                self.check('USB_POWER_PATH',f'USB 到 {r} 再到主控的静态通路存在，未验证瞬态启动',r)
            if rail.get('net') and vout != rail['net']:
                continue
            if 'voltageV' in rail and not math.isclose(rail['voltageV'],3.3):
                self.error('LDO_TARGET',f'{r} 固定 3.3 V 不符合目标 {rail["voltageV"]:g} V',r,source='AP')
            peak,continuous=rail.get('peakMa'),rail.get('continuousMa')
            load=max((i for i in (peak,continuous) if i is not None),default=None)
            if load is not None and load>600:
                kind='持续' if load==continuous else '峰值'
                self.error('LDO_CURRENT',f'{r} {kind}需求 {load:g} mA 超出 600 mA 保证能力',r,source='AP')
            if peak is None:
                self.warn('LDO_LOAD_UNKNOWN',f'{r} 缺少稳压输出峰值负载', r, source='AP')
            direct = vin in bat_side | self.battery
            if direct and 'minV' in b:
                self.ap_headroom(r,'电池',b['minV'],load)
            elif direct or self.bat:
                self.warn('LDO_INPUT_UNKNOWN',f'{r} 无法确认电池低压余量，600 mA 工况按 3.7 V 输入并另计串联损失核查',r,source='AP')
            drop=u.get('diodeDropV') if vin in diode_side else 0
            if drop is None:
                self.warn('LDO_INPUT_UNKNOWN',f'{r} 缺少 usb.diodeDropV，无法确定二极管后的输入电压和稳压余量',r,source='AP')
            if vin in self.five and 'voltageV' in u:
                if continuous is not None and u.get('systemMa',math.inf)<continuous:
                    self.warn('USB_LOAD_CONFLICT',f'{r} USB 系统预算低于线性稳压持续电流，同工况需重算，异工况分开核对',r)
                # An upstream voltage can prove insufficient headroom even without a known drop.
                v=u['voltageV'] if drop is None else round(u['voltageV']-drop,10)
                if v<3.3:
                    limit='上限' if drop is None else ''
                    self.error('USB_VOLTAGE',f'{r} USB 工况输入{limit}仅 {v:g} V，无法稳压至 3.3 V',r)
                else:
                    self.ap_headroom(r,'USB',v,load,upper_bound=drop is None)
                    if continuous is not None and drop is not None:
                        power = round((v-3.3)*continuous/1000,5)
                        self.warn('LDO_HEAT',f'{r} 持续负载估算 {power:g} W，按二极管压降 {drop:g} V 估算，需复核封装热阻和环境温度',r,source='AP',dissipationW=power)
            if vin not in self.five or 'voltageV' not in u or continuous is None or drop is None:
                self.warn('LDO_HEAT_UNKNOWN',f'{r} 未确定持续负载和最高输入下的功耗',r)
        if u.get('usbOnlyBoot') and not boot:
            self.warn('USB_BOOT_REVIEW','未自动证明无电池 USB 启动路径，需核对电源路径和使能时序')
        if rail.get('net') and rail['net'] not in {x for p in self.parts.values() for x in p['pins'].values()}:
            self.error('RAIL_NET','指定 rail.net 不在装配网络中')
        if rail and not any(not rail.get('net') or self.pin(r,5)==rail['net'] for r in self.ap):
            self.warn('RAIL_REVIEW','未识别该输出的内置稳压模型，需另查电源范围、峰值电流和热设计')

    def general(self):
        for spec in self.opts.get('ldos',[]):
            self.applied.add('LDO-manual')
            r = spec['ref']
            source = spec['source']
            if r not in self.parts:
                self.error('LDO_REF',f'声明的稳压器 {r} 不在装配清单中',r)
                continue
            a,b = (self.pin(r,spec[pin]) for pin in ('vinPin','voutPin'))
            if not a or not b or a==b or a in self.ground or b in self.ground:
                self.error('LDO_PINS',f'{r} 输入输出脚号错误、未接、同网或接地',r)
                continue
            required = round(spec['voutV']+spec['dropoutV'],8)
            power = round(max(0,spec['vinMaxV']-spec['voutV'])*spec['peakMa']/1000,8)
            self.check('LDO_MODEL',f'{r} 按声明的同一工况估算最低输入 {required:g} V、耗散 {power:g} W',
                       r,source=source,requiredV=required,dissipationW=power,vin=a,vout=b)
            if spec['vinMinV']<required:
                self.error('LDO_DROPOUT',f'{r} 最低输入低于 {required:g} V，压差余量不足',r,source=source)
            if spec['peakMa']>spec['ratedMa']:
                self.error('LDO_CURRENT',f'{r} 声明的峰值负载大于额定电流',r,source=source)
            if power>spec['limitW']:
                self.error('LDO_POWER',f'{r} 估算 {power:g} W 超过该工况限值 {spec["limitW"]:g} W',r,source=source)

    def controllers(self):
        if self.esp:
            self.applied.add('ESP32-S3FN8')
        for r in self.esp:
            def pin(i):
                return self.pin(r,i)
            self.present(r, [2,3,4,20,29,46,53,54,55,56], [57])
            if pin(5) in self.ground:
                self.error('ESP_BOOT_LOW',f'{r} GPIO0 固定接地，复核正常启动模式',r,source='ESP')
            if pin(53) and pin(53)==pin(54):
                self.error('ESP_XTAL_SHORT',f'{r} 晶振两端同网',r,source='ESP')
            if not any(p.startswith('L') for p,_ in self.pairs[pin(54)]):
                self.warn('ESP_XTAL_L',f'{r} XTAL_P 未识别串联电感，按 24 nH 初值复核',r,source='ESP')
            caps = [v for _,v in self.pull(pin(29),'C') if v]
            if not all(any(math.isclose(v,x,rel_tol=0.01) for v in caps) for x in (1e-6,1e-7)):
                self.warn('ESP_VDD_SPI',f'{r} VDD_SPI 未确认 1 µF 和 0.1 µF 就近去耦，需复核',r,source='ESP')
            for i in (2,3,20,46,55,56):
                n = pin(i)
                if n in self.vbus:
                    self.error('ESP_VBUS',f'{r}.{i} 电源与 USB 输入直接同网',r,source='ESP')
                if n in self.nominal and not 3.0 <= self.nominal[n] <= 3.6:
                    self.error('ESP_RAIL',f'{r}.{i} 电压超出 3.0 至 3.6 V',r,source='ESP')
            if not self.pull(pin(4),'R',self.power) or not self.pull(pin(4),'C'):
                self.warn('ESP_EN',f'{r} 未识别 CHIP_PU 上拉与 RC 延迟，复核监控器或复位时序',r,source='ESP')
            if not self.pull(pin(5),'R',self.power):
                self.warn('ESP_BOOT_PULL',f'{r} 未识别 GPIO0 外部上拉，复核启动电平',r,source='ESP')
            for c,val in self.pull(pin(5),'C'):
                self.warn('ESP_BOOT_CAP',f'{r} GPIO0 存在到地电容 {c}，需核实复位释放时的采样电平',r,c,source='ESP',capacitanceF=val)
            dm,dp = pin(25),pin(26)
            if self.usb.get('nativeFlash') or (self.ports and dm and dp):
                if not dm or not dp or dm==dp:
                    self.error('ESP_USB_PINS',f'{r} GPIO19/20 未分别接入原生 USB',r,source='ESP')
                elif any(self.reaches(self.pin(j,'A6'),dm) or self.reaches(self.pin(j,'A7'),dp) for j in self.ports):
                    self.error('ESP_USB_REVERSED',f'{r} 从 USB 插座追踪到反极性路径，GPIO19 应为 D−、GPIO20 应为 D+',r,source='ESP')
                elif any(self.reaches(self.pin(j,'A6'),dp) and self.reaches(self.pin(j,'A7'),dm) for j in self.ports):
                    self.check('ESP_USB_PATH', f'{r} 已追踪 GPIO19/20 的 D−/D+ 静态路径，仍需验证中间开关状态与枚举',r,source='ESP')
                else:
                    self.warn('ESP_USB_TRACE', f'{r} 无法完整追踪原生 USB 路径，需核对串阻或开关',r,source='ESP')
            rf = self.opts.get('rf', bool(pin(1)))
            if rf:
                if not pin(1) or pin(1) in self.ground:
                    self.error('RF_INPUT',f'{r} 已要求无线，LNA_IN 未接有效网络',r,source='ESP')
                else:
                    nodes = {pin(1)}
                    nodes.update(x for a,x in self.pairs[pin(1)] if a.startswith('L') and x not in self.ground)
                    group = sorted({a for n in nodes for a,x in self.pairs[n]
                                    if (a.startswith('L') and x in nodes) or (a.startswith('C') and x in self.ground)})
                    sizes = {a:self.parts[a].get('package','') for a in group}
                    non0201 = [a for a,x in sizes.items() if x and '0201' not in x]
                    if non0201:
                        self.warn('RF_FOOTPRINT',f'{r} 匹配网络含非 0201 器件，复核阻容封装要求与射频指南的取舍',
                                  r,*non0201,source='ESP',packages=sizes)
                    self.warn('RF_TUNE', f'{r} 需核查芯片和天线端匹配、条件装配及实板调谐',r,*group,source='ESP')
            if not any(a.startswith('L') for i in (2,3) for a,x in self.pairs[pin(i)] if x not in self.ground):
                self.warn('ESP_LC', f'{r} VDD3P3 未识别串联电感，需复核模拟电源 LC 和去耦位置',r,source='ESP')
        if self.opts.get('rf') and not self.esp:
            self.warn('RF_UNKNOWN','未识别受支持的射频主控，需核实匹配网络')

    def display(self):
        t = self.opts.get('tft',{})
        if not t:
            if any(re.search(r'(?:^|_)LEDA$',n or '',re.I) for p in self.parts.values() for n in p['pins'].values()):
                self.warn('TFT_PROFILE','发现 LEDA 网名，未声明屏接口和背光工况，不能核准背光限流')
            return
        self.applied.add('TFT')
        r = t['ref']
        if r not in self.parts:
            self.error('TFT_REF',f'{r} 不在装配清单中',r)
            return
        a,k = self.pin(r,t.get('ledaPin','3')),self.pin(r,t.get('ledkPin','2'))
        if not a or not k or a==k or a in self.ground:
            self.error('TFT_LED_PINS',f'{r} 背光端子缺接、同网或阳极接地，核实屏幕定义',r)
            return
        candidates = [(p,n) for p,n in self.pairs[a] if p.startswith('R') and n in self.power]
        if len(candidates)!=1:
            self.warn('TFT_RESISTOR',f'{r} 未能确认唯一高侧限流支路，需核对恒流源或其他限流结构',r)
            return
        resistor,node = candidates[0]
        c = self.parts[resistor]
        ohms = _quantity(c)
        known = k in self.ground and c.get('fit') != '条件装配' and len(self.pairs[a])==1
        if 'supplyV' in t and node in self.nominal and not math.isclose(t['supplyV'],self.nominal[node]):
            self.warn('TFT_SUPPLY_REVIEW',f'{r} 的估算电压与该网标称电压不同，核实极值工况',r,resistor)
        if not known:
            self.warn('TFT_PATH', f'{r} 存在驱动管、条件装配或其他支路，估算需核实开关压降和装配条件',r,resistor)
        if not ohms or not all(m in t for m in ('supplyV','vfV','maxMa')):
            self.warn('TFT_RATING', f'{r} 背光缺少有效串阻、供电、电压降或额定电流，不能确认限流',r,resistor,ohm=ohms,supply=node)
        else:
            ma = round(1000*max(0,t['supplyV']-t['vfV'])/ohms,6)
            msg = f'{r} 按声明工况和 {ohms:g} Ω 粗估 {ma:g} mA，给定上限 {t["maxMa"]:g} mA'
            if ma > t['maxMa'] or ma == 0:
                report = self.error if known else self.warn
                report('TFT_CURRENT',msg+'，需重新核实背光参数或电路',r,resistor,currentMa=ma)
            else:
                self.check('TFT_ESTIMATE',msg+'，未计器差及温漂',r,resistor,currentMa=ma)

    def run(self):
        self.type_c()
        self.chargers()
        self.supply()
        self.general()
        self.controllers()
        self.display()
        for ref,part in self.parts.items():
            names={str(x.get('pinName','')).upper() for x in part.get('geom',{}).get('pins',[])}
            if (names & {'SW','LX','PH'} or {'L1','L2'}<=names) and names & {'FB','VFB','VSENSE'}:
                self.warn('POWER_STAGE_REVIEW',f'{ref} 疑似开关电源，未自动计算。查手册核对输入范围、反馈、峰值电流、电感、补偿和热预算',ref)
        self.report['coverage'] = dict(
            profiles=sorted(self.applied),
            supplied=sorted(self.opts),
            assumptions='依据标称值与已声明场景筛查。未建模器件、动态时序、热设计、射频、USB 协议及样机试验需另验。')
        return self.report


def evaluate(data, requirements):
    """Return findings without writing files or changing input objects."""
    options = requirements.get('electrical', {})
    validate(options)
    return Review(data,options).run()
