# 文献检索、筛选、提取与综合

> 用途：阶段 2 研究设计与阶段 4 文献检索。对应产出 `02_design.md`、`04_literature/search-log.md`、`04_literature/evidence-matrix.md`、`04_literature/references.bib`。

## 1. 检索策略设计

### 1.1 概念分块

把研究问题拆成 2–4 个概念块（concept blocks），块内用 OR，块间用 AND：

```text
（概念 A 的同义词） AND （概念 B 的同义词） AND （概念 C 的同义词）
```

- 常用框架：PICO（Population, Intervention, Comparison, Outcome，医学/干预）；PCC（Population, Concept, Context，范围综述）；PEO（Population, Exposure, Outcome，定性/观察性）。
- 每个概念块列 5–15 个检索词：中文词、英文词、同义词、近义词、上下位词、缩写与全称、常见拼写变体（如 behaviour / behavior）、单复数与词形变化。
- 先做预检索（scoping search）：用 2–3 篇已知核心文献的题名/关键词反推检索词，再迭代补充。

### 1.2 布尔与字段技巧

| 技巧 | 写法示例 | 说明 |
| --- | --- | --- |
| 短语 | `"porous scaffold"` | 双引号精确匹配 |
| 截词 | `scaffold*`、`nano*` | 匹配词形变化，注意过度截断 |
| 邻近 | WoS `NEAR/5`、Scopus `W/5`、PubMed 无 | 两词相距 5 词以内 |
| 字段限定 | WoS `TS=`；Scopus `TITLE-ABS-KEY()`；PubMed `[tiab]` | 限定标题/摘要/关键词 |
| 排除 | `NOT (review OR survey)` | 慎用，易误杀 |
| 精确短语+同义词 | `("machine learning" OR "deep learning")` | 每块至少 1 个精确短语 |

### 1.3 数据库选择

| 领域 | 首选数据库 | 补充来源 |
| --- | --- | --- |
| 通用/跨学科 | Web of Science 核心合集、Scopus、Google Scholar、OpenAlex、Semantic Scholar、Dimensions | 图书馆目录、预印本平台 |
| 医学/生命/护理 | PubMed、Embase、Cochrane Library、CINAHL、PsycINFO | ClinicalTrials.gov、medRxiv、ProQuest |
| 工程/计算机 | IEEE Xplore、ACM Digital Library、Engineering Village（Compendex）、Scopus | arXiv、DBLP、技术报告、专利 |
| 化学/材料/物理 | Web of Science、Scopus、SciFinder、Reaxys | 预印本（ChemRxiv、arXiv）、数据手册 |
| 中文文献 | CNKI（知网）、万方、维普、中国生物医学文献数据库（CBM） | 学位论文库、会议论文、统计年鉴/政策文件 |
| 社科/管理 | Web of Science、Scopus、EBSCO、JSTOR、ProQuest | SSRN、NBER、政府/国际组织报告 |
| 灰色文献 | 灰色文献目录、OpenGrey、Google、机构网站、政府/行业报告 | 会议摘要、白皮书、预印本 |

规则：系统性/范围综述至少检索 2 个学科数据库 + 参考文献回溯；叙述性综述也应在 `02_design.md` 记录实际使用的来源与时间范围。

开放接口渠道：OpenAlex、Crossref、Europe PMC、arXiv 可通过 `lit_fetch.py` 检索与核验（免登录、可审计，见 §1.6）。中文商业库没有合规开放 API：CNKI 可用 `lit_fetch.py cnki` 低频按需查询知网空间公开题录（仅题录+约 128 字摘要预览，单次 ≤20 条，不翻页）；万方、维普及完整摘要/全文仍由作者人工检索，万方等的检索结果可导出 RIS/EndNote/BibTeX 后交给 `lit_fetch.py import` 解析并在日志中登记。

### 1.4 检索式示例（仅示格式，实际按主题替换）

```text
# Web of Science 核心合集（主题字段）
TS=(("solid oxide fuel cell*" OR SOFC*) AND (degradation OR durability OR "long-term stability") AND (model* OR simulat* OR "machine learning"))
AND DT=(Article OR Review)
时间范围：2015-01-01 至 2026-12-31；语种：English；数据库：SCI-EXPANDED

# Scopus
TITLE-ABS-KEY(("solid oxide fuel cell*" OR sofc*) AND (degrad* OR durabilit* OR "long-term stability") AND (model* OR simulat* OR "machine learning"))
AND PUBYEAR > 2014 AND (LIMIT-TO(DOCTYPE, "ar") OR LIMIT-TO(DOCTYPE, "re"))

# PubMed
("solid oxide fuel cells"[MeSH Terms] OR "solid oxide fuel cell*"[tiab]) AND (degradation[tiab] OR durability[tiab]) AND (model*[tiab] OR machine learning[tiab])
Filters: Review, Systematic Review, from 2015/1/1 to 2026/12/31

# 滚雪球（citation chasing）
对 3–5 篇种子文献：查其参考文献（后向）和引用它的文献（前向，Google Scholar / Semantic Scholar / OpenAlex cited_by）
```

