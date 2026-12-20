#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lit_fetch.py — 综述文献检索 / 元数据核验 / 合法 OA 全文获取（仅用标准库）

合规声明：只从 OpenAlex / Unpaywall / PMC 等公开接口返回的开放获取（OA）链接下载 PDF；
不访问 Sci-Hub，不绕过付费墙或登录，不抓取 CNKI / 万方 / Google Scholar。未找到合法 OA
链接时只报告结果并提示走机构渠道人工获取。

用法（建议在项目根目录运行）:
    python .opencode/skills/review-paper/scripts/lit_fetch.py search "brazing superalloy" -n 10
    python .../lit_fetch.py search "..." -s openalex,crossref --year-from 2020 --out hits.json
    python .../lit_fetch.py verify 10.1016/j.jallcom.2020.155775 \
        --expected-title "题名" --expected-first-author Zhang --expected-year 2020 --expected-journal "Journal of ..."
    python .../lit_fetch.py verify --bib 04_literature/references.bib
    python .../lit_fetch.py oa 10.xxxx/yyy
    python .../lit_fetch.py download 10.xxxx/yyy -o 04_literature/fulltext --name zhang2020brazing
    python .../lit_fetch.py sources

环境变量（均可选，但强烈建议配置邮箱）:
    LIT_MAILTO         联系邮箱（Crossref polite pool / OpenAlex / Unpaywall 共用）
    UNPAYWALL_EMAIL    Unpaywall 邮箱（未设则回退 LIT_MAILTO；必须是真实邮箱）
    OPENALEX_API_KEY   OpenAlex 免费 key（无 key 共享 $0.10/天/IP 预算，key 为 $1/天）
    NCBI_API_KEY       NCBI E-utilities key（可选）
    NCBI_EMAIL         NCBI 联系邮箱（未设则回退 LIT_MAILTO）

全局选项（写在子命令之前）:
    --mailto EMAIL    覆盖 LIT_MAILTO
    --timeout SEC     单次 HTTP 超时秒数（默认 20）
    --cache-dir DIR   缓存 GET JSON 响应（24 小时内有效）；默认不缓存

退出码:
    search   0 = 至少一个来源成功；1 = 参数错误或全部来源失败
    verify   0 = 全部 verified；1 = 存在 mismatch / not_found / manual_needed / 无 DOI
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
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen

VERSION = "1.0.0"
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
        timeout: float = 20.0,
        cache_dir: Optional[str] = None,
        retries: int = 2,
    ):
        self.mailto = (mailto or "").strip()
        self.unpaywall_email = (unpaywall_email or "").strip() or self.mailto
        self.openalex_key = (openalex_key or "").strip()
        self.ncbi_key = (ncbi_key or "").strip()
        self.ncbi_email = (ncbi_email or "").strip() or self.mailto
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
    payload = {"command": "sources", "generated_at": _utc_now(), "config": cfg.summary(), "probes": probe_sources(cfg)}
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
