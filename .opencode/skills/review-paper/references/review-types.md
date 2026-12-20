# 综述类型与报告规范

> 用途：立项阶段（阶段 0–2）确定"写哪一种综述"。综述类型决定研究设计、检索与筛选方式、质量评估要求、综合方法、篇幅和报告规范。类型一旦确定，写入 `00_brief.md` 与 `02_design.md`；中途改变需同步更新所有下游文件。

## 1. 综述类型对比

| 类型 | 核心问题 | 方案/预注册 | 检索与筛选 | 质量评估 | 综合方式 | 报告规范/质量工具 | 典型文献量 | 常见场景 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **叙述性综述** Narrative review | 某领域进展如何？应如何理解与推进？ | 通常不需要，但应简述选文策略 | 目的性/滚雪球，不必穷尽 | 非强制，可批判性点评 | 主题综合、论证驱动、提出框架 | SANRA（6 条质量清单） | 60–150+ | 多数期刊的 Review / State-of-the-art |
| **系统性综述** Systematic review | 针对明确问题，现有证据的整体结论是什么？ | 强烈建议（PROSPERO 等） | 全面、可复现、双人筛选 | 必须（偏倚风险/质量） | 叙述综合、定量合并（meta-analysis）或两者 | PRISMA 2020、PRISMA-P（方案）、MOOSE（观察性研究） | 20–100+（以检索为准） | 医学、心理学、教育、软件工程、管理 |
| **范围综述** Scoping review | 某领域的文献范围、类型与空白是什么？ | 推荐（OSF 等） | 系统但重在广度与制图 | 通常不做（可选） | 描述性制图、主题归类、框架综合 | PRISMA-ScR、Arksey & O'Malley 框架、JBI 方法 | 不限，常 50–200+ | 新兴领域、概念不清楚、绘制研究地图 |
| **整合性综述** Integrative review | 如何整合不同方法/理论/定量的证据形成新框架？ | 不强制 | 系统透明 | 视纳入研究类型 | 概念分析、框架综合、主题综合 | 可参考 PRISMA；方法学见 Whittemore & Knafl | 50–150 | 护理、管理等需要理论整合的领域 |
| **批判性综述** Critical review | 某理论/假设/结论是否站得住脚？ | 否 | 目的性，强调代表性证据 | 批判性评价为主 | 概念辨析、逻辑推演、证据权衡 | 类似叙述性综述 | 30–100 | 争论性议题、概念澄清、理论反思 |
| **文献计量综述** Bibliometric review | 领域的知识结构、热点、演进与主题聚类如何？ | 可选 | 数据库导出 + 计量分析 | 不适用（重在分析质量） | 共词、共被引、耦合、突现词、知识图谱 | 可参考 PRISMA 报告检索流程；软件 CiteSpace / VOSviewer / Bibliometrix | 数百至上万条 | 研究热点、领域全景、期刊/作者/机构分析 |
| **伞状综述** Umbrella review | 多篇系统综述/元分析的结论是否一致？ | 推荐 | 以已有系统综述/元分析为对象 | 对纳入的系统综述做质量评估（AMSTAR 2） | 证据图谱、再综合 | PRISMA 2020 | 10–50 篇 SR/MA | 医学、循证决策 |
| **快速综述** Rapid review | 在有限时间内给决策者一个可用的证据摘要？ | 可简化 | 对系统综述流程做取舍 | 视要求 | 叙述或简单合并 | 遵循 PRISMA 但报告简化之处 | 视时限 | 政策、应急 |
| **方法学/教程综述** Tutorial / Methodology review | 某方法的原理、实现、适用条件与最佳实践？ | 否 | 目的性、代表性 | 方法学评价 | 分类、对比、基准数据、实践建议 | 无统一 | 50–120 | 工程、计算机、统计学 |

补充：**Meta 分析**（Meta-analysis）是定量合并的统计方法，通常作为系统性综述的一部分出现，也可单独成文；若要做统计合并，需额外规划效应量、异质性（I²、Q 检验）、发表偏倚（漏斗图、Egger 检验）与敏感性分析。

## 2. 选择决策指南

按顺序回答：

1. **问题类型**：要回答"整体证据效应多大/是否有效"→ 系统性综述（+meta 分析）；要回答"文献分布、范围、空白在哪"→ 范围综述或文献计量；要回答"如何理解、分类、批判与建构理论/议程"→ 叙述性/批判性/整合性综述。
2. **领域惯例**：医学/护理/心理学/教育偏系统或范围综述；工程/计算机的 Review 多为叙述性或系统映射；管理/商科可以是框架驱动型、文献计量型或系统文献综述；材料/化学以叙述性批判综述为主。
3. **团队与时间**：系统/范围综述需双人筛选、协议与更长周期；单人短期成稿更适合叙述性/批判性综述。
4. **数据可得性**：文献计量需要数据库导出（题录、被引）；系统综述需要足够可筛选的文献量。
5. **目标期刊**：同主题不同期刊偏好的综述类型不同；以 `00_brief.md` 中的期刊要求为准，必要时先查期刊的 Article Types。

