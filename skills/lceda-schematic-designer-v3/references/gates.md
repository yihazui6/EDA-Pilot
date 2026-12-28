# 从需求到电路锁

以下命令在 Skill 目录中执行，路径可替换。电路与需求文件独立存放。真实项目使用独立的官方库 JSON，不把项目写进随附缓存。用已有官方快照可以离线复算。缺少器件时按 [实机手册](execution.md) 加入 --session 参数在线查库。

## 最短演练

下列阶段自动连续执行。对同一路径重复运行会拒绝覆盖，改用新的工作目录。

```powershell
$cli = 'scripts/board.py'
$job = Join-Path $env:TEMP ('eda-v3-' + [guid]::NewGuid().ToString('N'))
$lib = 'assets/library.json'
$doc = 'assets/example-v31.json'
python -B -X utf8 $cli select $doc "$job/选型锁.json" --cache $lib --requirements assets/requirements-v31.json
python -B -X utf8 $cli review $doc "$job/审核" --cache $lib --lock "$job/选型锁.json"
python -B -X utf8 $cli freeze $doc "$job/电路锁.json" --cache $lib --lock "$job/选型锁.json"
python -B -X utf8 $cli plan $doc "$job/排版" --cache $lib --lock "$job/电路锁.json"
python -B -X utf8 $cli check "$job/排版"
```

## 用户需求

使用 --requirements 指向 UTF-8 JSON，或以 requirements 对象嵌入电路，二者并存时必须一致。基线已绑定的需求可省略，程序从锁继承。以下为格式示例，按用户实际条款填写，避免照套料号、位号或阈值。

```json
{
  "summary": ["两个 USB 插入方向均可下载", "电脑端口只供电和刷机", "电阻电容使用 0603"],
  "packages": {"R": "0603", "C": "0603"},
  "counts": {"SW": 3},
  "parts": {"U3": {"lcsc": "C2913196", "pcb": true}},
  "pins": {"U3.25": "USB_DM", "U3.26": "USB_DP", "U3.57": "GND"},
  "electrical": {
    "usb": {"noChargeOnPC": true, "nativeFlash": true, "reversible": true, "usbOnlyBoot": true},
    "battery": {"chargeMa": 1000, "chargeV": 4.2},
    "rail": {"voltageV": 3.3}
  },
  "manual": {"FPC 触点朝向与排线一致": null}
}
```

- summary 为冻结必填的原话或准确复述。文本只做留存和变化比对。应将每条硬要求同时落实为可验证字段或 manual 条款。
- pins 精确指定物理脚号与网名。null 只接受存在且明确 NC 的脚。parts 可直接填料号，也可精确限制 lcsc、manufacturerPart、model、package、value、fit、bom、pcb。model 为库兼容标识。
- counts 按位号开头的连续字母统计，包含未装件。只在确定总数时用。若“三个侧键”还允许额外复位开关，应点名 SW1 至 SW3 而非要求所有 SW 只有三个。packages 按位号前缀精确比较库封装名称。不同的射频例外改用按位号的 parts。
- [electrical](electrical.md) 定义定量工况。无可靠输入时省略并列为待核实项，不编造峰值、允许电流或热设计依据。manual 的键是需另行举证的条款，值为证据说明及出处。null 会阻断写入。不要用“已确认”等空泛表述代替证明。
- `review` 可在排版前单独执行。review.html 可点击位号跳到已生成的预览，review.md 提供分项说明，review.json 保留规则码、位号及可用的依据。规则只覆盖有资料的器件和输入条件。模型仍需独立检查未覆盖的工况。

## 锁定与变更检查

1. select 读取已确认的料号和库身份。支持精简物料表，例如 `{"name":"示例","components":{"R1":"C25804","C1":{"lcsc":"C30926","value":"100nF"}}}`。可省略引脚。第一阶段向用户说明 BOM 与 PCB 属性。已固定的料号、库与封装、器件定义的脚名、标称值及装配状态均纳入比较。未指定的手工显示值与逐脚网络在电路阶段补齐。
2. freeze 读取完整电路，在选型锁基础上固定逐脚网络、NC、电源域、显示值与装配要求。用户给出完整且已确认的电路时，允许直接 freeze 原始电路并绑定需求。冻结供版本比较使用，不构成电气验收。已经存在原锁的项目必须继续传入该锁。每一版本独立留存，输出文件禁止覆盖。
3. diff 使用旧锁中的原始需求。如果计划修改需求，应传入新 --requirements。选择 --selection 时只用于选型表之间的比较。完整电路比对示例见下方。发现差异时命令返回非零，JSON 的 changes 保留字段路径和旧新值。change 摘要同时限定旧锁和目标数据。
4. 对物料更改说明原因、风险、参数差异、价格及兼容性，展示新旧接线。自动把对应摘要、理由和旧锁交给 freeze 或 select，生成新版本。变更阶段选择与 diff 一致。重新做电路及排版审阅。不得直接编辑锁或使用新基线抹去历史。

```powershell
python -B -X utf8 scripts/board.py diff "新版电路.json" --lock "旧电路锁.json" --cache "官方库.json"
python -B -X utf8 scripts/board.py freeze "新版电路.json" "新电路锁.json" --lock "旧电路锁.json" --cache "官方库.json" --change diff返回的完整变更摘要 --reason "具体更改理由"
```

没有电路锁时 plan 允许生成离线草图。锁不符时直接输出差异并停止排版。有明确电路阻断项时，允许预览以便讨论，命令返回非零，预览不能用于写入。check 会重新检查清单、基线、图面和电气结果，旧报告或预览被改动须重新生成。原生 write 在任何 EDA 操作前核对外部电路锁和 check 输出的摘要。

普通电路变更锁保存与父锁、目标电路匹配的 `change` 摘要。旧版中有变更却没有该摘要或试修结论的派生电路锁无法区分普通变更与待核试修，只能用 `recheck` 或 `verify` 复核。请从保留的原版重新执行变更或试修。直接冻结和无变更的选型转电路流程不受影响。

试修通过后，保留同目录的 `lock.json`、`plan/` 和 `delta.json`。没有新变更时沿用原候选，不能重新冻结来移除报告。继续变更时先验证原候选和对比报告，再按上面的 diff 和 freeze 步骤派生新版本。

试修按立创料号核对器件。改位号后仍须保留原有厂商、型号、库标识、封装、标称值和各项额定值。允许补充空缺属性。已有值缺失或冲突时，先核对缓存和同源档案。确需更新基准时，单独执行 diff 和 freeze 并记录依据。独立 recheck 也会在给出改善结论前核对器件依据。

旧试修锁若只按位号核对过，且改号后原料号仍在使用，须从原版重新试修。旧锁若只检查了属性是否存在，变更记录中有原值冲突或无法核实的料号迁移时也须重新试修。仅修引脚且器件依据不变的已核验候选可继续使用。

本地摘要用于防误改和绑定版本。它没有用户身份认证、密码学签名或对外部程序的访问控制能力。
