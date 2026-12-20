# 综述论文写作工作区

本目录用于撰写综述论文（review article）。所有 agent 共享以下文件协议与学术诚信规则；具体阶段流程见 `review-writer` 代理与 `review-paper` 技能。

## 目录与文件约定

| 路径 | 内容 | 维护者 |
| --- | --- | --- |
| `00_brief.md` | 论文简报：主题、综述类型、目标期刊、语种、篇幅、引用格式、已有材料 | review-writer |
| `01_brainstorm.md` | 头脑风暴：切入点、核心论点、研究问题、候选故事线、期刊候选 | review-writer |
| `02_design.md` | 研究设计：综述方法学、检索策略、纳排标准、筛选流程、质量评估、综合方法 | review-writer |
| `03_outline_options.md` | 候选大纲及横向对比 | outline-architect |
| `03_outline.md` | **选定大纲（唯一权威版本）**：章节编号、核心论点、证据需求、字数预算、图表规划 | review-writer |
| `04_literature/search-log.md` | 检索日志：数据库、检索式、日期、命中数 | lit-scout |
| `04_literature/evidence-matrix.md` | 文献证据矩阵（正文引用的唯一依据） | lit-scout |
| `04_literature/references.bib` | BibTeX 参考文献库（仅收录已核实条目） | lit-scout / review-writer |
| `04_literature/fulltext/` | OA 全文 PDF 与来源审计记录（`<key>.pdf` + `<key>.source.json`，仅本地保存） | lit-scout |
| `04_literature/search-runs/` | 原始检索结果 JSON（可选，供复查） | lit-scout |
| `05_draft/` | 分节草稿，文件名与大纲章节编号对应，如 `S3.2_xxx.md` | review-writer |
| `06_figures/` | 图表规划、图注、绘图脚本与草稿 | review-writer |
| `07_review/review-round-N.md` | 审稿意见（peer-reviewer 返回后由 review-writer 保存） | review-writer |
| `07_review/response-round-N.md` | 逐条回复与修改记录 | review-writer |
| `manuscript.md` | 合稿后的全文（按大纲顺序合并 `05_draft/`） | review-writer |
| `08_submission-checklist.md` | 投稿前自查清单与结果 | review-writer |

- `03_outline.md` 是全文结构、章节编号（S1、S2、S2.1…）的唯一事实来源。任何章节增删改，先改大纲，再改草稿。
- 需要某个产物时再创建对应文件或目录，不预建空文件。
- 不要删除、覆盖用户手写的文件或大段原文而不先征得确认。
- 每完成一个阶段，在对应文件顶部更新 `状态:` 与 `更新:` 日期。

## 引用与证据规则（强制）

- 正文引用写作 `[@citation-key]`，例如 `[@zhang2024porous]`；多条并列写作 `[@a2020; @b2021]`。
- citation key 规则：第一作者姓（小写）+ 年份 + 关键词，冲突时加字母后缀（`li2023a`、`li2023b`）。
- 每个 citation key 必须能在 `04_literature/evidence-matrix.md` 或 `04_literature/references.bib` 中找到。
- 没有来源支撑的论断标记 `[待补文献]`；不确定的信息标记 `[待核实]`；未写完处标记 `[待展开]`。
- **严禁编造**文献、作者、年份、期刊、DOI、数据或引文原句。元数据以 DOI / Crossref / 出版社页面为准。
- 区分"文献所述"与"作者推论"；推论用"这表明/提示/可能"等措辞显式标出。
- 引用数据、样本量、性能指标时必须与证据矩阵一致，并在首次出现处给出出处。
- 文献检索、元数据核验与全文获取优先使用 `review-paper` 技能自带的 `lit_fetch.py`（用法见 `references/search-and-screening.md` §1.6）。全文只从开放获取（OA）链接或作者所在机构订阅（人工）获取，**不得**使用 Sci-Hub、绕过付费墙/登录/验证码或批量抓取。中文文献：`lit_fetch.py cnki` 可低频按需查询知网空间公开题录（仅标题/作者/期刊/关键词/摘要片段，单次 ≤20 条，遇 403/验证码立即停止，不翻页、不下载全文）；万方与未配置 key 的 Google Scholar 不自动抓取，人工检索后导出 RIS/EndNote/NoteExpress/BibTeX 再用 `lit_fetch.py import` 解析；Google Scholar 仅在自备 `SERPAPI_KEY` 时经 SerpAPI 查询。工具失败或未找到合法 OA 时如实记录，不得用记忆补全。

## 写作语言

- 与用户沟通使用用户语言（默认中文）。
- 论文正文语言以 `00_brief.md` 中的"论文语种"为准；草稿默认使用论文语种。
