"""Power roles and cited capability assertions in new designs, never edit an old net."""
import re
import json
from intake import need

ROLES = {'usb_input':'VBUS','protected_5v':'+5V','regulated_3v3':'+3.3V','common_ground':'GND'}
ALIASES = {'USB_VBUS':'VBUS','VBUS_5V':'+5V','5V':'+5V','V5V':'+5V','V3V3':'+3.3V',
           '3V3':'+3.3V','3.3V':'+3.3V','VCC3V3':'+3.3V','VCC_3V3':'+3.3V'}


def inspect(body):
    req=body['requirements']
    parts=body['parts']
    errors=[]; notices=[]; aliases=[]
    domains=body.get('power',[])
    ground=body.get('ground',['GND'] if 'GND' in domains else [])
    roles=req.get('powerRoles',{})
    exceptions=req.get('powerExceptions',{})
    need(type(roles)==dict and type(exceptions)==dict,'电源角色或例外必须为对象')
    need(all(isinstance(k,str) and k.strip() and isinstance(v,str) and v.strip() for k,v in exceptions.items()),
         '电源例外必须写明独立理由')
    need(all(k in ROLES and isinstance(v,str) and v.strip() for k,v in roles.items()),'未识别的电源角色')
    if len(set(roles.values()))!=len(roles):
        errors.append('不同电源角色不可合并')
    if body['stage']=='circuit':
        for role,net in roles.items():
            if net not in domains or (role=='common_ground')!=(net in ground):
                errors.append(f'{role} 对应的电源或地不匹配 {net}')
            if ROLES[role]!=net and (net in ROLES.values() or net not in exceptions):
                errors.append(f'{role} 应使用 {ROLES[role]}，自定义名称须声明例外')
        for name in domains:
            if name in ALIASES and name not in exceptions:
                aliases.append(name)
                notices.append(f'{name} 请按电源域核对，常规名称 {ALIASES[name]}。旧网禁止自动改名')
        for net,why in exceptions.items():
            if net not in domains:errors.append('例外未对应实际电源 '+net)
            notices.append(f'确认保留 {net} 的理由  {why}')
        for ref,p in parts.items():
            if re.fullmatch(r'F\d+',ref,re.I):
                pins=list(p.get('pins',{}).values())
                if len(pins)==2 and pins[0] in domains and pins[0]==pins[1]:
                    errors.append(ref+' 保护器件两端为同一电源网')
    claims=req.get('capabilities',[])
    need(isinstance(claims,list),'capabilities 应为数组')
    def label(p):
        return ' '.join(str(p.get(k) or '') for k in ('model','manufacturerPart','spec','display','libraryValue')).upper()
    models={r:label(p) for r,p in parts.items()}
    for x in claims:
        keys=('ref','feature','source','section','conclusion')
        need(type(x)==dict and all(isinstance(x.get(k),str) and x[k].strip() for k in keys),
             '关键功能须提供 ref、feature、source、section、conclusion')
        need(x['ref'] in parts,'能力证据引用未知位号')
        if x.get('supported') is not True or any(x[k].strip() in ('待查','未知','已确认','TODO','待核实') for k in keys):
            errors.append(x['ref']+' 功能依据未核实 '+x['feature'])
        if x['feature'].strip().lower()=='rom_usb_dfu' and 'STM32F103' in models[x['ref']]:
            errors.append(x['ref']+' STM32F103 出厂系统引导不支持 USB DFU，核对 ST AN2606')
    for ref,model in models.items():
        if 'STM32F103' not in model:continue
        for line in req['summary']:
            if re.search('DFU',line,re.I) and re.search('系统存储|BOOT0|原厂|出厂|ROM',line,re.I):
                if not re.search('不支持|不可用|不能|无此功能|不具备',line):
                    errors.append(ref+' 需求中的出厂 DFU 与 STM32F103 不符，请区分应用固件与 ROM')
        if body['stage']=='circuit' and any(re.search(r'USB|^(D[PM+-]|D[+-]_[A-Z0-9]+)$',str(n),re.I) for n in parts[ref].get('pins',{}).values()):
            if not any(x['ref']==ref and x['feature']=='usb_device' for x in claims):
                errors.append(ref+' 需补 USB 外设数据手册依据 usb_device，出厂引导能力另核 AN2606')
    return dict(errors=errors,notices=notices,legacyNames=aliases)
