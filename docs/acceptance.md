# 目标验收表

面向需要把电路需求转成可编辑、可复查图纸的硬件开发者。先验证原理图，再扩大到 PCB。状态随 PR 更新，未通过的项目必须保留原因。

|编号|交付与通过条件|证据或复现入口|当前状态|
|---|---|---|---|
|稳定版|入口唯一、跨项目联查、读写隔离、审批与撤销、禁空身份|tests/host_check.py、tests/local_tools.py|本机宿主与工具验证，模型实际分流另测|
|P5|八类题、三组指令、重复执行、独立判卷、匿名图面和跨版本差异|tests/test_model_eval.py、docs/model-eval.md|离线参考答案及故障注入，真实模型与人工评分待测|
|P4|原算法兼容、自主与混合排版、几何摘要、候选比较、锁与错误拦截|tests/directed_layout.py|离线验证，新增几何方案实机待测|
|P3|入口按需引用、锁与验证提示、简版查询的范围与故障处理|tests/skill_entry.py、tests/local_tools.py|静态检查和离线调用，模型实际选择另测|
|P2|独立 CLI、双库查询、审核范围、备份恢复、损坏检测、归档预演|tests/local_tools.py|离线合成数据，现场操作另验|
|P1|复制 V3 到独立目录，脱离旧版运行示例、装配、共享总线、空库初始化、幂等补录、错误授权拦截、入库回滚与恢复|tests/portable.py（含 test_assembly.py、test_bus_plan.py）|本地离线通过，写入使用模拟调用，未覆盖本轮实机与硬件|
|M1|同页差异、未解析网络提示、料号冲突与同类图元 ID 重复时拒绝采集、待审隔离、批准料号提示、跨页拒绝、PCB 几何复盘|tests/memory.py|离线通过，原生活动页只读采集待实测，PCB 为合成样例|
|S1|未锁定时生成可审阅预览并禁止写入|Cases.test_preview|本地通过|
|S2|选型锁、电路锁、排版、复核均通过|Cases.test_lock|本地通过|
|S3|单脚错接能定位位号、脚号和新旧网络，原锁不变|Cases.test_rewire|本地通过|
|GPIO 标注|普通 IO 左右引出时，端口名和功能网名分列原生短接符两侧。端口重名、缺少短接符、端点错位或覆盖默认样式时拒绝通过|[标注规则](../skills/lceda-schematic-designer-v3/references/quality.md)、`python -B -X utf8 skills/lceda-schematic-designer-v3/scripts/test_gpio_labels.py`|合成布局和模拟回读通过。原生保存重开、逐脚网表与严格 DRC 待测|
|GPIO 模板与归档|自主模板往返及改接保留短接符。原生端口名不符、同网分裂或缺失短接符时拦截。归档保留功能网名与实际导出名|同上，test_template_roundtrip_and_rebind、test_pin_name_and_split_net、test_archive_exported_port|合成模板、模拟快照和临时目录验证通过，未操作实机或个人库|
|标注|密集侧脚使用对应网络标识，信号使用标签。误用和孤立标识阻断验收|Cases.test_markers|离线通过。立创 EDA 4.1.105 测试副本保存重开后，93 个网络标识、86 个信号标签、电源普通标签 0，逐脚网络差异与严格 DRC 均为 0|
|S4|至少三种不同规模公开电路，从干净克隆可复算且有独立预期|README、可公开输入和测试|当前仅一份电路的三种场景|
|S5|V3 实机保存重开，逐脚网名、NC、锁定物料和装配属性差异为零，严格 DRC 零条；全页与局部复核无文字遮挡、穿框或错分组|原生图、对比报告、版本和日志|待实测，[历史结果](history.md)仅供对照|
|S6|至少一家模型完成从需求到可核验输出，记录人工干预及失败情况|按贡献流程提供模型记录|待验证|
|B|在 S1–S6 后完成选定板型的板框、布局与基础布线，核对封装、未布网络数及 DRC，披露人工步骤|可编辑 PCB、差异表和规则报告|阶段目标，未开发|
|C|限定板型从自然语言到原理图、PCB、BOM、Gerber、钻孔与贴片坐标，复核位号、数量、层与坐标一致性|全流程复现、文件清单和独立查看结果|冲刺目标，未开发|

原理图标注验收要求保留逐脚网络和局部实体连接。侧边及密集引脚同样使用电源或地标识。信号标注使用网络标签。离线和回读均须拒绝混用、错类和孤立标识。

## 证据记录格式

每份记录写明编号、日期、代码 SHA、系统、Python / EDA / 模型版本、输入来源及摘要、操作命令、期望和实际、异常、人工修改、可公开证据和结论。无法复验写明原因。禁止用离线结果代替实机或生产验证。

## 原理图 V3.2

[自动绘制与电源规范](../skills/lceda-schematic-designer-v3/references/v31.md)按任务范围连续执行，保留版本和电气检查。沿用离线回归入口 `python -B -X utf8 tests/v31.py`。

|专项|通过条件|离线用例|
|---|---|---|
|试修与写入|删掉逐脚要求、未证实改善、对比报告缺失或被改动时拦截。合格候选用匹配的锁和报告通过预检|test_trial_cannot_drop_pin_requirement、test_trial_no_improvement_and_stale_cache、test_trial_report_bound_to_candidate|
|旧锁与派生|旧版无法区分来源的变更锁只读。普通变更摘要匹配时通过。禁止用无变更重冻或缺失、被改动的报告派生试修锁|test_legacy_trial_is_read_only、test_explicit_circuit_change、test_trial_report_bound_to_candidate|
|稳压筛查|AP2112-3.3 持续或峰值超限均阻断。电池、USB 检查压差，覆盖 300 到 301 mA 跨档|test_ap2112_limits、test_continuous_dropout_and_inrush|
|USB 压降|区分串联二极管压降未填、显式零值、已知压降和直接供电。未知时不估算功耗，输入上限已不足时仍阻断|test_usb_diode_drop_unknown|
|指定布局|两种试修方式保留自主和混合模板约束，冲突停下并保留原件|test_trial_custom_layout、test_trial_refuses_incompatible_geometry|
|器件证据|同源档案可复用。位号变更后同料号仍须保留厂商料号和额定值。证据缺失或变动时拦截|test_trial_evidence、test_trial_no_improvement_and_stale_cache、test_trial_renumber_preserves_evidence|
|同料号属性冲突|修正接线时，原有厂商、耐压或容差冲突须阻断。允许补充新字段。复核旧候选和单独对比时也要检查已记录的冲突|test_trial_conflicting_evidence、test_previous_trial_evidence、test_recheck_conflicting_evidence|

本组仅验证离线和模拟预检，原生重开、DRC 和实板仍需独立验证。
