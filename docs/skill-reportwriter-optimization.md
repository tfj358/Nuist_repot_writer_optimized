# Skill 与 ReportWriter 优化对比

本次更新将本地已验证的实验报告 Skill 优化同步到 ReportWriter 仓库的内置 skill/nuist-stem-lab-report。原版仓库为当前 main 分支 v1.2，宿主程序已有 PDF 抽取、DOCX 生成和 Word PDF 导出能力。

## 原版与更新版差异

| 项目 | 原版行为 | 更新版行为 |
|---|---|---|
| 扫描 PDF | 依赖文本抽取结果，扫描件可能只返回水印 | 抽取内容不足时必须逐页视觉读取，并登记指导书任务 |
| 理论计算 | 规则没有明确默认授权 | 根据已有公式和参数默认计算理论值、误差、插值和曲线 |
| 实测真实性 | 依赖通用证据规则 | 明确禁止把计算、仿真或插值写成实测 |
| 公式 | 仅有一般性的公式表达要求 | 检查 DOCX 原生 OMML 公式对象和 PDF 渲染可读性 |
| 曲线 | 没有专项内容覆盖检查 | 区分理论曲线、实测点和仿真曲线 |
| 验收 | 结构检查和视觉检查分开说明 | 增加内容覆盖、公式对象、曲线和视觉未验证状态 |
| 模电实验 | 通用要求 | 增加有源滤波器的参数、数据、曲线和设计性实验专项规则 |

## 文件变更

- 更新 SKILL.md，加入扫描版材料、默认计算授权和闭环验收规则。
- 更新 references/common-rules.md，加入扫描文档判定、可追溯计算和图表一致性规则。
- 更新 references/docx-pdf-qa.md，加入公式、曲线和内容覆盖专项检查。
- 新增 references/reportwriter.md，规定后台任务如何处理扫描 PDF、计算授权和页面反馈。
- 更新 模电实验/模电实验通用版提示词.md，增加有源滤波器报告专项要求。
- 新增 scripts/audit_report_content.py，检查章节、图片、OMML 公式和曲线覆盖。

## 验证与使用边界

在合并后的 Skill 目录运行以下命令（Python 3，图片测试依赖 Pillow）。

~~~sh
python scripts/test_audit_figures.py
python scripts/audit_report_content.py 报告.docx --evidence-text 指导书.txt --require-curves
~~~

内容脚本统计正文中的图片引用、表格和原生公式。每个 m:oMath 计一次。曲线检查查找相关图题和相邻图形，图例、数据来源和曲线正确性仍需人工或模型核对。扫描件告警提示回看原页。返回 0 表示未触发提示，1 表示需复核。

ReportWriter v1.2 使用 pypdf 提取文字，勾选导出后由宿主调用 Word 转换 PDF。扫描页阅读依赖运行环境提供渲染和看图工具。宿主未回传最终页面时，逐页验收仍需人工完成。使用原程序的在线 Skill 更新功能可能覆盖本仓库的改动。
