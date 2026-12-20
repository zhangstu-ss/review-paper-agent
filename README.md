# 综述论文写作 Agent（OpenCode）

一套面向**综述论文（Review Article）**的 OpenCode 智能体系统：**1 个主代理 + 3 个子代理 + 9 个阶段命令 + 1 个方法学技能**。它把综述写作拆成可回退的阶段，用文件保存决定与证据，帮助作者从选题一直走到投稿定稿。

> 本仓库只包含 agent 本体，不包含任何论文稿件、文献全文或期刊模板。使用前请自行核对目标期刊的最新投稿要求。

## 特性

- **阶段化流程**：立项访谈 → 头脑风暴 → 研究设计 → 大纲 → 文献检索 → 分节撰写 → 合稿评审 → 定稿自查。
- **论点驱动**：先定核心论点与研究问题，再规划章节；拒绝“谁做了什么”的流水账。
- **证据可溯**：正文只引用证据矩阵/参考文献库中已核实的文献；提供 `check_refs.py` 检查未定义引用、重复 key、未引用条目与残留占位标记。
- **文献渠道可审计**：内置零依赖 `lit_fetch.py`，支持 OpenAlex/Crossref/Europe PMC/arXiv 多源检索、DOI 逐字段核验（Crossref + OpenAlex 双源）与合法 OA 全文定位/下载；另预置两个 MIT 协议的文献 MCP（默认禁用，按需启用）。
- **文件即记忆**：所有决定、大纲、证据和草稿都落盘，跨会话可恢复；`03_outline.md` 是全文结构与章节编号的唯一事实来源。
- **专才子代理**：大纲架构、文献侦察、同行评审各自在独立上下文中运行，避免主会话过长与角色混淆。
- **中英文期刊适配**：支持 GB/T 7714、APA、IEEE、Vancouver 等引用格式，具体以 `00_brief.md` 中的目标期刊要求为准。

## 环境要求

