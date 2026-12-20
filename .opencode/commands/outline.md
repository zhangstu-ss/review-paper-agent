---
description: 阶段 3 大纲规划：生成候选大纲、比较并定稿
agent: review-writer
---

为当前综述规划大纲（阶段 3）。$ARGUMENTS

读取 `00_brief.md`、`01_brainstorm.md`、`02_design.md`，加载 `review-paper` 技能的 `references/outline-patterns.md` 与 `templates/03_outline.md`。调用 `outline-architect` 子代理生成候选大纲，让它把结果写入 `03_outline_options.md`。拿到结果后向我展示候选对比与推荐，用 `question` 工具让我选定；选定后把细化大纲写入 `03_outline.md`。
