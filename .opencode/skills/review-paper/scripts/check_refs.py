#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_refs.py — 综述草稿引用一致性检查（仅用标准库）

用法（建议在项目根目录运行）:
    python .opencode/skills/review-paper/scripts/check_refs.py
    python .opencode/skills/review-paper/scripts/check_refs.py 05_draft/S3_b.md
    python .opencode/skills/review-paper/scripts/check_refs.py --root D:\\path\\to\\project

默认检查范围: <root>/manuscript.md（如存在）+ <root>/05_draft/ 下所有 .md。
默认参考文献库: <root>/04_literature/references.bib
默认证据矩阵:   <root>/04_literature/evidence-matrix.md

支持的引用写法: [@key]、[@a; @b]、[@key, p. 12]、叙述式 @key
（代码块与行内代码中的内容不参与检查）

选项:
    --root DIR      项目根目录（默认当前目录）
    --bib PATH      BibTeX 文件路径
    --matrix PATH   证据矩阵路径
    --no-words      不做字数统计
    --online        联网用 lit_fetch.py 逐条核验 references.bib 中带 DOI 的条目
                    （题名/首位作者/年份/期刊；需联网，耗时约每条约 1–2 秒）
    --mailto EMAIL  在线核验使用的联系邮箱（默认读环境变量 LIT_MAILTO）

退出码: 0 = 未发现未定义引用（且 --online 时全部 verified）；
        1 = 存在未定义引用，或存在需要人工复核的 DOI 条目。
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

PLACEHOLDERS = ["[待核实]", "[待补文献]", "[待展开]", "[待定]", "[未见全文]", "[TODO]"]
BIB_SKIP_TYPES = {"string", "comment", "preamble"}

GROUP_RE = re.compile(r"\[([^\[\]\n]*@[^\[\]\n]*)\]")
AT_RE = re.compile(r"@([A-Za-z0-9_][A-Za-z0-9_\-:.]*)")
BARE_RE = re.compile(r"(?<![A-Za-z0-9_.\-])@([A-Za-z][A-Za-z0-9_\-:]*\d[A-Za-z0-9_\-:]*)")
BIB_ENTRY_RE = re.compile(r"^\s*@\s*([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,", re.MULTILINE)
CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
WORD_RE = re.compile(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*")
KEY_FULL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-:.]*$")


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def strip_code(text: str) -> str:
    """去掉 HTML 注释（作者注）、围栏代码块与行内代码，保留行号（用空行占位）。"""
    text = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    out = []
    in_fence = False
    fence_char = ""
    for line in text.splitlines():
        m = re.match(r"^\s*(`{3,}|~{3,})", line)
        if m:
            marker = m.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
                out.append("")
                continue
            if marker[0] == fence_char and re.match(
                r"^\s*" + re.escape(fence_char) + r"{3,}\s*$", line
            ):
                in_fence = False
                out.append("")
                continue
        if in_fence:
            out.append("")
        else:
            out.append(re.sub(r"`[^`]*`", lambda mm: " " * len(mm.group(0)), line))
    return "\n".join(out)


def extract_citations(text: str):
    """返回 [(key, lineno), ...]"""
    clean = strip_code(text)
    hits = []
    for lineno, line in enumerate(clean.splitlines(), 1):
        keys_here = []
        for g in GROUP_RE.finditer(line):
            for m in AT_RE.finditer(g.group(1)):
                k = m.group(1).rstrip(".,;:")
                if k:
                    keys_here.append(k)
        no_brackets = GROUP_RE.sub(" ", line)
        for m in BARE_RE.finditer(no_brackets):
            k = m.group(1).rstrip(".,;:")
            if k:
                keys_here.append(k)
        for k in keys_here:
            hits.append((k, lineno))
    return hits


def parse_bib(text: str):
    keys = []
    for m in BIB_ENTRY_RE.finditer(text):
        if m.group(1).lower() in BIB_SKIP_TYPES:
            continue
        keys.append(m.group(2).strip())
    return keys


def parse_matrix(text: str):
    keys = []
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 2:
            continue
        # 跳过分隔行
        if all(re.fullmatch(r":?-{1,}:?", c.replace(" ", "")) for c in cells if c != ""):
            continue
        cell = cells[1]
        low = cell.lower()
        # 跳过表头
        if "citation" in low or "key" in low or low in ("引用键", "引用", "文献键"):
            continue
        for tok in re.split(r"[\s,;，；]+|<br\s*/?>", cell):
            tok = tok.strip("`*[]()（）")
            if not tok or tok in {"-", "—", "–", "TBD", "N/A"}:
                continue
            if len(tok) >= 3 and any(ch.isalpha() for ch in tok) and KEY_FULL_RE.fullmatch(tok):
                keys.append(tok)
    return keys


def count_words(text: str):
    clean = strip_code(text)
    cjk = len(CJK_RE.findall(clean))
    clean2 = re.sub(r"https?://\S+", " ", clean)
    clean2 = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", clean2)
    words = len(WORD_RE.findall(clean2))
    return cjk + words, cjk, words