### 1.5 检索日志（写入 `04_literature/search-log.md`，只追加不改写）

| 编号 | 日期 | 渠道/工具 | 数据库/平台 | 检索式（原样复制） | 字段/筛选器 | 时间范围 | 命中数 | 备注（失败来源/去重/筛选） |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q1 | 2026-12-18 | 人工（机构订阅） | Web of Science | TS=(...) | Article, Review；English | 2015–2026 | 0 | — |
| Q2 | 2026-12-20 | lit_fetch.py search | OpenAlex、Crossref | "brazing superalloy" | 默认字段 | 2020–2026 | 32 | Europe PMC 超时；已去重 |

使用 `lit_fetch.py search` 时，把输出顶层的 `query`、`sources_ok`、`errors`、`meta.<source>.total`、`count` 填入上表，并用 `-o 04_literature/search-runs/<编号>.json` 保存原始结果备查。使用 `cnki` 时记录 `query`、`field`、`total`、`returned`、`status`，并在备注注明是否 `--detail`、是否被拦截（`blocked`）以及“仅摘要预览”；使用 `scholar` 时记录 `count` 与 `via: serpapi`；使用 `import` 时记录导出文件名、`format`、`count` 与导出日期（导出题录仍需逐条核验 DOI/出版社页面后再进证据矩阵）。

### 1.6 开放接口工具 `lit_fetch.py`（默认渠道）

脚本位于 `.opencode/skills/review-paper/scripts/lit_fetch.py`，仅用 Python 标准库（3.9+），无需安装第三方包。

| 子命令 | 用途 | 示例（在项目根目录运行） |
| --- | --- | --- |
| `search` | 多源检索并去重（OpenAlex、Crossref、Europe PMC、arXiv） | `python .opencode/skills/review-paper/scripts/lit_fetch.py search "brazing superalloy" -n 20 --year-from 2020 -o 04_literature/search-runs/q2.json` |
| `verify` | 按 DOI 回查 Crossref + OpenAlex，逐字段比对题名/首位作者/年份/期刊 | `... verify 10.xxxx/yyy --expected-title "…" --expected-first-author Zhang --expected-year 2024 --expected-journal "…"` |
| `verify --bib` | 以 BibTeX 字段为期望值，批量核验文库中所有带 DOI 的条目 | `... verify --bib 04_literature/references.bib -o 04_literature/bib-audit.json` |
| `oa` | 查询合法 OA 位置与许可（Unpaywall + OpenAlex + PMC） | `... oa 10.xxxx/yyy` |
| `download` | **仅**下载 OA 来源给出的 PDF，校验 `%PDF-` 文件头并写入 `.source.json` | `... download 10.xxxx/yyy -o 04_literature/fulltext --name zhang2024brazing` |
| `cnki` | 低频查询 CNKI 知网空间公开题录（标题/作者/期刊/年份/期/关键词/摘要预览）；`--detail` 补作者单位与关键词 | `... cnki "高温合金钎料" --field title -n 10 -o 04_literature/search-runs/cnki-1.json`；`... cnki "航空材料学报" --field journal --year-from 2024 -n 5 --detail` |
| `scholar` | 经 SerpAPI 查询 Google Scholar（需 `SERPAPI_KEY`；无 key 返回 `unavailable`） | `... scholar "brazing superalloy" -n 10 --year-from 2020` |
| `import` | 解析人工导出的 RIS / EndNote / NoteExpress / BibTeX 题录（CNKI、万方、Google Scholar、NoteExpress 等），自动识别编码并合并去重 | `... import cnki.txt wanfang.ris -o 04_literature/search-runs/import.json` |
| `sources` | 显示当前配置并探测各来源连通性（含可选中文渠道状态） | `... sources` |

**中文学术渠道的边界与用法**（2026-12-20 实测，务必如实告知用户）：

