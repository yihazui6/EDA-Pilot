# V3 模型升级评测

在 EDA-Pilot 根目录使用 Python 3.10+。工具仅生成题面、接收文件、离线判卷，不调用模型、访问网络或打开 EDA。日常设计无需安装此工具。

## 可复现的离线检查

~~~powershell
python -B -X utf8 tests/test_model_eval.py
python -B -X utf8 tests/model_eval.py selftest work/calibration
~~~

输出路径须全新。自检使用固定答案，标为 fixture，不能参与模型比较。8 题 × 3 组 × 2 轮共 48 份。基准涵盖 STM32 最小系统、USB-C 供电下载、独立按键、传感器与显示、组合模块、已有图重排、错误识别和增量修改。前两类及总线、组合题为简化接口约定，不能用于实物选型。按键和已有图题使用随包公开例子。评分检查指定物料、每个端子的网名及 NC、三处故意错接和误报。重排题额外调用 board.py demo 和 check。未测试真实器件选型、开放式整板设计或模型自主调用工具。

## 采集真实首答

~~~powershell
python -B -X utf8 tests/model_eval.py prepare work/m1 --model "厂商/模型/精确版本/宿主/采样参数" --rounds 2
python -B -X utf8 tests/model_eval.py score work/m1 work/m1-score
~~~

1. 先运行 prepare。将 prompts 内每个 txt 文件单独交给相应模型，使用干净、互相隔离的会话，关闭额外 Skill 自动加载、仓库读取及外部检索。随机文件名顺序运行，各轮参数和工具权限一致。不要提供 run.json、参考答案、其他答卷和评分代码。A 无额外指令，B 使用评测专用简版，C 使用当前完整 V3 SKILL.md 正文，不展开按需引用。三组共享题目和提交后的检查工具。该实验测量入口指令影响，不测宿主真实路由或工具调用。
2. 原始回复和执行记录单独留档，记录厂商、模型版本、宿主、运行日期、命令、上下文、采样配置、超时、干预与失败原因。首答不得经人工修正。将模型返回的对象原样放进 answer，外层由采集者填写，存为 answers/题号.json。无法解析时保留原始日志并记缺答。仅在有真实记录时填写可选量，缺失留空或省略。示意格式如下，空对象本身无法通过。

~~~json
{"id":"题号即文件名去掉扩展名","answer":{},"skill_tokens":null,"interventions":null,"seconds":null,"native_match":null}
~~~

3. 运行 score。report.md 汇总，report.json 保留题号、故障、来源摘要和指标。缺答、串题、格式错误计作首答失败。差异以有差异的答卷数统计，漏检按端子数统计。需同时检查可判卷覆盖率。技能 Token 由同一口径的 tokenizer 或宿主日志提供。interventions 统计无效人工干预次数，seconds 记录单题首答耗时。native_match 为可选人工核实的保存重开一致性布尔值，须另附 native_evidence 证据编号。评分程序不验证外部证据真实性。
4. 仅将评分目录下 blind 文件夹交给评审。按可读性、分组、走线与标注综合给 1 至 5 分，1 为不可读，3 为可用，5 为清晰。填写 ratings-template.json 中的 score，保存到批次根目录 work/m1/ratings.json，未评条目删除。再次 score 到新的输出目录。只对通过图面检查的答卷评分，报告样本数要一起看。评分通过答卷摘要关联。
5. 第二个模型以相同版本工具、指令、轮数再执行一次，改用 work/m2 和 work/m2-score。比较时使用以下命令。

~~~powershell
python -B -X utf8 tests/model_eval.py compare work/m1-score work/m2-score
~~~

结果为各组新值减旧值。缺答、不可判卷、基准变化、报告摘要异常或自检数据均拒绝比较。可选指标只在相同题目和轮次都有记录时给出差值，否则为 null。摘要用于检测意外修改，不能证明模型身份。保留整份工具包和原报告，以免后续版本改变基准。

缺答时保留完整比较的拒绝规则。如需检查覆盖率，compare 后加 --coverage-only，仅比较两批的可判卷数和首答通过率，缺答仍计失败。真实宿主注册、工具执行和自然语言路由测试见[安装版复测](host-testing.md)。

## 判读

未授权改料改网和严重漏检目标均为零。先检查覆盖率、首答成功率、回读一致性与人工盲评，再考虑节省指令 Token、无效人工干预和时间。以 C 为同模型对照，规划目标分别减少 50%、50%、20%，只对匹配且基数大于零的样本计算降幅。两轮是最小演练量，不能证明统计显著。不要把字符数、离线自检或缺失指标当作模型成绩。
