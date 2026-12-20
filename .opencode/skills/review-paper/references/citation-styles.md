# 引用规范与参考文献

> 用途：撰写引用、整理文献库、定稿格式化。具体格式以 `00_brief.md` 中目标期刊的 Author Guidelines 为最高优先级；此处给出通用规则与常见格式。

## 1. 通用规则

1. **引用来源**：优先引用原始研究论文/原始数据；综述转引只在无法获得原文时使用并注明。避免引用与论断无关的"凑数引用"或为自引而自引。
2. **引用位置**：引用放在具体论断之后，紧跟句末标点之前（GB/T 7714 顺序编码制可放标点后作上标，按期刊模板）。
3. **数量与归因**：一个具体结论至少 1 条直接来源；一句话引用多篇时，若各篇贡献不同，请分别归属；如 `A 已被证明 [@a]；B 则取决于 C [@b]`。
4. **引用文献的准确性**：引用的数字、结论、样本量等必须是你实际读到的原文内容（至少读到摘要/图表），不得凭题名推断结论。
5. **一致性**：同一文献全文只用一个 citation key、一种写法；参考文献表编号按正文首次出现顺序（顺序编码制）或字母顺序（著者—出版年制）。
6. **撤稿与勘误**：定稿前对核心文献检查是否撤稿/更正（出版社页面、Retraction Watch 数据库）。

## 2. 草稿约定：Pandoc 引用键

草稿文件中统一使用：

```markdown
单篇：……已被广泛证实 [@smith2023porous]。
多篇：……呈现出明显差异 [@smith2023porous; @lee2024fabrication; @wang2025review]。
带页码（可选）：……[@smith2023porous, p. 12]。
```

- `key` 必须存在于 `04_literature/references.bib` 或 `04_literature/evidence-matrix.md`。
- 定稿时用 Pandoc + CSL 或手工转换为目标格式。
- 运行 `python .opencode/skills/review-paper/scripts/check_refs.py` 检查未定义 key、未引用条目、重复 key 与残留标记。

## 3. 常见引用格式示例

> 以下为格式示例（作者/文献为虚构占位）。实际条目以核实后的元数据为准。

### 3.1 GB/T 7714（顺序编码制，中文期刊常用）

> 版本提示：国标已更新为 **GB/T 7714—2025**。例如《航空材料学报》官网"参考文献模板"页面明确要求按 GB/T 7714—2025 著录，正文以"[文献序号（右上角标）]"标注；投稿前务必以目标期刊最新模板与下载的著录要求为准（本文件示例为通用写法，定稿前需对照期刊模板核对细节）。

正文：`……具有良好的稳定性[1-3]。` 或上标形式（按期刊模板）。参考文献表：

```text
[1] 张三, 李四, 王五. 多孔陶瓷材料的研究进展[J]. 材料导报, 2023, 37(5): 101-108. DOI:10.xxxx/j.issn.xxxx.
[2] SMITH J, LEE K. Thermal stability of porous ceramics[J]. Journal of the European Ceramic Society, 2023, 43(2): 45-60.
[3] 赵六. 高温烟气过滤材料的结构调控[D]. 北京: 清华大学, 2022.
[4] 王五, 张三. 一种多孔陶瓷的制备方法: CN123456789A[P]. 2023-05-01.
[5] 国家标准. 多孔陶瓷性能测试方法: GB/T XXXXX-2023[S]. 北京: 中国标准出版社, 2023.
[6] 中国材料研究学会. 多孔材料发展报告[EB/OL]. (2024-01-10)[2026-12-18]. https://example.org/report.
```

要点：文献类型标识 `[J]` 期刊、`[M]` 专著、`[C]` 会议论文集、`[D]` 学位论文、`[P]` 专利、`[S]` 标准、`[R]` 报告、`[EB/OL]` 电子文献；会议论文用 `[C]//`；3 名作者以内全部列出，超过 3 名列前 3 名加", 等"（英文用 "et al."）；英文作者姓全大写、名缩写；页码用半角连字符。

补充（GB/T 7714—2025 及《航空材料学报》著录要求要点，2026-04 版）：正文中序号置于引用部分右上角（属句子成分的不上标）；同一处多篇文献连续序号用 "-" 连接、不连续用 "，" 分隔；多次引用同一文献只标首次序号；**中文文献有英文版本的须中英文对照著录**（无英文版则只著录中文，不自行翻译）；英文刊名首词与实词首字母大写；文献类型/载体标识新增 `[PP]`（预印本）、`[DS]`（数据集）、`[EB/OL]` 等；作者之间与各项之间用全角点号/逗号（按刊物模板）。定稿时以期刊最新模板与项目 `reference/` 目录中自备的著录要求文件（如有）为准。

### 3.2 APA 7（社科/管理/心理学常用）

正文：`(Smith & Lee, 2023)`；叙述式：`Smith and Lee (2023) reported ...`；三位及以上作者：`Smith et al. (2023)`；多篇按作者字母排序：`(Lee, 2024; Smith & Lee, 2023)`。参考文献表（悬挂缩进）：

