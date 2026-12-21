# Nuist_repot_writer_optimized

这是对 [KuruPeko/Nuist_repot_writer](https://github.com/KuruPeko/Nuist_repot_writer) 及其内置 `nuist-stem-lab-report` Skill 的优化版本。

优化内容包括扫描版 PDF 逐页读取、可追溯理论计算、OMML 公式、理论幅频曲线、实验报告内容覆盖检查和 DOCX/PDF 验收规则。

## 使用方法

本仓库提供适用于 [ReportWriter v1.2](https://github.com/KuruPeko/Nuist_repot_writer/tree/d9fca96312190484d015576571a4c0608b295e93) 的增量文件。先下载原项目，备份其内置报告 Skill，再将这里的 `skill/` 合并到原项目的同名目录，保留原有课程模板、示例和检查工具。若已自定义路径，请在设置中将 `skill_root` 指向合并后的 `nuist-stem-lab-report` 目录。启动新任务即可使用。

[查看原版对比与验收方法](docs/skill-reportwriter-optimization.md) · [原版 Skill](https://github.com/Yutai233/NUIST-stem-lab-report-skill)

本仓库以 Skill 优化为主，未修改原 ReportWriter 宿主程序。