- [OpenCode](https://opencode.ai)（支持 agents / commands / skills）
- Python 3.9+（`check_refs.py`、`lit_fetch.py` 与单元测试仅用标准库，无第三方依赖）
- 可选：[uv](https://docs.astral.sh/uv/)（仅在启用可选文献 MCP 时需要）

## 安装

### 方式一：项目级（推荐）

把本仓库放到你的论文项目根目录：

```bash
git clone https://github.com/zhangstu-ss/review-paper-agent.git my-review
cd my-review
```

或者只把 `.opencode/` 与 `AGENTS.md` 复制到已有项目根目录。OpenCode 会自动加载：

- `.opencode/agents/`：主代理与子代理
- `.opencode/commands/`：斜杠命令
- `.opencode/skills/`：方法学技能

### 方式二：全局安装

把 `.opencode/agents/`、`.opencode/commands/`、`.opencode/skills/review-paper/` 复制到全局配置目录：

- Linux/macOS：`~/.config/opencode/`
- Windows：`%USERPROFILE%\.config\opencode\`

## 快速开始

在 OpenCode 中打开项目目录，输入：

```text
/paper 你的综述主题
```

或直接对代理说：“我想写一篇关于……的综述”。

代理会按阶段推进，每个阶段先产出文件、经你确认后再进入下一阶段。

## 命令一览

| 命令 | 作用 | 阶段 |
| --- | --- | --- |
| `/paper [主题]` | 启动或继续项目（立项访谈 → 头脑风暴） | 0–1 |
| `/brainstorm [方向]` | 选题头脑风暴 | 1 |
| `/design` | 综述研究设计 | 2 |
| `/outline` | 候选大纲生成、比较与定稿 | 3 |
| `/lit-search [重点]` | 文献检索与证据矩阵 | 4 |
| `/write [章节]` | 分节起草或修订 | 5 |
| `/review [范围]` | 审稿式评审 | 6 |
| `/polish [范围]` | 学术润色与一致性校对 | 7 |
| `/status` | 进度盘点与下一步建议 | 任意 |

## Agent 与技能

| 名称 | 类型 | 职责 | 权限 |
| --- | --- | --- | --- |
| `review-writer` | 主代理（primary） | 全流程负责人，阶段门控，整合子代理结果 | 可读写、检索，可调用下列 3 个子代理 |
| `outline-architect` | 子代理 | 生成并比较 2–3 个候选大纲 | 只读写文件，禁联网/shell |
| `lit-scout` | 子代理 | 检索、筛选、证据矩阵、元数据核实 | 可联网检索与读写，禁再派子代理 |
| `peer-reviewer` | 子代理 | 目标期刊审稿人视角的只读评审 | 只读 + 可联网抽查，禁改稿/禁 shell |

技能 `review-paper` 包含：

- `references/`：综述类型与报告规范、选题与大纲模式、检索筛选与综合方法、分节写作指南、引用格式、质量自查清单
- `templates/`：`00_brief`、`01_brainstorm`、`02_design`、`03_outline`、`evidence-matrix`
- `scripts/check_refs.py`：引用一致性检查
- `scripts/lit_fetch.py`：文献检索、DOI 元数据核验、合法 OA 全文定位与下载
- `scripts/test_lit_fetch.py`：`lit_fetch.py` 的离线单元测试

## 文件协议

| 路径 | 内容 | 维护者 |
| --- | --- | --- |
| `00_brief.md` | 论文简报：主题、综述类型、目标期刊、语种、篇幅、引用格式、已有材料 | review-writer |
| `01_brainstorm.md` | 头脑风暴：切入点、核心论点、研究问题、候选故事线、期刊候选 | review-writer |
| `02_design.md` | 研究设计：综述方法学、检索策略、纳排标准、筛选流程、质量评估、综合方法 | review-writer |
| `03_outline_options.md` | 候选大纲及横向对比 | outline-architect |
| `03_outline.md` | 选定大纲（唯一权威版本） | review-writer |
| `04_literature/search-log.md` | 检索日志 | lit-scout |
| `04_literature/evidence-matrix.md` | 文献证据矩阵（正文引用的唯一依据） | lit-scout |
| `04_literature/references.bib` | BibTeX 参考文献库（仅收录已核实条目） | lit-scout / review-writer |
| `05_draft/` | 分节草稿 | review-writer |
| `06_figures/` | 图表规划、图注、绘图脚本与草稿 | review-writer |
| `07_review/review-round-N.md` | 审稿意见 | review-writer |
| `07_review/response-round-N.md` | 逐条回复与修改记录 | review-writer |
| `manuscript.md` | 合稿后的全文 | review-writer |
| `08_submission-checklist.md` | 投稿前自查清单与结果 | review-writer |

## 引用与证据规则

- 草稿统一用 Pandoc 风格 `[@key]`，例如 `[@zhang2024porous]`；多条并列写作 `[@a2020; @b2021]`。
- 每个 `key` 必须能在 `04_literature/evidence-matrix.md` 或 `04_literature/references.bib` 中找到。
- citation key 规则：第一作者姓（小写）+ 年份 + 关键词；冲突时加字母后缀（`li2023a`、`li2023b`）。
- 没有来源支撑的论断标 `[待补文献]`；不确定的信息标 `[待核实]`；未写完处标 `[待展开]`。
- **严禁编造**文献、作者、年份、期刊、DOI、数据或引文原句。元数据以 DOI / Crossref / 出版社页面为准。
- 区分“文献所述”与“作者推论”；推论用“这表明/提示/可能”等措辞显式标出。

## 引用检查

在项目根目录运行：

```bash
python .opencode/skills/review-paper/scripts/check_refs.py
```

脚本会报告：

- 正文使用但库中缺失的 key（硬伤）
- 库中未被引用的条目
- 重复 key
- 残留的 `[待核实]` / `[待补文献]` / `[待展开]` 标记
- 各草稿的近似字数

退出码为 1 表示存在未定义引用。

批量核验参考文献 DOI 的元数据（需要联网，逐条回查 Crossref + OpenAlex，约每条约 1–2 秒）：

```bash
python .opencode/skills/review-paper/scripts/check_refs.py --online
```

`--online` 会以 `references.bib` 自身字段（题名、首位作者、年份、期刊）作为期望值逐条核验，报告 `verified` / `mismatch` / `manual_needed` / `not_found` / `unavailable`；存在需人工复核的条目时退出码为 1。

## 文献检索与全文获取

### 默认渠道：`lit_fetch.py`（零第三方依赖）

`scripts/lit_fetch.py` 只使用 Python 标准库，开箱即用，不访问 Sci-Hub、不绕过付费墙。

```bash
# 1. 多源检索（OpenAlex / Crossref / Europe PMC / arXiv），按 DOI 去重
python .opencode/skills/review-paper/scripts/lit_fetch.py search "brazing superalloy" -n 20 --year-from 2020 -o 04_literature/search-runs/q1.json

# 2. 按 DOI 逐字段核验（题名 / 首位作者 / 年份 / 期刊）
python .opencode/skills/review-paper/scripts/lit_fetch.py verify 10.xxxx/yyyy \
  --expected-title "Paper title" --expected-first-author Zhang --expected-year 2024 --expected-journal "Journal name"

# 3. 以 BibTeX 字段为期望值批量核验
python .opencode/skills/review-paper/scripts/lit_fetch.py verify --bib 04_literature/references.bib

# 4. 查询合法 OA 位置与许可（Unpaywall + OpenAlex + PMC）
python .opencode/skills/review-paper/scripts/lit_fetch.py oa 10.xxxx/yyyy

# 5. 仅下载 OA 来源给出的 PDF（校验 %PDF- 文件头，并在同目录写入 <name>.source.json）
python .opencode/skills/review-paper/scripts/lit_fetch.py download 10.xxxx/yyyy -o 04_literature/fulltext --name zhang2024brazing

# 6. 查看配置并探测各来源连通性
python .opencode/skills/review-paper/scripts/lit_fetch.py sources
```

`verify` 输出状态：

| 状态 | 含义 | 建议处理 |
| --- | --- | --- |
| `verified` | 提供的期望字段全部匹配 | 证据矩阵标 `已核实(...)` |
| `mismatch` | 题名、首位作者或年份不符 | 回出版社页面人工确认，不得直接引用 |
| `manual_needed` | 硬性字段通过但期刊名缺失/不一致（缩写或预印本），或仅见预印本记录 | 人工确认正式出版信息 |
| `not_found` | DOI 不存在（HTTP 404） | 按无效 DOI 处理 |
| `unavailable` | 来源限流/超时（其余来源仍给出结论） | 记录失败来源，稍后重试 |

建议配置的环境变量（均可选，但至少建议设置 `LIT_MAILTO`）：

| 变量 | 作用 | 说明 |
| --- | --- | --- |
| `LIT_MAILTO` | 联系邮箱（Crossref polite pool / OpenAlex / Unpaywall / NCBI 共用） | Crossref 不带邮箱易返回 429；Unpaywall 必须是真实邮箱 |
| `UNPAYWALL_EMAIL` | Unpaywall 专用邮箱 | 未设则回退 `LIT_MAILTO` |
| `OPENALEX_API_KEY` | OpenAlex 免费 key | 无 key 共享 `$0.10/天/IP` 预算（每次查询约 `$0.001`）；免费 key 为 `$1/天`，见 <https://openalex.org/settings/api> |
| `NCBI_API_KEY` / `NCBI_EMAIL` | PMC ID Converter 等 NCBI 接口 | 可选 |

Windows PowerShell 设置示例：

```powershell
[Environment]::SetEnvironmentVariable("LIT_MAILTO", "you@example.edu", "User")
[Environment]::SetEnvironmentVariable("OPENALEX_API_KEY", "your-openalex-key", "User")
```

内置限速：Crossref ≤1 req/s、OpenAlex 0.25 s 间隔、Europe PMC 0.5 s、arXiv 3 s、Unpaywall 0.25 s、PMC 0.4 s；429/503 自动退避重试 2 次。`--cache-dir 04_literature/.cache` 可缓存 24 小时内的 JSON 响应。

离线测试（不联网）：

```bash
python .opencode/skills/review-paper/scripts/test_lit_fetch.py
```

### 可选 MCP（默认禁用）

`.opencode/opencode.json` 预置了两个 MIT 协议的文献 MCP，默认 `"disabled": true`（不连接、不占上下文）：

| 名称 | 上游项目 | 主要能力 | 启用后的工具前缀 |
| --- | --- | --- | --- |
| `academic-search` | [wp-a/nature-academic-search](https://github.com/wp-a/nature-academic-search) | 跨库检索、字段级引用核验、BibTeX/RIS 导出、引文滚雪球（4 个工具，中文文档） | `academic-search_*` |
| `paper-search` | [openags/paper-search-mcp](https://github.com/openags/paper-search-mcp) | 20+ 来源检索、OA 全文回退下载、PDF 文本抽取 | `paper-search_*` |

启用步骤：

1. 安装 [uv](https://docs.astral.sh/uv/)（提供 `uvx`）。
2. 把 `.opencode/opencode.json` 中对应条目的 `"disabled": true` 改为 `"disabled": false`。
3. 在项目目录运行 `opencode mcp list` 确认连接状态（首次 `uvx` 启动可能较慢，OpenCode 最多等待约 2 秒，工具会在就绪后的下一轮可用；旧版协议 server 可加 `"protocol": "legacy"`）。

注意事项：

- `academic-search` 的可选第三方 LLM 中转**不要配置**，避免摘要/全文外发；`PUBMED_EMAIL` 已在配置中引用 `{env:LIT_MAILTO}`。
- `paper-search` 的 OA 解析用 `PAPER_SEARCH_MCP_UNPAYWALL_EMAIL`（引用 `{env:LIT_MAILTO}`）；**禁止**开启 Sci-Hub 回退（不要传 `use_scihub` / `--use-scihub`）。
- MCP 工具会占用模型上下文，建议只启用当前需要的一个，并在 `lit-scout` 中优先使用 `lit_fetch.py`。

### 合规边界

- **只获取合法全文**：出版商/仓储的开放获取（OA）版本、PMC/Europe PMC、arXiv、机构知识库，或作者本人通过机构订阅人工下载。
- **禁止**：Sci-Hub 及镜像、绕过付费墙/验证码/登录、批量抓取 CNKI/万方/维普/Google Scholar。
- 中文商业库（CNKI、万方、维普）没有合规自动化接口，请人工检索并在 `04_literature/search-log.md` 登记。
- 下载的 PDF 与来源记录保存在本地 `04_literature/fulltext/`（已在 `.gitignore` 中忽略），不要提交到本仓库。
- 检索/核验失败（429、超时、无 key、无 OA）时，在日志与证据矩阵中如实记录，用 `[待核实]` / `[未见全文]` 标记，绝不用记忆补全。

## 自定义

- **默认代理**：修改 `.opencode/opencode.json` 中的 `default_agent`。
- **固定模型**：在对应 agent 文件的 frontmatter 中加 `model: provider/model`。
- **期刊要求**：把目标期刊的字数、摘要、图表、引用格式等写入 `00_brief.md` 与 `02_design.md`，代理会据此调整。
- **扩展技能**：在 `.opencode/skills/` 下新增技能目录，并在 `SKILL.md` 中写清触发条件与文件索引。

## 说明

- 本仓库的模板与检查脚本是通用起点，不保证覆盖所有期刊的细节要求；投稿前请以目标期刊官网与最新模板为准。
- 图表规划默认遵循“综述不得引用已发表综述中的图表；图片数量以期刊限制为准”的原则，具体限制请在 `00_brief.md` 中写明。
- 仓库不包含示例论文、文献全文或期刊模板，以避免版权与未发表内容问题。

## License

[MIT](LICENSE)
