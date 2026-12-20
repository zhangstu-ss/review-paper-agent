---
description: 阶段 6 审稿式评审：调用 peer-reviewer 对全文或指定章节提意见
agent: review-writer
---

对以下范围做审稿式评审：$ARGUMENTS（为空则默认评 `manuscript.md`；给出章节编号则评对应 `05_draft/` 草稿）

读取相关文件后调用 `peer-reviewer` 子代理。在任务说明中提供：目标期刊/文章类型、评审轮次、被评审文件路径、需要重点检查的方面。拿到评审报告后，完整保存到 `07_review/review-round-N.md`（N 取下一个可用轮次），并向我整理：总体结论、必须修改项 Top 列表、建议的修改顺序。之后用 `question` 工具询问我是否开始逐条修改。