```text
Smith, J., & Lee, K. (2023). Thermal stability of porous ceramics. Journal of the European Ceramic Society, 43(2), 45–60. https://doi.org/10.xxxx/xxxxx

Wang, L., Zhang, M., & Chen, H. (2022). Review of filtration materials. Materials Today, 55, 101–125.
```

要点：期刊名与卷号斜体；列出最多 20 位作者；标题仅首词与专有名词大写。

### 3.3 IEEE（工程/计算机常用）

正文：`……[1]`，按首次出现顺序编号。参考文献表：

```text
[1] J. Smith and K. Lee, "Thermal stability of porous ceramics," J. Eur. Ceram. Soc., vol. 43, no. 2, pp. 45–60, 2023, doi: 10.xxxx/xxxxx.
[2] A. B. Author, "Title of conference paper," in Proc. Int. Conf. Mater. Sci., Beijing, China, 2022, pp. 1–8.
```

要点：作者名首字母缩写在前；文章题名加双引号；期刊名缩写斜体；会议论文用 "in Proc."。

### 3.4 Vancouver（生物医学常用）

正文：上标或方括号数字 `……^{1,2}` / `...[1,2]`。参考文献表：

```text
1. Smith J, Lee K. Thermal stability of porous ceramics. J Eur Ceram Soc. 2023;43(2):45-60. doi:10.xxxx/xxxxx
```

要点：姓+首字母缩写（不加句点）；期刊名缩写无句点；年份;卷(期):页码。

## 4. BibTeX 条目模板（`04_literature/references.bib`）

```bibtex
@article{smith2023porous,
  author  = {Smith, John and Lee, Kate},
  title   = {Thermal stability of porous ceramics},
  journal = {Journal of the European Ceramic Society},
  year    = {2023},
  volume  = {43},
  number  = {2},
  pages   = {45--60},
  doi     = {10.xxxx/xxxxx},
  url     = {https://doi.org/10.xxxx/xxxxx}
}

@inproceedings{chen2022filtration,
  author    = {Chen, Hao and Wang, Li},
  title     = {Filtration performance of structured porous ceramics},
  booktitle = {Proceedings of the International Conference on Materials Science},
  year      = {2022},
  pages     = {1--8},
  publisher = {IEEE},
  doi       = {10.xxxx/xxxxx}
}

@book{kocher2020porous,
  author    = {Kocher, Peter},
  title     = {Introduction to Porous Materials},
  edition   = {2},
  publisher = {Springer},
  address   = {Cham},
  year      = {2020}
}

@phdthesis{zhao2022thesis,
  author = {赵六},
  title  = {高温烟气过滤材料的结构调控},
  school = {清华大学},
  address = {北京},
  year   = {2022}
}

@misc{who2024report,
  author = {{World Health Organization}},
  title  = {Report title},
  year   = {2024},
  howpublished = {\url{https://example.org/report}},
  note   = {访问日期: 2026-12-18}
}
```

- key 命名：`第一作者姓小写+年份+关键词`，如 `smith2023porous`；中文作者用拼音；冲突加 `a/b` 后缀。
- 中文条目使用 UTF-8 编码；`pages` 用 `--`；每条必须有 `doi` 或 `url`（至少其一），并附核实状态（可在 `note` 字段写 `verified: crossref`）。

## 5. 元数据核实流程

1. 由 DOI 解析到 Crossref/OpenAlex，核对题名、作者列表与顺序、年份、期刊/会议、卷期页。
2. 无 DOI 的文献：查出版社/期刊官网页面或 PubMed/arXiv/DBLP 记录；把链接写入 `url`。
3. 对不上或有歧义的（如早期在线发表年份 vs 正式年份、同名作者）：以正式出版版本为准，并在 `note` 说明。
4. 把核实等级写入证据矩阵：`已核实(Crossref)` / `已核实(页面)` / `部分` / `未核实`。

## 6. 定稿核对清单

- [ ] 运行 `check_refs.py`：无未定义 key、无重复 key；未引用条目已从参考文献表移除或补引。
- [ ] 正文引用编号/作者年份与参考文献表一一对应，顺序正确（顺序编码制按首次出现）。
- [ ] 作者姓名、年份、卷期页、DOI 与核实记录一致；DOI 链接可解析。
- [ ] 目标期刊的特殊要求（作者数量上限、期刊缩写、是否需要 `doi:` 前缀、是否标注共同一作/基金）。
- [ ] 转换工具：如用 Pandoc，示例命令：
  `pandoc manuscript.md --citeproc --bibliography=04_literature/references.bib --csl=<目标样式>.csl -o manuscript.docx`
  （GB/T 7714、APA、IEEE 等 CSL 样式可从 Zotero Style Repository 获取，文件名以实际为准。）
- [ ] 若最终用 Word 手工排版：先把正文的 `[@key]` 替换成目标格式编号，再与参考文献表逐一核对（避免遗漏）。
