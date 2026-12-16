# 电气审查与工况输入

从用户要求、对应版本数据手册和实际网络提取条件。把可逐脚验证的屏幕定义和器件要求放入需求的 pins、parts、packages 等字段，把以下对象放在需求的 electrical 字段。程序读取电路的物理脚号、网名、装配状态及精确料号。无需填写几何参数。未覆盖的硬要求在 manual 中逐项保存依据，未确认时填 null。

## 工况示例

以下为带 USB-C、线性充电、3.3 V 稳压和 TFT 的**压力测试假设**。这些数值只用来展示如何检出风险。实际项目请逐项替换，未知字段省略，勿复制假设作为依据。

```json
{
  "usb": {
    "noChargeOnPC": true, "usbOnlyBoot": true, "nativeFlash": true, "reversible": true,
    "voltageV": 5, "pcLimitMa": 500, "chargerLimitMa": 3000, "systemMa": 300,
    "diodeDropV": 0.35
  },
  "battery": {
    "chargeMa": 1000, "chargeV": 4.2, "minV": 3.0,
    "ccMinV": 3.2, "maxChargeMa": 1000
  },
  "rail": {"voltageV": 3.3, "peakMa": 600, "continuousMa": 400},
  "tft": {"ref": "J2", "supplyV": 3.3, "vfV": 3.0, "maxMa": 30},
  "rf": true
}
```

各组均可省略。布尔值只用 true 或 false，true 表示要求该能力，false 不要求验证该能力。请在 summary 中另述禁用条件。字段区分大小写，数字用 V、mA、W，禁止在数字后添加单位。未知数值不能写 0。系统零负载、假设零压降时可将 systemMa、diodeDropV 或 dropoutV 设为 0。输入代表一个共同适用的设计包络，若各极值不同时出现，应分场景核查，尤其避免把预充区电压当作恒流工况。

|组|参数及含义|
|---|---|
|usb|noChargeOnPC 要求电脑数据口禁充。usbOnlyBoot 要求无电池开机。nativeFlash 要求 MCU 原生 USB 下载，USB 转串口方案应省略。reversible 要求正反插。voltageV 为接插件输入工况，pcLimitMa、chargerLimitMa 为分别核实的端口电流预算。systemMa 是 USB 输入端除充电之外的同时负载，不直接等于稳压输出电流。diodeDropV 为同工况串联二极管压降。vbusNet 可补充明确的 USB 输入网名，别填开关后的网络。|
|battery|chargeMa 为目标恒流，chargeV 为目标恒压，maxChargeMa 为电池允许上限。minV 为系统必须维持稳压的最低电芯电压。ccMinV 为恒流区最低电芯电压。requireTemp 为 true 时要求充电芯片监测电芯温度。|
|rail|net 指定稳压输出网名。无 net 时假设电路中识别的 AP2112K-3.3 均应用同一工况。voltageV、peakMa、continuousMa 分别为目标输出电压、峰值电流、持续电流。|
|tft|提供此组时必填 ref。可指定字符串脚号 ledaPin 和 ledkPin，缺省取 "3" 和 "2"，仅适用于对应脚序。supplyV 为背光电阻上游电压，vfV 为 LED 正向压降，maxMa 为此支路允许总电流。信号、屏逻辑 VDD、接触面及排线方向另查。|
|rf|true 时检查支持型号的 LNA_IN 接线与匹配封装。缺省时根据 LNA_IN 是否接线判断。没有自动验证无线性能。|

## 其他 LDO 的手填模型

在 electrical.ldos 数组中按位号填写已核实的输入输出脚、负载、压差及热限制。以下是演示数据，请将 source 替换为真实手册版本、页码及工况出处。vinMinV、vinMaxV 必须是 **LDO 引脚处** 的输入电压，dropoutV 取相应电流和温度的保证值，limitW 为对应散热条件允许的耗散值。所有字段必填，程序检查配置与实际脚号、连接情况，无法替你验证手填额定值或推断所有上游状态。

```json
{
  "ldos": [{
    "ref": "U5", "source": "示例手册第 4 页及项目热预算表",
    "vinPin": "1", "voutPin": "5",
    "vinMinV": 3.8, "vinMaxV": 5, "voutV": 3.3, "ratedMa": 500,
    "dropoutV": 0.35, "peakMa": 300, "limitW": 0.7
  }]
}
```

检查最低输入是否满足输出加压差，峰值是否超过额定电流，最高输入时 (Vin − Vout) × I 是否超过热预算。按峰值持续出现作筛查，不含静态电流与瞬态热阻。额定电流、压差、封装功耗三个条件都要核对。手填模型不会覆盖内置检查。

## 已实现的规则与依据