若用户只给"写综述"，默认推荐**叙述性综述**，并在头脑风暴/设计阶段向用户说明：若目标期刊或选题适合系统性/范围综述，可切换类型并获得更高的方法学可信度。

## 3. 各类综述的"最低合格线"

### 叙述性综述（SANRA 六条）
1. 说明选题重要性/相关性；
2. 明确陈述目标或所回答的问题；
3. 描述文献检索方式（数据库、检索式、时间范围、选文标准，可简述）；
4. 引用文献（重要论断有出处，避免只引二手综述）；
5. 科学推理（论点有逻辑与证据支撑，而非观点堆砌）；
6. 数据呈现恰当（用表格/图呈现关键数据或对比）。

### 系统性综述（PRISMA 2020 要点）
- 注册方案（PROSPERO/INPLASY/OSF）与方案修订记录；
- 合格标准、信息来源、检索策略（至少一个数据库完整检索式）、选择流程（PRISMA 流程图与数字）、数据提取、偏倚风险评估、综合方法、结果、讨论（证据确定性、局限）；
- 报告规范的完整条目清单作为附录或补充材料。

### 范围综述（PRISMA-ScR / Arksey & O'Malley 五步 + Levac 修正）
- 明确研究问题（PCC：Population, Concept, Context）；
- 确定相关研究 → 筛选 → 提取图表化数据 → 汇总、报告、解释结果；
- 可选第 6 步：利益相关者咨询；建议报告方案与检索细节；一般不做偏倚风险评价。

### 文献计量综述
- 数据来源（WoS/Scopus 等）、检索式、时间窗、导出日期、纳入排除与清洗规则（去重、消歧）；
- 分析工具与参数（CiteSpace 阈值/剪枝、VOSviewer 聚类分辨率、Bibliometrix 设置）；
- 报告：发文趋势、国家/机构/期刊/作者、共被引/耦合聚类、突现词、主题演化；
- 不足：数据库覆盖偏差、作者/机构消歧误差、被引滞后、指标操纵风险。

## 4. 方法学延伸阅读（按需核实后引用）

- Grant MJ, Booth A. A typology of reviews: an analysis of 14 review types and associated methodologies. *Health Info Libr J*, 2009, 26(2): 91–108.
- Munn Z, et al. Systematic review or scoping review? Guidance for authors when choosing between a systematic or scoping review approach. *BMC Med Res Methodol*, 2018, 18: 143.
- Whittemore R, Knafl K. The integrative review: updated methodology. *J Adv Nurs*, 2005, 52(5): 546–553.
- Page MJ, et al. The PRISMA 2020 statement: an updated guideline for reporting systematic reviews. *BMJ*, 2021, 372: n71.
- Moher D, et al. Preferred reporting items for systematic review and meta-analysis protocols (PRISMA-P) 2015 statement. *Syst Rev*, 2015, 4: 1.
- Tricco AC, et al. PRISMA Extension for Scoping Reviews (PRISMA-ScR): checklist and explanation. *Ann Intern Med*, 2018, 169(7): 467–473.
- Arksey H, O'Malley L. Scoping studies: towards a methodological framework. *Int J Soc Res Methodol*, 2005, 8(1): 19–32.
- Levac D, Colquhoun H, O'Brien KK. Scoping studies: advancing the methodology. *Implement Sci*, 2010, 5: 69.
- Baethge C, Goldbeck-Wood S, Mertens S. SANRA—a scale for the quality assessment of narrative review articles. *Res Integr Peer Rev*, 2019, 4: 5.
- Stroup DF, et al. Meta-analysis of observational studies in epidemiology (MOOSE). *JAMA*, 2000, 283(15): 2008–2012.
- Webster J, Watson RT. Analyzing the past to prepare for the future: writing a literature review. *MIS Quarterly*, 2002, 26(2): xiii–xxiii.
- Snyder H. Literature review as a research methodology: an overview and guidelines. *J Bus Res*, 2019, 104: 333–339.
- Xiao Y, Watson M. Guidance on conducting a systematic literature review. *J Plan Educ Res*, 2019, 39(1): 93–112.
- Kitchenham B, et al. Systematic literature reviews in software engineering—a systematic literature review. *Inf Softw Technol*, 2009, 51(1): 7–15.
- Petersen K, Vakkalanka S, Kuzniarz L. Guidelines for conducting systematic mapping studies in software engineering: an update. *Inf Softw Technol*, 2015, 64: 1–18.
- Paul J, Criado AR. The art of writing literature review: what do we know and what do we need to know? *Int Bus Rev*, 2020, 29(4): 101717.
- Donthu N, et al. How to conduct a bibliometric analysis: an overview and guidelines. *J Bus Res*, 2021, 133: 285–296.
- Aria M, Cuccurullo C. bibliometrix: an R-tool for comprehensive science mapping analysis. *J Informetr*, 2017, 11(4): 959–975.
