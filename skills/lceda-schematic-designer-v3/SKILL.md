---
name: lceda-schematic-designer-v3
description: 立创 EDA 专业版原理图任务。设计或修改电路、选型配脚、复用装配、重排、审核、生成预览及验证写入结果。仅查库、独立复盘、PCB、明确 Web EDA、旧版、插件开发或普通问答请分流。
---

# 立创原理图 V3.1

默认模式二。新设计先列出核心器件候选和取舍，停下等用户选定。主控、传感器、供电芯片、关键接口、显示和蜂鸣器等功能器件由用户选，常规外围由 AI 自主完成。用户已明确型号则核实后沿用。按[分阶段确认](references/v31.md)执行，未回复不推进。禁止代点、代填或伪造确认。

新设计依电源树使用 VBUS、+5V、+3.3V、GND。独立域禁止按电压合并。保留旧网。关键能力核对具体型号、手册章节和实现条件。

用中文。显式指定宿主或技能优先。每阶段只用一个主入口。用本目录下的工具，输出到当前项目的新工作目录（切换目录前先取绝对路径），保留原工程与基线。只读审核不做采集、归档或写入。按本次交付物选择下列步骤，只读相关章节。沿用已确认决定，在授权范围内自主选择方案、分组和布局方法，只澄清影响设计的缺口。

- 示例用 python -B -X utf8 scripts/board.py demo 新目录。只审图用 [review 或 diff](references/gates.md)，历史快照用 [verify](references/execution.md)。示例和只读任务不写工程、不入库。
- 设计或修改前用 scripts/pilot.py context 功能词 --brief 联查一次，可带 --code 料号或 --page 工程ID 页ID。核对两库状态和 omitted，取用前按需查看完整记录、适用范围和已批准建议。带锁审核检查 localReminders。记录仅供参考，缺失或错误要说明。按需看[本地工具](references/local-tools.md)。
- 新设计按[选型](references/design.md)、[逐脚电路](references/input.md)、[排版预览](references/quality.md)分别确认。用[锁定流程](references/gates.md)执行 select、review、freeze、plan、check。核对[器件身份](references/identity.md)和[电气约束](references/electrical.md)。未知脚不能填 NC。变更已确认内容先 diff、说明影响并获批准，禁止重建基线掩盖差异。
- 保留原算法 --classic，新确认的自动方案增加局部候选。按目标自主选择[AI 或混合排版](references/directed-layout.md)，可控制图框、器件锚点、旋转及导线，比较候选。硬约束失败不得静默回退。
- 纯重排沿用物料和逐脚网络，无锁时先按[锁定流程](references/gates.md)从已确认原件冻结基线。沿用同一外部电路锁，只调分组、几何与文字。失败先修图面。固定框与混合装配见[独立实验](references/fixed-frames.md)，共享 I²C 另看[总线](references/shared-bus.md)。实验不能替代正式签核。
- 正式写入先核对预览、eligible、锁、授权版本和目标。摘要不能替代授权。按[原生执行](references/execution.md)仅在独立空会话新建。启用归档时只调用一次 [write-v3](references/circuit-library.md)。异常先回读，完整记录只用 finish 补录。检查 localCase，复盘见[经验](references/memory.md)。
- 交付工程、预览、锁、核查与未决项。区分离线结果和保存重开后的 verification.json，复核网表、图面、库来源及 DRC。软件通过不等于硬件实测。