| 渠道 | 能拿到什么 | 限制与正确做法 |
| --- | --- | --- |
| CNKI（`cnki` 子命令） | 题名、作者、期刊、日期/年/期、关键词、约 128 字摘要预览、CNKI 文献号、类型；加 `--detail` 可补作者单位（`affiliations`）与关键词 | 知网空间 `search.cnki.com.cn` 公开题录页，无开放 API；连续请求 4–5 次即超时或 403，手机知网详情页短时多次请求跳安全验证。脚本单次 CLI 只发 1 次检索请求、最多 20 条、不翻页；`--detail` 默认最多 3 条、间隔 ≥10 秒，遇 403/验证页立即停止（`detail_status: blocked`，后续条目 `skipped_blocked`）。**不得**重跑轰炸、不得用无头浏览器/打码/换 IP 绕过；完整摘要与全文走机构订阅人工获取。摘要预览必标 `abstract_truncated`，只能用于初筛，不能当完整摘要提取数据；未取得作者单位就留空并标 `[待核实]` |
| 万方 / 维普（`import` 子命令） | 人工检索后导出文件中的题名、作者、单位（`%+`/`{Author Address}`/`AD`）、期刊、年卷期页、摘要、关键词、DOI、URL | 万方为 SPA + `anti-climb` 人机验证，维普同样无合规公开 API；**不自动抓取**。请作者在浏览器检索后导出 RIS / EndNote / NoteExpress / BibTeX（CNKI 也可用其“导出与分析”），保存为 `.ris`/`.enw`/`.txt`/`.bib` 后运行 `import`；脚本识别 RIS、EndNote `%0/%A/%T/%X` 标签、NoteExpress `{Reference Type}: ...` 大括号标签与 BibTeX，支持 UTF-8/GB18030/UTF-16，按“题名+年份”合并，空字段互补 |
| Google Scholar（`scholar` 子命令 / `import`） | SerpAPI 返回题名、作者、来源（刊名/年份）、摘要片段（snippet）、被引数、链接 | Google Scholar 无官方 API，直接请求会跳 `/sorry` 验证码且违反其服务条款；**不直接抓取**。仅在自备 `SERPAPI_KEY` 时用 `scholar`（结果为片段，非完整摘要，通常无作者单位与 DOI）；否则人工导出 BibTeX 后 `import`，或改用 `search`（OpenAlex/Crossref） |

`cnki` 的 `--field` 可取 `theme`（主题，默认）、`title`（篇名）、`keyword`（关键词）、`author`（作者）、`journal`（刊名/来源）、`abstract`（摘要）、`affiliation`（单位）、`all`（全文）；`--year-from/--year-to` 限定出版时间。`cnki` 退出码：0 = 成功（含空结果/部分详情被拦截，看 `status`: `ok`/`partial`），2 = 被限流/验证拦截或请求失败（看 `status`: `blocked`/`unavailable` 与 `error`）。`scholar` 退出码：0 = 成功，2 = 未配置 key 或请求失败。`import` 退出码：0 = 至少解析出 1 条，2 = 无记录或文件不可读。

**核验状态**（`verify` 输出的 `status`）：

| 状态 | 含义 | 处理 |
| --- | --- | --- |
| `verified` | 提供的期望字段全部匹配（可用来源中至少一个通过，且无来源报不符） | 证据矩阵标 `已核实(...)` |
| `mismatch` | 题名、首位作者或年份不符 | 标 `存疑(字段不符)`，回出版社页面人工确认后再决定是否引用 |
| `manual_needed` | 硬性字段通过，但期刊名缺失/不一致（缩写或版本差异），或来源仅见预印本 | 人工确认正式出版信息后再标 `已核实` |
| `not_found` | DOI 在来源中不存在（HTTP 404） | 按无效 DOI 处理，不得引用 |
| `unavailable` | 来源限流/超时（单源失败时其余来源仍给出结论） | 备注中记录失败来源，稍后重试或换渠道 |

**环境变量与限额**（均可选，但强烈建议至少配置 `LIT_MAILTO`）：

| 变量 | 作用 | 说明 |
| --- | --- | --- |
| `LIT_MAILTO` | 联系邮箱（Crossref polite pool / OpenAlex / Unpaywall / NCBI 共用） | Crossref 不带邮箱易被 429；Unpaywall 必须是真实邮箱 |
| `UNPAYWALL_EMAIL` | Unpaywall 专用邮箱 | 未设则回退 `LIT_MAILTO` |
| `OPENALEX_API_KEY` | OpenAlex 免费 key | 无 key 共享 `$0.10/天/IP` 预算（每次查询约 `$0.001`）；免费 key 为 `$1/天`，见 https://openalex.org/settings/api |
| `NCBI_API_KEY` / `NCBI_EMAIL` | PMC ID Converter 等 NCBI 接口 | 可选 |
| `SERPAPI_KEY`（或 `SERPAPI_API_KEY`） | SerpAPI key，仅 `scholar` 子命令使用 | 可选；未设时 `scholar` 返回 `unavailable`，改用 `search`、人工检索后 `import` 或 websearch |

