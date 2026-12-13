#!/usr/bin/env python3
"""
test_gsc_fix.py v2.0 - 25-case automated verification suite for gsc-indexing-fix-skill.
Covers RFC 9309 robots.txt, Sitemaps 0.9 (<sitemapindex> recursion, gzip, BOM,
same-day lastmod), strict trailing-slash canonicals, 2MB HTML truncation,
CJK percent-decoded URLs, semicolon CSVs, strict --fix idempotency,
Delta Battle Card, and --share-card Markdown output.
"""

from __future__ import annotations

import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import gsc_csv_triage
import gsc_fix
import sitemap_doctor


LONG_UNIQUE_BODY_A = (
    "Google Search Console indexing diagnostics require separating crawl discovery problems "
    "from post-crawl content evaluation signals. When a static site launches on GitHub Pages "
    "or Cloudflare Pages, new URLs frequently enter the crawl queue without immediate fetching. "
    "Building strong internal link pathways from the homepage to topic hubs reduces click depth "
    "and signals priority to Googlebot. "
) * 8

LONG_UNIQUE_BODY_B = (
    "Technical canonicalization aligns four independent signals: the HTML canonical link element, "
    "the XML sitemap location entries, internal anchor href targets, and HTTP 301 redirect chains. "
    "When these four signals disagree across apex domains, www subdomains, or trailing slashes, "
    "Googlebot overrides user declarations and reports duplicate canonical exclusions. "
) * 8

LONG_DUP_BODY = (
    "Enterprise cloud migration checklist covering DNS cutover, TLS certificate validation, "
    "database replication lag monitoring, zero-downtime blue-green deployment pipelines, "
    "automated rollback triggers, observability dashboards, and post-launch latency audits. "
) * 8


