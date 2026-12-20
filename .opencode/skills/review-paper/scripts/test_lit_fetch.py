#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_lit_fetch.py — lit_fetch.py 的离线单元测试（不联网；仅标准库）

运行:
    python .opencode/skills/review-paper/scripts/test_lit_fetch.py
    python -m unittest discover -s .opencode/skills/review-paper/scripts -p "test_*.py"
"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lit_fetch as lf  # noqa: E402


def cfg(**kw) -> lf.Config:
    base = {"mailto": "tester@example.org", "timeout": 5.0}
    base.update(kw)
    return lf.Config(**base)


def rec(**kw):
    base = {
        "source": "crossref", "title": "Synergistic design of brazing filler metals for superalloys",
        "authors": ["Yuanwei Zhang", "Xia Li"], "year": 2024,
        "journal": "Journal of Alloys and Compounds", "doi": "10.1016/j.jallcom.2024.000001",
        "type": "journal-article", "abstract": "", "authors_more": [],
    }
    base.update(kw)
    return base


SAMPLE_ARXIV = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom"
      xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/">
  <opensearch:totalResults>2</opensearch:totalResults>
  <entry>
    <id>http://arxiv.org/abs/2106.12345v1</id>
    <published>2021-06-23T00:00:00Z</published>
    <title>Brazing of superalloys:
      a short review</title>
    <summary>We review brazing.</summary>
    <author><name>Alice Zhang</name></author>
    <author><name>Bob Li</name></author>
    <arxiv:doi>10.1000/example.1</arxiv:doi>
    <arxiv:journal_ref>Journal of Testing 12 (2021) 1-9</arxiv:journal_ref>
  </entry>
