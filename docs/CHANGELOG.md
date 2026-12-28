# ReportWriter 优化版 · 第 1 至 16 次更新总览

2026-12-20 至 2026-12-29　｜　16 次更新　｜　第十二版基准 [b61c8dd](https://github.com/tfj358/Nuist_repot_writer_optimized/tree/b61c8dd75ec05fb5eff66a1a053dbe58d7de7c0b)

从原版 ReportWriter v1.2 到第十六次更新，主要变化是把材料整理、模型写作、Word 排版和交付检查分开处理。报告和笔记都可选择模型、控制复核成本，并查看修订依据。

[返回项目首页](../README.md) · [安装与使用指南](guide.md) · [跳至分版记录](#按版本查看)

## 第十二版使用速查

| 项目 | 当前行为 |
| --- | --- |
| **生成入口** | 实验报告在第 4 步，复习笔记在第 5 步。先选驱动，再选写作模型和思考强度。复核可在同一驱动下另选模型和强度，留空时沿用写作设置。 |
| **材料与模板** | 第八次的五组已调整为四组。默认依次为任务要求、图片证据、数据记录、补充说明。教师报告模板在独立入口导入。工程制图预设将补充说明提前到数据之前，数据优先预设将数据提前到图片之前。顺序决定宿主怎样提供材料，不能保证模型严格按此顺序阅读。 |
| **三类复核** | 内容复核检查依据、计算和文字。原图复核对照实验图片与正文，仅实验报告提供，默认关闭。PDF 复核检查最终分页和布局。新建任务默认勾选内容复核、PDF 导出与逐页复核。单独关闭原图复核后，写作和其他复核仍可使用图片。 |
| **图像与隐私** | 原图核对按批发送图片、用途和相关正文，每批最多 4 张。报告 PDF 的封面页模糊处理，仍需自行检查敏感信息。笔记 PDF 包括首页课程信息和目录。导出 PDF 需本机桌面 Word，视觉检查需支持图片输入的模型。 |
| **修订与恢复** | 内容、排版修订上限分别可选 1 或 2 轮。质量优先会把两项上限设为 2，实际是否进入第二轮取决于首轮结果。缺少材料仍会标明。恢复 Word 初稿后需要重新导出 PDF。 |
| **篇幅与用量** | 篇幅可选标准、精简、详细、跟随模板。Token 预算留空或填 0 不限额，已知用量达到 80% 时提醒。达到预算后停止新复核请求，正在进行的写作或调用仍可能超额。 |
| **笔记交付** | 只要分章 Markdown 时，关闭笔记独立内容复核和整合导出。需要查看修订结果时打开整合 Word。原分章 Markdown 保持生成时的内容。 |
| **验收记录** | 在任务结果区或「验收.json」中分别查看内容、图片和 PDF 状态。另见「输出/制作说明.md」。遇到未核对、材料缺项或文件变化，应按提示补充证据或重新核验。 |

## 按版本查看

按 Git 提交日期整理。编号沿用项目的“第几次更新”。早期 Skill 和完整应用归入第一次，补丁、重复分支与合并记录归入对应更新。

### 第一次

**完整应用与报告逐页验收**

2026-12-20 至 2026-12-21　·　实验报告　·　[7d01fcd](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/7d01fcd3732e79d4125b7c99e5aedbfe1907f50a) / [996b64f](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/996b64fe923f0260c873870c326ac3d90479366a) / [23eec53](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/23eec537242860db8ae64af38d48e8d2de4c839f)

- 以原版 ReportWriter v1.2 为基础，先增强实验报告 Skill，再整合宿主程序、安装器、启动器和内置 Skill，形成完整 Windows 包。
- 扫描件文字不足时渲染页图。按来源区分实测、理论、仿真和插值，补充参数计算、公式对象、曲线与图片检查。
- 报告可通过桌面 Word 导出 PDF。发现排版问题时在副本上调整，重新导出并复查，验收失败时保留原稿。

### 第二次

**报告可切换驱动、模型与思考强度**

2026-12-21　·　实验报告　·　[47e0e2c](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/47e0e2cfe1fa68aa52f758f7987d2a513ac2b7cd)

- 报告第 4 步接入 Codex、DeepSeek Harness（DSH）和 WorkBuddy，可从本机模型列表搜索、刷新和选择思考强度。
- PDF 复核沿用所选驱动。DSH 支持暂停和续写，Codex 与 WorkBuddy 支持中止后重新生成。可用模型取决于本机配置和登录状态。

### 第三次

**笔记接入三驱动**

2026-12-21　·　复习笔记　·　[a6a2aff](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/a6a2afffcc46a873ca7dceaedae11a5ea9fcbf13)

- 笔记第 5 步加入同样的模型选择与思考强度设置。两个页面分开记忆选择，历史任务优先恢复自己的设置。
- 增加分章交付检查，核对 README、考试分析、章节、附录和制作说明。驱动无法直接写文件时可由宿主保存返回的章节内容。

### 第四次

**笔记整合为 Word、PDF 并逐页复核**

2026-12-21　·　复习笔记　·　[69a4787](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/69a4787c9eea4c460eb7c90a23ed8fe8e91d4f1e)

- 生成分章 Markdown 后可自动整合 Word 和 PDF，检查目录、正文和附录，历史笔记可补导并重新复核。
- 排版修订作用于整合版，保留分章原文。复用通过检查的整合版，来源变更时重新生成。结果区可展开逐页记录。

### 第五次

**报告独立内容复核与本地复算**

2026-12-21　·　实验报告　·　[01db995](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/01db995610dd6bd94c1c2b82d90774ea4887067c)

- 用独立会话对照指导书、原始材料和报告正文，检查漏题、推导、设计条件、单位及误差方向。可另选复核模型和思考强度。
- 本地核对可识别的同结构数值表，复算周期换算、相对偏差和部分拟合。原始测量值、图表和公式对象受保护。
- 先对允许修改的文字做副本修订与复查，再做 PDF 排版检查。内容和版式分别记录到验收结果。

### 第六次

**笔记独立内容复核与分批修订**

2026-12-21　·　复习笔记　·　[a80a825](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/a80a825f524d8ba503820cec1101d063ab3c50f0)

- 按章节分批核对考试范围、考频依据、概念、公式条件、例题和附录。没有试卷时，星级只能表示估计的复习优先级。
- 独立设置复核模型和思考强度。允许修订整合 Word 中可定位的普通文字，分章 Markdown 仍保留原文。历史笔记可重新核对内容。

### 第七次

**先分析材料，再规划章节和图表**

2026-12-22　·　实验报告　·　[e84d906](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/e84d906703e56ae9ad36d43803e2bf0bcd982a57)

- 从文件名、文档标题和材料清单定位实验任务。要求模型查看原图，说明图片适合放在正文、附录还是只作参考，再结合 Markdown 核对数据。
- 把章节、证据、图表位置和缺项写入报告结构规划。图片与图题尽量同页，增加重复标题、模板残留、空白页等检查。
- 材料分析见「材料/材料分析.md」和同名 JSON，结构规划见「_work/报告结构规划.json」。

### 第八次

**统一渲染、材料排序与 Token 预算**

2026-12-22 至 2026-12-23　·　共用能力　·　[280b249](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/280b2496deae302ddb71dba141ef9c6bf0a053cd) / [a8436aa](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/a8436aa2618c1a07b59f705539f0897683d2b7d5) / [e4434d1](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/e4434d10e3ec7e1b99928a05f4ab511bed856946)

- 三驱动统一返回报告结构，由宿主写入 Word。首批课程配置覆盖模电、数电、工程制图和 EDA，其余课程使用通用配置。
- 引入五组材料、三种预设和图片用途说明，随后修正工程制图预设。第九次更新移除了重复的模板组。
- 加入分阶段用量、预算提示、PDF 文本缓存及增量复核。PDF 初检覆盖全部页面，修订后比对页面，复查变化页、问题页及其邻页，页数变化时全量复查。

### 第九次

**恢复导入与按钮响应，精简为四组材料**

2026-12-26　·　共用能力　·　[465d064](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/465d06434be528264af0c18a0b26d9c8f7242aa2) / [2824407](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/2824407247f3cd9d2dc6a3d9466a4b0a2bf5df69) / [37a2430](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/37a24301f8cb70ea60c4547683f09529b56036dd)

- 修复课程封面、报告模板、文件拖放、压缩包导入，以及开始、设置、历史、退出等按钮失效。复用匹配版本的后台，减少“未知接口”和转换工具黑窗。
- 新建报告和套用历史填写时默认当天日期，修复日历图标。打开历史任务仍保留原实验日期。
- 报告模板改为单独导入。旧模板组文件保留在补充说明中并标记仅供排版。材料支持整组和组内移动，开始前等待顺序及图片用途保存。

### 第十次

**任务隔离、交付保护与可选原图核对**

2026-12-26　·　共用能力　·　[ff00a15](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/ff00a15c32d1fba6ae1d41a365ec3e13da5af442) / [12fb90c](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/12fb90cf40a31b4bc900c20d66ec8e668e5652e6)

- 按任务隔离输入、日志与结果。Ctrl+Enter 仅启动当前页面，连续上传排队，同名材料分开提取，修正页码范围和章节选择。补丁处理了章节识别与笔记启动争用。
- 多节封面和正文使用独立样式，按最终课程与教师模板排版。报告增加默认关闭的原图核对，仅供排版的材料退出事实核验。
- 笔记重跑先暂存，失败时保留可用交付。打开历史检查文件版本，支持搜索、分页和复用信息新建任务。扫描课件按需渲染，日志短暂断连后自动重连。

### 第十一次

**内置 Matplotlib 离线绘图环境**

2026-12-26　·　共用能力　·　[a2cb57c](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/a2cb57c44abc0d985a6266c601640a354d53abc2) / [b75ff89](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/b75ff897905da5825b4c36402edcd533ca9be9a5) / [2afc9ea](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/2afc9ead8cc5e6ee75335b82ac6b54fc03f5790c)

- 报告与笔记均可使用 Matplotlib。面向 Windows x64、64 位 CPython 3.12 提供 11 个离线包，安装至程序私有目录并绘图自检。其他环境需确保解释器可导入 Matplotlib。
- 离线安装只覆盖绘图组件。两条分支分别加入绘图包，合并时保留了第十次更新的笔记启动补丁。

### 第十六次

2026-12-29　[非线性电路设计、仿真及实测边界](update16.md)

- 识别图纸和新题，分别锁定拓扑和搜索候选电路。增加非线性元件、双向慢扫、步长收敛和稳态测量。
- 支持 ngspice、Multisim 及可选双引擎核对。附件保存仿真网表、压缩轨迹、逐项判据、失败日志和补充实验。
- 使用两组旧材料及四道新题验证。记录过零电路有限扫速下的超差，区分历史仿真、当次等效模型和硬件实测。

### 第十五次

2026-12-28　[时序验证、独立复算及分级绘图](update15.md)

- 组合电路穷举，时序电路逐拍执行。扩展寄存器及输入输出位宽，在第 4 步设置每个时序目标的测试上限。
- 用状态表、计数规则或滑动窗口独立计算基准。循环选址与 101 重叠检测、两位 BCD 级联增加模块验证和整机联测。
- 通过验证的波形、单模块记录和理论推演各有对应的数据出处。调整波形图幅和取整公式，按课程组织正文与边界分析。

### 第十四次

2026-12-28　[自主设计、等效仿真与可追溯图表](update14.md)

- 将需求提取与设计拆成独立会话。数字逻辑及线性模拟电路支持从材料生成设计与验证用例。
- 运行本机仿真器、核对本地解，以首个反例定向修订，保留各次输入、采样和日志。新增实验预算和结果面板，扩展相量与对数公式。
- 最多两项独立电路分别验收。时序图、状态转换图和可编辑采样表来自同一轮验证。调整短表分页、控制功能表列宽、小标题及取模公式，支持按篇幅抽取边界采样。

### 第十三次

2026-12-28　[实验工具、复核和测试对照](update13.md)

- 支持数电等效模型、接线和时序图，工具附件可独立检查。提供 FFT、卷积和连续系统幅频计算。
- 内容复核附带正文图片，独立核图优先处理直接上传和实际引用的图片。缺材料与修订后的事实冲突分别处理。
- 识别首页含作者栏的 PDF 参考模板。正文、表格、独立公式统一处理上下标和逻辑反相符号。兼容旧任务和三驱动。

### 第十二次

**模板解析、科学绘图、数据溯源与分项修订**

2026-12-26　·　共用能力　·　[b61c8dd](https://github.com/tfj358/Nuist_repot_writer_optimized/commit/b61c8dd75ec05fb5eff66a1a053dbe58d7de7c0b)

- 识别常见封面和正文混排模板，加入实验编号、学院、专业等字段。改进表格列宽、公式、页脚和章节排版。复杂文本框及特殊公式仍需检查。
- 结构化绘图支持多系列、子图、误差棒、拟合、对数轴、滞回轨迹与跳变方向。关键值可记录来源、页码、单位、原值、倍率和换算依据。
- 把材料缺项和可修订问题分开处理，按版本归档差异，允许恢复 Word 初稿。内容与排版可分别设定修订上限。
- 报告与笔记增加生成策略、篇幅选择和生成前检查。默认均衡、标准篇幅，可选择节省 Token、质量优先或自定义。

## 来源

[第十二次更新源码](https://github.com/tfj358/Nuist_repot_writer_optimized/tree/b61c8dd75ec05fb5eff66a1a053dbe58d7de7c0b)　·　[第十二次更新时的 README](https://github.com/tfj358/Nuist_repot_writer_optimized/blob/b61c8dd75ec05fb5eff66a1a053dbe58d7de7c0b/README.md)　·　[与原版的差异](https://github.com/tfj358/Nuist_repot_writer_optimized/blob/b61c8dd75ec05fb5eff66a1a053dbe58d7de7c0b/docs/skill-reportwriter-optimization.md)　·　[第十二次使用说明和测试边界](https://github.com/tfj358/Nuist_repot_writer_optimized/blob/b61c8dd75ec05fb5eff66a1a053dbe58d7de7c0b/docs/update12.md)
