# 维护与贡献流程

以下是 EDA-Pilot 的内部约定。赛事义务见[官方赛页](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)。仓库启动时在 main 导入基线、测试和规范。此后按以下流程开发。

## 每个任务

1. 在 Issues 搜索重复项，按模板写目标、不可改变的约束、复现步骤和验收判据。大任务拆成可以单独验证的小改动。
2. 在干净工作区从最新 main 建分支。示例用 12 代表实际 Issue 编号。

```powershell
git status -sb
git switch main
git pull --ff-only
git switch -c fix/12-pin-check
```

3. 修复缺陷先构造失败测试，功能变更同时更新示例、文档和验收表。每个提交只解决一个问题，使用 feat、fix、test、docs、refactor 或 ci 前缀。按真实进度推送，禁止倒签、补造记录或临近截止才一次上传。
4. 运行以下检查，按实际文件逐项暂存。白名单由 .gitignore 管理，新增类型须审查后放行。禁止用强制添加绕过。

```powershell
python -B -X utf8 tests/cases.py
git status --short --ignored
git add -- tests/cases.py
git diff --cached --check
git diff --cached
git commit -m "test(schematic): 增加错接定位用例"
git push -u origin HEAD
```

5. 在 GitHub 打开 PR，正文写 Closes #12 和复现证据。检查 Files changed 和 Actions。单人维护也应逐项自审，涉及设计取舍的变更由项目负责人确认。保留实现过程，使用合并提交，失败先修复。若失败源于外部服务，记录原因并重跑。
6. 合并后核对 main 结果。仅当验收完成才打版本标签，发布说明列出变更、复现命令、限制及回退版本。错误通过新 PR 和 git revert 回退，禁止重写共享历史。Skill 模块 V3 与未来仓库发行版本分别计数。

## 每周及提交前

- 每周检查未关闭的问题、失败任务和验收表，按实际进展更新。记录失败样例和原因，保护原始基准。
- 每个模型记录厂商、模型名和版本、宿主、提交 SHA、日期、环境、输入、命令或提示词、预期、实际、脱敏证据及人工干预。同一版本同一组输入横测。只统计真实通过的厂商。
- 提交前从空目录匿名克隆，逐例执行 README。使用有权公开的文件，并确认许可证、第三方来源、目标验收表、模型记录及视频链接。演示真实输入、异常处理和未完成项。README 与视频简介均保留 `#嘉立创EDA AI生态热身赛`。评审期间保持公开可访问。
- 报名前核对官方 CLI 练习、项目原创性和早期记录说明。报名与提交截止 2027-02-12，变动以官方公告为准。
