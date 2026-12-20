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


if __name__ == "__main__":
    unittest.main(verbosity=2)
