# EDA-Pilot

嘉立创 EDA 专业版的 AI 硬件设计助手。当前专注于原理图。模型梳理需求和电路判断，Python 检查选型与逐脚连接、生成分区排版，专业版 CLI 负责写入和回读。

**#嘉立创EDA AI生态热身赛** · AI Agent 赛道拟参赛项目 · [赛事规则](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)

[目标验收表](docs/acceptance.md) · [维护流程](CONTRIBUTING.md) · [AI 开发约定](AGENTS.md) · [自动测试](https://github.com/yihazui6/EDA-Pilot/actions)

## 第一次运行

安装 Git 和 Python 3.10+，无需第三方 Python 包。以下为 PowerShell 命令。

```powershell
git clone https://github.com/yihazui6/EDA-Pilot.git
cd EDA-Pilot
$skill = 'skills/lceda-schematic-designer-v3'
$job = Join-Path $env:TEMP ('eda-pilot-' + [guid]::NewGuid())
python -B -X utf8 "$skill/scripts/board.py" demo "$job"
Invoke-Item "$job/preview.html"
Invoke-Item "$job/review.html"
```

预期为 15 个器件、34 个引脚、6 个网络，未锁定提示属于预期，禁止据此写入。示例离线运行，无需模型、账号或 EDA。每次使用新目录。

## 本地设计复盘

按[本地复盘手册](skills/lceda-schematic-designer-v3/references/memory.md)比较同一工程两次原生快照。V3 写入并复核后留存本机基线，手改后可说“复盘这版，先独立检查，暂不批准”。已批准的料号提醒在带锁审阅和排版时返回，不改变原始锁或验收。PCB 仅支持外部 geom.json 对比。无后台监听、云端同步或模型微调。

离线专项测试运行 `python -B -X utf8 tests/memory.py`。本地数据库默认在用户目录下的 .eda-pilot/memory，测试或隔离保密项目可将 EDA_PILOT_MEMORY 指向独立私有目录。

## 可运行测试

在仓库根目录执行 `python -B -X utf8 tests/cases.py`，预期四项均为 ok，最终显示 OK。也可以逐条运行。每次在独立临时目录中用随附按键电路及合成标注样例测试，结束后自动清理。

|案例|运行命令|预期结果|
|---|---|---|
|未锁定预览|`python -B -X utf8 tests/cases.py Cases.test_preview`|15 件、34 脚、6 网，两份 HTML 非空，禁止写入|
|选型到排版|`python -B -X utf8 tests/cases.py Cases.test_lock`|先锁选型再锁电路，排版继承锁，独立 check 通过|
|网络标注| `python -B -X utf8 tests/cases.py Cases.test_markers` |侧边供电脚使用标识，信号用标签，拒绝错类和孤立标识|
|错接检测|`python -B -X utf8 tests/cases.py Cases.test_rewire`|把 SW1.1 从 KEY_PREV 接到 KEY_NEXT，diff 返回 1 并定位变化，原锁不变，测试通过|

## 通过 Agent 使用

将 [完整技能目录](skills/lceda-schematic-designer-v3) 复制到宿主技能目录，保留文件夹名。例如 Codex 使用 `~/.codex/skills/`。重新加载技能后可输入以下请求。

> 使用 $lceda-schematic-designer-v3 离线审阅随附的按键与复位电路。按需求逐脚检查，生成分区预览，指出不能自动判定的项目。不要写入 EDA。

[需求和锁定命令](skills/lceda-schematic-designer-v3/references/gates.md) · [原生实机流程](skills/lceda-schematic-designer-v3/references/execution.md) · [电气检查范围](skills/lceda-schematic-designer-v3/references/electrical.md)

实机需要专业版和可用的 lceda-pro CLI。当前仅支持半离线新建、单页、受支持的单单元符号及 5 单位栅格。写入前核对目标、锁和预览。离线预览不能替代原生回读、DRC 或样机验证。

## 项目范围

阶段目标 B 为增加 PCB 布局和基础布线，冲刺目标 C 为在限定板型上打通自然语言到生产文件的流程。两项均未完成。

[早期开发记录及证据边界](docs/history.md) · [Skill 入口](skills/lceda-schematic-designer-v3/SKILL.md)

仓库公开供审阅。开源许可证待维护者确认，第三方资料权利归各自权利人。
