#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lit_fetch.py — 综述文献检索 / 元数据核验 / 合法 OA 全文获取（仅用标准库）

合规声明：只从 OpenAlex / Unpaywall / PMC 等公开接口返回的开放获取（OA）链接下载 PDF；
不访问 Sci-Hub，不绕过付费墙、登录或验证码。CNKI 仅查询“知网空间”公开题录页的元数据
（标题/作者/期刊/日期/关键词/摘要片段，可选详情页作者单位），单次最多 20 条，遇 403/安全
验证立即停止；万方/Google Scholar 不直接抓取，分别走“人工导出题录导入”与 SerpAPI。
未找到合法 OA 链接时只报告结果并提示走机构渠道人工获取。

用法（建议在项目根目录运行）:
    python .opencode/skills/review-paper/scripts/lit_fetch.py search "brazing superalloy" -n 10
    python .../lit_fetch.py search "..." -s openalex,crossref --year-from 2020 --out hits.json
    python .../lit_fetch.py verify 10.1016/j.jallcom.2020.155775 \
        --expected-title "题名" --expected-first-author Zhang --expected-year 2020 --expected-journal "Journal of ..."
    python .../lit_fetch.py verify --bib 04_literature/references.bib
    python .../lit_fetch.py cnki "高温合金钎料" --field theme -n 10
    python .../lit_fetch.py cnki "航空材料学报" --field journal --detail -n 5
    python .../lit_fetch.py scholar "brazing superalloy" -n 10   # 需 SERPAPI_KEY
    python .../lit_fetch.py import cnki-export.txt wanfang-export.ris --out records.json
    python .../lit_fetch.py oa 10.xxxx/yyy
    python .../lit_fetch.py download 10.xxxx/yyy -o 04_literature/fulltext --name zhang2020brazing
    python .../lit_fetch.py sources

环境变量（均可选，但强烈建议配置邮箱）:
    LIT_MAILTO         联系邮箱（Crossref polite pool / OpenAlex / Unpaywall 共用）
    UNPAYWALL_EMAIL    Unpaywall 邮箱（未设则回退 LIT_MAILTO；必须是真实邮箱）
    OPENALEX_API_KEY   OpenAlex 免费 key（无 key 共享 $0.10/天/IP 预算，key 为 $1/天）
    NCBI_API_KEY       NCBI E-utilities key（可选）
    NCBI_EMAIL         NCBI 联系邮箱（未设则回退 LIT_MAILTO）
    SERPAPI_KEY        SerpAPI key（可选；仅 `scholar` 子命令使用，查询 Google Scholar）

全局选项（写在子命令之前）:
    --mailto EMAIL    覆盖 LIT_MAILTO
    --timeout SEC     单次 HTTP 超时秒数（默认 20）
    --cache-dir DIR   缓存 GET JSON 响应（24 小时内有效）；默认不缓存

退出码:
    search   0 = 至少一个来源成功；1 = 参数错误或全部来源失败
    verify   0 = 全部 verified；1 = 存在 mismatch / not_found / manual_needed / 无 DOI
    cnki     0 = 成功（含空结果）；2 = 被限流/验证拦截或请求失败
    scholar  0 = 成功；2 = 未配置 SERPAPI_KEY 或请求失败
    import   0 = 至少解析出 1 条记录；2 = 无记录/文件不可读
    oa       0 = 查询完成（is_oa 字段见输出）
    download 0 = 已保存 PDF；2 = 无合法 OA PDF 或下载失败
    sources  0 = 探测完成
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import ipaddress
import json
import os
import re
import socket
import sys
import time
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlencode, urlparse
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen

VERSION = "1.1.0"
DOCS_URL = "https://github.com/zhangstu-ss/review-paper-agent"
MAX_PDF_BYTES = 50 * 1024 * 1024
BIB_SKIP_TYPES = {"string", "comment", "preamble"}

# 各主机最小请求间隔（秒）。未知主机默认 0.5s。
MIN_INTERVALS = {
    "api.crossref.org": 1.0,
    "api.openalex.org": 0.25,
    "www.ebi.ac.uk": 0.5,
    "export.arxiv.org": 3.0,
    "api.unpaywall.org": 0.25,
    "www.ncbi.nlm.nih.gov": 0.4,
    "eutils.ncbi.nlm.nih.gov": 0.4,
    # 中文商业库限流严格：单次 CLI 只发 1 次检索请求；详情页逐条间隔。
    "search.cnki.com.cn": 8.0,
    "wap.cnki.net": 10.0,
    "serpapi.com": 1.0,
}


class SourceError(Exception):
    """单个数据源请求失败（不影响其他来源）。"""

    def __init__(self, source: str, url: str, message: str, status: Optional[int] = None):
        super().__init__(f"[{source}] {message}")
        self.source = source
        self.url = url
        self.message = message
        self.status = status


class Config:
    """运行配置（均可用环境变量覆盖）。"""

    def __init__(
        self,
        mailto: str = "",
        unpaywall_email: str = "",
        openalex_key: str = "",
        ncbi_key: str = "",
        ncbi_email: str = "",
        serpapi_key: str = "",
        timeout: float = 20.0,
        cache_dir: Optional[str] = None,
        retries: int = 2,
    ):
        self.mailto = (mailto or "").strip()
        self.unpaywall_email = (unpaywall_email or "").strip() or self.mailto
        self.openalex_key = (openalex_key or "").strip()
        self.ncbi_key = (ncbi_key or "").strip()
        self.ncbi_email = (ncbi_email or "").strip() or self.mailto
        self.serpapi_key = (serpapi_key or "").strip()
        self.timeout = float(timeout or 20.0)
        self.cache_dir = Path(cache_dir).expanduser().resolve() if cache_dir else None
        self.retries = max(0, int(retries))

    @classmethod
    def from_env(cls, mailto: Optional[str] = None, timeout: Optional[float] = None, cache_dir: Optional[str] = None) -> "Config":
        return cls(
            mailto=mailto or os.environ.get("LIT_MAILTO", ""),
            unpaywall_email=os.environ.get("UNPAYWALL_EMAIL", ""),
            openalex_key=os.environ.get("OPENALEX_API_KEY", ""),
            ncbi_key=os.environ.get("NCBI_API_KEY", ""),
            ncbi_email=os.environ.get("NCBI_EMAIL", ""),
            serpapi_key=os.environ.get("SERPAPI_KEY", "") or os.environ.get("SERPAPI_API_KEY", ""),
            timeout=timeout if timeout is not None else 20.0,
            cache_dir=cache_dir,
        )

    @property
    def user_agent(self) -> str:
        contact = f"mailto:{self.mailto}" if self.mailto else "no-contact-configured"
        return f"review-paper-agent-lit-fetch/{VERSION} ({contact}; {DOCS_URL})"

    def summary(self) -> Dict[str, Any]:
        return {
            "mailto": _mask_email(self.mailto),
            "unpaywall_email": _mask_email(self.unpaywall_email),
            "openalex_api_key": "configured" if self.openalex_key else "not configured",
            "ncbi_api_key": "configured" if self.ncbi_key else "not configured",
            "serpapi_key": "configured" if self.serpapi_key else "not configured",
            "timeout_sec": self.timeout,
            "cache_dir": str(self.cache_dir) if self.cache_dir else None,
        }


def _mask_email(email: str) -> str:
    if not email:
        return "not configured"
    if "@" not in email:
        return "configured"
    local, domain = email.split("@", 1)
    return (local[:1] + "***@" + domain) if local else "***@" + domain


# ---------------------------------------------------------------------------
# HTTP 层：限速、重试、缓存
# ---------------------------------------------------------------------------

class _Limiter:
    def __init__(self, min_interval: float):
        self.min_interval = max(0.0, float(min_interval))
        self._last = 0.0

    def wait(self) -> None:
        if self.min_interval <= 0:
            return
        now = time.monotonic()
        delay = self._last + self.min_interval - now
        if delay > 0:
            time.sleep(delay)
        self._last = time.monotonic()


_LIMITERS: Dict[str, _Limiter] = {}


def _limiter_for(host: str) -> _Limiter:
    host = (host or "").lower()
    if host not in _LIMITERS:
        _LIMITERS[host] = _Limiter(MIN_INTERVALS.get(host, 0.5))
    return _LIMITERS[host]


def _retry_after(value: Optional[str], default: float) -> float:
    if not value:
        return default
    try:
        return min(max(float(value), 0.0), 30.0)
    except (TypeError, ValueError):
        pass
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return min(max((dt - datetime.now(timezone.utc)).total_seconds(), 0.0), 30.0)
    except Exception:
        return default


def http_get(
    url: str,
    cfg: Config,
    source: str,
    timeout: Optional[float] = None,
    headers: Optional[Dict[str, str]] = None,
    retries: Optional[int] = None,
    max_bytes: Optional[int] = None,
) -> Tuple[bytes, str, Dict[str, str]]:
    """GET 原始字节。对 429/503 退避重试；其他 HTTP 错误与网络错误抛出 SourceError。"""
    if retries is None:
        retries = cfg.retries
    host = urlparse(url).hostname or ""
    limiter = _limiter_for(host)
    hdrs = {"User-Agent": cfg.user_agent, "Accept": "*/*"}
    if headers:
        hdrs.update(headers)
    last_error: Optional[SourceError] = None
    for attempt in range(retries + 1):
        limiter.wait()
        req = Request(url, headers=hdrs, method="GET")
        try:
            with urlopen(req, timeout=timeout or cfg.timeout) as resp:
                if max_bytes is not None:
                    data = resp.read(max_bytes + 1)
                    if len(data) > max_bytes:
                        raise SourceError(source, url, f"响应超过大小上限 {max_bytes} 字节")
                else:
                    data = resp.read()
                return data, resp.geturl(), dict(resp.headers.items())
        except HTTPError as e:
            if e.code in (429, 503) and attempt < retries:
                last_error = SourceError(source, url, f"HTTP {e.code}（已重试 {attempt + 1} 次）", status=e.code)
                wait = _retry_after(e.headers.get("Retry-After") if e.headers else None, 2.0 * (attempt + 1))
                time.sleep(wait)
                continue
            raise SourceError(source, url, f"HTTP {e.code}", status=e.code)
        except (URLError, TimeoutError, socket.timeout, OSError) as e:
            last_error = SourceError(source, url, f"网络错误: {e}")
            if attempt < retries:
                time.sleep(1.0 * (attempt + 1))
                continue
            raise last_error
    assert last_error is not None
    raise last_error


def _cache_path(cfg: Config, url: str) -> Optional[Path]:
    if not cfg.cache_dir:
        return None
    return cfg.cache_dir / (hashlib.sha1(url.encode("utf-8")).hexdigest() + ".json")


def _cache_read(path: Optional[Path], max_age: float = 86400.0) -> Any:
    try:
        if path and path.is_file() and (time.time() - path.stat().st_mtime) < max_age:
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return None


def _cache_write(path: Optional[Path], data: Any) -> None:
    try:
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def http_get_json(url: str, cfg: Config, source: str, timeout: Optional[float] = None, retries: Optional[int] = None) -> Any:
    cpath = _cache_path(cfg, url)
    cached = _cache_read(cpath)
    if cached is not None:
        return cached
    data, _final, _headers = http_get(url, cfg, source, timeout=timeout, headers={"Accept": "application/json"}, retries=retries)
    try:
        obj = json.loads(data.decode("utf-8-sig", errors="replace"))
    except json.JSONDecodeError as e:
        raise SourceError(source, url, f"响应不是合法 JSON: {e}")
    _cache_write(cpath, obj)
    return obj


