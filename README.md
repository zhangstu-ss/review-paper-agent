# 综述论文写作 Agent（OpenCode）

一套面向**综述论文（Review Article）**的 OpenCode 智能体系统：**1 个主代理 + 3 个子代理 + 9 个阶段命令 + 1 个方法学技能**。它把综述写作拆成可回退的阶段，用文件保存决定与证据，帮助作者从选题一直走到投稿定稿。

> 本仓库只包含 agent 本体，不包含任何论文稿件、文献全文或期刊模板。使用前请自行核对目标期刊的最新投稿要求。

## 特性

- **阶段化流程**：立项访谈 → 头脑风暴 → 研究设计 → 大纲 → 文献检索 → 分节撰写 → 合稿评审 → 定稿自查。
- **论点驱动**：先定核心论点与研究问题，再规划章节；拒绝“谁做了什么”的流水账。
- **证据可溯**：正文只引用证据矩阵/参考文献库中已核实的文献；提供 `check_refs.py` 检查未定义引用、重复 key、未引用条目与残留占位标记。
- **文件即记忆**：所有决定、大纲、证据和草稿都落盘，跨会话可恢复；`03_outline.md` 是全文结构与章节编号的唯一事实来源。
- **专才子代理**：大纲架构、文献侦察、同行评审各自在独立上下文中运行，避免主会话过长与角色混淆。
- **中英文期刊适配**：支持 GB/T 7714、APA、IEEE、Vancouver 等引用格式，具体以 `00_brief.md` 中的目标期刊要求为准。

## 环境要求

- [OpenCode](https://opencode.ai)（支持 agents / commands / skills）
- Python 3.9+（仅 `check_refs.py` 需要，使用标准库，无第三方依赖）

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
