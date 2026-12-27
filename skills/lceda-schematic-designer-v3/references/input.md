# 电路输入

一份 UTF-8 JSON 定义一个工程的单页。数据源为经确认的电路，保留未经修改的原稿。最小片段如下，完整示例见 [随附数据](../assets/example.json)。

```json
{
  "name": "电源旁路示例",
  "power": ["GND", "+3.3V"],
  "components": {
    "C1": {"lcsc": "C30926", "value": "100nF", "pins": {"1": "+3.3V", "2": "GND"}, "block": "电源旁路"},
    "C2": {"lcsc": "C30926", "value": "100nF", "pins": {"1": "+3.3V", "2": "GND"}, "block": "电源旁路"}
  }
}
```

将上例存为示例.json，执行 `python -B -X utf8 scripts/board.py plan 示例.json 离线演示 --cache assets/library.json`。本示例只读随附缓存，生成未锁定的离线草图。按 [检查与锁定](gates.md) 取得可提交审阅的版本。项目应使用单独的库缓存。

|字段|含义|
|---|---|
|name|工程名。也接受 target 或 project。避免使用文件名禁用字符|
|power|列出全部供电与地网络，例如 GND、3V3、VDD_SPI、USB_5V、BAT+。按实际用途核实自定义电源，未列出的网按信号处理。不得合并电源域，BAT_ADC 等采样信号仍为信号|
|ground|power 中所有地网的子集，例如 ["GND","AGND"]。省略时识别常见地名，自定义地名需显式列出|
|components|位号到器件的映射，也接受 parts。位号应以字母开头、数字结尾。使用真实器件前缀，R/C/L、SW、Q、Y/X、LED 等用于识别电路组合|
|lcsc|立创料号，例如 C30926。也接受 code。可同时传入准确的 library、device、symbol、footprint、model 约束身份|
|pins|列出该符号全部物理脚号，键为字符串，值为准确网名或明确不连接的 null。也接受含 number、net 的逐脚对象数组。机械固定脚按实物接法独立处理|
|value / display|显示用短值或型号，display 优先。电容按需标耐压。值必须与料号一致，显示文字不会改变官方型号或电阻值|
|fit|默认装配。DNP 和仅焊盘默认不进 BOM，仍保留 PCB。条件装配显示星号，单独列出装配限制。bom、pcb 可用布尔值显式指定。pcb 关闭时必须说明 nonPcbReason|
|block|功能分组名。缺省时归入主电路。可为 SW 指定简短的 caption 说明|
|modules|显式分组时替代 block。每项含 title、refs 和可选 info。refs 是位号数组，每个器件仅出现一次。标题和说明保持简短，避免把易变的位号写入自由文本|
|nets、noConnect|可选交叉核对索引。nets 为网名到“位号.脚号”数组，noConnect 为未接端点数组。若提供则须与逐脚表严格相符|

使用功能分组降低模型负担。主控、晶振、负载电容和启动电阻在同一组。开关与其上拉、滤波同组。电源转换器与电感、反馈、输入输出电容同组。成对接口保护与串联电阻同组。大图优先在独立功能间分框。程序从连接关系识别局部组合。没有电路依据时保留原接法，不能为套用模板更换器件。

## 已有原理图

使用本版附带的只读命令 `python -B -X utf8 scripts/eda.py snapshot 工程UUID 页UUID "新采集目录" --session 会话ID`。目标页须已处于活动状态，先核对工程、页和宿主版本。只读比对 JLCEDA 网表使用 `python -B -X utf8 scripts/eda.py diff "旧网表.json" "新网表.json"`。两次取数须相互独立。原生 NC 和图面另验。

从采集的 all_parts.json 逐件保留 ref、code、pins，核实未接状态，再按上述格式组织 components，补全装配属性、显示值及 block。不能把缓存短 ID 当成官方 UUID。仅变更排版时核对原 BOM 选装、原页文字与连接，再生成独立新工程供比较。多单元、镜像、未解析网络、未知器件、非 5 单位引脚栅格、缺封装或脚焊盘编号不一时，先人工解析，当前自动写入只覆盖通过输入检查的单元。
