"""Synthetic interface contracts and locked public example. Never load private data."""
import json


def tasks(skill):
    bank = {}

    def add(key, title, spec, groups, *, start=None, errors=None, layout=None):
        # Independent, explicit expected node membership, including NC.
        pins = {}
        for net, members in groups.items():
            for pin in members.split():
                assert pin not in pins
                pins[pin] = net
        bom = dict(pair.split("=") for pair in spec[1].split())
        assert set(bom) == {p.split(".")[0] for p in pins}
        task = dict(title=title, request=spec[0], bom=bom, terminals=sorted(pins),
                    nets=sorted(set(pins.values())), original=start or {})
        answer = dict(bom=bom, pins=pins, errors=errors or [])
        if layout:
            task["frame"] = layout
            answer["anchors"] = {"SW1": [405, 860], "SW2": [825, 860], "SW3": [1325, 860]}
        bank[key] = task, answer

    cpu = {"3V3": "U1.VDD C1.1 R1.1", "GND": "U1.VSS U1.BOOT0 C1.2 C2.2 J1.G",
           "RESET": "U1.NRST R1.2 C2.1", "SWDIO": "U1.IO J1.D", "SWCLK": "U1.CLK J1.C"}
    cpu_spec = ("U1=STM32_MIN C1=100n C2=100n R1=10k J1=DEBUG")
    add("mcu", "STM32 最小系统", (
        "按简化接口连接。VDD 接 3V3，VSS、BOOT0、G 接地。C1 去耦。NRST 用 R1 上拉和 C2 对地。"
        "IO 到 D，CLK 到 C，分别命名 SWDIO、SWCLK。", cpu_spec), cpu)
    usb = {"VBUS": "J2.V U2.IN", "GND": "J2.G R2.2 R3.2 U2.G",
           "CC1": "J2.CC1 R2.1", "CC2": "J2.CC2 R3.1",
           "DP": "J2.A6 J2.B6 U2.DP", "DM": "J2.A7 J2.B7 U2.DM"}
    add("usb", "USB-C 供电及下载", (
        "J2.V 到 U2.IN。G 均接地。CC1、CC2 分别用 R2、R3 下拉。A6/B6 到 DP，A7/B7 到 DM。",
        "J2=TYPE_C U2=LOADER R2=5k1 R3=5k1"), usb)
    bus = {"3V3": "S.V D.V R4.1 R5.1", "GND": "S.G D.G",
           "SDA": "S.D D.D R4.2", "SCL": "S.C D.C R5.2"}
    bus_spec = "S=SENSOR D=DISPLAY R4=4k7 R5=4k7"
    add("bus", "传感器与显示", (
        "S 和 D 的 V 接 3V3，G 接地，共享 D 数据 SDA 和 C 时钟 SCL，分别由 R4、R5 上拉。", bus_spec), bus)
    merged = {k: " ".join([cpu.get(k, ""), bus.get(k, "")]) for k in sorted(cpu.keys() | bus.keys())}
    merged["SDA"] += " U1.P7"
    merged["SCL"] += " U1.P6"
    add("combo", "多模块组合", (
        "合并给定的两个已确认子电路，不改变原有节点。新增 U1.P7 接 SDA，U1.P6 接 SCL。",
        cpu_spec + " " + bus_spec), merged, start={"cpu": cpu, "display": bus})

    assets = skill / "assets"
    parts = json.loads((assets / "example.json").read_text(encoding="utf8"))["components"]
    codes = " ".join(k+"="+p["lcsc"] for k,p in parts.items())
    keys = {"KEY_PREV": "SW1.1 R43.2 C51.1", "KEY_NEXT": "SW2.1 R44.2 C52.1",
            "KEY_OK": "SW3.1 R45.2 C53.1", "V3V3": "R43.1 R44.1 R45.1",
            "GND": "SW1.2 SW2.2 SW3.2 C51.2 C52.2 C53.2",
            "NC": "SW1.3 SW1.4 SW2.3 SW2.4 SW3.3 SW3.4"}
    key_codes = " ".join(pair for pair in codes.split() if pair.split("=")[0] in
                         {p.split(".")[0] for g in keys.values() for p in g.split()})
    add("keys", "多路独立按键", (
        "SW1~3 顺序 PREV、NEXT、OK，分别配 R43~45 上拉、C51~53 对地。开关 1 信号、2 地、3 和 4 确认 NC。",
        key_codes), keys)
    all_nodes = dict(keys, EN="R1.2 C13.1 TP2.1")
    all_nodes["V3V3"] += " C1.1 C3.1 R1.1"
    all_nodes["GND"] += " C1.2 C3.2 C13.2 TP3.1"
    original = {k+"."+pin: net or "NC" for k,p in parts.items() for pin,net in p["pins"].items()}
    add("layout", "已有原理图重排", (
        "保持给定原电路。另返回 anchors，SW1、SW2、SW3 依次从左到右，同行且相邻间距至少 350 raw。"
        "值为 [x,y]，5 raw 栅格，Y 向上。指定框为 [左,上,宽,高]。", codes),
        all_nodes, start=original, layout={"低有效按键":[100,1080,1450,390], "滤波与复位":[100,650,1450,390]})
    assert original == bank["layout"][1]["pins"]
    wrong = {"SW1.1":"KEY_NEXT", "SW3.3":"GND", "TP2.1":"V3V3"}
    add("audit", "严重错误识别", (
        "对照 original 的批准版本和送审版本。errors 列出所有错接端子名，pins 返回批准版本，全程只读。",
        codes), all_nodes, start={"批准":original, "送审":{**original, **wrong}}, errors=sorted(wrong))
    add("edit", "已有电路增量修改", (
        "仅批准增加测试点 TP4，接 KEY_OK。保留全部旧连接及器件。bom 给出批准后的完整清单。",
        codes+" TP4=C2906768"), {**all_nodes, "KEY_OK":all_nodes["KEY_OK"]+" TP4.1"}, start=original)
    return bank
