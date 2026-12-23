# 共享 I²C 总线

用 requests 将短英文标识映射到单一功能查询。designs 可为缺失项提供接口和 draft，与已有 catalog 互斥。命中时直接从只读库校验提取。外接成品模块的 interface 需填 volts、khz、address、source 和 externalPullOhms（每条线各自的欧姆值）。务必查具体板卡版本及跳线。成品模块和连接线另列采购，不能把连接器当作屏幕本身。

busPlan 填 host、ref、model、bus（I2C）、rail、volts、khz、availableGPIO、reservedGPIO、reserved（已占七位地址）、capacitancePF、tolerance（小数）、sinkMA（预算）。由 AI 审核模组具体版本、保留接口、启动、外部晶振与版面空闲区域后提供引脚集合。程序取官方符号左右侧同列可用 NC 中间距最小的一对，靠上者 SDA，另一脚 SCL，按符号朝向出线。重新检查几何、绕线和固件复用。若已存在活动总线、额外供电域、模拟开关、电平转换器、串阻或多主机，另做专项计划。

check_bus 逐线检查主控与外设端点，从已装配上拉的官方库值和外接板电阻计算并联、容差下上升时间和低电平电流。过强、过弱、未提供上拉、地址冲突均停止。达标时保留并联，避免额外添加。100/400 kHz 分别以 1000/300 ns 筛查。总电容和灌电流预算是设计输入，结果不代表实测。资料参考 [TI SLVA689](https://www.ti.com/lit/an/slva689a/slva689a.pdf)。

命令及工作区路径沿用固定框联合流程。新图放不下时可把最多 465×145 的短框排在标题栏左侧，需核对页脚文本。先运行 python -B -X utf8 scripts/test_bus_plan.py 电路库Skill目录。验证时比对 decisions.json、原生网表、NC、DRC 和图像。

## 功能选择

按需用 scripts/pilot.py library discover 查可移植模块。普通选择按约束权衡性能、成本、可得性和适配工作。明确要求全自动时才用 auto 处理同分项。不能跳过电气检查或扩大正式写入授权。核对 decisions.json，先离线审阅再创建获准的独立实验工程。
