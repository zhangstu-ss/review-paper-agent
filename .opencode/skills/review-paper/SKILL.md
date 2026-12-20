---
name: 综述论文写作方法
description: 综述论文（叙述性/系统性/范围/文献计量等）的选题定位、研究设计、大纲模式、文献检索筛选、分节写作、引用规范与投稿自查。规划、撰写、评审综述论文时加载。
---

# 综述论文写作方法（review-paper）

本技能是 `review-writer` 主代理及其子代理的方法库。先读本文件了解流程与文件索引，再按需读取下列文件（路径相对于本技能目录）。

## 文件索引

| 文件 | 何时读取 |
| --- | --- |
| `references/review-types.md` | 立项、确定综述类型与报告规范时 |
| `references/outline-patterns.md` | 阶段 1 头脑风暴、阶段 3 大纲规划时 |
| `references/search-and-screening.md` | 阶段 2 研究设计、阶段 4 文献检索与筛选时 |
| `references/writing-guide.md` | 阶段 5 撰写、润色、评审时 |
| `references/citation-styles.md` | 撰写引用、整理参考文献、定稿时 |
| `references/quality-checklist.md` | 评审、自查、定稿时 |
| `templates/00_brief.md` | 阶段 0 立项访谈 |
| `templates/01_brainstorm.md` | 阶段 1 头脑风暴 |
| `templates/02_design.md` | 阶段 2 研究设计 |
| `templates/03_outline.md` | 阶段 3 大纲定稿 |
| `templates/evidence-matrix.md` | 阶段 4 证据矩阵 |
| `scripts/check_refs.py` | 校对引用时运行：检查 `[@key]` 与 `references.bib` / 证据矩阵的一致性；加 `--online` 可联网核验 BibTeX 的 DOI 元数据 |
| `scripts/lit_fetch.py` | 阶段 4 检索与核验：多源检索、DOI 逐字段核验、合法 OA 全文定位与下载、CNKI 公开题录低频查询、导出题录导入、可选 SerpAPI 查 Google Scholar（见 `references/search-and-screening.md` §1.6） |
| `scripts/test_lit_fetch.py` | `lit_fetch.py` 的离线单元测试（不联网） |

## 全流程速览

0. **立项访谈** → `00_brief.md`
1. **头脑风暴** → `01_brainstorm.md`（已有综述盘点、候选切入点、核心论点、RQ、故事线、期刊候选）
2. **研究设计** → `02_design.md`（综述类型、报告规范、检索式、纳排标准、筛选、提取、质量评估、综合方法）
3. **大纲规划** → `03_outline_options.md` → `03_outline.md`（候选结构对比 → 选定 → 论点-证据-字数-图表映射）
4. **文献检索与矩阵** → `04_literature/`（`search-log.md`、`evidence-matrix.md`、`references.bib`，OA 全文与来源审计存于 `fulltext/`）
5. **分节撰写** → `05_draft/S*.md`
6. **合稿与评审** → `manuscript.md`、`07_review/`
7. **定稿** → `08_submission-checklist.md`

## 贯穿全程的四条标准

1. **有论点**：能用一句话说出"本文认为……"，全文章节服务于它。
2. **有综合**：按问题、方法、观点或时间线重组文献，而不是按论文逐篇介绍。
3. **有批判**：指出方法局限、证据冲突、适用边界与原因。
4. **有增量**：相对已有综述，提供新框架、新分类、新空白识别或新议程。

## 引用约定

- 草稿统一用 Pandoc 风格 `[@key]`；`key` 必须已存在于 `04_literature/references.bib` 或 `evidence-matrix.md`。
- 定稿时按 `00_brief.md` 指定的格式（GB/T 7714、APA、IEEE、Vancouver 等）转换。
- 转换前在项目根目录运行引用一致性检查：

```bash
python .opencode/skills/review-paper/scripts/check_refs.py
```

脚本会报告：正文使用但库中缺失的 key（硬伤）、库中未被引用的条目、重复 key、残留的 `[待核实]`/`[待补文献]`/`[待展开]` 标记。用法见脚本头部注释。
