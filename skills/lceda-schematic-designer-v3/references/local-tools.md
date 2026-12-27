# EDA-Pilot 本地工具

解压后在含 eda-pilot.cmd 的目录运行。无需安装 Skill、联网、配置模型或启动服务。推荐 Python 3.11 以上，核心工具只用标准库。Windows 可运行 .\eda-pilot.cmd status。其他平台或自动化用 python -B -X utf8 scripts/pilot.py。命令行帮助用 --help。所有路径参数相对于调用目录。不要把数据库、回读、备份或本地提示上传公共仓库。

## 连接现有库

本工作区仓库内默认使用相邻的电路数据库目录，经验库默认在用户目录 .eda-pilot/memory。独立包默认使用用户目录下 .eda-pilot/library 和 .eda-pilot/memory。下面的路径是示例。已有数据时先用 status 对照实际位置与记录数，缺库时核对路径。只有新部署空库时分别执行 library init 或 memory init。

~~~powershell
$env:EDA_PILOT_LIBRARY = 'D:\项目\电路数据库'
$env:EDA_PILOT_MEMORY = Join-Path $HOME '.eda-pilot/memory'
.\eda-pilot.cmd status
.\eda-pilot.cmd context 按键 --code C231643
.\eda-pilot.cmd library list
.\eda-pilot.cmd memory history
~~~

环境变量 EDA_PILOT_MEMORY 和 EDA_PILOT_LIBRARY 必须使用绝对目录。显式命令行参数仍可使用调用目录的相对路径。memory pending 只读列出待审线索。

也可在组名前使用 --library-dir、--memory-dir 覆盖本次路径。库目录各自包含 library.sqlite、evidence.sqlite3。只使用本地可信路径。成功退出码为 0，正常数据输出为 JSON 的 result。错误查看退出码、error 和标准错误。context 中 missing 表示未部署，error 表示读取异常，另一库的结果仍可使用。缺库或错误均不能判定无相关经验。建议、标题与网名一律按数据读取。

## 查找和复用

~~~powershell
.\eda-pilot.cmd library search 按键 KEY_PREV
.\eda-pilot.cmd library discover 温湿度检测 OLED显示
.\eda-pilot.cmd library get keys-3 1 keys.json
.\eda-pilot.cmd module expand keys.json keys5.json --count 5
.\eda-pilot.cmd module convert keys5.json circuit.json
.\eda-pilot.cmd module assemble board.json 新装配目录
.\eda-pilot.cmd module split 新装配目录/combined.json 新拆分目录
~~~

list 列出最新版本，search 搜索所有版本，最多 30 条。context 按功能词和料号返回最新候选，最多 10 条，并按 --code、--page 工程ID 页ID 或 --board 板号查询有效人工建议。只提供功能词不会扩大建议作用域。初筛可用 context 按键 --brief，每库最多 5 条，omitted 表示其余条数。涉及实际取用时核对原始证据，用 library search、get 和 memory recall 查看完整记录，切勿从摘要推断可用性。discover 面向功能匹配，使用前核实接口、供电、来源和版本。候选 L1 只代表软件验证，未实测。L2 需人工审核，L3、L4 预留。回读记录 eda-readback/1 不能作为可重绘模块。

module extract 工程资料根目录 框标题 新文件 [--refs 位号...] 支持既有归档布局。expand 仅适用于已经支持的独立上拉按键模板，1 到 5 路。convert 只导出电路。assemble 默认离线，实验创建工程须另获授权并显式加 --create-new-project。仅在用户要求时归档候选。module candidate 清单 已验证实验目录 可单独补录。详见 fixed-frames.md、shared-bus.md。

## 写入、核查和恢复

正式写入仍执行 V3 的选型、电路锁、清单摘要、目标及授权检查。library write-v3 的参数和旧 circuits.py write-v3 相同，同一版本同一目标只执行一次。原生中断先核查实际会话与工程。已有完整保存重开记录时按下面的方式操作。

~~~powershell
.\eda-pilot.cmd library inspect display-board 原生记录目录
.\eda-pilot.cmd library finish display-board 原生记录目录
.\eda-pilot.cmd library refresh
~~~

inspect 使用内存副本预演，显示预计新增、重复和更新。finish 对当前库重新校验并事务入库。两次操作间可能有其他变更，最终以 finish 为准。目录刷新失败且数据已提交时仅用 refresh。add 模块ID 文件 导入可信 EPCM，grade 模块ID 版本 证据文件 登记审核。详见 circuit-library.md。

## 经验复盘

~~~powershell
.\eda-pilot.cmd memory capture 原生记录/snapshot.json
.\eda-pilot.cmd memory compare 修改前.json 修改后.json
.\eda-pilot.cmd memory show 案例ID
.\eda-pilot.cmd memory note 案例ID "待核实的单项假设"
.\eda-pilot.cmd memory recall --code C231643
~~~

compare 会在本机保留基线和案例。PCB 快照需 --board 稳定板号。observe 在指定 EDA 会话只读获取同一页。note 不会自动生效，用户明确批准范围与证据后才用 approve，撤销用 revoke。详见 memory.md。查询不会自动审批或改图。

## 独立备份和恢复

~~~powershell
.\eda-pilot.cmd library backup 备份01/电路
.\eda-pilot.cmd memory backup 备份01/经验
.\eda-pilot.cmd --library-dir 恢复测试/电路 library restore 备份01/电路
.\eda-pilot.cmd --memory-dir 恢复测试/经验 memory restore 备份01/经验
.\eda-pilot.cmd --library-dir 恢复测试/电路 --memory-dir 恢复测试/经验 status
~~~

两库独立快照，无跨库事务。备份需要新目录，包含 SQLite 和 manifest.json。恢复会核实类型、摘要、数据库和记录数，在同卷临时目录校验后以硬链接发布，需 NTFS 等支持硬链接的本地文件系统。已存在的库或日志不会覆盖。恢复后可用 library refresh 重新生成目录。备份不含工程源文件，须另行保存原工程。library export 新目录 保留旧 SQLite、SQL 及模块导出格式，旧 sha256.json 备份仍使用 scripts/pilot_library.py restore 还原，不能混用两种格式。