ONLINE_FLAGGED = ("mismatch", "manual_needed", "not_found", "unavailable")


def run_online_check(bib_path: Path, mailto=None):
    """用同目录的 lit_fetch.py 逐条核验 BibTeX 的 DOI 元数据。返回 counts 或 None（无法执行）。"""
    if not bib_path.exists():
        print("  [跳过] 未找到 BibTeX 文件。")
        return None
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import lit_fetch  # type: ignore
    except Exception as e:  # pragma: no cover - 环境缺脚本时的降级提示
        print(f"  [错误] 无法加载 lit_fetch.py: {e}")
        return None
    cfg = lit_fetch.Config.from_env(mailto=mailto) if mailto else lit_fetch.Config.from_env()
    res = lit_fetch.verify_bib_text(read_text(bib_path), cfg, source_name=str(bib_path))
    summary = res["summary"]
    counts = summary.get("counts") or {}
    items = res.get("items") or []
    print(f"  核验条目: {summary.get('total', 0)}（需联网，逐条回查 Crossref + OpenAlex）")
    if not cfg.mailto:
        print("  提示: 未设置 LIT_MAILTO 邮箱；Crossref 可能限流，建议设置后重试。")
    order = ["verified", "mismatch", "manual_needed", "not_found", "unavailable", "missing_doi"]
    parts = [f"{k} {counts[k]}" for k in order if counts.get(k)]
    print("  结果:", "，".join(parts) if parts else "（无条目）")
    issues = [it for it in items if it.get("status") not in ("verified", "missing_doi")]
    if issues:
        print("  需人工复核:")
        for it in issues[:30]:
            detail = []
            for k, v in (it.get("issues") or {}).items():
                if isinstance(v, dict) and v.get("status") == "mismatch":
                    detail.append(k)
                elif isinstance(v, dict) and v.get("status") in ("not_found", "unavailable"):
                    detail.append(f"{k}={v.get('status')}")
            suffix = ("  " + "；".join(detail[:4])) if detail else ""
            print(f"    - @{it.get('key', '?')}  [{it.get('status')}]  {it.get('doi', '')}{suffix}")
        if len(issues) > 30:
            print(f"    … 其余 {len(issues) - 30} 条略")
    missing = summary.get("missing_doi") or []
    if missing:
        preview = "、".join(missing[:20]) + (" …" if len(missing) > 20 else "")
        print(f"  无 DOI（未在线核验）: {len(missing)} 条 — {preview}")
    return counts


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    ap = argparse.ArgumentParser(description="综述草稿引用一致性检查")
    ap.add_argument("paths", nargs="*", help="要检查的 .md 文件或目录（默认 manuscript.md + 05_draft/）")
    ap.add_argument("--root", default=".", help="项目根目录（默认当前目录）")
    ap.add_argument("--bib", default=None, help="BibTeX 文件（默认 <root>/04_literature/references.bib）")
    ap.add_argument("--matrix", default=None, help="证据矩阵（默认 <root>/04_literature/evidence-matrix.md）")
    ap.add_argument("--no-words", action="store_true", help="不统计字数")
    ap.add_argument("--online", action="store_true", help="联网核验 references.bib 中带 DOI 条目的元数据（需 lit_fetch.py）")
    ap.add_argument("--mailto", default=None, help="在线核验使用的联系邮箱（默认读环境变量 LIT_MAILTO）")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    bib_path = Path(args.bib).resolve() if args.bib else root / "04_literature" / "references.bib"
    matrix_path = Path(args.matrix).resolve() if args.matrix else root / "04_literature" / "evidence-matrix.md"

    targets = []
    for raw in args.paths:
        p = Path(raw)
        if not p.is_absolute():
            p = root / p
        if p.is_dir():
            targets.extend(sorted(p.rglob("*.md")))
        elif p.exists():
            targets.append(p)
        else:
            print(f"[警告] 路径不存在，已跳过: {p}")
    if not args.paths:
        ms = root / "manuscript.md"
        if ms.exists():
            targets.append(ms)
        draft_dir = root / "05_draft"
        if draft_dir.exists():
            targets.extend(sorted(draft_dir.rglob("*.md")))
    # 去重并保持顺序
    seen = set()
    uniq_targets = []
    for t in targets:
        rt = t.resolve()
        if rt not in seen:
            seen.add(rt)
            uniq_targets.append(t)
    targets = uniq_targets

    print("=" * 62)
    print("综述引用一致性检查 · check_refs.py")
    print(f"项目根目录: {root}")
    print("=" * 62)

    bib_keys, dup_bib = [], []
    if bib_path.exists():
        raw_keys = parse_bib(read_text(bib_path))
        counter = defaultdict(int)
        for k in raw_keys:
            counter[k] += 1
        bib_keys = list(dict.fromkeys(raw_keys))
        dup_bib = sorted([k for k, n in counter.items() if n > 1])
    else:
        print(f"[警告] 未找到 BibTeX 文件: {bib_path}")

    matrix_keys = []
    if matrix_path.exists():
        matrix_keys = list(dict.fromkeys(parse_matrix(read_text(matrix_path))))
    else:
        print(f"[警告] 未找到证据矩阵: {matrix_path}")

    available = set(bib_keys) | set(matrix_keys)

    if not targets:
        print("[提示] 没有找到要检查的草稿文件（manuscript.md 或 05_draft/*.md 均不存在）。")
        return 0

    missing = defaultdict(list)      # key -> ["file:line", ...]
    cited = defaultdict(int)         # key -> count
    placeholders = defaultdict(int)  # marker -> count
    ph_by_file = defaultdict(dict)
    total_cites = 0

    print("扫描文件:")
    for f in targets:
        text = read_text(f)
        try:
            rel = f.resolve().relative_to(root)
        except Exception:
            rel = f
        hits = extract_citations(text)
        total_cites += len(hits)
        for k, ln in hits:
            cited[k] += 1
            if k not in available:
                missing[k].append(f"{rel}:{ln}")
        stripped = strip_code(text)
        for ph in PLACEHOLDERS:
            c = text.count(ph) if ph == "[TODO]" else stripped.count(ph)
            if c:
                placeholders[ph] += c
                ph_by_file[str(rel)][ph] = c
        if args.no_words:
            print(f"  - {rel}  (引用 {len(hits)} 处)")
        else:
            total, cjk, en = count_words(text)
            print(f"  - {rel}  (引用 {len(hits)} 处；字数约 {total} = 中文 {cjk} + 英文词 {en})")

    cited_keys = set(cited.keys())
    print("\n" + "-" * 62)
    print(f"引用总处数: {total_cites}    被引用 key 数: {len(cited_keys)}")
    print(f"BibTeX 条目数: {len(bib_keys)}    证据矩阵 key 数: {len(matrix_keys)}    可用 key 数: {len(available)}")

    print("\n[1] 未定义引用（硬伤）:", len(missing))
    if missing:
        for k in sorted(missing):
            locs = missing[k]
            shown = "；".join(locs[:6]) + (" …" if len(locs) > 6 else "")
            print(f"  ✗ @{k}  出现在: {shown}")
    else:
        print("  ✓ 所有正文引用都能在 references.bib 或证据矩阵中找到。")

    print("\n[2] 重复的 BibTeX key:", len(dup_bib))
    if dup_bib:
        print("  ⚠ " + "、".join(dup_bib))
    else:
        print("  ✓ 无重复 key。")

    uncited_bib = sorted(k for k in bib_keys if k not in cited_keys)
    print(f"\n[3] BibTeX 中尚未被正文引用的条目: {len(uncited_bib)}")
    if uncited_bib:
        preview = "、".join(uncited_bib[:40]) + (" …" if len(uncited_bib) > 40 else "")
        print("  提示:", preview)
        print("  （初稿阶段可忽略；定稿前请删除或补引，避免参考文献表出现未引用条目。）")

    matrix_only = sorted(k for k in matrix_keys if k not in set(bib_keys))
    if matrix_only:
        print(f"\n[4] 仅在证据矩阵中、尚未写入 references.bib 的 key: {len(matrix_only)}")
        preview = "、".join(matrix_only[:25]) + (" …" if len(matrix_only) > 25 else "")
        print("  提示:", preview)

    total_ph = sum(placeholders.values())
    print(f"\n[5] 残留占位标记: {total_ph}")
    if total_ph:
        for ph in PLACEHOLDERS:
            if placeholders[ph]:
                print(f"  {ph}: {placeholders[ph]}")
        for fname, d in ph_by_file.items():
            detail = "，".join(f"{k}×{v}" for k, v in d.items())
            print(f"    · {fname}: {detail}")
    else:
        print("  ✓ 无残留占位标记。")

    online_counts = None
    if args.online:
        print("\n[6] 在线 DOI 元数据核验（--online）")
        online_counts = run_online_check(bib_path, args.mailto)
    else:
        print("\n[6] 在线 DOI 元数据核验: 未启用（加 --online 可联网核验 references.bib）")
    online_fail = bool(online_counts) and any(online_counts.get(k) for k in ONLINE_FLAGGED)

    print("\n" + "=" * 62)
    if missing or online_fail:
        reasons = []
        if missing:
            reasons.append(f"{len(missing)} 个未定义引用 key")
        if online_fail:
            reasons.append("在线元数据核验存在需人工复核的条目")
        print("结论: " + "；".join(reasons) + "，请修正后重跑。")
        return 1
    if args.online and online_counts is not None:
        print("结论: 引用一致性检查通过（在线元数据核验全部 verified 或仅缺 DOI）。")
    else:
        print("结论: 引用一致性检查通过（未发现未定义引用）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