- **USB-C**　按 A5/B5、A6/B6、A7/B7 识别插座，核对 CC、下拉及按需核对双面数据脚和成组电源脚。两个独立 5.1 kΩ 不能证明对端可供大电流。D± 路径只追踪同名网络、实装 0 至 100 Ω 串阻和 C128408 的两对开关端点。后者还须核实使能与时序。[TI Type-C 说明](https://www.ti.com/lit/ds/symlink/tps25852-q1.pdf#page=39)、[TI BC1.2 端口分类](https://www.ti.com/lit/an/slvae17a/slvae17a.pdf#page=2)、[BQ24392 引脚](https://www.ti.com/lit/ds/symlink/bq24392.pdf#page=3)。
- **TP4056**　核对 VCC、BAT、地、PROG 独立电阻、CE、TEMP 及已给定的工况。VCC 直连 VBUS 且 CE 直接拉高时，电脑口禁充要求产生 PC_CHARGE_ENABLED 阻断。输入侧电流按线性充电标称恒流加系统负载估算。复杂使能、检测电路、开关充电或多个充电器均须另查。热估算取 (VBUS − ccMinV) × 恒流。TEMP 接地时提醒失去芯片测温。无电池通路仅检查 C8678、C15127、C51118 与主控的已知连接，结合丝印、实际器件方向、插拔波形和电池保护条件复查。[SS34 料号](https://www.lcsc.com/product-detail/C8678.html)、[AO3401A 图示](https://www.aosmd.com/sites/default/files/res/datasheets/AO3401A.pdf#page=1)。
- **两种 TP4056 分表处理**　C725790 使用 [UMW 手册](https://www.umw-ic.com/static/pdf/fc94ef2c75a185f3e66737ebb4fd777c.pdf) 第 3、4、11 至 13 页。1.2 kΩ 对应典型 1000 mA。超过 1.5 W 最大耗散时阻断，低于该值也需验证热调节及降流。C16581 使用 [TOP POWER ASIC 手册](https://www.toppwr.com/uploadfile/file/20240125/65b1c5246d0a0.pdf#page=8) 第 4、6 至 8 页的表值，1.2 kΩ 对应 900 mA，1.1 kΩ 对应 1000 mA。[旧版料号文档](https://item.szlcsc.com/17264.html) 部分典型条件与电阻表有差异，需核实交付批次。热限制不跨厂家套用。只识别已列的阻值，其他值留待个别核对。
- **C51118**　按 [Diodes AP2112](https://www.diodes.com/datasheet/download/AP2112.pdf#page=8) 第 3、8 页检查 3.3 V 输出、600 mA 额定负载与该电流的压差。典型 0.25 V，最大 0.40 V。电池直接或经已识别的 MOS 管供电时，忽略串联损失仍不足则阻断。其他电流不外推压差。持续热耗按 (USB 输入 − 二极管压降 − 3.3 V) × 持续电流，未提供压降时对热耗取零压降上界。
- **C2913196**　按 [乐鑫 ESP32-S3 设计指南](https://docs.espressif.com/projects/esp-hardware-design-guidelines/zh_CN/latest/esp32s3/schematic-checklist.html) 检查关键电源、EP、复位、启动、晶振、VDD_SPI 及 GPIO19/20 的 USB 数据路径。射频匹配封装偏离推荐 0201、GPIO0 对地电容、未识别 VDD3P3 供电滤波时给复核提醒。阻容统一 0603 与射频建议的取舍要交代，不能擅改料。
- **TFT 背光**　模型为无内部限流的 LED、高侧单电阻、阴极接地。以 (supplyV − vfV) / R 粗估，比较支路允许值。应按所用屏幕资料分别检查最低和最高工作条件。有条件装配、开关管等情况按风险提示处理。

## 判读

errors 表示可定位的接法、需求或给定工况冲突。warnings 要核对证据和未覆盖项。checks 仅表示追到的连接、完成的计算和比较，不能仅据条数宣布验收通过。coverage 列出识别出的规则组与已给定场景。未知芯片不会依名称猜测引脚。未填电气需求时仍检查已识别的拓扑，但无法验证用户未提供的电流、电压、温度或目标。跨电源域、条件装配、输入浪涌、工作容差、端口协议、器件替代、续航、散热、无线匹配及实物行为需要额外证据。

### 使能追踪边界

电脑口禁充检查覆盖 CE 直接接输入、电池或已识别的常供电网络。向前追踪实装 C8678 正向二极管和输入与 EN 同网、GND 接地的 C51118 输出。多选器、逻辑门、PD 控制器或固件策略需另列模式真值表。遇到未识别电路或缺少参数，不能把警告当成硬要求已经通过。把仍待核实的硬性条款加入 manual，在有证据前保持 null。
