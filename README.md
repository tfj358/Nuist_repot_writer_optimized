<p align="center">
  <img src="web/icon.png" width="72" alt="ReportWriter">
</p>

<h1 align="center">ReportWriter 优化版</h1>

<p align="center">
  面向南信大理工科课程的 Windows 写作助手，用实验材料生成 Word 报告，用课件和试卷生成分章复习笔记。
</p>

<p align="center">
  <a href="https://github.com/tfj358/Nuist_repot_writer_optimized/archive/refs/heads/main.zip"><strong>下载 Windows 完整版 ZIP</strong></a>
  · <a href="#安装与启动">安装与启动</a>
  · <a href="#写实验报告">写实验报告</a>
  · <a href="#做复习笔记">做复习笔记</a>
  · <a href="docs/guide.md">使用指南</a>
  · <a href="#更新记录">更新记录</a>
</p>

## 能做什么

**[第十六次更新 · 非线性电路设计及瞬态验证](docs/update16.md)**　支持锁定原图或自主设计。用 ngspice 验证门限、回差、振荡、整流等指标，可选 Multisim 独立复算。附件保留网表、原始采样和失败记录。

**[第十五次更新 · 数电逐拍仿真与独立复算](docs/update15.md)**　时序验证默认上限 512 拍，可选 128 至 4096 拍。程序从同一份记录生成状态转换图、逐拍波形和可编辑采样表。验证未通过时，已有独立参考机的任务可保留标明「理论推演」的图表。

以重叠检测 101 和两位 BCD 计数为例，程序分别检查循环选址、JK 检测和计数，再运行整机。报告展示各组命中拍次、跨字节检测、09 进位及 99 回绕，附件保留 Verilog、测试台、采样 CSV 和外部引擎日志。

在实验报告第 4 步选择「自主实验 → 自动」，在补充要求中写明题号、分组条件和需要验证的电路。可指定 ModelSim、ngspice 或本地求解。采样表随篇幅调整，验收面板可查看对应的 CSV 路径。硬件下载和板上表现仍须有原始记录支持。

**[第十三次更新 · 数电实验与实测对照](docs/update13.md)**　支持本机 ModelSim 等效仿真、Quartus II 分析与展开、组合逻辑枚举和时序图。教师 PDF 的首页题头可直接沿用，复核时分别处理实测缺项和文字错误。

| 选择任务 | 准备材料 | 得到的文件 |
| :--- | :--- | :--- |
| **实验报告** | 指导书、数据、截图，可附教师模板 | 可编辑的 Word 报告，可选 PDF |
| **复习笔记** | 课程名和课件，可选章节和往年试卷 | 分章 Markdown、考试分析和附录，可选 Word 与 PDF |

- **按课程排版**　封面和正文模板分开导入，支持表格、公式与图题。模电、数电、工程制图和 EDA 有专用排版配置，也可使用通用配置。
- **绘图与核对**　支持多系列曲线、拟合、误差棒和滞回轨迹。可分别检查正文、实验原图和 PDF 页面，查看修订差异或恢复 Word 初稿。
- **选择模型与控制用量**　可切换 Codex、DeepSeek Harness（DSH）或 WorkBuddy，分别选择写作与复核模型、思考强度，查看各阶段 Token 用量。

<details>
<summary>查看实际界面 · 封面填写与 A4 预览</summary>

![实验报告页，左侧填写课程与实验信息，右侧预览封面](docs/report.png)

</details>

## 安装与启动

**系统要求为 Windows 10 / 11。** 推荐 Windows x64 和带 pip 的 64 位 CPython 3.12，可直接使用随包提供的 Matplotlib 离线绘图组件。