def _with_params(url: str, params: Dict[str, Any]) -> str:
    clean = {k: v for k, v in params.items() if v is not None and v != ""}
    if not clean:
        return url
    sep = "&" if urlparse(url).query else "?"
    return url + sep + urlencode(clean)


# ---------------------------------------------------------------------------
# 文本归一化与字段比对
# ---------------------------------------------------------------------------

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_DOI_RE = re.compile(r"10\.\d{4,9}/\S+", re.I)


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    s = _TAG_RE.sub(" ", str(value))
    s = unescape(s)
    return _WS_RE.sub(" ", s).strip()


def norm_title(value: Any) -> str:
    s = unicodedata.normalize("NFKC", clean_text(value)).casefold()
    s = re.sub(r"[\W_]+", " ", s, flags=re.UNICODE)
    return _WS_RE.sub(" ", s).strip()


def title_similarity(a: Any, b: Any) -> float:
    na, nb = norm_title(a), norm_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ratio = difflib.SequenceMatcher(None, na, nb).ratio()
    shorter, longer = (na, nb) if len(na) <= len(nb) else (nb, na)
    if len(shorter) >= 12 and shorter in longer and len(shorter) / len(longer) >= 0.6:
        ratio = max(ratio, 0.93)
    return round(ratio, 4)


def norm_name(value: Any) -> str:
    s = unicodedata.normalize("NFKD", clean_text(value))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.replace("-", " ").replace(".", " ").replace(",", " ")
    return _WS_RE.sub(" ", s).strip().casefold()


def author_match(expected: Any, actual: Any) -> bool:
    """宽松比对姓名：支持全名、姓、带缩写首字母；中英文语序均可。"""
    ne, na = norm_name(expected), norm_name(actual)
    if not ne or not na:
        return False
    if ne == na:
        return True
    te, ta = ne.split(), na.split()
    if set(te) <= set(ta):
        return True
    # 姓氏位置启发式：西方姓名末词为姓，中文姓名首词为姓
    return te[-1] == ta[-1] or te[0] == ta[-1] or te[-1] == ta[0]


def journal_match(expected: Any, actual: Any) -> bool:
    ne, na = norm_title(expected), norm_title(actual)
    if not ne or not na:
        return False
    if ne == na:
        return True
    if (ne in na or na in ne) and min(len(ne), len(na)) / max(len(ne), len(na)) >= 0.6:
        return True
    return difflib.SequenceMatcher(None, ne, na).ratio() >= 0.88


def norm_doi(value: Any) -> str:
    if not value:
        return ""
    s = str(value).strip()
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", s, flags=re.I)
    s = re.sub(r"^doi:\s*", "", s, flags=re.I)
    m = _DOI_RE.search(s)
    if not m:
        return ""
    return m.group(0).rstrip(".,;)]}>\"'").strip()


def _to_int(value: Any) -> Optional[int]:
    try:
        if value is None or value == "":
            return None
        return int(str(value).strip()[:4])
    except (TypeError, ValueError):
        return None


def _extract_digits(value: Any) -> str:
    m = re.search(r"(\d+)\s*$", str(value or ""))
    return m.group(1) if m else ""


# ---------------------------------------------------------------------------
# 各来源记录归一化
# ---------------------------------------------------------------------------

def _norm_oa_location(loc: Any, source: str) -> Optional[Dict[str, str]]:
    if not isinstance(loc, dict):
        return None
    pdf = loc.get("url_for_pdf") or loc.get("pdf_url") or ""
    landing = loc.get("url") or loc.get("landing_page_url") or ""
    if not pdf and not landing:
        return None
    return {
        "pdf_url": pdf or "",
        "landing_page_url": landing or "",
        "license": loc.get("license") or "",
        "version": loc.get("version") or "",
        "host_type": loc.get("host_type") or "",
        "source": source,
    }


def openalex_abstract(inv: Any) -> str:
    if not isinstance(inv, dict) or not inv:
        return ""
    pos: List[Tuple[int, str]] = []
    for word, idxs in inv.items():
        if isinstance(idxs, list):
            pos.extend((int(i), word) for i in idxs if isinstance(i, int))
    pos.sort(key=lambda x: x[0])
    return clean_text(" ".join(w for _, w in pos))


def _openalex_record(w: Dict[str, Any]) -> Dict[str, Any]:
    loc = w.get("primary_location") or {}
    src = loc.get("source") or {}
    ids = w.get("ids") or {}
    oa = w.get("open_access") or {}
    best = _norm_oa_location(w.get("best_oa_location") or {}, "openalex")
    authors = []
    for a in w.get("authorships") or []:
        nm = ((a.get("author") or {}).get("display_name")) or ""
        if nm:
            authors.append(clean_text(nm))
    return {
        "source": "openalex",
        "title": clean_text(w.get("display_name") or w.get("title") or ""),
        "authors": authors,
        "year": _to_int(w.get("publication_year")),
        "journal": clean_text(src.get("display_name") or ""),
        "doi": norm_doi(w.get("doi") or ""),
        "type": w.get("type") or "",
        "abstract": openalex_abstract(w.get("abstract_inverted_index")),
        "cited_by": w.get("cited_by_count"),
        "url": loc.get("landing_page_url") or w.get("id") or "",
        "ids": {
            "openalex": str(w.get("id") or "").rsplit("/", 1)[-1],
            "pmid": _extract_digits(ids.get("pmid")),
            "pmcid": str(ids.get("pmcid") or "").rstrip("/").rsplit("/", 1)[-1],
        },
        "oa": {
            "is_oa": bool(oa.get("is_oa")),
            "oa_status": oa.get("oa_status") or "",
            "oa_url": oa.get("oa_url") or "",
            "best": best,
        },
    }


def _crossref_year(it: Dict[str, Any]) -> Optional[int]:
    for key in ("issued", "published-print", "published-online", "published", "created"):
        dp = (it.get(key) or {}).get("date-parts")
        if dp and dp[0] and dp[0][0]:
            return _to_int(dp[0][0])
    return None


def _crossref_record(it: Dict[str, Any]) -> Dict[str, Any]:
    titles = it.get("title") or []
    title = clean_text(titles[0]) if titles else ""
    authors = []
    for a in it.get("author") or []:
        family = clean_text(a.get("family") or "")
        given = clean_text(a.get("given") or "")
        nm = (given + " " + family).strip() if family else clean_text(a.get("name") or "")
        if nm:
            authors.append(nm)
    journal = ""
    ct = it.get("container-title") or []
    if ct:
        journal = clean_text(ct[0])
    elif (it.get("event") or {}).get("name"):
        journal = clean_text(it["event"]["name"])
    doi = norm_doi(it.get("DOI") or "")
    return {
        "source": "crossref",
        "title": title,
        "authors": authors,
        "year": _crossref_year(it),
        "journal": journal,
        "doi": doi,
        "type": it.get("type") or "",
        "abstract": clean_text(it.get("abstract") or ""),
        "cited_by": it.get("is-referenced-by-count"),
        "url": it.get("URL") or (f"https://doi.org/{doi}" if doi else ""),
        "publisher": clean_text(it.get("publisher") or ""),
        "ids": {
            "crossref": doi,
            "issn": (it.get("ISSN") or [""])[0] if it.get("ISSN") else "",
        },
    }


def _epmc_record(r: Dict[str, Any]) -> Dict[str, Any]:
    authors = []
    al = (r.get("authorList") or {}).get("author") or []
    for a in al:
        if isinstance(a, dict):
            nm = a.get("fullName") or ((a.get("firstName") or "") + " " + (a.get("lastName") or "")).strip()
            if nm:
                authors.append(clean_text(nm))
    if not authors and r.get("authorString"):
        authors = [clean_text(x) for x in str(r["authorString"]).rstrip(".").split(",") if x.strip()]
    doi = norm_doi(r.get("doi") or "")
    pmid = str(r.get("pmid") or "")
    pmcid = str(r.get("pmcid") or "")
    journal = clean_text(r.get("journalTitle") or "")
    if not journal and r.get("bookOrReportDetails"):
        journal = clean_text((r.get("bookOrReportDetails") or {}).get("publisher") or "")
    rid = r.get("id") or pmid
    url = f"https://europepmc.org/article/{r.get('source') or 'MED'}/{rid}" if rid else (f"https://doi.org/{doi}" if doi else "")
    return {
        "source": "europepmc",
        "title": clean_text(r.get("title") or ""),
        "authors": authors,
        "year": _to_int(r.get("pubYear")),
        "journal": journal,
        "doi": doi,
        "type": clean_text(r.get("pubType") or ""),
        "abstract": clean_text(r.get("abstractText") or ""),
        "cited_by": r.get("citedByCount"),
        "url": url,
        "ids": {"pmid": pmid, "pmcid": pmcid, "epmc_source": r.get("source") or ""},
        "is_open_access": r.get("isOpenAccess") or "",
    }


ATOM_NS = "{http://www.w3.org/2005/Atom}"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"
OPENSEARCH_NS = "{http://a9.com/-/spec/opensearch/1.1/}"


def build_arxiv_query(query: str) -> str:
    """普通关键词转为 arXiv all: 字段的 AND 检索；已含字段前缀或布尔词时原样使用。"""
    q = (query or "").strip()
    if not q:
        return ""
    if re.search(r"\b(?:all|ti|abs|au|cat|co|jr|rn|id):", q) or re.search(r"\b(?:AND|OR|ANDNOT|NOT)\b", q):
        return q
    tokens = re.findall(r'"[^"]+"|\S+', q)
    parts = ["all:" + t for t in tokens if t.upper() not in ("AND", "OR", "NOT", "ANDNOT")]
    return " AND ".join(parts) if parts else "all:" + q


def _parse_arxiv_feed(raw: bytes) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        raise SourceError("arxiv", "https://export.arxiv.org/api/query", f"XML 解析失败: {e}")
    total = root.findtext(OPENSEARCH_NS + "totalResults")
    recs: List[Dict[str, Any]] = []
    for entry in root.findall(ATOM_NS + "entry"):
        eid = (entry.findtext(ATOM_NS + "id") or "").strip()
        if "/api/errors" in eid:
            continue
        title = clean_text(entry.findtext(ATOM_NS + "title") or "")
        if not title:
            continue
        authors = [clean_text(a.findtext(ATOM_NS + "name") or "") for a in entry.findall(ATOM_NS + "author")]
        authors = [a for a in authors if a]
        published = (entry.findtext(ATOM_NS + "published") or "").strip()
        recs.append({
            "source": "arxiv",
            "title": title,
            "authors": authors,
            "year": _to_int(published[:4]) if published else None,
            "journal": clean_text(entry.findtext(ARXIV_NS + "journal_ref") or ""),
            "doi": norm_doi(entry.findtext(ARXIV_NS + "doi") or ""),
            "type": "preprint",
            "abstract": clean_text(entry.findtext(ATOM_NS + "summary") or ""),
            "cited_by": None,
            "url": eid,
            "ids": {"arxiv": eid.rsplit("/abs/", 1)[-1] if "/abs/" in eid else eid},
        })
    info = {"total": _to_int(total) if total else None}
    return recs, info