- 限速已内置：Crossref ≤1 req/s、OpenAlex 0.25s 间隔、Europe PMC 0.5s、arXiv 3s、Unpaywall 0.25s、PMC 0.4s、CNKI 检索 8s / 详情 10s（且单次 CLI 只发一次检索请求）。429/503 自动退避重试 2 次；单源失败不影响其他来源，`errors` 字段如实返回。
- 中文渠道仅在需要时按需调用（例如确认中文库是否已有同类综述、补检《航空材料学报》近年论文）：每次只跑一条检索式，间隔至少十几秒到数分钟；返回 `blocked`/超时立即停手，改用 `import` 人工导出或稍后重试，绝不并发、翻页或反复重试。
- `--cache-dir 04_literature/.cache` 可缓存 24 小时内的 JSON 响应，避免重复核验反复请求（缓存目录不提交）。
- `verify --bib` 与 `check_refs.py --online` 会对每条 DOI 请求 Crossref + OpenAlex，耗时约每条约 1–2 秒；批量核验建议配置 `LIT_MAILTO` 并耐心等待。
- **可选 MCP（默认禁用）**：`.opencode/opencode.json` 预置 `academic-search`（`nature-academic-search`，MIT）与 `paper-search`（`paper-search-mcp`，MIT），均带 `"disabled": true`。需要时把对应条目的 `disabled` 改为 `false`（本机需安装 `uv`，见 README），再用 `opencode mcp list` 确认连接。`paper-search` 只用于 OA 来源，**禁止**使用 Sci-Hub 回退或 `--use-scihub`；不配置任何第三方 LLM 中转。

## 2. 纳入与排除标准

- 写成"主题/人群、研究或文献类型、时间范围、语种、其他（如必须有实证数据/原始方法）"五类，可判定、可复现。
- 每条排除都要能给出理由类别（主题不符、类型不符、重复、无法获取全文、非目标语种、质量不达标）。
- 范围综述通常只按 PCC 做相关性筛选，不做质量排除；系统性综述可设质量底线。
- 预先写进 `02_design.md`；筛选过程中的修改需记录修改理由与日期。

## 3. 筛选流程与 PRISMA 计数

```text
识别 Identification：数据库检索 n = ___；其他来源（滚雪球/登记库/网站）n = ___
                          ↓ 去重 n = ___
初筛 Screening：标题/摘要筛选 n = ___；排除 n = ___（理由：……）
                          ↓
全文 Eligibility：全文评估 n = ___；排除 n = ___（主题不符 __；类型不符 __；无全文 __；质量不达标 __）
                          ↓
纳入 Included：最终纳入 n = ___（进入定量综合 __；进入定性综合 __）
```

- 系统性/范围综述用 PRISMA 流程图（图 1）呈现以上数字；题目/摘要与全文筛选建议双人独立 + 分歧仲裁（或至少 20% 双筛并报告一致性）。
- 叙述性综述也建议记录来源、时间范围与选文策略，写入 `02_design.md`，并在正文引言末简要说明。

## 4. 数据提取（证据矩阵）

每篇纳入文献提取以下字段（对应 `templates/evidence-matrix.md`）：

| 字段 | 说明 |
| --- | --- |
| ID / citation key | 唯一标识；key 只用小写字母、数字、下划线，见 AGENTS.md 规则 |
| 作者(年) | 第一作者等/年份；中文写"张三等" |
| 题名 | 原文题名 |
| 期刊/会议/类型 | 刊名或会议名；类型：期刊论文/会议论文/综述/学位论文/报告/预印本 |
| DOI/URL | 可解析链接；缺 DOI 时写稳定 URL |
| 元数据核实 | 已核实(Crossref) / 已核实(页面) / 部分 / 未核实 |
| 研究问题/目标 | 一句话 |
| 方法/数据/样本 | 设计、样本量、数据来源、关键参数 |
| 关键发现与数据 | 只写原文报告的结果与数字；注明页码/图表号 |
| 局限 | 作者自述或评审者识别（标明来源） |
| 对应章节/RQ | 如 S3.2 / RQ2 |
| 主题标签 | 3–5 个主题词，用于聚类与综合 |
| 备注 | 证据等级、与其他文献矛盾、待核实点、是否需原文全文 |

## 5. 质量评估与偏倚风险工具