1. **准备一个可用的 AI 驱动。** 安装并登录 Codex CLI、DSH 或 WorkBuddy 中的任意一个，确认能调用模型。使用 Codex 或 WorkBuddy 时，安装器询问 `dsh.cmd` 路径可直接按回车跳过。
2. **检查 Python。** 已有 DSH 自带的 Python 且能导入 `docx` 和 `PIL` 时可跳过。自行安装 Python 的用户请把它加入 PATH，并在 PowerShell 中运行 `python -m pip install python-docx Pillow`。
3. **[下载完整 ZIP](https://github.com/tfj358/Nuist_repot_writer_optimized/archive/refs/heads/main.zip)**，解压到准备长期保留的可写目录。双击 **`一键安装.exe`**，按提示选择工作区。看到 `SELFTEST OK` 后，检查是否还有驱动或绘图组件提醒。
4. **启动 ReportWriter。** 双击桌面快捷方式或解压目录里的 **`ReportWriter.exe`**。快捷方式指向这个目录，请保留整个文件夹。

> [!TIP]
> **没有 Microsoft Word 也可以生成 DOCX。** 导出 PDF 和逐页复核需本机桌面版 Word。未安装时，在报告页取消「同时导出 PDF」，在笔记页取消「导出整合 Word 和 PDF」。看图需使用支持图片输入的模型。

已有旧版？先[备份配置和历史任务](docs/guide.md#升级与卸载)。遇到启动问题可查[安装排错](docs/guide.md#安装排错)。

## 写实验报告

1. **封面信息**　填写课程和实验名称，使用内置封面或导入课程发的 DOCX。检查字段映射和实验日期，点击「生成封面」。
2. **实验内容材料**　拖入指导书、截图和数据。教师提供的正文格式放在「实验报告模板」。可移动材料组，并给图片写明用途，例如「第 4 节，低通滤波器输入与输出波形」。
3. **自动复现（可跳过）**　已有实验结果时直接跳过。需要实际运行 MATLAB、采集串口或操作窗口时，先阅读[复现与权限说明](docs/guide.md#自动复现)。
4. **开始**　核对课程资源、驱动、模型和输出选项，点击「开始写报告」。完成后打开 Word，逐项对照原始记录和验收提示。

<details>
<summary>查看示例 · 四组材料与图片用途</summary>

![指导书、波形图、测量记录和补充说明分别放入四组](docs/materials.png)

</details>

### 如何仿真非线性电路

第 4 步选「智能仿真」。有图纸时可指定「锁定复现」，新题选「自主设计」。提供元件参数、输入范围、输出节点及验收指标。使用本机 ngspice，可另选已安装并授权的 Multisim。阅读[等效模型与复跑说明](docs/update16.md)了解适用范围。仿真结果与实测值分列。

### 如何得到数电波形

1. 将实验任务、原理图和已有的实测或仿真记录分别导入，写清目标序列、位序、是否允许重叠及复位条件。教师模板用于排版。
2. 第 4 步选择「自动」或「ModelSim」，按需设置「时序测试上限」。使用 ModelSim 需在本机安装并将 vlib、vlog 和 vsim 所在目录加入 PATH 后重启程序。
3. 在「验收 → 自主实验」检查模块、整机和采样依据。解压「实验工具附件.zip」，按 result.json 中的路径核对 trace.csv 和波形。选「本地求解」时图题标为本地计算。详见[支持范围和复跑方法](docs/update15.md)。

## 做复习笔记

1. 切换到 **复习笔记**，填写课程名称，按需补充考试信息。
2. 上传 **PPTX、PDF 或 DOCX 课件**。PDF 和 PPTX 可逐份指定范围，例如 `1-20,35-40`，留空读取全部。
3. 勾选章节或填写自定义范围。两处都留空时生成全部章节。
4. 可选上传往年试卷。没有试卷时，星级表示估计的复习优先级，不能当作历年考频。
5. 在「开始」选择驱动和模型，点击「开始写笔记」。只需 Markdown 时，同时关闭独立内容复核和整合导出。修订后的文字请在整合 Word 中查看。

<details>
<summary>查看示例 · 从课件识别章节并选择范围</summary>

![课件识别出四章，勾选前三章，也可以补充自定义范围](docs/notes.png)

</details>

## 复核与输出

| 检查项 | 新任务默认值 | 主要检查内容 |
| :--- | :--- | :--- |
| 独立内容复核 | 开启 | 报告的任务覆盖、计算与原理，笔记的考频依据、公式条件与例题 |
| 独立核对实验原图 | **关闭**，仅报告 | 对照原图、图片用途和正文摘录，列出图文冲突与未核对项 |
| PDF 逐页复核 | 开启，联动 PDF 导出 | 初检覆盖全部页面，修订后复查改动页、问题页及邻页，页数变化时全量复查 |

**第一次使用**可以保留「均衡」和「标准」篇幅。内容和排版修订上限可分别设为 1 或 2 轮。「质量优先」将两项上限设为 2。Token 预算达到 80% 时提醒，达到预算后停止发起新的复核，正在运行的请求仍可能超额。

**快捷键**　在当前任务页按 `Ctrl + Enter` 可启动报告或笔记生成。

**找文件**　从结果区打开「输出目录」，或在「历史任务」按课程、日期和类型查找。默认任务根目录为 `%LOCALAPPDATA%\ReportWriter\tasks`。请查看任务下的 `验收.json` 和 `输出/制作说明.md`，尤其留意缺失材料和未核对项目。

> [!IMPORTANT]
> 写作和复核可能向所选模型发送材料、正文或页图，并消耗 Token。报告 PDF 封面会模糊处理，笔记会包含首页和目录。请提前移除敏感信息，核对数据、公式和引用，并遵守课程的学术诚信要求。

## 更新记录

以下按功能更新倒序排列，补丁合并到对应更新。点击更新编号可查看详细说明和 Git 提交。

| 更新 | 主要变化 |
| :--- | :--- |
| [第十六次](docs/CHANGELOG.md#第十六次) | 非线性电路复现、自主设计、瞬态测量、双引擎复算及原始数据归档 |
| [第十五次](docs/CHANGELOG.md#第十五次) | 时序位宽与拍数扩展、模块和整机验证、独立参考机、理论图与分课程规划 |
| [第十四次](docs/CHANGELOG.md#第十四次) | 双目标独立验证、外部仿真与本地复算、反例修订、状态图和可追溯采样表 |
| [第十三次](docs/CHANGELOG.md#第十三次) | 实验工具、数字逻辑绘图、图文联合复核、分项验收、数学公式与 PDF 题头 |
| [第十二次](docs/CHANGELOG.md#第十二次) | 解析混合模板，增加多系列科学绘图、数据溯源、分项修订、初稿恢复和生成策略 |
| [第十一次](docs/CHANGELOG.md#第十一次) | 内置 Matplotlib 离线绘图包和安装自检，报告与笔记共用 |
| [第十次](docs/CHANGELOG.md#第十次) | 隔离任务、保护旧成果，增加原图核对、历史搜索、按页缓存和断线重连，修复笔记启动冲突 |
| [第九次](docs/CHANGELOG.md#第九次) | 修复模板导入、拖放、按钮无响应和黑窗，优化日期选择，材料精简为四组 |
| [第八次](docs/CHANGELOG.md#第八次) | 统一三驱动排版，加入课程配置、材料排序、图片用途、Token 预算和增量复核 |
| [第七次](docs/CHANGELOG.md#第七次) | 先分析材料、规划章节与图表，再生成报告正文 |
| [第六次](docs/CHANGELOG.md#第六次) | 笔记增加独立内容复核、分批修订与复核模型选择 |
| [第五次](docs/CHANGELOG.md#第五次) | 报告增加独立内容复核、本地复算和受限文字修订 |
| [第四次](docs/CHANGELOG.md#第四次) | 笔记自动整合为 Word 和 PDF，支持逐页检查与修订 |
| [第三次](docs/CHANGELOG.md#第三次) | 笔记支持三驱动、模型和思考强度选择 |
| [第二次](docs/CHANGELOG.md#第二次) | 报告支持三驱动、模型和思考强度选择 |
| [第一次](docs/CHANGELOG.md#第一次) | 整合完整 Windows 应用和增强版 Skill，支持扫描件处理与报告 PDF 逐页复核 |

[完整更新日志与提交记录](docs/CHANGELOG.md) · [配置、排错与开发自测](docs/guide.md) · [第十二次更新的用法与测试边界](docs/update12.md) · [原版对比](docs/skill-reportwriter-optimization.md)

## 来源与许可

本项目基于 [KuruPeko 的 ReportWriter v1.2](https://github.com/KuruPeko/Nuist_repot_writer/tree/d9fca96) 和 [Yutai233 的实验报告 Skill](https://github.com/Yutai233/NUIST-stem-lab-report-skill) 继续开发，内置[实验报告](skill/nuist-stem-lab-report/)和[复习笔记](skill/exam-cram-notes/)两套 Skill。[原版视频教程](https://www.bilibili.com/video/BV1iunA6xEeM/)可供参考，界面以当前版本为准。

社区维护的个人项目，与南京信息工程大学无官方隶属关系。程序采用 [MIT 许可](LICENSE) © 2026 ReportWriter Contributors。校名标识归学校所有，内置 Skill 和第三方依赖遵循各自的许可条款，详见 [Skill 目录](skill/) 和 [依赖目录](vendor/)。