# ---------------------------------------------------------------------------
# 检索（search）
# ---------------------------------------------------------------------------

def search_openalex(query: str, cfg: Config, limit: int = 10, year_from: Optional[int] = None, year_to: Optional[int] = None) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    params: Dict[str, Any] = {
        "search": query,
        "per-page": max(1, min(int(limit), 50)),
        "mailto": cfg.mailto,
        "api_key": cfg.openalex_key,
    }
    filters = []
    if year_from:
        filters.append(f"from_publication_date:{int(year_from)}-01-01")
    if year_to:
        filters.append(f"to_publication_date:{int(year_to)}-12-31")
    if filters:
        params["filter"] = ",".join(filters)
    url = _with_params("https://api.openalex.org/works", params)
    data = http_get_json(url, cfg, "openalex")
    meta = data.get("meta") or {}
    info: Dict[str, Any] = {"total": meta.get("count"), "cost_usd": meta.get("cost_usd")}
    if not cfg.openalex_key:
        info["notice"] = "未配置 OPENALEX_API_KEY：使用共享免费预算（$0.10/天/IP）；免费 key 见 https://openalex.org/settings/api"
    elif meta.get("notice"):
        info["notice"] = str(meta.get("notice"))[:200]
    return [_openalex_record(w) for w in (data.get("results") or [])], info


def search_crossref(query: str, cfg: Config, limit: int = 10, year_from: Optional[int] = None, year_to: Optional[int] = None) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    params: Dict[str, Any] = {
        "query.bibliographic": query,
        "rows": max(1, min(int(limit), 100)),
        "mailto": cfg.mailto,
    }
    filters = []
    if year_from:
        filters.append(f"from-pub-date:{int(year_from)}-01-01")
    if year_to:
        filters.append(f"until-pub-date:{int(year_to)}-12-31")
    if filters:
        params["filter"] = ",".join(filters)
    url = _with_params("https://api.crossref.org/works", params)
    data = http_get_json(url, cfg, "crossref")
    msg = data.get("message") or {}
    return [_crossref_record(it) for it in (msg.get("items") or [])], {"total": msg.get("total-results")}


def search_europepmc(query: str, cfg: Config, limit: int = 10, year_from: Optional[int] = None, year_to: Optional[int] = None) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    q = query
    if year_from or year_to:
        yf = f"{int(year_from)}-01-01" if year_from else "1900-01-01"
        yt = f"{int(year_to)}-12-31" if year_to else "3000-12-31"
        q = f"({query}) AND (FIRST_PDATE:[{yf} TO {yt}])"
    params = {"query": q, "format": "json", "pageSize": max(1, min(int(limit), 100)), "resultType": "core"}
    url = _with_params("https://www.ebi.ac.uk/europepmc/webservices/rest/search", params)
    data = http_get_json(url, cfg, "europepmc")
    results = (data.get("resultList") or {}).get("result") or []
    return [_epmc_record(r) for r in results], {"total": _to_int(data.get("hitCount")) if data.get("hitCount") is not None else None}


def search_arxiv(query: str, cfg: Config, limit: int = 10, year_from: Optional[int] = None, year_to: Optional[int] = None) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    q = build_arxiv_query(query)
    if year_from or year_to:
        yf = f"{int(year_from)}01010000" if year_from else "199101010000"
        yt = f"{int(year_to)}12312359" if year_to else "300012312359"
        q = f"({q}) AND submittedDate:[{yf} TO {yt}]"
    params = {"search_query": q, "start": 0, "max_results": max(1, min(int(limit), 50))}
    url = _with_params("https://export.arxiv.org/api/query", params)
    raw, _final, _headers = http_get(url, cfg, "arxiv")
    return _parse_arxiv_feed(raw)


SEARCHERS: Dict[str, Callable[..., Tuple[List[Dict[str, Any]], Dict[str, Any]]]] = {
    "openalex": search_openalex,
    "crossref": search_crossref,
    "europepmc": search_europepmc,
    "arxiv": search_arxiv,
}


