# EDA-Pilot

**用自然语言设计嘉立创 EDA 专业版原理图，逐脚检查连接，再决定是否写入工程。**

[离线试跑](#离线试跑) · [安装到智能体](#安装到智能体) · [复盘手动修改](#复盘手动修改) · [反馈问题](https://github.com/yihazui6/EDA-Pilot/issues)

> 做三个低电平有效的按键，分别用于上一项、下一项和确认。电阻、电容统一用 0603 封装，复位电路预留两个焊盘。

这是随附的[按键与复位示例](skills/lceda-schematic-designer-v3/assets/example.json)生成的离线预览。左侧是三路按键，右侧是滤波与复位电路。点击图片可放大查看。

[![按键与复位电路离线预览，包含 15 个器件、34 个引脚和 6 个网络](docs/keys-preview.svg)](docs/keys-preview.svg)

## 离线试跑

准备好 Git 和 Python 3.10 或更高版本。在 Windows PowerShell 中运行以下命令，即可用随附的电路和器件数据生成预览。无需安装 EDA、接入模型或配置 API 密钥。

```powershell
git clone https://github.com/yihazui6/EDA-Pilot.git
cd EDA-Pilot
$skill = 'skills/lceda-schematic-designer-v3'
$job = Join-Path $env:TEMP ('eda-pilot-' + [guid]::NewGuid())
python -B -X utf8 "$skill/scripts/board.py" demo "$job"
Invoke-Item "$job/preview.html"
Invoke-Item "$job/review.html"
```

- **`preview.html`** 用于查看器件位置、网络标签和分区。示例应有 15 个器件、34 个引脚、6 个网络。
- **`review.html`** 用于核对[设计需求](skills/lceda-schematic-designer-v3/assets/requirements.json)和检查结果。示例尚未锁定选型与连接，出现未锁定提示属于预期，不能直接写入工程。

## 原理图 V3.2

[自动绘制](skills/lceda-schematic-designer-v3/references/v31.md)沿用用户指定的器件和网络，连续完成选型、逐脚核对和排版。仅要求审图或预览时不会写入工程。原生交付仍须核对电路锁、预览清单和独立空白会话。

- 在 [电气检查](skills/lceda-schematic-designer-v3/references/electrical.md) 中记录参数来源，按 `findings.json` 里的 P0～P3 分级复核风险。P0 阻断写入。
- 用 `autofix` 恢复锁定的引脚要求，用 `repair` 试修副本。对照 `delta.json` 核实修改、残留问题和检查覆盖范围。保留同一立创料号时，已有器件依据缺失或冲突会阻断试修。
- 从分步确认流程迁移时，旧命令中的 `--mode` 和 `--confirm-window` 只为兼容保留。示例、手册和回归脚本沿用原有的 `v31` 文件名。

## 安装到智能体

将 [V3 技能目录](skills/lceda-schematic-designer-v3) 整体复制到支持 Skill 的智能体的技能目录，保留文件夹名和内部文件。以 Codex 为例，在仓库根目录执行以下 PowerShell 命令。

```powershell
$dest = Join-Path $HOME '.codex/skills/lceda-schematic-designer-v3'
if (Test-Path $dest) { throw "已存在同名技能，请先核对版本：$dest" }
New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null
Copy-Item -Recurse -Path 'skills/lceda-schematic-designer-v3' -Destination $dest
```

重新加载技能后，可以先让智能体审阅示例。

### 自动、AI 自主与混合排版

默认算法和原有命令不变。需要自定义图框、器件与走线时，按[几何输入与对照](skills/lceda-schematic-designer-v3/references/directed-layout.md)使用 plan --layout。可先运行以下离线示例。每次使用新的输出目录。

~~~powershell
Push-Location skills/lceda-schematic-designer-v3
python -B -X utf8 scripts/board.py demo ../../work/auto
python -B -X utf8 scripts/board.py demo ../../work/ai --layout assets/layout-ai.json
python -B -X utf8 scripts/board.py demo ../../work/hybrid --layout assets/layout-hybrid.json
python -B -X utf8 scripts/board.py compare-layouts ../../work/auto ../../work/ai ../../work/hybrid --html ../../work/compare.html
Pop-Location
~~~

### 本地电路库与独立安装

[本地工具说明](skills/lceda-schematic-designer-v3/references/local-tools.md) 提供不依赖智能体的双库检索、模块装配、复盘、备份与恢复。切到 V3 目录后可用 .\eda-pilot.cmd status 检查两个库。

V3 自带原理图、装配、功能检索和归档脚本。复制整个技能目录即可，无需旧版绘图技能或工作区模块插件。工程、个人经验与数据库均不随包分发。完整库操作推荐 Python 3.11+。已有库在 V3 目录按下面的示例指定，路径换成本机存放 library.sqlite 的目录。

~~~powershell
$env:EDA_PILOT_LIBRARY = Join-Path $HOME '.eda-pilot/library'
python -B -X utf8 scripts/circuits.py search 按键
python -B -X utf8 scripts/modules/discover.py 温湿度
~~~

首次部署空库时先运行 python -B -X utf8 scripts/pilot_library.py init。已有库禁止重新初始化。详见[本地归档与恢复](skills/lceda-schematic-designer-v3/references/circuit-library.md)。现阶段本地运行，L1 表示软件检查，L2 需要人工审核，L3、L4 暂不纳入验收。

> 使用 $lceda-schematic-designer-v3 审阅随附的按键与复位电路。检查每个按键接到了哪个网络，列出需要我确认的引脚，生成分区预览。先不要写入 EDA。

**写入前自动检查选型和连接。** 例如，锁定后若 SW1 的 1 脚从 `KEY_PREV` 变为 `KEY_NEXT`，差异报告会标出位号、脚号和新旧网名。核对修改意图后再继续。

实机绘制需要嘉立创 EDA 专业版和可用的 `lceda-pro` CLI。当前支持半离线模式下新建单页原理图，使用受支持的单单元符号和 5 单位栅格。保存后仍需重开工程、逐脚核对网表并运行原生 DRC。PCB 自动布局布线尚未提供。

[需求和锁定命令](skills/lceda-schematic-designer-v3/references/gates.md) · [原生实机流程](skills/lceda-schematic-designer-v3/references/execution.md) · [电气检查范围](skills/lceda-schematic-designer-v3/references/electrical.md)

## 复盘手动修改

手动调整电路后，可以比较同一工程、同一页面的两份快照，查看哪些引脚改了网络、哪些器件换了料、哪些检查项仍然存在。

> 比较修改前后的快照。先列出可能的错接，再把位置调整和换料分开说明。所有建议先保留待审。

只有你明确批准的建议才会进入后续提醒。按料号批准的建议可在其他工程使用相同料号时出现，不会自动改图或改锁。

复盘记录默认保存在本机 `~/.eda-pilot/memory`，可用 `EDA_PILOT_MEMORY` 为不同项目指定独立目录。复盘工具不会自动上传记录或训练模型。使用在线智能体时，请先确认哪些工程内容可以交给模型处理。

[查看快照采集、建议审批与撤销方法](skills/lceda-schematic-designer-v3/references/memory.md)

## 安装版复查

[真实宿主与跨项目复测](docs/host-testing.md)仅用于已配置个人双库的本机。稳定版独立部署，开发代码变更不会自动同步到安装版。

## 模型升级评测

[离线评测说明](docs/model-eval.md)涵盖八类题目、三种指令配置、匿名图面评分和跨模型比较。评测工具独立于日常 Skill。

## 运行测试

在仓库根目录运行以下命令。八组测试都应以 `OK` 结束。

```powershell
python -B -X utf8 tests/cases.py
python -B -X utf8 tests/v31.py
python -B -X utf8 tests/memory.py
python -B -X utf8 tests/portable.py
python -B -X utf8 tests/local_tools.py
python -B -X utf8 tests/skill_entry.py
python -B -X utf8 tests/directed_layout.py
python -B -X utf8 tests/test_model_eval.py
```

<details>
<summary>逐项运行原理图测试，查看预期结果</summary>

|案例|运行命令|预期结果|
|---|---|---|
|未锁定预览|`python -B -X utf8 tests/cases.py Cases.test_preview`|15 件、34 脚、6 网，两份 HTML 非空，禁止写入|
|选型到排版|`python -B -X utf8 tests/cases.py Cases.test_lock`|先锁选型再锁电路，排版继承锁，独立 check 通过|
|网络标注| `python -B -X utf8 tests/cases.py Cases.test_markers` |侧边供电脚使用标识，信号用标签，拒绝错类和孤立标识|
|错接检测|`python -B -X utf8 tests/cases.py Cases.test_rewire`|把 SW1.1 从 KEY_PREV 接到 KEY_NEXT，diff 返回 1 并定位变化，原锁不变，测试通过|

</details>

---

仓库公开供审阅，开源许可证待确认。第三方资料权利归各自权利人。

[目标验收表](docs/acceptance.md) · #嘉立创EDA AI生态热身赛