class TestGscIndexingFixV2(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="gsc_fix_v2_")
        self.docs = os.path.join(self.tmp, "docs")
        os.makedirs(self.docs, exist_ok=True)
        os.makedirs(os.path.join(self.docs, "blog"), exist_ok=True)

        with open(os.path.join(self.docs, "CNAME"), "w", encoding="utf-8") as f:
            f.write("example.com\n")

        with open(os.path.join(self.docs, "index.html"), "w", encoding="utf-8") as f:
            f.write(
                f"<!DOCTYPE html><html><head><title>Home</title></head><body>"
                f"<h1>Welcome</h1><a href='/guide-a.html'>Guide A</a>"
                f"<a href='/missing-page.html'>Broken</a><p>{LONG_UNIQUE_BODY_A}</p></body></html>"
            )

        with open(os.path.join(self.docs, "guide-a.html"), "w", encoding="utf-8") as f:
            f.write(
                f"<!DOCTYPE html><html><head><title>Guide A</title>"
                f"<link rel='canonical' href='http://www.example.com/guide-a.html'></head>"
                f"<body><h1>Guide A</h1><p>{LONG_UNIQUE_BODY_B}</p></body></html>"
            )

        with open(os.path.join(self.docs, "blog", "orphan.html"), "w", encoding="utf-8") as f:
            f.write(
                f"<!DOCTYPE html><html><head><title>Orphan Post</title></head>"
                f"<body><h1>Orphan Post</h1><p>{LONG_UNIQUE_BODY_A} Extra unique notes.</p></body></html>"
            )

        for name in ("dup-1.html", "dup-2.html"):
            with open(os.path.join(self.docs, name), "w", encoding="utf-8") as f:
                f.write(
                    f"<!DOCTYPE html><html><head><title>{name}</title></head>"
                    f"<body><h1>{name}</h1><p>{LONG_DUP_BODY}</p></body></html>"
                )

        with open(os.path.join(self.docs, "soft404.html"), "w", encoding="utf-8") as f:
            f.write(
                "<!DOCTYPE html><html><head><title>Coming Soon</title></head>"
                "<body><h1>Coming Soon</h1><p>This page is under construction.</p></body></html>"
            )

        with open(os.path.join(self.docs, "private.html"), "w", encoding="utf-8") as f:
            f.write(
                "<!DOCTYPE html><html><head><title>Private</title>"
                "<meta name='robots' content='noindex, nofollow'></head>"
                "<body><h1>Private</h1><p>Internal draft.</p></body></html>"
            )

        with open(os.path.join(self.docs, "404.html"), "w", encoding="utf-8") as f:
            f.write("<!DOCTYPE html><html><head><title>404</title></head><body><h1>Not Found</h1></body></html>")

        bad_sitemap = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            "  <url><loc>https://example.com/</loc></url>\n"
            "  <url><loc>http://example.com/private.html</loc></url>\n"
            "  <url><loc>https://example.com/404.html</loc></url>\n"
            "</urlset>\n"
        )
        with open(os.path.join(self.docs, "sitemap.xml"), "wb") as f:
            f.write(b"\xef\xbb\xbf" + bad_sitemap.encode("utf-8"))

        with open(os.path.join(self.docs, "robots.txt"), "w", encoding="utf-8") as f:
            f.write("User-agent: *\nDisallow: /sitemap.xml\n")

        csv_content = (
            "URL,Last crawled\n"
            "https://example.com/blog/orphan.html,\n"
            "https://example.com/soft404.html,2026-12-01\n"
            "https://example.com/private.html,2026-12-02\n"
            "https://example.com/guide-a.html?utm_source=twitter,\n"
            "https://example.com/deleted-old.html,2026-11-20\n"
        )
        self.csv_path = os.path.join(self.tmp, "Table.csv")
        with open(self.csv_path, "wb") as f:
            f.write(b"\xef\xbb\xbf" + csv_content.encode("utf-8"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    # --- Sitemap Doctor & Protocol Tests (1-10) ---
    def test_01_sitemap_bom_and_robots_block(self) -> None:
        res = sitemap_doctor.diagnose_local_sitemap(
            os.path.join(self.docs, "sitemap.xml"),
            expected_base_url="https://example.com",
            robots_file=os.path.join(self.docs, "robots.txt"),
        )
        self.assertEqual(res["verdict"], "REAL_FETCH_BLOCKER")
        fails = {c["code"] for c in res["checks"] if c["status"] == "FAIL"}
        self.assertTrue({"UTF8_BOM", "HOST_CONSISTENCY", "ROBOTS_BLOCKS_SITEMAP"}.issubset(fails))

    def test_02_sitemap_spa_html_masquerade(self) -> None:
        res = sitemap_doctor.diagnose_sitemap_bytes(
            b"<!DOCTYPE html><html><body><div id='root'></div></body></html>",
            source_label="https://spa.example.com/sitemap.xml",
            http_meta={"status_code": 200, "final_url": "https://spa.example.com/sitemap.xml", "redirects": [], "content_type": "text/html", "x_robots_tag": "", "error": None},
        )
        self.assertEqual(res["verdict"], "REAL_FETCH_BLOCKER")
        fails = {c["code"] for c in res["checks"] if c["status"] == "FAIL"}
        self.assertTrue({"CONTENT_TYPE", "HTML_MASQUERADE"}.issubset(fails))

    def test_03_sitemap_clean_returns_likely_gsc_deferred(self) -> None:
        xml = b'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://example.com/</loc></url></urlset>'
        res = sitemap_doctor.diagnose_sitemap_bytes(
            xml,
            source_label="https://example.com/sitemap.xml",
            expected_base_url="https://example.com",
            robots_text="User-agent: *\nAllow: /\nSitemap: https://example.com/sitemap.xml\n",
            http_meta={"status_code": 200, "final_url": "https://example.com/sitemap.xml", "redirects": [], "content_type": "application/xml", "x_robots_tag": "", "error": None},
        )
        self.assertEqual(res["verdict"], "LIKELY_GSC_DEFERRED")
        self.assertTrue(any("?v=1" in a for a in res["next_actions"]))

    def test_04_sitemap_gzip_valid(self) -> None:
        xml = b'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://example.com/</loc></url></urlset>'
        res = sitemap_doctor.diagnose_sitemap_bytes(gzip.compress(xml), "sitemap.xml.gz", "https://example.com")
        self.assertEqual(res["verdict"], "LIKELY_GSC_DEFERRED")
        self.assertEqual(res["url_count"], 1)

    def test_05_sitemap_index_1_level_recursion(self) -> None:
        idx_dir = os.path.join(self.tmp, "idx_site")
        os.makedirs(idx_dir, exist_ok=True)
        child_xml = '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://example.com/a.html</loc></url><url><loc>https://example.com/b.html</loc></url></urlset>'
        parent_xml = '<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://example.com/sitemap-posts.xml</loc></sitemap></sitemapindex>'
        with open(os.path.join(idx_dir, "sitemap-posts.xml"), "w", encoding="utf-8") as f:
            f.write(child_xml)
        with open(os.path.join(idx_dir, "sitemap.xml"), "w", encoding="utf-8") as f:
            f.write(parent_xml)
        res = sitemap_doctor.diagnose_local_sitemap(os.path.join(idx_dir, "sitemap.xml"), "https://example.com")
        self.assertTrue(res["is_sitemap_index"])
        self.assertEqual(res["url_count"], 2)
        self.assertIn("https://example.com/a.html", res["all_urls"])

    def test_missing_local_child(self) -> None:
        root = Path(self.tmp)
        index = root / "sitemap.xml"
        base = "https://example.org"
        ns = "http://www.sitemaps.org/schemas/sitemap/0.9"

        def diagnose(*names):
            entries = "".join(f"<sitemap><loc>{base}/{name}</loc></sitemap>" for name in names)
            index.write_text(f'<sitemapindex xmlns="{ns}">{entries}</sitemapindex>', encoding="utf-8")
            report = sitemap_doctor.diagnose_local_sitemap(str(index), base)
            check = next(c for c in report["checks"] if c["code"] == "SITEMAP_INDEX_CHILDREN")
            return report, check

        report, check = diagnose("missing.xml")
        self.assertGreaterEqual(report["fail_count"], 1)
        self.assertEqual(check["status"], "FAIL")
        self.assertIn("missing.xml", check["detail"])
        self.assertIn("expanded 0", check["detail"])

        (root / "ok.xml").write_text(
            f'<urlset xmlns="{ns}"><url><loc>{base}/a</loc></url></urlset>', encoding="utf-8"
        )
        (root / "broken.xml").write_text("<urlset>", encoding="utf-8")
        report, check = diagnose("ok.xml", "missing.xml", "broken.xml")
        self.assertEqual(report["all_urls"], [f"{base}/a"])
        self.assertEqual(check["status"], "FAIL")
        self.assertIn("expanded 1", check["detail"])
        self.assertIn("missing.xml", check["detail"])
        self.assertIn("broken.xml", check["detail"])

        (root / "mixed.xml").write_text(
            f'<urlset xmlns="{ns}"><url><loc>{base}/b</loc></url>'
            '<url><loc>/relative</loc></url></urlset>', encoding="utf-8"
        )
        report, check = diagnose("mixed.xml", "ok.xml")
        self.assertEqual(check["status"], "FAIL")
        self.assertIn("expanded 1", check["detail"])
        self.assertEqual(report["all_urls"], [f"{base}/b", "/relative", f"{base}/a"])

        with patch.object(sitemap_doctor, "MAX_CHILD_SITEMAPS", 1):
            report, check = diagnose("ok.xml", "missing.xml")
        self.assertEqual(check["status"], "WARN")
        self.assertIn("expanded 1", check["detail"])
        self.assertIn("1 unchecked", check["detail"])
        self.assertEqual(report["all_urls"], [f"{base}/a"])

    def test_local_project_child_paths(self) -> None:
        root = Path(self.tmp) / "project"
        root.mkdir()
        base = "https://example.org/repo"
        ns = "http://www.sitemaps.org/schemas/sitemap/0.9"
        for name in ("news map.xml", "a%20b.xml", "../outside.xml"):
            (root / name).write_text(
                f'<urlset xmlns="{ns}"><url><loc>{base}/post</loc></url></urlset>', encoding="utf-8"
            )
        names = ["news%20map.xml", "a%2520b.xml", "%2E%2E/outside.xml", "absent.xml"]
        entries = "".join(f"<sitemap><loc>{base}/{name}</loc></sitemap>" for name in names)
        index = root / "sitemap.xml"
        index.write_text(f'<sitemapindex xmlns="{ns}">{entries}</sitemapindex>', encoding="utf-8")
        report = sitemap_doctor.diagnose_local_sitemap(str(index), base + "/")
        check = next(c for c in report["checks"] if c["code"] == "SITEMAP_INDEX_CHILDREN")
        self.assertEqual(check["status"], "FAIL")
        self.assertIn("expanded 2", check["detail"])
        self.assertIn("outside.xml", check["detail"])
        self.assertIn("absent.xml", check["detail"])
        self.assertEqual(report["url_count"], 2)

    def test_06_sitemap_same_day_lastmod_warning(self) -> None:
        entries = "".join(f"<url><loc>https://example.com/p{i}.html</loc><lastmod>2026-12-10</lastmod></url>" for i in range(6))
        xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{entries}</urlset>'.encode("utf-8")
        res = sitemap_doctor.diagnose_sitemap_bytes(xml, "sitemap.xml", "https://example.com")
        warns = {c["code"] for c in res["checks"] if c["status"] == "WARN"}
        self.assertIn("SAME_DAY_LASTMOD", warns)

    def test_invalid_lastmod_calendar(self) -> None:
        path = Path(self.tmp) / "sitemap.xml"

        def warnings(value, count=1):
            entries = "".join(
                f"<url><loc>https://example.org/{i}</loc><lastmod>{value}</lastmod></url>"
                for i in range(count)
            )
            path.write_text(
                f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{entries}</urlset>',
                encoding="utf-8",
            )
            report = sitemap_doctor.diagnose_local_sitemap(str(path), "https://example.org")
            self.assertEqual(report["fail_count"], 0)
            return {c["code"] for c in report["checks"] if c["status"] == "WARN"}

        for value in ("2025-02-31", "2025-02-29", "2024-02-29T25:00:00Z", "2024-02-29T09:30+01:60"):
            with self.subTest(value=value):
                self.assertIn("LASTMOD_FORMAT", warnings(value))
        for value in ("2024-02-29", "2024-02-29T01:02:03Z", "2024-02-29T12:30:01.1+08:00"):
            with self.subTest(value=value):
                self.assertNotIn("LASTMOD_FORMAT", warnings(value))
        self.assertNotIn("SAME_DAY_LASTMOD", warnings("2025-02-31", 6))

    def test_07_sitemap_unescaped_ampersand_detected(self) -> None:
        xml = b'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://example.com/?a=1&b=2</loc></url></urlset>'
        res = sitemap_doctor.diagnose_sitemap_bytes(xml, "sitemap.xml")
        self.assertEqual(res["verdict"], "REAL_FETCH_BLOCKER")
        self.assertTrue(any("&amp;" in c.get("fix_hint", "") for c in res["checks"]))

    def test_08_sitemap_wrong_namespace_detected(self) -> None:
        xml = b'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://wrong.example/ns"><url><loc>https://example.com/</loc></url></urlset>'
        res = sitemap_doctor.diagnose_sitemap_bytes(xml, "sitemap.xml")
        fails = {c["code"] for c in res["checks"] if c["status"] == "FAIL"}
        self.assertIn("XML_NAMESPACE", fails)

    def test_09_rfc9309_robots_wildcard_and_allow_precedence(self) -> None:
        r1 = "User-agent: *\nDisallow: /*\nAllow: /public/\n"
        self.assertTrue(sitemap_doctor.parse_robots_blocks(r1, "/blog/post.html"))
        self.assertFalse(sitemap_doctor.parse_robots_blocks(r1, "/public/guide.html"))

    def test_10_rfc9309_robots_end_anchor_dollar(self) -> None:
        r2 = "User-agent: Googlebot\nDisallow: /*.pdf$\n"
        self.assertTrue(sitemap_doctor.parse_robots_blocks(r2, "/docs/file.pdf"))
        self.assertFalse(sitemap_doctor.parse_robots_blocks(r2, "/docs/file.pdf.html"))

    # --- Site Audit & Edge Cases (11-18) ---
    def test_11_full_audit_catches_orphans_duplicates_soft404_pollution(self) -> None:
        report = gsc_fix.run_audit(self.docs, "", error_slug="discovered-not-indexed", gsc_csv_path=self.csv_path)
        self.assertEqual(report["base_url"], "https://example.com")
        self.assertIn("/blog/orphan.html", report["orphan_routes"])
        self.assertGreaterEqual(report["summary"]["duplicate_pairs"], 1)
        cmap = {c["code"]: c["status"] for c in report["checks"]}
        self.assertEqual(cmap["SOFT_404_PAGES"], "FAIL")
        self.assertEqual(cmap["BROKEN_INTERNAL_LINKS"], "FAIL")
        self.assertEqual(cmap["SITEMAP_POLLUTION"], "FAIL")

    def test_12_strict_trailing_slash_canonical_mismatch(self) -> None:
        ts_dir = os.path.join(self.tmp, "ts_site")
        os.makedirs(os.path.join(ts_dir, "about"), exist_ok=True)
        with open(os.path.join(ts_dir, "about", "index.html"), "w", encoding="utf-8") as f:
            # Route is /about/ (with trailing slash), but canonical omits trailing slash!
            f.write(f"<!DOCTYPE html><html><head><title>About</title><link rel='canonical' href='https://example.com/about'></head><body><p>{LONG_UNIQUE_BODY_A}</p></body></html>")
        report = gsc_fix.run_audit(ts_dir, "https://example.com")
        cmap = {c["code"]: c["status"] for c in report["checks"]}
        self.assertEqual(cmap["CANONICAL_CONSISTENCY"], "FAIL")

    def test_13_googlebot_2mb_html_truncation_detected(self) -> None:
        big_dir = os.path.join(self.tmp, "big_site")
        os.makedirs(big_dir, exist_ok=True)
        with open(os.path.join(big_dir, "index.html"), "w", encoding="utf-8") as f:
            f.write("<!DOCTYPE html><html><head><title>Big</title></head><body>" + ("A" * (2 * 1024 * 1024 + 100)) + "</body></html>")
        report = gsc_fix.run_audit(big_dir, "https://example.com")
        cmap = {c["code"]: c["status"] for c in report["checks"]}
        self.assertEqual(cmap["HTML_SIZE_2MB"], "FAIL")

    def test_14_directory_level_robots_block_detected(self) -> None:
        rb_dir = os.path.join(self.tmp, "rb_site")
        os.makedirs(os.path.join(rb_dir, "blog"), exist_ok=True)
        with open(os.path.join(rb_dir, "robots.txt"), "w", encoding="utf-8") as f:
            f.write("User-agent: *\nDisallow: /blog/\n")
        with open(os.path.join(rb_dir, "blog", "post.html"), "w", encoding="utf-8") as f:
            f.write(f"<!DOCTYPE html><html><head><title>Post</title></head><body><p>{LONG_UNIQUE_BODY_A}</p></body></html>")
        report = gsc_fix.run_audit(rb_dir, "https://example.com")
        cmap = {c["code"]: c["status"] for c in report["checks"]}
        self.assertEqual(cmap["ROBOTS_TXT"], "FAIL")

    def test_15_cjk_percent_encoded_url_in_gsc_csv(self) -> None:
        cjk_dir = os.path.join(self.tmp, "cjk_site")
        os.makedirs(cjk_dir, exist_ok=True)
        with open(os.path.join(cjk_dir, "指南.html"), "w", encoding="utf-8") as f:
            f.write(f"<!DOCTYPE html><html><head><title>指南</title></head><body><p>{LONG_UNIQUE_BODY_A}</p></body></html>")
        csv_p = os.path.join(self.tmp, "zh.csv")
        with open(csv_p, "w", encoding="utf-8") as f:
            f.write("网页,上次抓取时间\nhttps://example.com/%E6%8C%87%E5%8D%97.html,\n")
        report = gsc_fix.run_audit(cjk_dir, "https://example.com", gsc_csv_path=csv_p)
        ct = report["gsc_csv_triage"]
        self.assertEqual(ct["counts"]["FIX_IMMEDIATELY"], 1)
        self.assertNotIn("MISSING_LOCAL_FILE", ct["buckets"]["FIX_IMMEDIATELY"][0]["root_cause"])

    def test_16_semicolon_delimited_european_csv(self) -> None:
        semi_p = os.path.join(self.tmp, "de.csv")
        with open(semi_p, "w", encoding="utf-8") as f:
            f.write("Seite;Zuletzt gecrawlt\nhttps://example.com/blog/orphan.html;\n")
        parsed = gsc_csv_triage.parse_gsc_csv(semi_p)
        self.assertEqual(parsed["delimiter"], ";")
        self.assertEqual(parsed["total"], 1)

    def test_17_gsc_csv_triage_buckets_and_causes(self) -> None:
        report = gsc_fix.run_audit(self.docs, "https://example.com", gsc_csv_path=self.csv_path)
        ct = report["gsc_csv_triage"]
        self.assertEqual(ct["total_urls_analyzed"], 5)
        fix_urls = {i["url"]: i["root_cause"] for i in ct["buckets"]["FIX_IMMEDIATELY"]}
        self.assertIn("ORPHAN_PAGE_ZERO_INLINKS", fix_urls["https://example.com/blog/orphan.html"])
        self.assertIn("SOFT_404_CONTENT", fix_urls["https://example.com/soft404.html"])

    def test_18_csv_bucket_truncation_bounds_tokens(self) -> None:
        big_csv = os.path.join(self.tmp, "big.csv")
        with open(big_csv, "w", encoding="utf-8") as f:
            f.write("URL,Last crawled\n")
            for i in range(40):
                f.write(f"https://example.com/missing-{i}.html,\n")
        report = gsc_fix.run_audit(self.docs, "https://example.com", gsc_csv_path=big_csv)
        ct = report["gsc_csv_triage"]
        self.assertEqual(ct["counts"]["EXPECTED_OR_IGNORE"], 40)
        self.assertEqual(len(ct["buckets"]["EXPECTED_OR_IGNORE"]), gsc_csv_triage.MAX_BUCKET_ITEMS)

    # --- Auto-Fix, Idempotency & Guardrails (19-25) ---
    def test_19_dry_run_is_non_destructive(self) -> None:
        with open(os.path.join(self.docs, "sitemap.xml"), "rb") as f:
            before = f.read()
        res = gsc_fix.apply_fixes(self.docs, "https://example.com", dry_run=True)
        self.assertEqual(res["status"], "DRY_RUN")
        with open(os.path.join(self.docs, "sitemap.xml"), "rb") as f:
            self.assertEqual(before, f.read())

    def test_20_fix_repairs_and_verifies_clean(self) -> None:
        res = gsc_fix.apply_fixes(self.docs, "https://example.com", dry_run=False, generate_html_sitemap=True)
        self.assertEqual(res["status"], "APPLIED")
        with open(os.path.join(self.docs, "sitemap.xml"), "rb") as f:
            sm_bytes = f.read()
        self.assertFalse(sm_bytes.startswith(b"\xef\xbb\xbf"))
        sm_text = sm_bytes.decode("utf-8")
        self.assertNotIn("/private.html", sm_text)
        self.assertNotIn("/404.html", sm_text)
        post = gsc_fix.run_audit(self.docs, "https://example.com")
        cmap = {c["code"]: c["status"] for c in post["checks"]}
        self.assertEqual(cmap["SITEMAP_DOCTOR"], "PASS")
        self.assertEqual(cmap["CANONICAL_CONSISTENCY"], "PASS")
        self.assertEqual(cmap["SITEMAP_POLLUTION"], "PASS")
        self.assertEqual(cmap["SITEMAP_COVERAGE"], "PASS")

    def test_21_fix_strict_idempotency_second_run_zero_actions(self) -> None:
        gsc_fix.apply_fixes(self.docs, "https://example.com", dry_run=False, generate_html_sitemap=True)
        res2 = gsc_fix.apply_fixes(self.docs, "https://example.com", dry_run=False, generate_html_sitemap=True)
        self.assertEqual(res2["action_count"], 0)

    def test_22_ssg_ephemeral_build_dir_protection(self) -> None:
        dist_dir = os.path.join(self.tmp, "dist")
        os.makedirs(dist_dir, exist_ok=True)
        with open(os.path.join(dist_dir, "index.html"), "w", encoding="utf-8") as f:
            f.write("<!DOCTYPE html><html><head><title>App</title></head><body><h1>Hi</h1></body></html>")
        res = gsc_fix.apply_fixes(dist_dir, "https://example.com", dry_run=False, force_build_dir=False)
        self.assertEqual(res["status"], "BLOCKED_EPHEMERAL_BUILD_DIR")
        res_f = gsc_fix.apply_fixes(dist_dir, "https://example.com", dry_run=False, force_build_dir=True)
        self.assertEqual(res_f["status"], "APPLIED")

    def test_23_js_shell_skips_canonical_injection(self) -> None:
        spa_dir = os.path.join(self.tmp, "spa")
        os.makedirs(spa_dir, exist_ok=True)
        with open(os.path.join(spa_dir, "index.html"), "w", encoding="utf-8") as f:
            f.write("<!DOCTYPE html><html><head><title>SPA</title></head><body><div id='root'></div></body></html>")
        res = gsc_fix.apply_fixes(spa_dir, "https://spa.example.com", dry_run=False)
        self.assertTrue(any(a["type"] == "SKIP_CANONICAL_JS_SHELL" for a in res["actions"]))

    def test_24_cli_delta_card_and_share_card(self) -> None:
        proc = subprocess.run(
            [sys.executable, os.path.join(SCRIPT_DIR, "gsc_fix.py"), "--root", self.docs, "--fix", "--share-card"],
            capture_output=True,
            text=True,
        )
        self.assertIn("GSC Indexing Diagnostic Card", proc.stdout)
        self.assertIn("Before -> After", proc.stdout)

    def test_25_cli_list_errors_and_exit_codes(self) -> None:
        p1 = subprocess.run(
            [sys.executable, os.path.join(SCRIPT_DIR, "gsc_fix.py"), "--list-errors", "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(len(json.loads(p1.stdout)), 12)
        p2 = subprocess.run(
            [sys.executable, os.path.join(SCRIPT_DIR, "gsc_fix.py"), "--root", self.docs, "--json"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(p2.returncode, 1)



    def test_26_gsc_zip_archive_triage_and_summary_hint(self) -> None:
        import zipfile
        zip_path = os.path.join(self.tmp, "gsc_export.zip")
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("Chart.csv", "Date,Not indexed,Indexed\n2026-12-01,10,5\n")
            zf.writestr("Table.csv", "URL,Last crawled\nhttps://example.com/a.html,N/A\nhttps://example.com/b.html,2026-12-09\n")
        parsed = gsc_csv_triage.parse_gsc_csv(zip_path)
        self.assertEqual(len(parsed["rows"]), 2)
        summary_csv = os.path.join(self.tmp, "ReasonSummary.csv")
        with open(summary_csv, "w", encoding="utf-8") as f:
            f.write("Reason,Source,Validation,Pages\nDiscovered - currently not indexed,Website,Not Started,42\n")
        parsed_sum = gsc_csv_triage.parse_gsc_csv(summary_csv)
        self.assertIn("diagnostic_hint", parsed_sum)

    def test_27_duplicate_canonical_detection_and_deduplication(self) -> None:
        d = os.path.join(self.tmp, "dupcanon")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
            f.write(
                "<!DOCTYPE html><html><head><title>Dup</title>"
                '<link rel="canonical" href="https://example.com/">'
                '<link rel="canonical" href="https://other.example.com/">'
                "</head><body><h1>Home</h1><p>" + ("word " * 260) + "</p></body></html>"
            )
        rep = gsc_fix.run_audit(d, "https://example.com")
        cmap = {c["code"]: c["status"] for c in rep["checks"]}
        self.assertEqual(cmap["DUPLICATE_CANONICAL_TAGS"], "FAIL")
        gsc_fix.apply_fixes(d, "https://example.com", dry_run=False)
        with open(os.path.join(d, "index.html"), "r", encoding="utf-8") as f:
            fixed_html = f.read()
        self.assertEqual(fixed_html.lower().count('rel="canonical"'), 1)

    def test_28_hreflang_self_ref_and_reciprocity_conflict(self) -> None:
        d = os.path.join(self.tmp, "hreflang")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
            f.write(
                '<!DOCTYPE html><html><head><title>EN</title><link rel="canonical" href="https://example.com/">'
                '<link rel="alternate" hreflang="es" href="https://example.com/es.html"></head>'
                "<body><h1>EN</h1><p>" + ("hello " * 260) + "</p><a href='/es.html'>ES</a></body></html>"
            )
        with open(os.path.join(d, "es.html"), "w", encoding="utf-8") as f:
            f.write(
                '<!DOCTYPE html><html><head><title>ES</title><link rel="canonical" href="https://example.com/es.html">'
                '<link rel="alternate" hreflang="es" href="https://example.com/es.html"></head>'
                "<body><h1>ES</h1><p>" + ("hola " * 260) + "</p></body></html>"
            )
        rep = gsc_fix.run_audit(d, "https://example.com")
        cmap = {c["code"]: c["status"] for c in rep["checks"]}
        self.assertEqual(cmap["HREFLANG_CONFLICT"], "WARN")

    def test_29_nested_sitemapindex_fail(self) -> None:
        raw = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            b"<sitemap><loc>https://example.com/child.xml</loc></sitemap>"
            b"</sitemapindex>"
        )
        res = sitemap_doctor.diagnose_sitemap_bytes(raw, "nested_index.xml", recurse_index=False)
        cmap = {c["code"]: c["status"] for c in res["checks"]}
        self.assertEqual(cmap["NESTED_SITEMAP_INDEX"], "FAIL")

    def test_30_render_asset_blocked_by_robots(self) -> None:
        d = os.path.join(self.tmp, "assetblock")
        os.makedirs(os.path.join(d, "assets"), exist_ok=True)
        with open(os.path.join(d, "assets", "app.js"), "w", encoding="utf-8") as f:
            f.write("console.log('ok');")
        with open(os.path.join(d, "robots.txt"), "w", encoding="utf-8") as f:
            f.write("User-agent: *\nDisallow: /assets/\n")
        with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
            f.write(
                '<!DOCTYPE html><html><head><title>App</title><link rel="canonical" href="https://example.com/">'
                '<script src="/assets/app.js"></script></head><body><h1>Hi</h1><p>' + ("word " * 260) + "</p></body></html>"
            )
        rep = gsc_fix.run_audit(d, "https://example.com")
        cmap = {c["code"]: c["status"] for c in rep["checks"]}
        self.assertEqual(cmap["ROBOTS_BLOCKS_RENDER_ASSET"], "FAIL")

    def test_31_html_sitemap_linked_from_index_and_idempotent(self) -> None:
        res1 = gsc_fix.apply_fixes(self.docs, "https://example.com", dry_run=False, generate_html_sitemap=True)
        self.assertTrue(any(a["type"] == "LINK_HTML_SITEMAP_IN_INDEX" for a in res1["actions"]))
        with open(os.path.join(self.docs, "index.html"), "r", encoding="utf-8") as f:
            self.assertIn("/sitemap-links.html", f.read())
        res2 = gsc_fix.apply_fixes(self.docs, "https://example.com", dry_run=False, generate_html_sitemap=True)
        self.assertEqual(res2["action_count"], 0)

    def test_32_sitemap_sharding_when_over_limit(self) -> None:
        res = gsc_fix.apply_fixes(self.docs, "https://example.com", dry_run=False, max_urls_per_sitemap=1)
        self.assertTrue(any(a["type"] == "WRITE_SITEMAP_SHARD" for a in res["actions"]))
        with open(os.path.join(self.docs, "sitemap.xml"), "r", encoding="utf-8") as f:
            self.assertIn("<sitemapindex", f.read())

    def test_33_cli_sarif_github_and_allow_build_dir(self) -> None:
        p_sarif = subprocess.run(
            [sys.executable, os.path.join(SCRIPT_DIR, "gsc_fix.py"), "--root", self.docs, "--output", "sarif", "--fail-on", "none"],
            capture_output=True,
            text=True,
            check=True,
        )
        sarif = json.loads(p_sarif.stdout)
        self.assertEqual(sarif["version"], "2.1.0")
        p_gh = subprocess.run(
            [sys.executable, os.path.join(SCRIPT_DIR, "gsc_fix.py"), "--root", self.docs, "--output", "github"],
            capture_output=True,
            text=True,
        )
        self.assertIn("::error title=", p_gh.stdout)
        self.assertEqual(p_gh.returncode, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
