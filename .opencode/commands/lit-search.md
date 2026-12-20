---
description: 阶段 4 文献检索与证据矩阵（调用 lit-scout）
agent: review-writer
---

执行文献检索与证据整理（阶段 4）：$ARGUMENTS

读取 `00_brief.md`、`02_design.md`、`03_outline.md`，然后调用 `lit-scout` 子代理。在任务说明中写明：要读的文件、本轮检索重点（如"先补 S2/S3 的方法类文献"）、目标数量与输出路径（`04_literature/search-log.md`、`04_literature/evidence-matrix.md`、`04_literature/references.bib`）。子代理返回后，检查证据矩阵是否覆盖各章节与 RQ，更新 `03_outline.md` 中的证据需求状态，并向我汇报覆盖度、空白和下一步建议。