</feed>"""


class TextUtilsTests(unittest.TestCase):
    def test_norm_title_and_similarity(self):
        self.assertEqual(lf.norm_title("Deep Learning!"), lf.norm_title("deep   learning"))
        self.assertEqual(lf.title_similarity("Deep Learning", "deep learning."), 1.0)
        self.assertLess(lf.title_similarity("Deep learning", "Brazing of superalloys"), 0.5)
        short = "Synergistic design of brazing filler metals for superalloys"
        long = short + ": a review"
        self.assertGreaterEqual(lf.title_similarity(short, long), 0.90)

    def test_norm_doi(self):
        self.assertEqual(lf.norm_doi("https://doi.org/10.1038/NATURE14539"), "10.1038/NATURE14539")
        self.assertEqual(lf.norm_doi("doi: 10.1038/nature14539."), "10.1038/nature14539")
        self.assertEqual(lf.norm_doi("10.1016/j.jallcom.2020.155775)"), "10.1016/j.jallcom.2020.155775")
        self.assertEqual(lf.norm_doi("not a doi"), "")

    def test_author_match(self):
        self.assertTrue(lf.author_match("Zhang", "Yuanwei Zhang"))
        self.assertTrue(lf.author_match("Zhang", "Zhang, Yuanwei"))
        self.assertTrue(lf.author_match("Y. Zhang", "Yuanwei Zhang"))
        self.assertTrue(lf.author_match("Zhang Y", "Yuanwei Zhang"))
        self.assertTrue(lf.author_match("Yann LeCun", "Yann LeCun"))
        self.assertTrue(lf.author_match("LeCun", "Yann LeCun"))
        self.assertTrue(lf.author_match("Müller", "Hans Muller"))
        self.assertFalse(lf.author_match("Smith", "Yann LeCun"))
        self.assertFalse(lf.author_match("J. Smith", "John Doe"))

    def test_journal_match(self):
        self.assertTrue(lf.journal_match("Journal of Alloys and Compounds", "JOURNAL OF ALLOYS AND COMPOUNDS"))
        self.assertTrue(lf.journal_match("Journal of Alloys and Compounds", "Journal of Alloys and Compounds, Part A"))
        self.assertFalse(lf.journal_match("J. Alloys Compd.", "Journal of Alloys and Compounds"))

    def test_build_arxiv_query(self):
        self.assertEqual(lf.build_arxiv_query("brazing superalloy"), "all:brazing AND all:superalloy")
        self.assertEqual(lf.build_arxiv_query('"brazing filler" superalloy'), 'all:"brazing filler" AND all:superalloy')
        raw = "ti:brazing AND abs:superalloy"
        self.assertEqual(lf.build_arxiv_query(raw), raw)


class RecordParsingTests(unittest.TestCase):
    def test_openalex_record(self):
        w = {
            "id": "https://openalex.org/W123", "display_name": "A <i>title</i>",
            "publication_year": 2024, "doi": "https://doi.org/10.1000/abc", "type": "article",
            "authorships": [{"author": {"display_name": "Yuanwei Zhang"}}],
            "primary_location": {"source": {"display_name": "Journal X"}, "landing_page_url": "https://x.org/1"},
            "ids": {"pmid": "https://pubmed.ncbi.nlm.nih.gov/12345678", "pmcid": "https://www.ncbi.nlm.nih.gov/pmc/articles/PMC999"},
            "abstract_inverted_index": {"Brazing": [0], "review": [1]},
            "open_access": {"is_oa": True, "oa_status": "gold", "oa_url": "https://x.org/pdf"},
            "best_oa_location": {"pdf_url": "https://x.org/pdf", "landing_page_url": "https://x.org/1", "license": "cc-by", "version": "publishedVersion"},
            "cited_by_count": 5,
        }
        r = lf._openalex_record(w)
        self.assertEqual(r["title"], "A title")
        self.assertEqual(r["year"], 2024)
        self.assertEqual(r["doi"], "10.1000/abc")
        self.assertEqual(r["abstract"], "Brazing review")
        self.assertEqual(r["ids"]["pmid"], "12345678")
        self.assertEqual(r["ids"]["pmcid"], "PMC999")
        self.assertEqual(r["oa"]["best"]["license"], "cc-by")
        self.assertTrue(r["oa"]["is_oa"])

    def test_crossref_record(self):
        it = {
            "DOI": "10.1016/J.JALLCOM.2024.000001",
            "title": ["<jats:p>Synergistic design</jats:p>"],
            "author": [{"given": "Yuanwei", "family": "Zhang"}, {"name": "ASTM International"}],
            "issued": {"date-parts": [[2024, 5, 1]]},
            "container-title": ["Journal of Alloys and Compounds"],
            "type": "journal-article", "abstract": "<jats:p>An abstract.</jats:p>",
            "is-referenced-by-count": 3, "publisher": "Elsevier BV", "ISSN": ["0925-8388"],
        }
        r = lf._crossref_record(it)
        self.assertEqual(r["title"], "Synergistic design")
        self.assertEqual(r["authors"], ["Yuanwei Zhang", "ASTM International"])
        self.assertEqual(r["year"], 2024)
        self.assertEqual(r["journal"], "Journal of Alloys and Compounds")
        self.assertEqual(r["abstract"], "An abstract.")
        self.assertEqual(r["doi"], "10.1016/J.JALLCOM.2024.000001")

    def test_epmc_record(self):
        r = lf._epmc_record({
            "id": "123", "source": "MED", "title": "A paper.", "authorString": "Zhang Y, Li X, Wang Z.",
            "pubYear": "2023", "journalTitle": "Journal Y", "doi": "10.1000/xyz",
            "pubType": "review", "abstractText": "Text", "citedByCount": 7, "pmid": "123",
        })
        self.assertEqual(r["authors"], ["Zhang Y", "Li X", "Wang Z"])
        self.assertEqual(r["year"], 2023)
        self.assertEqual(r["ids"]["pmid"], "123")
        self.assertEqual(r["url"], "https://europepmc.org/article/MED/123")

    def test_parse_arxiv_feed(self):
        recs, info = lf._parse_arxiv_feed(SAMPLE_ARXIV)
        self.assertEqual(info["total"], 2)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["title"], "Brazing of superalloys: a short review")
        self.assertEqual(recs[0]["authors"], ["Alice Zhang", "Bob Li"])
        self.assertEqual(recs[0]["year"], 2021)
        self.assertEqual(recs[0]["doi"], "10.1000/example.1")
        self.assertEqual(recs[0]["ids"]["arxiv"], "2106.12345v1")
        self.assertEqual(recs[0]["type"], "preprint")


class VerifyTests(unittest.TestCase):
    def test_compare_record_states(self):
        exp = {"title": "Synergistic design of brazing filler metals for superalloys", "first_author": "Zhang",
               "year": 2024, "journal": "Journal of Alloys and Compounds"}
        self.assertEqual(lf.compare_record(rec(), exp)["status"], "verified")
        self.assertEqual(lf.compare_record(rec(year=2023), exp)["status"], "mismatch")
        self.assertEqual(lf.compare_record(rec(title="Unrelated paper entirely"), exp)["status"], "mismatch")
        self.assertEqual(lf.compare_record(rec(journal="Journal of Materials Science"), exp)["status"], "manual_needed")
        self.assertEqual(lf.compare_record(rec(journal=""), exp)["status"], "manual_needed")
        self.assertEqual(lf.compare_record(rec(journal="", type="preprint"), exp)["status"], "manual_needed")
        no_journal_exp = {"title": exp["title"], "first_author": "Zhang", "year": 2024}
        self.assertEqual(lf.compare_record(rec(journal=""), no_journal_exp)["status"], "verified")

    def _fake_fetchers(self, crossref=None, openalex=None):
        def make(val):
            if isinstance(val, Exception):
                def f(doi, c):
                    raise val
                return f
            return lambda doi, c: val
        return mock.patch.multiple(lf, _fetch_crossref_doi=make(crossref), _fetch_openalex_doi=make(openalex))

    def test_verify_expected(self):
        exp = {"title": rec()["title"], "first_author": "Zhang", "year": 2024, "journal": rec()["journal"]}
        with self._fake_fetchers(crossref=rec(), openalex=rec(source="openalex")):
            res = lf.verify_doi("10.1016/j.jallcom.2024.000001", cfg(), exp)
        self.assertEqual(res["status"], "verified")
        self.assertEqual(res["method"], "expected_field_check")
        self.assertIn("crossref", res["sources"])
        self.assertIn("record", res["sources"]["crossref"])

    def test_verify_unavailable_fallback(self):
        exp = {"title": rec()["title"], "first_author": "Zhang", "year": 2024}
        with self._fake_fetchers(crossref=lf.SourceError("crossref", "u", "HTTP 429", status=429), openalex=rec(source="openalex")):
            res = lf.verify_doi("10.1000/abc", cfg(), exp)
        self.assertEqual(res["status"], "verified")
        self.assertEqual(res["sources"]["crossref"]["status"], "unavailable")
        self.assertTrue(any("不可用" in n for n in res["notes"]))

    def test_verify_not_found_and_mismatch(self):
        err = lf.SourceError("x", "u", "HTTP 404", status=404)
        with self._fake_fetchers(crossref=err, openalex=err):
            self.assertEqual(lf.verify_doi("10.1000/none", cfg())["status"], "not_found")
        exp = {"title": "Completely different title here", "first_author": "Zhang", "year": 2024}
        with self._fake_fetchers(crossref=rec(), openalex=rec(source="openalex")):
            self.assertEqual(lf.verify_doi("10.1016/j.jallcom.2024.000001", cfg(), exp)["status"], "mismatch")

    def test_verify_without_expected(self):
        with self._fake_fetchers(crossref=rec(), openalex=rec(source="openalex")):
            res = lf.verify_doi("10.1016/j.jallcom.2024.000001", cfg())
        self.assertEqual(res["status"], "verified")
        self.assertTrue(any("未提供期望字段" in n for n in res["notes"]))
        with self._fake_fetchers(crossref=rec(), openalex=rec(source="openalex", title="A totally unrelated paper")):
            self.assertEqual(lf.verify_doi("10.1000/x", cfg())["status"], "mismatch")
        err = lf.SourceError("x", "u", "HTTP 404", status=404)
        with self._fake_fetchers(crossref=err, openalex=rec(source="openalex", journal="", type="preprint")):
            self.assertEqual(lf.verify_doi("10.1000/x", cfg())["status"], "manual_needed")

    def test_parse_bib_and_verify_bib(self):
        bib = """