| 纳入研究类型 | 常用工具 |
| --- | --- |
| 系统综述/Meta 分析（作为被评对象） | AMSTAR 2 |
| 随机对照试验 | Cochrane RoB 2 |
| 非随机干预研究 | ROBINS-I |
| 观察性研究（队列/病例对照/横断面） | Newcastle-Ottawa Scale（NOS）、JBI 清单 |
| 定性研究 | CASP 清单 |
| 混合方法研究 | MMAT |
| 工程/计算机实证研究（无统一工具） | 自定义清单：数据集公开性、基线公平性、指标完整性、消融/敏感性、代码可复现性、统计检验 |
| 范围综述 | 通常不评价（若需，可用简化清单并说明） |

- 评分/评级结果并入证据矩阵的"备注"列，或在 `02_design.md` 增加汇总表。
- 报告：工具名称、评价人数、分歧解决方式；不要把质量评分简单加总成"总分"误导读者。

## 6. 综合与分析方法

| 方法 | 做法 | 适用 |
| --- | --- | --- |
| 叙述综合 Narrative synthesis | 用文字归纳主题、比较、解释矛盾 | 各类综述的基础 |
| 主题综合 Thematic synthesis | 逐篇编码 → 生成描述性主题 → 生成分析性主题 | 定性证据、范围综述 |
| 框架综合 Framework synthesis | 先设初步框架，再按证据修订 | 整合性/管理类综述 |
| Meta 分析 | 统一效应量（SMD、OR、RR、相关系数等），随机/固定效应模型，报告异质性 I²、预测区间、漏斗图/Egger、敏感性分析、GRADE 证据确定性 | 系统性综述且研究间可比 |
| 文献计量 | 共词/共被引/文献耦合/突现词/引文突现；工具 CiteSpace、VOSviewer、Bibliometrix | 文献计量综述、领域全景 |

## 7. 元数据核实与记录规范

- 验证 DOI：优先用 `lit_fetch.py verify`（Crossref + OpenAlex 双源逐字段核验，见 §1.6）；手工核对可用 `https://api.crossref.org/works/<DOI>`、`https://api.openalex.org/works/https://doi.org/<DOI>`（备选 Europe PMC、PubMed E-utilities、arXiv API）。
- 核实顺序：DOI → Crossref/OpenAlex 元数据 → 出版社页面（摘要/卷期页）→ 必要时检索题名确认。
- 只有题名+作者+年份匹配且至少一个唯一标识（DOI/PMID/arXiv ID/稳定 URL）一致，才标"已核实"；仅凭数据库搜索摘要标"部分"；凭记忆补全的字段一律不写。
- 批量核验：`lit_fetch.py verify --bib 04_literature/references.bib` 或 `check_refs.py --online`。`mismatch` / `not_found` 必须修正或剔除；`manual_needed` 须回出版社页面确认；`unavailable` 记录失败来源后重试。
- 被引用的关键数据/结论必须回到原文（PDF 或全文页面）确认；只读摘要时要标注 `[未见全文]`，并在证据矩阵备注中写明待人工获取。
- 文献库与证据矩阵中的 citation key 必须一致；重复条目合并时保留最完整的记录并在备注注明合并来源。

## 8. 检索资源与常见问题

- 全文获取顺序（合法渠道优先）：① `lit_fetch.py oa <DOI>` 查询 OA 位置 → `download` 下载 OA PDF（保存到 `04_literature/fulltext/`，附 `.source.json` 来源审计）；② PMC / Europe PMC / arXiv / 作者主页 / 机构知识库；③ 仍无全文时走机构图书馆人工获取（付费墙文章由作者下载，agent 不代登）。
- 合规红线：不使用 Sci-Hub 及镜像，不绕过付费墙/验证码/登录；不批量抓取或翻页爬取 CNKI / 万方 / 维普 / Google Scholar，不使用浏览器自动化/无头浏览器/打码/代理池规避人机验证。CNKI 仅用 `lit_fetch.py cnki` 低频按需查公开题录；万方、维普与未配置 `SERPAPI_KEY` 的 Google Scholar 只做人工检索 + `lit_fetch.py import` 解析导出题录，并在日志中如实登记渠道与限制。
- 无法获得全文时标注 `[仅摘要]` / `[未见全文]`，并列入待人工获取清单，不要编造细节或推测结论。
- 数据库不可用（429/超时/无 key）：改用 `lit_fetch.py` 其他来源或 websearch 降级，并在检索日志的 `errors`/备注中如实记录工具限制，不得用记忆补全。
- 检索结果过少：减少 AND 概念块、增加同义词、放宽时间、启用滚雪球；结果过多：加限定字段（标题）、限定文献类型、缩小时间窗、加核心概念块。
- 检索过时：每轮写作前对关键检索式重跑或限近 1–2 年增量检索，并在日志中记录更新。