def _dedupe_records(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """按 DOI 合并多源结果；保留首次出现的记录，并合并来源列表与缺失字段。"""
    merged: List[Dict[str, Any]] = []
    index: Dict[str, Dict[str, Any]] = {}
    for rec in records:
        doi = (rec.get("doi") or "").lower()
        if doi and doi in index:
            existing = index[doi]
            if rec.get("source") and rec["source"] not in existing["sources"]:
                existing["sources"].append(rec["source"])
            for field in ("abstract", "journal", "year", "doi"):
                if not existing.get(field) and rec.get(field):
                    existing[field] = rec[field]
            continue
        item = dict(rec)
        item["sources"] = [rec.get("source")] if rec.get("source") else []
        merged.append(item)
        if doi:
            index[doi] = item
    return merged


# ---------------------------------------------------------------------------
# DOI 回查与字段级核验（verify）
# ---------------------------------------------------------------------------

def _crossref_doi_url(doi: str, cfg: Config) -> str:
    return _with_params("https://api.crossref.org/works/" + quote(doi, safe="/"), {"mailto": cfg.mailto})


def _openalex_doi_url(doi: str, cfg: Config) -> str:
    return _with_params(
        "https://api.openalex.org/works/" + quote("https://doi.org/" + doi, safe="/:"),
        {"mailto": cfg.mailto, "api_key": cfg.openalex_key},
    )


def _fetch_crossref_doi(doi: str, cfg: Config) -> Dict[str, Any]:
    url = _crossref_doi_url(doi, cfg)
    data = http_get_json(url, cfg, "crossref")
    it = (data or {}).get("message") or {}
    if not it.get("DOI"):
        raise SourceError("crossref", url, "响应缺少 DOI 字段", status=404)
    return _crossref_record(it)


def _openalex_doi_raw(doi: str, cfg: Config) -> Dict[str, Any]:
    url = _openalex_doi_url(doi, cfg)
    data = http_get_json(url, cfg, "openalex")
    if not isinstance(data, dict) or not (data.get("id") or data.get("doi")):
        raise SourceError("openalex", url, "记录为空", status=404)
    return data


def _fetch_openalex_doi(doi: str, cfg: Config) -> Dict[str, Any]:
    return _openalex_record(_openalex_doi_raw(doi, cfg))


def compare_record(rec: Dict[str, Any], expected: Dict[str, Any]) -> Dict[str, Any]:
    """按期望字段比对一条来源记录。

    返回 status:
      verified      = 所有提供的期望字段均匹配
      mismatch      = 题名/首位作者/年份存在硬性不符
      manual_needed = 硬性字段通过，但期刊名缺失或不一致（可能为缩写/预印本），需人工确认
    """
    fields: Dict[str, Any] = {}
    hard_mismatch = False
    manual = False
    for name in ("title", "first_author", "year", "journal"):
        exp = expected.get(name)
        if exp in (None, ""):
            continue
        if name == "title":
            actual = rec.get("title") or ""
            sim = title_similarity(str(exp), actual)
            st = "match" if sim >= 0.90 else "mismatch"
            fields[name] = {"status": st, "similarity": sim, "expected": exp, "actual": actual}
            if st == "mismatch":
                hard_mismatch = True
        elif name == "first_author":
            actual = (rec.get("authors") or [""])[0] if rec.get("authors") else ""
            st = "match" if author_match(str(exp), actual) else "mismatch"
            fields[name] = {"status": st, "expected": exp, "actual": actual}
            if st == "mismatch":
                hard_mismatch = True
        elif name == "year":
            actual = rec.get("year")
            try:
                exp_i: Optional[int] = int(str(exp)[:4])
            except (TypeError, ValueError):
                exp_i = None
            st = "match" if (exp_i is not None and actual is not None and int(actual) == exp_i) else "mismatch"
            fields[name] = {"status": st, "expected": exp, "actual": actual}
            if st == "mismatch":
                hard_mismatch = True
        elif name == "journal":
            actual = rec.get("journal") or ""
            if not actual:
                note = "来源为预印本或无期刊出版信息" if rec.get("type") in ("preprint", "posted-content", "posted_content") else "来源无期刊信息"
                fields[name] = {"status": "mismatch", "expected": exp, "actual": actual, "note": note}
                manual = True
            elif journal_match(str(exp), actual):
                fields[name] = {"status": "match", "expected": exp, "actual": actual}
            else:
                fields[name] = {"status": "mismatch", "expected": exp, "actual": actual, "note": "期刊名不一致（可能是缩写或版本差异），需人工确认"}
                manual = True
    if hard_mismatch:
        status = "mismatch"
    elif manual:
        status = "manual_needed"
    else:
        status = "verified"
    return {"status": status, "fields": fields}


def verify_doi(identifier: str, cfg: Config, expected: Optional[Dict[str, Any]] = None, compact: bool = False) -> Dict[str, Any]:
    """按 DOI 回查 Crossref 与 OpenAlex，可给出期望字段做逐字段核验。"""
    doi = norm_doi(identifier)
    expected = {k: v for k, v in (expected or {}).items() if v not in (None, "")}
    method = "expected_field_check" if expected else "identifier_lookup"
    notes: List[str] = []
    if not doi:
        return {
            "input": identifier, "doi": "", "status": "not_found", "method": method,
            "expected": expected, "consensus": {}, "sources": {}, "notes": ["无法解析为 DOI"],
        }
    sources: Dict[str, Any] = {}
    records: Dict[str, Dict[str, Any]] = {}
    for name, fetcher in (("crossref", _fetch_crossref_doi), ("openalex", _fetch_openalex_doi)):
        try:
            rec = fetcher(doi, cfg)
            records[name] = rec
            if expected:
                ev = compare_record(rec, expected)
                entry: Dict[str, Any] = {"status": ev["status"], "fields": ev["fields"]}
            else:
                entry = {
                    "status": "found",
                    "title": rec.get("title"), "journal": rec.get("journal"),
                    "year": rec.get("year"), "type": rec.get("type"),
                }
            if not compact:
                entry["record"] = rec
            sources[name] = entry
        except SourceError as e:
            st = "not_found" if e.status == 404 else "unavailable"
            sources[name] = {"status": st, "error": e.message}
            if st == "unavailable":
                notes.append(f"{name} 不可用: {e.message}")
    statuses = [s["status"] for s in sources.values()]
    if expected:
        if any(s == "mismatch" for s in statuses):
            status = "mismatch"
        elif any(s == "verified" for s in statuses):
            status = "verified"
        elif any(s == "manual_needed" for s in statuses):
            status = "manual_needed"
        elif any(s == "not_found" for s in statuses) and all(s in ("not_found", "unavailable") for s in statuses):
            status = "not_found"
        else:
            status = "manual_needed"
        if any(s == "unavailable" for s in statuses):
            notes.append("部分来源不可用，结论仅基于可用来源")
    else:
        found_recs = [records[n] for n, s in sources.items() if s["status"] == "found"]
        if not found_recs:
            status = "not_found" if any(s == "not_found" for s in statuses) else "manual_needed"
        else:
            disagree = False
            for i in range(len(found_recs)):
                for j in range(i + 1, len(found_recs)):
                    if title_similarity(found_recs[i].get("title", ""), found_recs[j].get("title", "")) < 0.75:
                        disagree = True
            if disagree:
                status = "mismatch"
                notes.append("不同来源题名差异较大，需人工核对")
            elif all(r.get("type") in ("preprint", "posted-content", "posted_content") for r in found_recs):
                status = "manual_needed"
                notes.append("来源仅见预印本记录，无期刊出版信息，需人工确认")
            else:
                status = "verified"
            if len(found_recs) == 1:
                notes.append("仅单一来源返回记录，建议用第二来源或出版社页面复核")
            if not expected:
                notes.append("未提供期望字段：本次仅核验 DOI 存在性与多源一致性，未比对题名/作者/年份")
    base = records.get("crossref") or records.get("openalex") or {}
    authors = base.get("authors") or []
    consensus = {
        "title": base.get("title", ""),
        "first_author": authors[0] if authors else "",
        "authors": authors[:5],
        "year": base.get("year"),
        "journal": base.get("journal", ""),
        "type": base.get("type", ""),
        "doi": base.get("doi") or doi,
    }
    return {
        "input": identifier, "doi": doi, "status": status, "method": method,
        "expected": expected, "consensus": consensus, "sources": sources, "notes": notes,
    }


# ---------------------------------------------------------------------------
# BibTeX 解析与 --bib 批量核验
# ---------------------------------------------------------------------------

_BIB_FIELD_RE = re.compile(
    r"([A-Za-z][A-Za-z0-9_\-]*)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\"(?:[^\"\\]|\\.)*\"|[^,\n]+)",
    re.S,
)


def _parse_bib_fields(body: str) -> Dict[str, str]:
    fields: Dict[str, str] = {}
    for m in _BIB_FIELD_RE.finditer(body):
        name = m.group(1).lower()
        val = m.group(2).strip()
        if val.startswith("{") and val.endswith("}"):
            val = val[1:-1]
        elif val.startswith('"') and val.endswith('"'):
            val = val[1:-1]
        val = clean_text(val.replace("{", "").replace("}", ""))
        if name not in fields:
            fields[name] = val
    return fields


def parse_bib_entries(text: str) -> List[Dict[str, Any]]:
    """轻量 BibTeX 解析：返回 [{key, type, fields}]；忽略 @string/@comment/@preamble。"""
    entries: List[Dict[str, Any]] = []
    pos, n = 0, len(text)
    while pos < n:
        m = re.search(r"@\s*([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,", text[pos:])
        if not m:
            break
        etype = m.group(1).lower()
        key = m.group(2).strip()
        start = pos + m.end()
        depth, j = 1, start
        while j < n and depth > 0:
            ch = text[j]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            j += 1
        body = text[start:j - 1]
        pos = j
        if etype in BIB_SKIP_TYPES:
            continue
        entries.append({"key": key, "type": etype, "fields": _parse_bib_fields(body)})
    return entries


def first_author_from_bib(author_field: str) -> str:
    s = (author_field or "").strip()
    if not s:
        return ""
    first = re.split(r"\s+and\s+", s, maxsplit=1)[0].strip().strip("{}").strip()
    if not first:
        return ""
    if "," in first:
        return first.split(",", 1)[0].strip()
    return first


def verify_bib_text(text: str, cfg: Config, source_name: str = "references.bib") -> Dict[str, Any]:
    """逐条核验 BibTeX 中带 DOI 的条目（compact 输出，适合脚本与 check_refs --online）。"""
    entries = parse_bib_entries(text)
    items: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {}
    missing_doi: List[str] = []
    for ent in entries:
        f = ent["fields"]
        key = ent["key"]
        doi = norm_doi(f.get("doi") or "")
        if not doi:
            missing_doi.append(key)
            counts["missing_doi"] = counts.get("missing_doi", 0) + 1
            items.append({"key": key, "doi": "", "status": "missing_doi", "issues": {}})
            continue
        expected: Dict[str, Any] = {}
        if f.get("title"):
            expected["title"] = f["title"]
        fa = first_author_from_bib(f.get("author") or "")
        if fa:
            expected["first_author"] = fa
        yr = f.get("year") or (f.get("date") or "")[:4]
        if yr:
            expected["year"] = yr
        jr = f.get("journal") or f.get("booktitle") or ""
        if jr:
            expected["journal"] = jr
        res = verify_doi(doi, cfg, expected, compact=True)
        counts[res["status"]] = counts.get(res["status"], 0) + 1
        issues: Dict[str, Any] = {}
        for sname, sinfo in res["sources"].items():
            if sinfo.get("status") in ("not_found", "unavailable"):
                issues[sname] = {"status": sinfo["status"], "error": sinfo.get("error", "")}
            for fname, fval in (sinfo.get("fields") or {}).items():
                if fval.get("status") != "match":
                    issues[f"{sname}.{fname}"] = fval
        items.append({
            "key": key, "doi": doi, "status": res["status"], "expected": expected,
            "consensus": res["consensus"], "issues": issues, "notes": res["notes"],
        })
    summary = {"total": len(entries), "counts": counts, "missing_doi": missing_doi}
    return {"source": source_name, "summary": summary, "items": items}


# ---------------------------------------------------------------------------
# 合法 OA 定位（oa）与下载（download）
# ---------------------------------------------------------------------------

def _unpaywall_lookup(doi: str, cfg: Config) -> Dict[str, Any]:
    if not cfg.unpaywall_email:
        raise SourceError("unpaywall", "https://api.unpaywall.org", "未配置 UNPAYWALL_EMAIL 或 LIT_MAILTO，已跳过")
    url = _with_params("https://api.unpaywall.org/v2/" + quote(doi, safe="/"), {"email": cfg.unpaywall_email})
    return http_get_json(url, cfg, "unpaywall")


def _pmc_lookup(doi: str, cfg: Config) -> Optional[Dict[str, str]]:
    url = _with_params(
        "https://www.ncbi.nlm.nih.gov/pmc/utils/idconv/v1.0/",
        {"ids": doi, "format": "json", "tool": "review-paper-agent", "email": cfg.ncbi_email},
    )
    data = http_get_json(url, cfg, "pmc")
    recs = data.get("records") or []
    if not recs:
        return None
    r = recs[0] or {}
    pmcid = r.get("pmcid") or ""
    if not pmcid or r.get("status") == "error":
        return None
    return {
        "pmcid": pmcid,
        "pmid": str(r.get("pmid") or ""),
        "url": f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/",
    }


def lookup_oa(identifier: str, cfg: Config) -> Dict[str, Any]:
    """查询合法 OA 位置：Unpaywall（优先）+ OpenAlex + PMC ID Converter。"""
    doi = norm_doi(identifier)
    out: Dict[str, Any] = {
        "input": identifier, "doi": doi, "is_oa": False, "oa_status": "",
        "best": None, "locations": [], "pmc": None, "sources": {},
    }
    if not doi:
        out["sources"]["error"] = {"status": "error", "error": "无法解析为 DOI"}
        return out
    up_best: Optional[Dict[str, str]] = None
    oa_best: Optional[Dict[str, str]] = None
    all_locs: List[Dict[str, str]] = []

    try:
        up = _unpaywall_lookup(doi, cfg)
        up_best = _norm_oa_location(up.get("best_oa_location") or {}, "unpaywall")
        ulocs = [x for x in (_norm_oa_location(l, "unpaywall") for l in (up.get("oa_locations") or [])) if x]
        out["sources"]["unpaywall"] = {
            "status": "ok", "is_oa": bool(up.get("is_oa")), "oa_status": up.get("oa_status") or "",
            "best": up_best, "count": len(ulocs),
        }
        out["is_oa"] = out["is_oa"] or bool(up.get("is_oa"))
        out["oa_status"] = out["oa_status"] or (up.get("oa_status") or "")
        if up_best:
            all_locs.append(up_best)
        all_locs.extend(ulocs)
    except SourceError as e:
        hint = "（请检查 UNPAYWALL_EMAIL 是否为真实邮箱）" if e.status == 422 else ""
        out["sources"]["unpaywall"] = {"status": "unavailable", "error": e.message + hint}

    try:
        w = _openalex_doi_raw(doi, cfg)
        oa = w.get("open_access") or {}
        oa_best = _norm_oa_location(w.get("best_oa_location") or {}, "openalex")
        olocs = [x for x in (_norm_oa_location(l, "openalex") for l in (w.get("locations") or [])) if x]
        out["sources"]["openalex"] = {
            "status": "ok", "is_oa": bool(oa.get("is_oa")), "oa_status": oa.get("oa_status") or "",
            "best": oa_best, "count": len(olocs),
        }
        out["is_oa"] = out["is_oa"] or bool(oa.get("is_oa"))
        out["oa_status"] = out["oa_status"] or (oa.get("oa_status") or "")
        if oa_best:
            all_locs.append(oa_best)
        all_locs.extend(olocs)
    except SourceError as e:
        out["sources"]["openalex"] = {"status": "unavailable", "error": e.message}

    try:
        pmc = _pmc_lookup(doi, cfg)
        out["sources"]["pmc"] = {"status": "ok", "found": bool(pmc)}
        out["pmc"] = pmc
        if pmc:
            all_locs.append({
                "pdf_url": "", "landing_page_url": pmc["url"], "license": "",
                "version": "", "host_type": "repository", "source": "pmc",
            })
    except SourceError as e:
        out["sources"]["pmc"] = {"status": "unavailable", "error": e.message}

    # 去重
    seen = set()
    locations: List[Dict[str, str]] = []
    for loc in all_locs:
        key = (loc.get("pdf_url") or "") + "|" + (loc.get("landing_page_url") or "")
        if key in seen:
            continue
        seen.add(key)
        locations.append(loc)
    out["locations"] = locations

    # 最佳位置：优先带 PDF 的（Unpaywall 优先，其次 OpenAlex），否则退回任意 landing 页
    candidates = [up_best, oa_best] + locations
    best = None
    for cand in candidates:
        if cand and cand.get("pdf_url"):
            best = cand
            break
    if best is None:
        for cand in candidates:
            if cand and (cand.get("pdf_url") or cand.get("landing_page_url")):
                best = cand
                break
    out["best"] = best
    return out


def _safe_name(value: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", (value or "").strip())
    return s.strip("._") or "paper"


def _is_private_host(host: str) -> bool:
    h = (host or "").lower().strip("[]")
    if not h or h == "localhost" or h.endswith(".local") or h.endswith(".internal"):
        return True
    try:
        ip = ipaddress.ip_address(h)
        return bool(ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_unspecified or ip.is_multicast)
    except ValueError:
        return False


def download_oa_pdf(
    identifier: str, out_dir: str, cfg: Config, name: Optional[str] = None, force: bool = False
) -> Dict[str, Any]:
    """只下载 OA 来源给出的 PDF 链接；校验 HTTPS、主机与 %PDF- 文件头；同时写入来源审计 JSON。"""
    doi = norm_doi(identifier)
    info = lookup_oa(identifier, cfg)
    best = info.get("best") or {}
    pdf_url = best.get("pdf_url") or ""
    if not pdf_url:
        return {
            "ok": False, "error": "no_oa_pdf", "doi": doi,
            "message": "未找到合法 OA PDF 链接（不绕过付费墙；请改用机构订阅等人工渠道获取）",
            "oa": info,
        }
    parsed = urlparse(pdf_url)
    if parsed.scheme != "https":
        return {"ok": False, "error": "insecure_url", "doi": doi, "message": f"OA PDF 链接不是 HTTPS，拒绝下载: {pdf_url}", "oa": info}
    if _is_private_host(parsed.hostname or ""):
        return {"ok": False, "error": "unsafe_host", "doi": doi, "message": f"拒绝下载内网/本机地址: {pdf_url}", "oa": info}

    out = Path(out_dir).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    base = _safe_name(name or doi.replace("/", "_"))
    pdf_path = out / (base + ".pdf")
    source_path = out / (base + ".source.json")
    if pdf_path.exists() and not force:
        return {"ok": False, "error": "file_exists", "doi": doi, "path": str(pdf_path), "message": "文件已存在（如需覆盖请加 --force）"}

    try:
        data, final_url, headers = http_get(
            pdf_url, cfg, "download", timeout=60.0,
            headers={"Accept": "application/pdf,*/*"}, retries=1, max_bytes=MAX_PDF_BYTES,
        )
    except SourceError as e:
        return {"ok": False, "error": "download_failed", "doi": doi, "url": pdf_url, "message": e.message}

    if not data.startswith(b"%PDF-"):
        ctype = ""
        for k, v in (headers or {}).items():
            if k.lower() == "content-type":
                ctype = v
        return {
            "ok": False, "error": "not_pdf", "doi": doi, "url": pdf_url,
            "message": f"响应不是 PDF（Content-Type: {ctype or '未知'}），未保存；可能需要登录或返回了 HTML 页面",
        }

    pdf_path.write_bytes(data)
    record = {
        "doi": doi, "file": pdf_path.name, "pdf_url": pdf_url, "final_url": final_url,
        "license": best.get("license") or "", "version": best.get("version") or "",
        "host_type": best.get("host_type") or "", "source": best.get("source") or "",
        "retrieved_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
    }
    source_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "ok": True, "doi": doi, "path": str(pdf_path), "source_json": str(source_path),
        "sha256": record["sha256"], "bytes": record["bytes"], "license": record["license"],
        "version": record["version"], "source": record["source"], "final_url": final_url,
    }


# ---------------------------------------------------------------------------
# 中文商业库题录（CNKI 知网空间）与题录文件导入
# ---------------------------------------------------------------------------

CNKI_SEARCH_PAGE = "https://search.cnki.com.cn/Search/Result"
CNKI_SEARCH_API = "https://search.cnki.com.cn/api/search/listresult"
CNKI_WAP_DETAIL = "https://wap.cnki.net/touch/web/Journal/Article/{cnki_id}.html"
CNKI_DESKTOP_DETAIL = "https://www.cnki.com.cn/Article/CJFDTOTAL-{cnki_id}.htm"
CNKI_HIGHLIGHT_RE = re.compile(r"~#@(.*?)@#~", re.S)
CNKI_FIELDS = {
    "theme": "Theme",
    "title": "Title",
    "keyword": "KeyWd",
    "author": "Author",
    "journal": "Originate",
    "abstract": "Summary",
    "affiliation": "Unit",
}
CNKI_TYPE_NAMES = {
    "CJFD": "期刊论文",
    "CPFD": "会议论文",
    "CCND": "报纸",
    "CDMD": "学位论文",
    "IPFD": "专利",
    "SCPD": "标准",
    "CJFN": "期刊",
}
CNKI_ABSTRACT_PREVIEW_CHARS = 120


def cnki_clean(value: Any) -> str:
    """清理知网检索结果中的高亮标记（~#@词@#~）、HTML 与多余空白。"""
    s = CNKI_HIGHLIGHT_RE.sub(r"\1", str(value or ""))
    s = clean_text(s)
    return s.replace("\u3000", " ").strip()


def _split_cnki_list(value: Any) -> List[str]:
    return [x.strip() for x in re.split(r"[;；]", str(value or "")) if x.strip()]


def _extract_year(value: Any) -> Optional[int]:
    m = re.search(r"(19|20)\d{2}", str(value or ""))
    return int(m.group(0)) if m else None


def _cnki_abstract(summary: Any) -> Tuple[str, bool]:
    text = cnki_clean(summary)
    truncated = bool(re.search(r"(\.\.\.|…)\s*$", text)) or len(text) >= CNKI_ABSTRACT_PREVIEW_CHARS
    text = re.sub(r"(\.\.\.|…)+\s*$", "", text).strip()
    return text, truncated


def _cnki_record(item: Dict[str, Any]) -> Dict[str, Any]:
    cnki_id = str(item.get("fileName") or "").strip()
    db_type = str(item.get("dbType") or "").strip().upper()
    db_name = str(item.get("dbName") or "").strip()
    abstract, truncated = _cnki_abstract(item.get("summary"))
    authors = _split_cnki_list(item.get("author"))
    keywords = _split_cnki_list(item.get("keyWord"))
    journal = cnki_clean(item.get("originate"))
    date = cnki_clean(item.get("publishTime"))
    year = _extract_year(item.get("year") or date)
    issue = cnki_clean(item.get("period"))
    url = CNKI_DESKTOP_DETAIL.format(cnki_id=cnki_id) if (cnki_id and db_type == "CJFD") else ""
    wap_url = CNKI_WAP_DETAIL.format(cnki_id=cnki_id) if (cnki_id and db_type == "CJFD") else ""
    return {
        "source": "cnki",
        "title": cnki_clean(item.get("title")),
        "authors": authors,
        "affiliations": [],
        "journal": journal,
        "date": date,
        "year": year,
        "volume": "",
        "issue": issue,
        "keywords": keywords,
        "abstract": abstract,
        "abstract_truncated": truncated,
        "abstract_chars": len(abstract),
        "abstract_kind": "preview",
        "type": cnki_clean(item.get("arcitleType")) or CNKI_TYPE_NAMES.get(db_type, db_type),
        "db_type": db_type,
        "db_name": db_name,
        "cnki_id": cnki_id,
        "url": url,
        "wap_url": wap_url,
        "detail_status": "not_requested",
        "detail_error": "",
        "download_count": item.get("downloadCount"),
        "cited_count": item.get("quoteCount"),
    }


def _cnki_search_params(query: str, field: str, limit: int, year_from: Optional[int], year_to: Optional[int]) -> Dict[str, str]:
    q = (query or "").strip()
    params = {
        "searchType": "QuickSearch", "ArticleType": "0", "ReSearch": "",
        "ParamIsNullOrEmpty": "false", "Islegal": "true",
        "Content": q, "Theme": q, "Title": "", "KeyWd": "", "Author": "",
        "SearchFund": "", "Originate": "", "Summary": "", "PublishTimeBegin": "",
        "PublishTimeEnd": "", "MapNumber": "", "Name": "", "Issn": "", "Cn": "",
        "Unit": "", "Public": "", "Boss": "", "FirstBoss": "", "Catalog": "",
        "Reference": "", "Speciality": "", "Type": "", "Subject": "",
        "SpecialityCode": "", "UnitCode": "", "Year": "", "AcefuthorFilter": "",
        "BossCode": "", "Fund": "", "Level": "", "Elite": "", "Organization": "",
        "Order": "1", "Page": "1", "PageIndex": "1", "ExcludeField": "", "ZtCode": "",
    }
    if field != "all":
        params["searchType"] = "MulityTermsSearch"
        params["Content"] = ""
        params["Theme"] = ""
        params[CNKI_FIELDS[field]] = q
    if year_from:
        params["PublishTimeBegin"] = f"{int(year_from)}-01-01"
    if year_to:
        params["PublishTimeEnd"] = f"{int(year_to)}-12-31"
    return params


def _cnki_open(opener: Any, url: str, cfg: Config, source: str, data: Optional[bytes] = None,
               headers: Optional[Dict[str, str]] = None, timeout: Optional[float] = None) -> Tuple[bytes, str]:
    host = urlparse(url).hostname or ""
    hdrs = {
        "User-Agent": cfg.user_agent,
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    }
    if data is not None:
        hdrs["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
        hdrs["X-Requested-With"] = "XMLHttpRequest"
        hdrs["Accept"] = "application/json, text/javascript, */*; q=0.01"
    if headers:
        hdrs.update(headers)
    _limiter_for(host).wait()
    req = Request(url, data=data, headers=hdrs, method="POST" if data is not None else "GET")
    try:
        with opener.open(req, timeout=timeout or cfg.timeout) as resp:
            return resp.read(), resp.geturl()
    except HTTPError as e:
        hint = "（可能触发访问限制，请稍后重试或改人工检索）" if e.code in (403, 429, 503) else ""
        raise SourceError(source, url, f"HTTP {e.code}{hint}", status=e.code)
    except (URLError, TimeoutError, socket.timeout, OSError) as e:
        raise SourceError(source, url, f"网络错误: {e}")


def _looks_blocked(text: str, final_url: str = "") -> bool:
    low = (final_url or "").lower()
    if "/verify" in low or "captcha" in low:
        return True
    return any(k in text for k in ("安全验证", "请完成安全验证", "验证码", "访问验证", "fault filter abort"))


def cnki_detail(cnki_id: str, cfg: Config, opener: Any) -> Dict[str, Any]:
    """读取手机知网公开详情页：作者单位、关键词、期刊/年/期与摘要预览。"""
    url = CNKI_WAP_DETAIL.format(cnki_id=cnki_id)
    try:
        raw, final_url = _cnki_open(opener, url, cfg, "cnki-detail")
    except SourceError as e:
        status = "blocked" if e.status in (403, 429, 503) else "unavailable"
        return {"status": status, "error": e.message}
    text = raw.decode("utf-8", errors="replace")
    if _looks_blocked(text, final_url):
        return {"status": "blocked", "error": "触发 CNKI 安全验证（未尝试绕过）"}

    title = _first_group(r'<div class="c-card__title2">(.*?)</div>', text)
    block = _first_html(r'<div class="c-card__author">(.*?)</div>', text)
    affiliations = [cnki_clean(x).strip("；; ") for x in re.findall(r'<a[^>]+href="[^"]*?/Organization/List/[^"]*"[^>]*>(.*?)</a>', block, re.S)]
    authors = []
    for href, name in re.findall(r'<a[^>]+href="([^"]*?/Scholar/Index/[^"]*)"[^>]*>(.*?)</a>', block, re.S):
        clean_name = cnki_clean(name)
        if not clean_name:
            m = re.search(r"[?&]name=([^&]+)", href)
            clean_name = unquote(m.group(1)) if m else ""
        if clean_name:
            authors.append(clean_name)
    abstract = _first_group(r'<div class="c-card__aritcle">(.*?)</div>', text)
    abstract_text, abstract_truncated = _cnki_abstract(abstract)
    keywords: List[str] = []
    m = re.search(r'关键词[:：]\s*</div>\s*<div[^>]*class="c-card__paper-content[^"]*"[^>]*>(.*?)</div>', text, re.S)
    if m:
        keywords = [cnki_clean(x).strip("；;，, ") for x in re.findall(r"<a[^>]*>(.*?)</a>", m.group(1), re.S) if cnki_clean(x)]
    journal = _first_group(r'<div class="c-book__title">(.*?)</div>', text)
    issue_text = _first_group(r'<div class="c-book__time">(.*?)</div>', text)
    issue = ""
    m = re.search(r"\d{4}\s*年\s*([^\s<]+?)\s*期", issue_text)
    if m:
        issue = cnki_clean(m.group(1))
    return {
        "status": "ok",
        "title": title,
        "authors": authors,
        "affiliations": affiliations,
        "journal": journal,
        "issue": issue,
        "abstract": abstract_text,
        "abstract_truncated": abstract_truncated,
        "keywords": keywords,
        "detail_url": final_url,
    }


def _first_group(pattern: str, text: str) -> str:
    m = re.search(pattern, text or "", re.S)
    return cnki_clean(m.group(1)) if m else ""


def _first_html(pattern: str, text: str) -> str:
    m = re.search(pattern, text or "", re.S)
    return m.group(1) if m else ""


def cnki_search(
    query: str,
    cfg: Config,
    field: str = "theme",
    limit: int = 10,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
    detail: bool = False,
    detail_limit: int = 3,
) -> Dict[str, Any]:
    """查询知网空间公开题录页。只做单页、低频、最多 20 条的元数据查询。"""
    if field not in CNKI_FIELDS and field != "all":
        raise SourceError("cnki", CNKI_SEARCH_PAGE, f"不支持的字段: {field}")
    limit = min(max(int(limit), 1), 20)
    detail_limit = min(max(int(detail_limit), 0), limit)
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    page_url = CNKI_SEARCH_PAGE + "?" + urlencode({"content": query})
    raw, final_url = _cnki_open(opener, page_url, cfg, "cnki")
    if _looks_blocked(raw.decode("utf-8", errors="replace"), final_url):
        raise SourceError("cnki", page_url, "触发 CNKI 安全验证（未尝试绕过）；请稍后重试或改人工检索", status=403)

    params = _cnki_search_params(query, field, limit, year_from, year_to)
    body = urlencode(params).encode("utf-8")
    raw, final_url = _cnki_open(
        opener, CNKI_SEARCH_API, cfg, "cnki", data=body,
        headers={"Referer": page_url},
    )
    text = raw.decode("utf-8-sig", errors="replace")
    if _looks_blocked(text, final_url):
        raise SourceError("cnki", CNKI_SEARCH_API, "触发 CNKI 安全验证（未尝试绕过）；请稍后重试或改人工检索", status=403)
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        raise SourceError("cnki", CNKI_SEARCH_API, "响应不是 JSON（可能被限流或改版）")
    if not isinstance(obj, dict):
        raise SourceError("cnki", CNKI_SEARCH_API, "响应结构异常")

    items = obj.get("articleList") or []
    records = [_cnki_record(x) for x in items[:limit] if isinstance(x, dict)]
    warnings = [
        "CNKI 公开题录页只提供约 128 字摘要预览；完整摘要与全文需机构订阅或人工获取。",
        "摘要片段不能作为数据提取依据；引用具体数据、工艺参数或性能指标必须回原文核实。",
    ]
    detail_blocked = False
    if detail and records:
        for rec in records[:detail_limit]:
            if not rec.get("cnki_id") or rec.get("db_type") != "CJFD":
                rec["detail_status"] = "unsupported"
                continue
            if detail_blocked:
                rec["detail_status"] = "skipped_blocked"
                continue
            info = cnki_detail(rec["cnki_id"], cfg, opener)
            rec["detail_status"] = info.get("status", "unavailable")
            rec["detail_error"] = info.get("error", "")
            if info.get("status") == "ok":
                rec["affiliations"] = info.get("affiliations") or rec["affiliations"]
                if info.get("authors"):
                    rec["authors"] = info["authors"]
                if info.get("keywords"):
                    rec["keywords"] = info["keywords"]
                if info.get("issue"):
                    rec["issue"] = info["issue"]
                if info.get("journal"):
                    rec["journal"] = info["journal"]
                if info.get("abstract") and len(info["abstract"]) > len(rec.get("abstract") or ""):
                    rec["abstract"] = info["abstract"]
                    rec["abstract_truncated"] = info.get("abstract_truncated", True)
                    rec["abstract_chars"] = len(rec["abstract"])
                rec["detail_url"] = info.get("detail_url", rec.get("wap_url", ""))
            elif info.get("status") == "blocked":
                detail_blocked = True
                warnings.append("详情页触发 CNKI 安全验证，已停止后续详情请求；作者单位可能缺失。")
    status = "partial" if detail_blocked else "ok"
    return {
        "command": "cnki",
        "generated_at": _utc_now(),
        "source": "cnki",
        "channel": "search.cnki.com.cn（知网空间公开题录页）",
        "query": query,
        "field": field,
        "filters": {"year_from": year_from, "year_to": year_to, "limit": limit, "detail": bool(detail)},
        "status": status,
        "total": obj.get("totalCount"),
        "returned": len(records),
        "records": records,
        "warnings": warnings,
        "notes": [
            "仅获取题录与摘要预览；不登录、不绕过验证码、不下载全文。",
            "遇 403/验证页立即停止；请勿连续翻页或批量调用。",
            "作者单位仅来自可选详情页；未取得时留空，不得凭记忆补全。",
        ],
    }


def search_google_scholar(
    query: str, cfg: Config, limit: int = 10,
    year_from: Optional[int] = None, year_to: Optional[int] = None, hl: str = "zh-CN",
) -> Dict[str, Any]:
    """Google Scholar 无官方 API；仅通过 SerpAPI（用户自备 key）查询。"""
    if not cfg.serpapi_key:
        raise SourceError("google_scholar", "https://serpapi.com/", "未配置 SERPAPI_KEY；不直接抓取 Google Scholar（会触发验证码且违反其条款）")
    limit = min(max(int(limit), 1), 20)
    params: Dict[str, Any] = {
        "engine": "google_scholar", "q": query, "hl": hl, "num": limit, "api_key": cfg.serpapi_key,
    }
    if year_from:
        params["as_ylo"] = int(year_from)
    if year_to:
        params["as_yhi"] = int(year_to)
    url = _with_params("https://serpapi.com/search.json", params)
    try:
        obj = http_get_json(url, cfg, "google_scholar")
    except SourceError as e:
        msg = e.message.replace(cfg.serpapi_key, "***") if cfg.serpapi_key else e.message
        raise SourceError("google_scholar", "https://serpapi.com/search.json", msg, status=e.status)
    if isinstance(obj, dict) and obj.get("error"):
        raise SourceError("google_scholar", "https://serpapi.com/search.json", str(obj["error"]))
    records: List[Dict[str, Any]] = []
    for item in (obj.get("organic_results") or [])[:limit]:
        pub = item.get("publication_info") or {}
        authors = [a.get("name", "").strip() for a in (pub.get("authors") or []) if isinstance(a, dict) and a.get("name")]
        summary = cnki_clean(pub.get("summary"))
        year = _extract_year(summary)
        cited = 0
        inline = item.get("inline_links") or {}
        if isinstance(inline.get("cited_by"), dict):
            cited = inline["cited_by"].get("total") or 0
        records.append({
            "source": "google_scholar",
            "via": "serpapi",
            "title": cnki_clean(item.get("title")),
            "authors": authors,
            "affiliations": [],
            "journal": summary,
            "year": year,
            "abstract": cnki_clean(item.get("snippet")),
            "abstract_kind": "snippet",
            "abstract_truncated": True,
            "keywords": [],
            "doi": "",
            "url": item.get("link") or "",
            "cited_by": cited,
        })
    return {
        "command": "scholar",
        "generated_at": _utc_now(),
        "source": "google_scholar",
        "via": "serpapi",
        "query": query,
        "filters": {"year_from": year_from, "year_to": year_to, "limit": limit},
        "status": "ok",
        "count": len(records),
        "records": records,
        "notes": [
            "Google Scholar 无官方 API；本命令仅使用 SerpAPI 商业接口。",
            "结果为搜索片段（snippet），不是完整摘要；作者单位通常不提供。",
        ],
    }


# ---------------------------- 题录文件导入 ----------------------------

def _read_text_auto(path: Path) -> str:
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _split_keywords(value: Any) -> List[str]:
    s = str(value or "").strip()
    if not s:
        return []
    parts = [x.strip() for x in re.split(r"[;；]", s) if x.strip()]
    if len(parts) == 1 and s.count(",") >= 1 and len(s) < 120:
        parts = [x.strip() for x in s.split(",") if x.strip()]
    return parts


def _split_import_authors(value: Any) -> List[str]:
    return [x.strip() for x in re.split(r"[;；]", str(value or "")) if x.strip()]


def _import_type(value: Any) -> str:
    s = str(value or "").strip().lower()
    mapping = {
        "jour": "journal-article", "journal article": "journal-article", "article": "journal-article",
        "conf": "conference-paper", "conference paper": "conference-paper", "conference": "conference-paper",
        "conference proceedings": "conference-paper",
        "thes": "thesis", "thesis": "thesis", "dissertation": "thesis",
        "rprt": "report", "report": "report", "book": "book", "book section": "book-chapter",
        "patent": "patent", "standard": "standard",
        "newspaper": "newspaper-article", "newspaper article": "newspaper-article",
    }
    return mapping.get(s, s or "")


def parse_ris_records(text: str) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    current: Dict[str, List[str]] = {}
    last_tag = ""
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        m = re.match(r"^([A-Z0-9]{2})  -(?: (.*))?$", line)
        if m:
            tag, value = m.group(1), (m.group(2) or "").strip()
            if tag == "ER":
                if current:
                    records.append({k: v for k, v in current.items()})
                current, last_tag = {}, ""
                continue
            if tag == "TY" and current:
                records.append({k: v for k, v in current.items()})
                current = {}
            current.setdefault(tag, []).append(value)
            last_tag = tag
        elif line[:1].isspace() and last_tag:
            if current.get(last_tag):
                current[last_tag][-1] = (current[last_tag][-1] + " " + line.strip()).strip()
    if current:
        records.append({k: v for k, v in current.items()})
    return records


def parse_tagged_records(text: str) -> List[Dict[str, Any]]:
    """解析 EndNote / NoteExpress / CNKI / 万方导出的 %0/%A/%T/%X 标签格式。"""
    records: List[Dict[str, Any]] = []
    current: Dict[str, List[str]] = {}
    last_tag = ""
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        m = re.match(r"^%([A-Za-z0-9@+])\s+(.*)$", line)
        if m:
            tag, value = m.group(1), m.group(2).strip()
            if tag == "0" and current:
                records.append({k: v for k, v in current.items()})
                current = {}
            current.setdefault(tag, []).append(value)
            last_tag = tag
        elif line[:1].isspace() and last_tag:
            if current.get(last_tag):
                current[last_tag][-1] = (current[last_tag][-1] + " " + line.strip()).strip()
    if current:
        records.append({k: v for k, v in current.items()})
    return records


def parse_noteexpress_records(text: str) -> List[Dict[str, Any]]:
    """解析 NoteExpress / CNKI“NoteExpress”导出的 {Field}: value 大括号标签格式。"""
    records: List[Dict[str, Any]] = []
    current: Dict[str, List[str]] = {}
    last_tag = ""
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        m = re.match(r"^\{([^{}]+)\}\s*[:：]\s*(.*)$", line)
        if m:
            tag, value = m.group(1).strip(), m.group(2).strip()
            if tag.lower() == "reference type" and current:
                records.append({k: v for k, v in current.items()})
                current = {}
            current.setdefault(tag, []).append(value)
            last_tag = tag
        elif line[:1].isspace() and last_tag:
            if current.get(last_tag):
                current[last_tag][-1] = (current[last_tag][-1] + " " + line.strip()).strip()
    if current:
        records.append({k: v for k, v in current.items()})
    return records


def parse_bib_records(text: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for entry in parse_bib_entries(text):
        fields = {k.lower(): v for k, v in entry.get("fields", {}).items()}
        out.append({"type": entry.get("type", ""), "fields": fields})
    return out


def _normalize_import_record(raw: Dict[str, Any], fmt: str, source_file: str = "") -> Dict[str, Any]:
    if fmt == "ris":
        first = lambda *tags: next((raw.get(t, [""])[0] for t in tags if raw.get(t)), "")
        authors = [a for t in ("AU", "A1") for v in raw.get(t, []) for a in _split_import_authors(v)]
        affiliations = [a for t in ("AD",) for v in raw.get(t, []) for a in _split_import_authors(v)]
        keywords = [k for t in ("KW",) for v in raw.get(t, []) for k in _split_keywords(v)]
        title = first("TI", "T1")
        journal = first("JO", "JF", "T2", "JA")
        year = _extract_year(first("PY", "Y1"))
        abstract = first("AB", "N2")
        doi = norm_doi(first("DO"))
        url = first("UR", "L2")
        volume, issue = first("VL"), first("IS")
        pages = "-".join(x for x in (first("SP"), first("EP")) if x)
        rtype = _import_type(first("TY"))
    elif fmt == "tagged":
        first = lambda *tags: next((raw.get(t, [""])[0] for t in tags if raw.get(t)), "")
        authors = [a for t in ("A",) for v in raw.get(t, []) for a in _split_import_authors(v)]
        affiliations = [a for t in ("+",) for v in raw.get(t, []) for a in _split_import_authors(v)]
        keywords = [k for t in ("K",) for v in raw.get(t, []) for k in _split_keywords(v)]
        title = first("T")
        journal = first("J", "B")
        year = _extract_year(first("D"))
        abstract = first("X")
        doi = norm_doi(first("R"))
        url = first("U")
        volume, issue, pages = first("V"), first("N"), first("P")
        rtype = _import_type(first("0"))
    elif fmt == "noteexpress":
        lower = {str(k).lower(): v for k, v in raw.items()}

        def first(*tags: str) -> str:
            for t in tags:
                vals = lower.get(t.lower())
                if vals and str(vals[0]).strip():
                    return str(vals[0])
            return ""

        def collect(*tags: str, splitter: Callable[[Any], List[str]] = _split_import_authors) -> List[str]:
            out: List[str] = []
            for t in tags:
                for v in lower.get(t.lower(), []):
                    out.extend(splitter(v))
            return out

        authors = collect("Author", "Authors", "作者")
        affiliations = collect("Author Address", "Affiliation", "Address", "作者单位", "单位")
        keywords = collect("Keywords", "Keyword", "关键词", splitter=_split_keywords)
        title = first("Title", "题名", "标题")
        journal = first("Journal", "Source", "刊名", "来源")
        year = _extract_year(first("Year", "Date", "年"))
        abstract = first("Abstract", "摘要")
        doi = norm_doi(first("DOI"))
        url = first("URL", "Link", "链接")
        volume, issue, pages = first("Volume", "卷"), first("Issue", "期"), first("Pages", "页码")
        rtype = _import_type(first("Reference Type", "文献类型"))
    else:  # bib
        fields = raw.get("fields", {})
        authors = [a.strip() for a in re.split(r"\s+and\s+", fields.get("author", "")) if a.strip()]
        affiliations = [a.strip() for a in re.split(r"[;；]", fields.get("affiliation", "") or fields.get("address", "")) if a.strip()]
        keywords = _split_keywords(fields.get("keywords", ""))
        title = fields.get("title", "")
        journal = fields.get("journal", "") or fields.get("booktitle", "")
        year = _extract_year(fields.get("year", ""))
        abstract = fields.get("abstract", "")
        doi = norm_doi(fields.get("doi", ""))
        url = fields.get("url", "")
        volume, issue, pages = fields.get("volume", ""), fields.get("number", ""), fields.get("pages", "")
        rtype = _import_type(raw.get("type", ""))
    title = clean_text(title)
    return {
        "title": title,
        "authors": [clean_text(a) for a in authors if clean_text(a)],
        "affiliations": [clean_text(a) for a in affiliations if clean_text(a)],
        "journal": clean_text(journal),
        "year": year,
        "volume": clean_text(volume),
        "issue": clean_text(issue),
        "pages": clean_text(pages).replace("--", "-"),
        "abstract": clean_text(abstract),
        "abstract_truncated": bool(re.search(r"(\.\.\.|…)\s*$", str(abstract or ""))),
        "keywords": [clean_text(k) for k in keywords if clean_text(k)],
        "doi": doi,
        "url": clean_text(url),
        "type": rtype,
        "language": "zh" if re.search(r"[\u4e00-\u9fff]", title) else "",
        "source_format": fmt,
        "source_file": source_file,
    }


def parse_export_file(path: Path) -> Tuple[str, List[Dict[str, Any]]]:
    """自动识别导出题录格式：bib / ris / noteexpress / tagged。"""
    text = _read_text_auto(path)
    suffix = path.suffix.lower()
    if suffix == ".bib" or re.search(r"@\s*\w+\s*\{", text):
        return "bib", parse_bib_records(text)
    if re.search(r"^TY  - ", text, re.M) and re.search(r"^ER  -", text, re.M):
        return "ris", parse_ris_records(text)
    if re.search(r"^\{\s*(?:Reference Type|Title|Author|Journal)\s*\}\s*[:：]", text, re.M | re.I):
        return "noteexpress", parse_noteexpress_records(text)
    if re.search(r"^%[0A-Z]", text, re.M):
        return "tagged", parse_tagged_records(text)
    if suffix in (".ris", ".enw", ".txt"):
        # 尝试所有解析器，取记录最多的一种
        candidates = [
            ("ris", parse_ris_records(text)),
            ("tagged", parse_tagged_records(text)),
            ("noteexpress", parse_noteexpress_records(text)),
        ]
        fmt, recs = max(candidates, key=lambda x: len(x[1]))
        return fmt, recs
    return "unknown", []


def _merge_import_records(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    merged: Dict[Tuple[str, Optional[int]], Dict[str, Any]] = {}
    order: List[Tuple[str, Optional[int]]] = []
    for rec in records:
        key = (norm_title(rec.get("title")), rec.get("year"))
        if key not in merged:
            merged[key] = dict(rec)
            order.append(key)
            continue
        cur = merged[key]
        for field in ("abstract", "journal", "doi", "url", "volume", "issue", "pages"):
            if not cur.get(field) and rec.get(field):
                cur[field] = rec[field]
        for field in ("authors", "affiliations", "keywords"):
            if len(rec.get(field) or []) > len(cur.get(field) or []):
                cur[field] = rec[field]
    return [merged[k] for k in order]


def cmd_cnki(args: argparse.Namespace, cfg: Config) -> int:
    try:
        payload = cnki_search(
            args.query, cfg, field=args.field, limit=args.limit,
            year_from=args.year_from, year_to=args.year_to,
            detail=args.detail, detail_limit=args.detail_limit,
        )
    except SourceError as e:
        status = "blocked" if e.status in (403, 429, 503) else "unavailable"
        payload = {
            "command": "cnki", "generated_at": _utc_now(), "source": "cnki",
            "query": args.query, "status": status, "error": e.message,
            "records": [], "warnings": ["未获取到题录；不要用记忆补全，改用人工检索或其他来源。"],
        }
        _write_out(payload, args.out)
        _print_json(payload)
        return 2
    _write_out(payload, args.out)
    _print_json(payload)
    return 0


def cmd_scholar(args: argparse.Namespace, cfg: Config) -> int:
    try:
        payload = search_google_scholar(
            args.query, cfg, limit=args.limit,
            year_from=args.year_from, year_to=args.year_to, hl=args.hl,
        )
    except SourceError as e:
        payload = {
            "command": "scholar", "generated_at": _utc_now(), "source": "google_scholar",
            "query": args.query, "status": "unavailable" if not cfg.serpapi_key else "error",
            "error": e.message, "records": [],
            "notes": ["未配置 SERPAPI_KEY 时请使用 search（OpenAlex/Crossref）或人工检索。"],
        }
        _write_out(payload, args.out)
        _print_json(payload)
        return 2
    _write_out(payload, args.out)
    _print_json(payload)
    return 0


def cmd_import(args: argparse.Namespace, cfg: Config) -> int:
    files: List[Dict[str, Any]] = []
    records: List[Dict[str, Any]] = []
    warnings: List[str] = []
    for name in args.files:
        path = Path(name).expanduser()
        if not path.is_file():
            warnings.append(f"文件不存在: {path}")
            continue
        try:
            fmt, raw_records = parse_export_file(path)
        except Exception as e:
            warnings.append(f"解析失败 {path}: {type(e).__name__}: {e}")
            continue
        normalized = [_normalize_import_record(r, fmt, str(path)) for r in raw_records]
        normalized = [r for r in normalized if r.get("title")]
        files.append({"path": str(path), "format": fmt, "records": len(normalized)})
        records.extend(normalized)
    merged = _merge_import_records(records)
    payload = {
        "command": "import", "generated_at": _utc_now(),
        "files": files, "count": len(merged), "records": merged, "warnings": warnings,
        "notes": [
            "支持 RIS、EndNote 的 %0/%A/%T/%X 标签格式、NoteExpress/CNKI 的 {Reference Type}: 大括号标签格式与 BibTeX。",
            "字段以导出文件为准；缺失的作者单位/摘要留空，不得凭记忆补全。",
            "导入后仍需用 DOI/出版社页面核实题录，再写入 evidence-matrix.md。",
        ],
    }
    _write_out(payload, args.out)
    _print_json(payload)
    return 0 if merged else 2


# ---------------------------------------------------------------------------
# 连通性探测与命令行入口
# ---------------------------------------------------------------------------

def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def probe_sources(cfg: Config) -> Dict[str, Any]:
    """轻量探测各来源连通性与当前配置（会实际发出请求）。"""
    # 探测模式：单次尝试、较短超时，避免某个不可达来源拖慢整体
    pcfg = Config(
        mailto=cfg.mailto, unpaywall_email=cfg.unpaywall_email, openalex_key=cfg.openalex_key,
        ncbi_key=cfg.ncbi_key, ncbi_email=cfg.ncbi_email,
        timeout=min(cfg.timeout, 10.0), cache_dir=str(cfg.cache_dir) if cfg.cache_dir else None,
        retries=0,
    )
    checks: List[Tuple[str, Callable[[], Any]]] = [
        ("openalex", lambda: search_openalex("brazing", pcfg, limit=1)),
        ("crossref", lambda: search_crossref("brazing", pcfg, limit=1)),
        ("europepmc", lambda: search_europepmc("brazing", pcfg, limit=1)),
        ("arxiv", lambda: search_arxiv("brazing", pcfg, limit=1)),
        ("unpaywall", lambda: _unpaywall_lookup("10.1038/nature14539", pcfg)),
        ("pmc", lambda: _pmc_lookup("10.1038/nature14539", pcfg)),
    ]
    out: Dict[str, Any] = {}
    for name, fn in checks:
        t0 = time.monotonic()
        try:
            if name == "unpaywall" and not pcfg.unpaywall_email:
                out[name] = {"status": "skipped", "ms": 0, "detail": "未配置 UNPAYWALL_EMAIL / LIT_MAILTO"}
                continue
            fn()
            out[name] = {"status": "ok", "ms": int((time.monotonic() - t0) * 1000)}
        except SourceError as e:
            out[name] = {"status": "error", "ms": int((time.monotonic() - t0) * 1000), "error": e.message}
        except Exception as e:  # 不让单一来源异常中断探测
            out[name] = {"status": "error", "ms": int((time.monotonic() - t0) * 1000), "error": f"{type(e).__name__}: {e}"}
    return out


def _write_out(obj: Any, out_path: Optional[str]) -> None:
    if not out_path:
        return
    p = Path(out_path).expanduser().resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _print_json(obj: Any) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def cmd_search(args: argparse.Namespace, cfg: Config) -> int:
    requested = [s.strip().lower() for s in str(args.sources or "").split(",") if s.strip()]
    unknown = [s for s in requested if s not in SEARCHERS]
    if not requested or unknown:
        _print_json({"error": "invalid_sources", "unknown": unknown, "supported": sorted(SEARCHERS)})
        return 1
    raw_records: List[Dict[str, Any]] = []
    errors: Dict[str, str] = {}
    meta: Dict[str, Any] = {}
    ok_sources: List[str] = []
    for name in requested:
        try:
            recs, info = SEARCHERS[name](args.query, cfg, limit=args.limit, year_from=args.year_from, year_to=args.year_to)
            raw_records.extend(recs)
            meta[name] = {"returned": len(recs), **(info or {})}
            ok_sources.append(name)
        except SourceError as e:
            errors[name] = e.message
        except Exception as e:  # 单源异常不拖垮整个检索
            errors[name] = f"{type(e).__name__}: {e}"
    merged = _dedupe_records(raw_records)
    payload = {
        "command": "search",
        "generated_at": _utc_now(),
        "query": args.query,
        "filters": {"year_from": args.year_from, "year_to": args.year_to, "limit_per_source": args.limit},
        "sources_requested": requested,
        "sources_ok": ok_sources,
        "meta": meta,
        "errors": errors,
        "count": len(merged),
        "results": merged,
    }
    _write_out(payload, args.out)
    _print_json(payload)
    return 0 if ok_sources else 1


def cmd_verify(args: argparse.Namespace, cfg: Config) -> int:
    if args.bib and args.identifiers:
        _print_json({"error": "invalid_arguments", "message": "--bib 与位置参数 DOI 不能同时使用"})
        return 1
    if args.bib:
        p = Path(args.bib)
        if not p.is_file():
            _print_json({"error": "file_not_found", "path": str(p)})
            return 1
        text = p.read_text(encoding="utf-8-sig", errors="replace")
        res = verify_bib_text(text, cfg, source_name=str(p))
        payload = {"command": "verify", "generated_at": _utc_now(), "mode": "bib", **res}
        _write_out(payload, args.out)
        _print_json(payload)
        counts = res["summary"]["counts"]
        bad = sum(v for k, v in counts.items() if k not in ("verified", "missing_doi"))
        return 0 if bad == 0 else 1
    if not args.identifiers:
        _print_json({"error": "invalid_arguments", "message": "请提供至少一个 DOI（或使用 --bib references.bib）"})
        return 1
    expected = {
        "title": args.expected_title,
        "first_author": args.expected_first_author,
        "year": args.expected_year,
        "journal": args.expected_journal,
    }
    if len(args.identifiers) == 1:
        res = verify_doi(args.identifiers[0], cfg, expected)
        payload = {"command": "verify", "generated_at": _utc_now(), **res}
        _write_out(payload, args.out)
        _print_json(payload)
        return 0 if res["status"] == "verified" else 1
    items = [verify_doi(x, cfg, expected) for x in args.identifiers]
    counts: Dict[str, int] = {}
    for it in items:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    payload = {"command": "verify", "generated_at": _utc_now(), "mode": "multi", "summary": {"total": len(items), "counts": counts}, "items": items}
    _write_out(payload, args.out)
    _print_json(payload)
    return 0 if all(it["status"] == "verified" for it in items) else 1


def cmd_oa(args: argparse.Namespace, cfg: Config) -> int:
    res = lookup_oa(args.identifier, cfg)
    payload = {"command": "oa", "generated_at": _utc_now(), **res}
    _write_out(payload, args.out)
    _print_json(payload)
    return 0


def cmd_download(args: argparse.Namespace, cfg: Config) -> int:
    res = download_oa_pdf(args.identifier, args.out_dir, cfg, name=args.name, force=args.force)
    _print_json({"command": "download", "generated_at": _utc_now(), **res})
    return 0 if res.get("ok") else 2


def cmd_sources(args: argparse.Namespace, cfg: Config) -> int:
    payload = {
        "command": "sources", "generated_at": _utc_now(), "config": cfg.summary(),
        "probes": probe_sources(cfg),
        "optional_channels": {
            "cnki": {
                "status": "on-demand",
                "note": "知网空间公开题录页；单次最多 20 条、遇 403/验证即停，不获取全文。",
            },
            "wanfang": {
                "status": "manual_import",
                "note": "无公开题录 API 且有人机验证；请在浏览器检索后导出 RIS/EndNote，再用 import 子命令。",
            },
            "google_scholar": {
                "status": "configured" if cfg.serpapi_key else "not configured",
                "note": "仅支持 SerpAPI（SERPAPI_KEY）；不直接抓取 Google Scholar。",
            },
        },
    }
    _write_out(payload, getattr(args, "out", None))
    _print_json(payload)
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="lit_fetch.py",
        description="综述文献检索 / 元数据核验 / 合法 OA 全文获取（仅标准库）。只走公开接口与 OA 链接，不访问 Sci-Hub。",
    )
    ap.add_argument("--mailto", default=None, help="联系邮箱（覆盖 LIT_MAILTO）")
    ap.add_argument("--timeout", type=float, default=None, help="HTTP 超时秒数（默认 20）")
    ap.add_argument("--cache-dir", default=None, help="JSON 响应缓存目录（24 小时内有效，可选）")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("search", help="多源检索（OpenAlex / Crossref / Europe PMC / arXiv）")
    p.add_argument("query", help="检索词（支持布尔式；Crossref 使用 query.bibliographic）")
    p.add_argument("-s", "--sources", default="openalex,crossref,europepmc,arxiv", help="逗号分隔的来源列表（默认四源）")
    p.add_argument("-n", "--limit", type=int, default=10, help="每个来源返回条数（默认 10）")
    p.add_argument("--year-from", type=int, default=None, help="起始年份（含）")
    p.add_argument("--year-to", type=int, default=None, help="结束年份（含）")
    p.add_argument("-o", "--out", default=None, help="同时把 JSON 写入文件")
    p.set_defaults(handler=cmd_search)

    p = sub.add_parser("verify", help="按 DOI 回查并逐字段核验题名/首位作者/年份/期刊；或核验 BibTeX")
    p.add_argument("identifiers", nargs="*", help="一个或多个 DOI")
    p.add_argument("--bib", default=None, help="核验 BibTeX 文件中所有带 DOI 的条目（以 bib 字段作为期望值）")
    p.add_argument("--expected-title", default=None, help="期望题名")
    p.add_argument("--expected-first-author", default=None, help="期望首位作者（姓即可，如 Zhang）")
    p.add_argument("--expected-year", type=int, default=None, help="期望年份")
    p.add_argument("--expected-journal", default=None, help="期望期刊/会议名")
    p.add_argument("-o", "--out", default=None, help="同时把 JSON 写入文件")
    p.set_defaults(handler=cmd_verify)

    p = sub.add_parser("oa", help="查询合法 OA 位置与许可（Unpaywall + OpenAlex + PMC）")
    p.add_argument("identifier", help="DOI")
    p.add_argument("-o", "--out", default=None, help="同时把 JSON 写入文件")
    p.set_defaults(handler=cmd_oa)

    p = sub.add_parser("download", help="仅下载 OA 来源给出的 PDF（校验 %%PDF- 头，并写入 .source.json）")
    p.add_argument("identifier", help="DOI")
    p.add_argument("-o", "--out-dir", default="downloads", help="保存目录（建议 04_literature/fulltext）")
    p.add_argument("--name", default=None, help="文件名（不含扩展名，建议用 citation key）")
    p.add_argument("--force", action="store_true", help="覆盖已存在的同名文件")
    p.set_defaults(handler=cmd_download)

    p = sub.add_parser("cnki", help="CNKI 知网空间公开题录查询（仅题录/摘要预览，低频）")
    p.add_argument("query", help="检索词")
    p.add_argument("--field", default="theme", choices=["theme", "title", "keyword", "author", "journal", "abstract", "affiliation", "all"], help="检索字段（默认主题；all=全文）")
    p.add_argument("-n", "--limit", type=int, default=10, help="返回条数（最多 20，默认 10）")
    p.add_argument("--year-from", type=int, default=None, help="起始年份（含）")
    p.add_argument("--year-to", type=int, default=None, help="结束年份（含）")
    p.add_argument("--detail", action="store_true", help="额外读取手机知网详情页补作者单位（可能触发验证）")
    p.add_argument("--detail-limit", type=int, default=3, help="最多补几条详情（默认 3）")
    p.add_argument("-o", "--out", default=None, help="同时把 JSON 写入文件")
    p.set_defaults(handler=cmd_cnki)

    p = sub.add_parser("scholar", help="Google Scholar 检索（仅 SerpAPI，需要 SERPAPI_KEY）")
    p.add_argument("query", help="检索词")
    p.add_argument("-n", "--limit", type=int, default=10, help="返回条数（最多 20，默认 10）")
    p.add_argument("--year-from", type=int, default=None, help="起始年份（含）")
    p.add_argument("--year-to", type=int, default=None, help="结束年份（含）")
    p.add_argument("--hl", default="zh-CN", help="界面语言（默认 zh-CN）")
    p.add_argument("-o", "--out", default=None, help="同时把 JSON 写入文件")
    p.set_defaults(handler=cmd_scholar)

    p = sub.add_parser("import", help="导入 CNKI/万方/Google Scholar 导出的 RIS/EndNote/NoteExpress/BibTeX 题录")
    p.add_argument("files", nargs="+", help="一个或多个导出文件（.ris/.enw/.txt/.bib）")
    p.add_argument("-o", "--out", default=None, help="同时把 JSON 写入文件")
    p.set_defaults(handler=cmd_import)

    p = sub.add_parser("sources", help="显示配置并探测各来源连通性")
    p.add_argument("-o", "--out", default=None, help="同时把 JSON 写入文件")
    p.set_defaults(handler=cmd_sources)
    return ap


def main(argv: Optional[List[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    args = build_parser().parse_args(argv)
    cfg = Config.from_env(mailto=args.mailto, timeout=args.timeout, cache_dir=args.cache_dir)
    try:
        return int(args.handler(args, cfg))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