@article{zhang2024brazing,
  title = {Synergistic design of brazing filler metals for superalloys},
  author = {Zhang, Yuanwei and Li, Xia},
  journal = {Journal of Alloys and Compounds},
  year = {2024},
  doi = {10.1016/j.jallcom.2024.000001}
}
@book{smith2020book,
  title = {A Book Without DOI},
  author = {Smith, John},
  year = {2020}
}
"""
        entries = lf.parse_bib_entries(bib)
        self.assertEqual([e["key"] for e in entries], ["zhang2024brazing", "smith2020book"])
        self.assertEqual(lf.first_author_from_bib(entries[0]["fields"]["author"]), "Zhang")
        with self._fake_fetchers(crossref=rec(), openalex=rec(source="openalex")):
            res = lf.verify_bib_text(bib, cfg())
        self.assertEqual(res["summary"]["total"], 2)
        counts = res["summary"]["counts"]
        self.assertEqual(counts.get("verified"), 1)
        self.assertEqual(counts.get("missing_doi"), 1)
        self.assertEqual(res["items"][0]["status"], "verified")
        self.assertEqual(res["items"][1]["status"], "missing_doi")


UP_DATA = {
    "is_oa": True, "oa_status": "gold",
    "best_oa_location": {
        "url_for_pdf": "https://journal.example/pdf/1", "url": "https://journal.example/1",
        "license": "cc-by", "version": "publishedVersion", "host_type": "publisher",
    },
    "oa_locations": [{
        "url_for_pdf": "https://journal.example/pdf/1", "url": "https://journal.example/1",
        "license": "cc-by", "version": "publishedVersion", "host_type": "publisher",
    }],
}
OA_WORK = {
    "id": "https://openalex.org/W1", "doi": "https://doi.org/10.1000/oa",
    "open_access": {"is_oa": True, "oa_status": "gold"},
    "best_oa_location": {"pdf_url": "https://repo.example/1.pdf", "landing_page_url": "https://repo.example/1",
                         "license": "cc-by-nc", "version": "acceptedVersion", "host_type": "repository"},
    "locations": [{"pdf_url": "https://repo.example/1.pdf", "landing_page_url": "https://repo.example/1",
                   "license": "cc-by-nc", "version": "acceptedVersion", "host_type": "repository"}],
}


class OaDownloadTests(unittest.TestCase):
    def _patch_oa(self, up=UP_DATA, oa_work=OA_WORK, pmc=None):
        if isinstance(up, Exception):
            up_f = lambda doi, c, _e=up: (_ for _ in ()).throw(_e)
        else:
            up_f = lambda doi, c: up
        if isinstance(oa_work, Exception):
            oa_f = lambda doi, c, _e=oa_work: (_ for _ in ()).throw(_e)
        else:
            oa_f = lambda doi, c: oa_work
        if isinstance(pmc, Exception):
            pmc_f = lambda doi, c: (_ for _ in ()).throw(pmc)
        else:
            pmc_f = lambda doi, c: pmc
        return mock.patch.multiple(lf, _unpaywall_lookup=up_f, _openalex_doi_raw=oa_f, _pmc_lookup=pmc_f)

    def test_lookup_oa_prefers_unpaywall(self):
        with self._patch_oa(pmc={"pmcid": "PMC123", "pmid": "1", "url": "https://pmc.ncbi.nlm.nih.gov/articles/PMC123/"}):
            res = lf.lookup_oa("10.1000/oa", cfg())
        self.assertTrue(res["is_oa"])
        self.assertEqual(res["oa_status"], "gold")
        self.assertEqual(res["best"]["pdf_url"], "https://journal.example/pdf/1")
        self.assertEqual(res["best"]["source"], "unpaywall")
        self.assertEqual(res["pmc"]["pmcid"], "PMC123")
        self.assertEqual(len(res["locations"]), 3)  # unpaywall 去重后 1 + openalex 1 + pmc landing

    def test_lookup_oa_fallback_when_unpaywall_unavailable(self):
        with self._patch_oa(up=lf.SourceError("unpaywall", "u", "HTTP 422", status=422)):
            res = lf.lookup_oa("10.1000/oa", cfg())
        self.assertEqual(res["sources"]["unpaywall"]["status"], "unavailable")
        self.assertIn("422", res["sources"]["unpaywall"]["error"])
        self.assertTrue(res["is_oa"])
        self.assertEqual(res["best"]["pdf_url"], "https://repo.example/1.pdf")

    def test_lookup_oa_not_oa(self):
        empty = {"is_oa": False, "oa_status": "closed", "best_oa_location": None, "oa_locations": []}
        work = {"id": "https://openalex.org/W9", "open_access": {"is_oa": False, "oa_status": "closed"}, "locations": []}
        with self._patch_oa(up=empty, oa_work=work):
            res = lf.lookup_oa("10.1000/closed", cfg())
        self.assertFalse(res["is_oa"])
        self.assertIsNone(res["best"])

    def test_download_no_oa(self):
        with mock.patch.object(lf, "lookup_oa", return_value={"best": None}):
            res = lf.download_oa_pdf("10.1000/x", tempfile.mkdtemp(), cfg())
        self.assertFalse(res["ok"])
        self.assertEqual(res["error"], "no_oa_pdf")

    def test_download_rejects_non_pdf(self):
        oa = {"best": {"pdf_url": "https://journal.example/a.pdf", "source": "unpaywall", "license": "cc-by", "version": "publishedVersion"}}
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(lf, "lookup_oa", return_value=oa), \
                mock.patch.object(lf, "http_get", return_value=(b"<html>login</html>", "https://journal.example/a.pdf", {"Content-Type": "text/html"})):
            res = lf.download_oa_pdf("10.1000/x", td, cfg())
            self.assertFalse(res["ok"])
            self.assertEqual(res["error"], "not_pdf")
            self.assertEqual(list(Path(td).glob("*.pdf")), [])

    def test_download_success_and_source_json(self):
        oa = {"best": {"pdf_url": "https://journal.example/a.pdf", "source": "unpaywall", "license": "cc-by", "version": "publishedVersion", "host_type": "publisher"}}
        pdf = b"%PDF-1.7\nfake pdf bytes\n"
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(lf, "lookup_oa", return_value=oa), \
                mock.patch.object(lf, "http_get", return_value=(pdf, "https://journal.example/a.pdf", {"Content-Type": "application/pdf"})):
            res = lf.download_oa_pdf("10.1000/x", td, cfg(), name="key2024test")
            self.assertTrue(res["ok"], res)
            self.assertTrue(Path(res["path"]).is_file())
            meta = json.loads(Path(res["source_json"]).read_text(encoding="utf-8"))
            self.assertEqual(meta["license"], "cc-by")
            self.assertEqual(meta["bytes"], len(pdf))
            self.assertEqual(len(meta["sha256"]), 64)
            self.assertTrue(meta["retrieved_at"].endswith("Z"))
            again = lf.download_oa_pdf("10.1000/x", td, cfg(), name="key2024test")
            self.assertEqual(again["error"], "file_exists")
            forced = lf.download_oa_pdf("10.1000/x", td, cfg(), name="key2024test", force=True)
            self.assertTrue(forced["ok"])

    def test_download_url_guards(self):
        for url, err in (("http://journal.example/a.pdf", "insecure_url"), ("https://127.0.0.1/a.pdf", "unsafe_host"),
                         ("https://localhost/a.pdf", "unsafe_host")):
            oa = {"best": {"pdf_url": url, "source": "unpaywall"}}
            with tempfile.TemporaryDirectory() as td, mock.patch.object(lf, "lookup_oa", return_value=oa):
                res = lf.download_oa_pdf("10.1000/x", td, cfg())
            self.assertFalse(res["ok"])
            self.assertEqual(res["error"], err)


class CliTests(unittest.TestCase):
    def test_dedupe_records(self):
        a = rec(source="openalex", doi="10.1000/abc", abstract="")
        b = rec(source="crossref", doi="10.1000/ABC", abstract="abstract from crossref")
        c = rec(source="arxiv", doi="", title="Preprint without DOI")
        merged = lf._dedupe_records([a, b, c])
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["sources"], ["openalex", "crossref"])
        self.assertEqual(merged[0]["abstract"], "abstract from crossref")
        self.assertEqual(merged[1]["sources"], ["arxiv"])

    def test_search_cli_writes_output(self):
        def fake(query, c, limit=10, year_from=None, year_to=None):
            return [rec(source="openalex"), rec(source="openalex")], {"total": 2}
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(lf.SEARCHERS, {"openalex": fake}):
            out = Path(td) / "hits.json"
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = lf.main(["search", "brazing", "-s", "openalex", "-o", str(out)])
            self.assertEqual(code, 0)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["count"], 1)
            self.assertEqual(data["sources_ok"], ["openalex"])
            self.assertEqual(data["errors"], {})

    def test_search_cli_partial_failure_and_invalid_source(self):
        def bad(*a, **k):
            raise lf.SourceError("crossref", "u", "HTTP 429", status=429)

        def good(query, c, limit=10, year_from=None, year_to=None):
            return [rec(source="openalex")], {}
        with mock.patch.dict(lf.SEARCHERS, {"openalex": good, "crossref": bad}):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lf.main(["search", "brazing", "-s", "openalex,crossref"]), 0)
                self.assertEqual(lf.main(["search", "brazing", "-s", "crossref"]), 1)
                self.assertEqual(lf.main(["search", "brazing", "-s", "bogus"]), 1)

    def test_verify_bib_cli_exit_codes(self):
        good_bib = '@article{k, title={Synergistic design of brazing filler metals for superalloys}, author={Zhang, Yuanwei}, journal={Journal of Alloys and Compounds}, year={2024}, doi={10.1016/j.jallcom.2024.000001}}\n'
        bad_bib = good_bib.replace("year={2024}", "year={1999}")
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(lf, "_fetch_crossref_doi", lambda doi, c: rec()), \
                mock.patch.object(lf, "_fetch_openalex_doi", lambda doi, c: rec(source="openalex")):
            g = Path(td) / "good.bib"; g.write_text(good_bib, encoding="utf-8")
            b = Path(td) / "bad.bib"; b.write_text(bad_bib, encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lf.main(["verify", "--bib", str(g)]), 0)
                self.assertEqual(lf.main(["verify", "--bib", str(b)]), 1)
                self.assertEqual(lf.main(["verify", "10.1016/j.jallcom.2024.000001", "--expected-year", "2024",
                                          "--expected-title", "Synergistic design of brazing filler metals for superalloys",
                                          "--expected-first-author", "Zhang"]), 0)

    def test_sources_cli(self):
        with mock.patch.object(lf, "probe_sources", return_value={"openalex": {"status": "ok", "ms": 1}}):
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = lf.main(["sources"])
        self.assertEqual(code, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["probes"]["openalex"]["status"], "ok")
        self.assertIn("config", data)


CNKI_LIST_JSON = {
    "totalCount": 2,
    "articleList": [
        {
            "title": "Co基~#@钎料@#~钎焊CMC/~#@高温合金@#~接头界面组织",
            "summary": "研究了Co基钎料对CMC/高温合金接头界面组织和力学性能的影响，揭示了界面反应层演化规律与接头强度之间的关系，为新型钎料设计提供了依据...",
            "author": "陈修凯;陶军;柴禄;",
            "originate": "航空材料学报",
            "publishTime": "2026-01-30",
            "keyWord": "钎料;高温合金;界面组织",
            "dbType": "CJFD",
            "dbName": "CJFDTEMP",
            "fileName": "HKGJ202603009",
            "arcitleType": "期刊",
            "year": "2026",
            "period": "3",
        },
        {
            "title": "无摘要记录",
            "summary": "",
            "author": "",
            "originate": "测试期刊",
            "publishTime": "2025-12-01",
            "keyWord": "",
            "dbType": "CCND",
            "dbName": "CCNDTEMP",
            "fileName": "TEST202512010001",
            "arcitleType": "报纸",
        },
    ],
}

CNKI_DETAIL_HTML = """<html><body>
<div class="c-card__title2">示例钎料研究进展</div>
<div class="c-card__author"><!--[--><a href="//wap.cnki.net/touch/web/Organization/List/0001.html">示例大学材料学院;</a><a href="//wap.cnki.net/touch/web/Organization/List/0002.html">示例研究所</a><!--]--><a href="javascript:void(0);" class="author-icon"> | </a><!--[--><a href="//wap.cnki.net/touch/web/Scholar/Index/?code=1&amp;name=%E5%BC%A0%E4%B8%89">张三 </a><a href="//wap.cnki.net/touch/web/Scholar/Index/?code=2&amp;name=%E6%9D%8E%E5%9B%9B">李四</a><!--]--></div>
<div class="c-card__aritcle">本文综述了示例钎料的研究进展，讨论了降熔元素与扩散行为之间的关系，并展望了未来方向...</div>
<div class="c-card__paper-name">关键词:</div><div class="c-card__paper-content c-card__paper-content-normal" style="flex-wrap:wrap;"><a href="#">钎料；</a><a href="#">高温合金；</a></div>
<a class="c-book" href="#"><div class="c-book__title">航空材料学报</div><div class="c-book__time">2026年11期</div></a>
</body></html>"""


class CnkiTests(unittest.TestCase):
    def test_cnki_clean_record(self):
        self.assertEqual(lf.cnki_clean("Co基~#@钎料@#~钎焊"), "Co基钎料钎焊")
        r = lf._cnki_record(CNKI_LIST_JSON["articleList"][0])
        self.assertEqual(r["title"], "Co基钎料钎焊CMC/高温合金接头界面组织")
        self.assertEqual(r["authors"], ["陈修凯", "陶军", "柴禄"])
        self.assertEqual(r["keywords"], ["钎料", "高温合金", "界面组织"])
        self.assertEqual(r["journal"], "航空材料学报")
        self.assertEqual(r["year"], 2026)
        self.assertEqual(r["issue"], "3")
        self.assertEqual(r["cnki_id"], "HKGJ202603009")
        self.assertTrue(r["abstract_truncated"])
        self.assertFalse(r["abstract"].endswith("..."))
        self.assertEqual(r["url"], "https://www.cnki.com.cn/Article/CJFDTOTAL-HKGJ202603009.htm")
        empty = lf._cnki_record(CNKI_LIST_JSON["articleList"][1])
        self.assertEqual(empty["authors"], [])
        self.assertFalse(empty["abstract_truncated"])
        self.assertEqual(empty["url"], "")

    def test_cnki_search_params(self):
        p = lf._cnki_search_params("高温合金钎料", "title", 10, 2020, 2024)
        self.assertEqual(p["searchType"], "MulityTermsSearch")
        self.assertEqual(p["Title"], "高温合金钎料")
        self.assertEqual(p["Theme"], "")
        self.assertEqual(p["PublishTimeBegin"], "2020-01-01")
        self.assertEqual(p["PublishTimeEnd"], "2024-12-31")
        p = lf._cnki_search_params("钎焊", "all", 10, None, None)
        self.assertEqual(p["searchType"], "QuickSearch")
        self.assertEqual(p["Content"], "钎焊")
        self.assertEqual(p["Order"], "1")

    def test_cnki_detail_parse(self):
        html = CNKI_DETAIL_HTML.encode("utf-8")
        with mock.patch.object(lf, "_cnki_open", return_value=(html, lf.CNKI_WAP_DETAIL.format(cnki_id="X"))):
            info = lf.cnki_detail("X", cfg(), object())
        self.assertEqual(info["status"], "ok")
        self.assertEqual(info["authors"], ["张三", "李四"])
        self.assertEqual(info["affiliations"], ["示例大学材料学院", "示例研究所"])
        self.assertEqual(info["keywords"], ["钎料", "高温合金"])
        self.assertEqual(info["journal"], "航空材料学报")
        self.assertEqual(info["issue"], "11")
        self.assertTrue(info["abstract_truncated"])
        self.assertIn("降熔元素", info["abstract"])

    def test_cnki_detail_blocked(self):
        page = "<html><title>安全验证</title><body>请完成安全验证</body></html>".encode("utf-8")
        final = "https://wap.cnki.net/touch/verify?returnurl=x"
        with mock.patch.object(lf, "_cnki_open", return_value=(page, final)):
            info = lf.cnki_detail("X", cfg(), object())
        self.assertEqual(info["status"], "blocked")

    def test_cnki_search_flow_and_cli(self):
        calls = []

        def fake_open(opener, url, c, source, data=None, headers=None, timeout=None):
            calls.append((url, data))
            if url == lf.CNKI_SEARCH_API:
                return json.dumps(CNKI_LIST_JSON, ensure_ascii=False).encode("utf-8"), url
            return b"<html>ok</html>", url

        with mock.patch.object(lf, "_cnki_open", side_effect=fake_open), redirect_stdout(io.StringIO()) as buf:
            code = lf.main(["cnki", "高温合金钎料", "--field", "title", "-n", "1"])
        self.assertEqual(code, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["returned"], 1)
        self.assertEqual(data["records"][0]["cnki_id"], "HKGJ202603009")
        self.assertEqual(len(calls), 2)
        self.assertIn(b"Title=", calls[1][1])

    def test_cnki_blocked_cli(self):
        def fake_open(*a, **k):
            raise lf.SourceError("cnki", "u", "HTTP 403（可能触发访问限制）", status=403)

        with mock.patch.object(lf, "_cnki_open", side_effect=fake_open), redirect_stdout(io.StringIO()) as buf:
            code = lf.main(["cnki", "钎焊"])
        self.assertEqual(code, 2)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["status"], "blocked")

    def test_cnki_detail_budget_stops_on_block(self):
        list_calls = []

        def fake_open(opener, url, c, source, data=None, headers=None, timeout=None):
            if url == lf.CNKI_SEARCH_API:
                payload = {"totalCount": 3, "articleList": [CNKI_LIST_JSON["articleList"][0]] * 3}
                return json.dumps(payload, ensure_ascii=False).encode("utf-8"), url
            if url == lf.CNKI_SEARCH_PAGE or url.startswith(lf.CNKI_SEARCH_PAGE + "?"):
                return b"<html>ok</html>", url
            list_calls.append(url)
            return "<html>安全验证</html>".encode("utf-8"), "https://wap.cnki.net/touch/verify"

        with mock.patch.object(lf, "_cnki_open", side_effect=fake_open):
            res = lf.cnki_search("x", cfg(), detail=True, detail_limit=3, limit=3)
        self.assertEqual(res["status"], "partial")
        self.assertEqual(len(list_calls), 1)
        self.assertEqual(res["records"][0]["detail_status"], "blocked")
        self.assertEqual(res["records"][1]["detail_status"], "skipped_blocked")


class ScholarTests(unittest.TestCase):
    def test_scholar_requires_key(self):
        with mock.patch.object(lf.Config, "from_env", return_value=cfg()), redirect_stdout(io.StringIO()) as buf:
            code = lf.main(["scholar", "brazing"])
        self.assertEqual(code, 2)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["status"], "unavailable")

    def test_scholar_mapping(self):
        api = {
            "organic_results": [
                {
                    "title": "Synergistic design of brazing filler metals",
                    "link": "https://example.org/1",
                    "snippet": "This review discusses brazing filler metals for superalloys.",
                    "publication_info": {
                        "summary": "Y Zhang, X Li - Journal of Alloys and Compounds, 2024 - Elsevier",
                        "authors": [{"name": "Y Zhang"}, {"name": "X Li"}],
                    },
                    "inline_links": {"cited_by": {"total": 12}},
                }
            ]
        }
        with mock.patch.object(lf, "http_get_json", return_value=api) as mocked:
            res = lf.search_google_scholar("brazing", cfg(serpapi_key="secret-key"), limit=5, year_from=2020)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["count"], 1)
        r = res["records"][0]
        self.assertEqual(r["authors"], ["Y Zhang", "X Li"])
        self.assertEqual(r["year"], 2024)
        self.assertEqual(r["cited_by"], 12)
        self.assertEqual(r["via"], "serpapi")
        url = mocked.call_args[0][0]
        self.assertIn("engine=google_scholar", url)
        self.assertIn("as_ylo=2020", url)

    def test_scholar_error_message_masks_key(self):
        def boom(url, c, source):
            raise lf.SourceError(source, "https://serpapi.com/search.json", "HTTP 401 secret-key")

        with mock.patch.object(lf, "http_get_json", side_effect=boom):
            with self.assertRaises(lf.SourceError) as ctx:
                lf.search_google_scholar("x", cfg(serpapi_key="secret-key"))
        self.assertNotIn("secret-key", str(ctx.exception))
        self.assertIn("***", str(ctx.exception))


class ImportTests(unittest.TestCase):
    RIS = (
        "TY  - JOUR\nAU  - 刘申\nAU  - 张铁邦\nTI  - 示例题名一\nJO  - 焊管\nPY  - 2026\n"
        "VL  - 49\nIS  - 11\nSP  - 1\nEP  - 10\nAB  - 示例摘要一。\nKW  - 钎焊\nKW  - 高温合金\n"
        "AD  - 示例大学\nDO  - 10.1000/example.1\nUR  - https://example.org/1\nER  - \n"
    )
    TAGGED = (
        "%0 Journal Article\n%A 张三\n%A 李四\n%T 示例题名二\n%J 航空材料学报\n%D 2025年\n"
        "%V 45\n%N 6\n%P 10-20\n%X 示例摘要二。\n%K 单晶；钎焊\n%+ 示例研究所\n"
        "%R 10.1000/example.2\n%U https://example.org/2\n"
    )
    BIB = (
        "@article{key1,\n author = {王五 and 赵六},\n title = {示例题名三},\n journal = {焊接学报},\n"
        " year = {2024},\n number = {3},\n pages = {5--15},\n keywords = {钎料; 综述},\n"
        " abstract = {示例摘要三。},\n doi = {10.1000/example.3}\n}\n"
    )
    NOTE_EXPRESS = (
        "{Reference Type}: Journal Article\n"
        "{Title}: 示例题名四\n"
        "{Author}: 陈修凯; 陶军\n"
        "{Author Address}: 哈尔滨工业大学材料科学与工程学院\n"
        "{Journal}: 航空材料学报\n"
        "{Year}: 2026\n"
        "{Volume}: 46\n"
        "{Issue}: 3\n"
        "{Pages}: 25-34\n"
        "{Keywords}: 钎料; 高温合金; 界面组织\n"
        "{Abstract}: 示例摘要四：研究了钎料对界面组织的影响。\n"
        "{DOI}: 10.1000/example.4\n"
        "{URL}: https://example.org/article/4\n"
        "\n"
        "{Reference Type}: Journal Article\n"
        "{Title}: 示例题名五\n"
        "{Author}: 李四\n"
        "{Journal}: 焊接学报\n"
        "{Year}: 2025\n"
    )

    def test_parse_ris(self):
        raws = lf.parse_ris_records(self.RIS)
        self.assertEqual(len(raws), 1)
        r = lf._normalize_import_record(raws[0], "ris", "a.ris")
        self.assertEqual(r["authors"], ["刘申", "张铁邦"])
        self.assertEqual(r["keywords"], ["钎焊", "高温合金"])
        self.assertEqual(r["affiliations"], ["示例大学"])
        self.assertEqual(r["pages"], "1-10")
        self.assertEqual(r["doi"], "10.1000/example.1")
        self.assertEqual(r["type"], "journal-article")

    def test_parse_tagged(self):
        raws = lf.parse_tagged_records(self.TAGGED)
        self.assertEqual(len(raws), 1)
        r = lf._normalize_import_record(raws[0], "tagged", "a.enw")
        self.assertEqual(r["authors"], ["张三", "李四"])
        self.assertEqual(r["year"], 2025)
        self.assertEqual(r["issue"], "6")
        self.assertEqual(r["affiliations"], ["示例研究所"])
        self.assertEqual(r["keywords"], ["单晶", "钎焊"])
        self.assertEqual(r["doi"], "10.1000/example.2")

    def test_parse_bib_and_dedupe(self):
        raws = lf.parse_bib_records(self.BIB)
        self.assertEqual(len(raws), 1)
        r = lf._normalize_import_record(raws[0], "bib", "a.bib")
        self.assertEqual(r["authors"], ["王五", "赵六"])
        self.assertEqual(r["pages"], "5-15")
        self.assertEqual(r["keywords"], ["钎料", "综述"])
        # 同名同年记录合并，空字段由另一条补齐
        a = dict(r, abstract="", affiliations=[], volume="")
        b = dict(r, abstract="更完整摘要", affiliations=["示例单位"], volume="46")
        merged = lf._merge_import_records([a, b])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["abstract"], "更完整摘要")
        self.assertEqual(merged[0]["affiliations"], ["示例单位"])
        self.assertEqual(merged[0]["volume"], "46")

    def test_import_cli_gb18030(self):
        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "cnki.txt"
            p1.write_bytes(self.TAGGED.encode("gb18030"))
            p2 = Path(td) / "wf.ris"
            p2.write_text(self.RIS, encoding="utf-8")
            out = Path(td) / "out.json"
            with redirect_stdout(io.StringIO()):
                code = lf.main(["import", str(p1), str(p2), "-o", str(out)])
            self.assertEqual(code, 0)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["count"], 2)
            self.assertEqual([f["format"] for f in data["files"]], ["tagged", "ris"])
            self.assertEqual(data["records"][0]["title"], "示例题名二")

    def test_parse_export_detect(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "x.txt"
            p.write_text(self.RIS, encoding="utf-8")
            fmt, recs = lf.parse_export_file(p)
            self.assertEqual(fmt, "ris")
            self.assertEqual(len(recs), 1)
            p.write_text(self.BIB, encoding="utf-8")
            fmt, recs = lf.parse_export_file(p)
            self.assertEqual(fmt, "bib")
            self.assertEqual(len(recs), 1)

    def test_parse_noteexpress(self):
        raws = lf.parse_noteexpress_records(self.NOTE_EXPRESS)
        self.assertEqual(len(raws), 2)
        r = lf._normalize_import_record(raws[0], "noteexpress", "a.txt")
        self.assertEqual(r["title"], "示例题名四")
        self.assertEqual(r["authors"], ["陈修凯", "陶军"])
        self.assertEqual(r["affiliations"], ["哈尔滨工业大学材料科学与工程学院"])
        self.assertEqual(r["journal"], "航空材料学报")
        self.assertEqual(r["year"], 2026)
        self.assertEqual(r["volume"], "46")
        self.assertEqual(r["issue"], "3")
        self.assertEqual(r["pages"], "25-34")
        self.assertEqual(r["keywords"], ["钎料", "高温合金", "界面组织"])
        self.assertIn("界面组织", r["abstract"])
        self.assertEqual(r["doi"], "10.1000/example.4")
        self.assertEqual(r["url"], "https://example.org/article/4")
        self.assertEqual(r["type"], "journal-article")
        r2 = lf._normalize_import_record(raws[1], "noteexpress", "a.txt")
        self.assertEqual(r2["title"], "示例题名五")
        self.assertEqual(r2["journal"], "焊接学报")
        self.assertEqual(r2["year"], 2025)
        self.assertEqual(r2["authors"], ["李四"])

    def test_import_noteexpress_detect_and_cli(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "cnki-noteexpress.txt"
            p.write_bytes(self.NOTE_EXPRESS.encode("gb18030"))
            fmt, recs = lf.parse_export_file(p)
            self.assertEqual(fmt, "noteexpress")
            self.assertEqual(len(recs), 2)
            out = Path(td) / "out.json"
            with redirect_stdout(io.StringIO()):
                code = lf.main(["import", str(p), "-o", str(out)])
            self.assertEqual(code, 0)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["files"][0]["format"], "noteexpress")
            self.assertEqual(data["count"], 2)
            self.assertEqual(data["records"][0]["affiliations"], ["哈尔滨工业大学材料科学与工程学院"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
