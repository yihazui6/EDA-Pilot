# EDA-Pilot 开发约定

先读 README、[贡献流程](CONTRIBUTING.md) 和 [验收表](docs/acceptance.md)。正式源码以本仓库为准。不要从旧目录整包覆盖，不自动更新个人已安装的 Skill。

1. 开始时检查 git status -sb 和当前分支，保护未提交工作。在独立任务分支工作。先记录可验证的需求、保留项与失败条件，再实现最小变更。只做讨论时不改代码。
2. 原理图优先。分开管理用户要求、模型推断和手册证据。未决引脚不可填作 NC。不得擅自换料、改网、放宽规则或重生成基准来隐藏差异。
3. 先离线复现。修改电气、锁、排版、回读逻辑时至少覆盖一个正常和一个异常案例。实机写入仅限明确批准的目标及版本，在独立空白会话新建测试副本，异常先回读，不清空或覆盖原工程。
4. 提交前运行 `python -B -X utf8 tests/cases.py` 和相关专项验证，核对暂存差异、文件名及来源。输出和日志留在 work/。不上传令牌、个人路径、账号信息、原始工程或未经许可的库资源。
5. 交付报告列明改动、命令、实测结果、未测范围、风险和对应 Issue/PR。区分预览、模型运行、原生重开验证与实板测试。不得虚构提交历史、测试或模型版本。禁止强推主分支。
6. 不将仓库管理授权扩展为参赛报名、对外代发消息、同意协议或发布私人资料的授权。

## EDA 任务分流

按用户指定的技能与宿主优先，否则每个交付阶段只选一个主入口。关键词重叠不追加技能，跨阶段传递已验证结果。普通问答、代码维护不启动 EDA。

- 原生原理图设计、复用装配、重排和审图用 lceda-schematic-designer-v3。仅明确旧版流程才用 lceda-schematic-designer。V2 快照复核由 V3 verify 处理。
- 单独处理电路模块或复盘手改分别用 skills/lceda-schematic-designer-v3/scripts/pilot.py 的 library、module 或 memory 命令。设计中直接用 V3 的 pilot.py context 功能词 --brief 联查，已有结果不重复读取。PCB 用 pilot.py context --board 稳定板号 --brief。仅 PCB 设计交付时留存 geom.json 并 capture，只读审核不入库。
- 原生 PCB 布局、布线和生产检查用 lceda-pcb-automation。明确 Web EDA 或 easyeda CLI 才用 easyeda-agent。扩展开发、API 查询、明确的 EDA 启动口令或 Bridge 调试才用 easyeda-api。只读不写，后端失败先核实现场，不自动切换或重复写入。
