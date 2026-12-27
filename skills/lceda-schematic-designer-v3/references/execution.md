# 立创 EDA 专业版运行与故障定位

## 预览

在 PowerShell 切到 Skill 目录，输出路径建议使用项目工作目录的绝对路径。用 python -B -X utf8 scripts/board.py --help 查看入口。以下 PATH 代指实际文件路径。

1. 核实宿主为立创 EDA 专业版。首次查询用 `lceda-pro open --headless | Out-String` 取得本次独立空会话的 value.sessionId。用 `lceda-pro session list | Out-String` 核对 ID、headless 和路径。不要用其他项目窗口的 ID。
2. `python -B -X utf8 scripts/board.py plan "PATH/电路.json" "PATH/预览01" --cache "PATH/官方库.json" --session SESSION --lock "PATH/电路锁.json"`。按料号和库真实身份抓取符号引脚与封装焊盘。可用完整缓存离线复算，省略 --session。仅需重新采集时用 `python -B -X utf8 scripts/intake.py "PATH/电路.json" "PATH/规范数据.json" --session SESSION --cache "PATH/新缓存.json" --refresh`。
3. 审阅 review.md、preview.html、preview.svg、check.json 与 candidates.json。检查 eligible 为 true，无待解决的硬约束，向用户说明其余风险。plan.json 记录原生坐标。检查 `python -B -X utf8 scripts/board.py check "PATH/预览01"` 的退出码和 JSON。记录 review 返回的 64 位摘要。确认稿只能用于该版本。输出目录请保持完整。
4. 提醒用户当前结果的性质。离线符号为几何示意，图片不能替代软件原生图。预览材料需同时给出未核实项和例外。申明准备写入的工程及是否测试副本。仅请求预览时不写入。

## 原生绘制

已启用本地库的正式项目按 [电路库](circuit-library.md) 用 scripts/circuits.py write-v3 替代下方 write 命令，只执行一次。独立测试或明确排除归档时使用下方原命令。

仅在用户授权范围内使用。write 要求独立、未打开任何项目的 CLI 隐藏窗口和本地半离线模式。可以继续使用仍为空白的查库会话。工程名为输入名称，测试副本另加下划线后缀。允许版本名时加 --versioned，同名自动选用 _V002 起的空闲后缀，以 target.json 为准。指定精确名称时省略。失败后先回读，禁止强停进程、移动占用目录或盲目重写。

```powershell
python -B -X utf8 scripts/board.py write "PATH/预览01" "PATH/原生记录01" --session SESSION --name "目标工程名称" --versioned --lock "PATH/电路锁.json" --approved 预览对应的完整摘要
```

--lock 指向与排版时完全相同的外部电路锁。用 check 输出的 review 值替换最后一个参数。该摘要由程序核对文件版本。会话、参数或清单不符时停止。不得通过自动选择第一个工程、改用用户活动页、删除原有图元或直接改工程数据库来恢复。执行时请等待 CLI 进程完成，阶段日志保存在原生记录目录。

程序在立创 EDA 默认半离线目录新建 eprj3 文件夹工程，使用默认原理图及第一页。检查空白页并备份，使用官方库身份放件。先放置再旋转，回读脚号、坐标及 NC。通过 FileManager 对新建页的最后一次快照比对签名，只修改图签、位号及显示属性，保留官方 Name/Value。额外的“图面标注”为静态文字，改料时需复核。使用原生导线、网络名属性、电源符号、NC、矩形与文字。保存并关闭重开图页，运行严格 DRC 和原生回读。

## 验收和恢复

- 结果在 target.json、snapshot.json、native.svg 和 verification.json。核查 ok、errors、warnings、categories、limits、origin，打开 native.svg 审图。目标工程在 target.json 中的 base 及 title 对应文件夹，移动时整体复制。默认不关闭已创建的窗口。
- 独立复核已有快照可运行 `python -B -X utf8 scripts/board.py verify "PATH/预览01" "PATH/原生记录01/snapshot.json" "PATH/重新核验.json" --source "PATH/工程名/sch/Schematic1/P1.esch2"`。请传入同一次保存的对应页面。此命令也可以复验 V2 已保存的清单和原生快照。即使 DRC 尚有问题，程序仍按原生缓存记录追溯器件、符号及封装的库来源，检查 origin.ok 和 untracedCacheIDs。没有工程文件时可以省略 --source，此时短 ID 的来源可能未核实。此命令只比较存档，工程变更后须重新回读。
- 剩有未解决错误不得声称验收通过。若发生异常，保存 failure.json、分步记录和已完成的草图。先按目标身份回读现场。若仅核查器误判，修正核查器并用同一份回读重验。若需要改电路或改图，修正源数据后另建预览。禁止重放被中断的写入队列。现有设计只支持向独立新建工程执行自动写入。
- 关闭本次自建的隐藏会话前，核对 sessionId、目标标题和最后一次保存结果。仅在无需继续查看时执行 `lceda-pro session close --session SESSION --destroy | Out-String`。需要重开时用 `lceda-pro open --path "文件夹内完整的.eprj3路径" | Out-String`，文件模式可能分配新工程 ID。
