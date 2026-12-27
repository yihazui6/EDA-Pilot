# 库属性和原生回读

## 排版前的物料核查

从立创料号精确查器件、符号、封装和所属库。器件的真实引脚编号须与原理图符号和封装焊盘逐一对应。电路表若给出 manufacturerPart、libraryName 或 libraryValue，程序逐项核对，不从图面文字猜测缺失属性。

|规范字段|含义|
|---|---|
|lcsc、device、symbol、footprint、library|立创编号和四个原始库 UUID|
|manufacturerPart、manufacturer|厂商料号、厂商名称。空值表示无独立证据|
|libraryName、model|前者为库标题，后者是兼容旧缓存的检索标识。旧 model 可能来自库标题|
|package、libraryValue、ratings|库封装描述、独立 Value 和可用的耐压、电流等额定值。保留原始单位|
|libraryPartName、lifecycle|商品名称中出现停产、EOL 等提示时标记 flagged。unreported 表示名称中未发现，unknown 表示缺依据。这些信息不能证明现货状态|
|metadataSource|official 为本版查库，archive 为同源工程属性，legacy 为缺少独立字段的旧缓存|

只要读取过的旧缓存未包含厂商属性，预检会按位号合并 LEGACY_METADATA 提示。缺值时优先使用新的缓存路径查库。已有对应原生工程的情况下，可在 select、freeze、diff、review、plan 时传入 `--evidence "工程/sch/Schematic1/P1.esch2"`，多个档案分别传参。各阶段沿用相同证据，避免冻结后身份基准改变。

程序只读工程 DEVICE、SYMBOL、FOOTPRINT 的 META 来源。仅在立创编号、原始器件、符号、封装及所属库均一致时补充属性。多份证据冲突时停止并列出差异。未覆盖的旧料号继续提示。证据摘要在 evidenceSHA256，原始缓存子集和补全后的摘要分别在 libraryDigest、identityDigest。引用存档不改原库、原工程或旧缓存内的属性。

## 如何处理常见提示

- MANUFACTURER_MISSING　正式写入前阻断。按准确立创编号检查厂商型号和贴片资料。库条目名可能含编辑器后缀，不能自动充当厂商型号。
- LIFECYCLE_FLAGGED　复核采购状态。替代品必须按选型差异处理。
- CONDITIONAL_BOM　条件装配仍在 BOM。核实首板和量产的装配状态。
- VALUE_MISMATCH、RATING_MISMATCH　检查电路值、显示值与库额定值，先核实引起冲突的字段，再按任务范围更正。程序能比较常见单值阻容、感量、频率及明确标注的电容耐压。复杂文字、容差及工作条件仍需手册核对。
- PACKAGE_TEXT　封装描述不同，核对厂家图纸、焊盘和机械结构。明确的四位尺寸代码冲突会报错。

## 原生验收归类

`verify --source` 的工程页必须来自被核查的保存快照。这里还会核对页 UUID 及位号。即使原生 DRC 失败，也能单独追溯缓存短 ID。origin.matched 是核对一致的原始库引用数量。归档复验不会启动编辑器，也不会重新运行现场 DRC。

categories 中的 electrical、material、attribute、drawing、drc、archive 分别列出网络与引脚、物料身份及装配、已确认属性缺失、图面、原生 DRC、保存回读方面的阻断项。drcItems 保留原始条目。warnings 和 limits 另列未核实项目，必须结合具体器件逐条处理。

若原来就无厂商料号且两处回读都为空，程序将位号记入 limits.missingManufacturer。已确认的厂商料号消失或发生冲突仍然阻断。立创返回 ATTRMATCHCODE 即使级别为 warn 也会使严格验收失败。先核对此位号的库属性，再检查立创料号、网表、原生器件和工程引用来源。禁止删掉警告、伪填型号或因字段为空直接认定元件已被更换。
