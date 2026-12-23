# 固定框联合流程

适用情况为本地、可信、同版库的 A3 原理图实验。电路库提取和重复单元生成放在模块侧。绘制侧统一规划位置、位号和电源域。先检查有无其他连接器、输入电源、使能、外置上拉和测试点依赖。不要用电源名称猜测允许短接。

1. 各模块使用左上角局部 raw 坐标，横轴向右，纵轴向上。frames 元组为 (模块, X, Y)，Y 取页面原生正坐标。新设计的 caption 为位号显示点 x、y、对齐方式。为每个局部模块分配独立图元 ID。检查下方原生标题栏留白。
2. 调用 fixed_frames.merge(frames, shared=允许跨框连接的网络名集合)。重名、越界、跨框未声明同名网络或重复图元应先解决。不能仅改位号文字，必须更新物理端点、关联文字和图元。固定模块仅平移，禁止缩放。
3. fixed_frames.circuit(合并结果, 电源和地名称列表) 填充 BOM 并导出 V3 电路输入。调用后再保存组合计划和电路。执行 board.py review，核对实际端点、DNP、供电、器件及需求。ESP32-S3-WROOM-1-N8 C2913198 的特定库封装由九块 41 号焊盘组成，核对乐鑫手册 Pin Definitions 的 EPAD 41 GND。禁止将重复焊盘规则套用于其他封装。
4. 本实验分支用于用户授权的独立验证，用随附模块工具新建独立空工程。严禁调用普通 plan 后声称保留了模板坐标。此分支没有接入正式 write 的签核流程。不得操作已有工程。
5. 保存、重开、原生 DRC 后按位号、库身份、逐脚、NC、装配和线段对比。局部按相同原点、尺寸和倍率渲染，说明所有差异。发现文字遮挡时单独校正新模块标注并复核。

## 单命令入口
从工作区根目录调用，参数路径用实际清单和未使用的输出目录。

    python -B -X utf8 EDA-Pilot/skills/lceda-schematic-designer-v3/scripts/assemble.py board.json out --create-new-project

未指定 --create-new-project 时只进行离线审阅。默认使用 scripts/modules。--library 仅用于显式指定可信的兼容模块 Skill 目录。正式项目仍按普通签核流程。使用可信本地 JSON，不上传，不执行清单中的代码。入口的相对目录按清单所在文件夹解析。

- name 为标题，project 为英文工程名前缀，cache 指官方器件库快照，include 是必选模块名，catalog 是模块名到描述对象的字典。common 表示批准公共连接的网络，power 列出地和电源名。notes 最多三行，写在标题栏左边。
- 每个描述对象有 file、provides，可选 needs、optional、channels。先录入精确的逻辑提供方。模块数据 ports 中余下的端口视为需求，自动补齐唯一提供方。USB 数据等双向连接选一个逻辑端口来源，不代表驱动方向。channels 仅适用于已验证按键模板。核查 USB 端口供电、GPIO、器件版本及 DNP 限制。
- 保留原图无冲突位号。重复位号重编，同名私网隔离，绑定关系见 assembly.json。自动分行支持 1 至 12 个固定框，按最小总高度、再按行内剩余宽度平方和搜索，保持框内相对坐标，给页脚和原生标题栏留白。放不下直接停止，不缩放。
- 核查日志 review/review.md、native/result.json、verification.json、page.svg 和 project.zip。按帧比对用电路库的 compare.cjs。DRC 或写入异常先检查会话和落盘状态，不自动修改网络。
- 独立测试命令为 python -B scripts/test_assembly.py。重名、缺供方、歧义、超出页面均需测试。

## 混合设计
清单 style 指向含标题栏、导线、网络标签和电源符号的本地模块。catalog 中用 draft 声明新模块，或 file 加 draft 绑定已有模块的 NC。数据结构如下。

- 新框指定 title、size、ports，可选 subtitle、notes（每项为文字、x、y）。parts 按位号索引，每项含 code、at（x、y、逆时针角度）、display、caption（x、y、对齐方式）和 pins（完整脚号到网络，明确 NC 为 null）。坐标相对框左上角，向下为负。
- 复用框可声明 bind 数组，每项为位号、脚号字符串、网络名。wires 每项为网络名、模式、路径。路径使用位号.脚号或坐标对，逐段正交。模式 L 或 R 表示终点文字朝向，Power 或 Ground 表示原模板中的同名电源地，空串优先并入已声明的同网相接线组，独立隐藏网名可能被编辑器重显。模式也可用坐标和对齐方式三元组指定标签位置。仅用于可信本地输入。确认引脚语义、上拉、地址、去耦和版面可读性。
- 明确需要自动收录时，在新框条目中与 draft 并列指定 candidate 对象，含 slug、source、limits。传 --create-new-project --archive-candidates，在原生验证、物料核对和打包通过后调用电路模块库收录。需要先看图时省略后一个参数，核图后调用 candidate.py。仅实验候选，不替代正式签核。候选再次使用时以候选 JSON 为 file，重新核对接口和供电。

已有框仅允许绑定明确空闲且带 NC 标记的引脚。新框按具体订货型号核对裸焊盘、接口、电源和时序。普通 plan 会重排，不能据此声称保留了原框。禁止在已有工程重放独立实验。候选须由用户要求收录。
