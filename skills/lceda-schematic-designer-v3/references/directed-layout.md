# 自主与混合排版

## 选择方式

默认不传 --layout，继续运行原有自动分组、候选打分与连线。需要保持部分模块、指定位置或重构图面时，AI 或用户可提供纯几何 JSON。脚本不调用在线模型。所有模式遵循同一套物料与电路锁、原生预检及图面审核。

从 V3 目录运行，使用可用的电路、缓存、原锁和新输出路径。示例预览可替换为已有的合格离线预览。可从零设计，无需先成功运行自动排版。

~~~powershell
python -B -X utf8 scripts/board.py layout-template 原预览 自主.json
python -B -X utf8 scripts/board.py layout-template 原预览 混合.json --mode hybrid
python -B -X utf8 scripts/board.py plan 电路.json 自主预览 --cache 库.json --lock 电路锁.json --layout 自主.json
python -B -X utf8 scripts/board.py plan 电路.json 混合预览 --cache 库.json --lock 电路锁.json --layout 混合.json
python -B -X utf8 scripts/board.py check 自主预览
python -B -X utf8 scripts/board.py compare-layouts 原预览 自主预览 混合预览 --html 方案对照.html
~~~

## 只固定一个器件组

~~~json
{"mode":"hybrid","frames":{"低有效按键":{"anchors":{"SW2":[500,700]}}}}
~~~

这会把 SW2 原点放在指定位置，同一自动电路组的阻容、线和文字整体跟随，未指定的组由程序在余下空间排布。同组多锚点须给出相同平移量。需要打散电路组时改用该框的 parts。混合模板默认提供全部图框，可以删除未指定的框。省略图框时会尝试最多六个原自动组合，不保证找到全部可行解。若位置冲突，请补全 box 或调整图框。

## 几何文件

- mode 为 ai 或 hybrid。sheet 可选 A3、A2、A1、A0，完整指定所有框而未指定纸张时默认 A3。模板 source 绑定规范化输入摘要，电路变化时重新导出。frames 按唯一模块标题索引，沿用原始成员与信息。
- 坐标绝对 raw，Y 向上。box 为 [左,上,宽,高]，图框、器件原点、锚点及导线坐标使用 5 raw 整数栅格。保留上方框标题、下方图签和外边距。
- ai 指定全部图框 box 与每框全部 parts。hybrid 按框选 box、anchors 或完整 parts。anchors 与 parts 互斥。parts 以位号为键，值为 [x,y,角度] 或 [x,y,角度,[标注x,标注y,对齐]]。角度为 0、90、180、270，对齐为 start、middle、end。按器件库重新计算引脚。不能覆盖料号、封装、网络、NC 和装配。
- 完整 parts 可附 notes 数组，每项含 x、y 和 text。wires 数组可省略或仅提供部分网络。未指定网先复用刚性平移的原组布线，其余尝试自动引出和连接；空间不足须调整，检查同框信号分段提示。手工指定一个网时须给出本框该网所有线岛，程序不会补齐部分缺线或擅改手工路径。
- 每个线岛包含 n、path 和唯一标识。path 为非零正交线段 [x1,y1,x2,y2] 的数组，电源用 flag [x,y,"power"]，地用 flag [x,y,"ground"]，信号用 text [x,y,对齐码,字号]，左、中、右为 2、5、8。完整示例见 assets/layout-ai.json 和 assets/layout-hybrid.json。标注坐标不受走线栅格限制。

- 自动生成的普通 IO 引线还带有 `gpio`，例如 `PA8`。导出自主模板后保留这个字段，`n` 仍填功能网名。单条水平线段从真实端口向外延伸，程序根据引线长度还原两段导线、短接符和标签。端口名、引出方向、标签位置或空间不符时停止排版。

## 验收与限制

用 `autofix` 或 `repair` 试修时，脚本先验证原模板，再将副本绑定到新电路。保留指定的图框、锚点、器件坐标及说明。对于手工指定的导线，只拆下改接脚的末端支线，重新检查网络、标注和间距。若改接点在分支上、符号几何不兼容或无法容纳新标注，停止并复核原布局。未指定位置的器件仍按该框的排版约束重新计算。

约束不满足时不退回原算法，查看错误或 candidates.json 并另建输出目录。check 及写入前复算几何，核对 layout.json、清单与锁。不同方案独立检查，不能借用其他预览摘要。compare-layouts 仅比较同一规范化输入、需求和基线。长度为原理图线段总长，不能用作 PCB 线长。分组来源计数不表示电气质量。对照页内嵌图纸，请妥善保存。

原生绘制仍见 execution.md，归档仍见 circuit-library.md。保留 EPCM 框内部原始图元的独立装配实验继续走固定框流程。没有新增 PCB 排版、多页或硬件验证能力。
