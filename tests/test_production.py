#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生產加固回歸測試（純 stdlib + feed_clean；生成腳本部分冇 deps 就 skip）。

行法：python3 -m unittest discover -s tests -v    （裝咗 deps 嘅 venv 行效果最全）
"""
import importlib.util
import os
import sys
import tempfile
import unittest
from unittest import mock

CODE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "code")
sys.path.insert(0, CODE_DIR)

from feed_clean import atomic_write_text, md_url_encode  # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(CODE_DIR, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


validate_feeds = _load("validate_feeds")

try:
    import akp as generated  # 任一生成腳本（template 同所有源共用一份）
    HAVE_GENERATED = True
except Exception:
    generated = None
    HAVE_GENERATED = False


class AtomicWriteTests(unittest.TestCase):
    def test_writes_and_replaces(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "sub", "f.xml")
            atomic_write_text(p, "v1")
            self.assertEqual(open(p, encoding="utf-8").read(), "v1")
            atomic_write_text(p, "v2-更長嘅內容")
            self.assertEqual(open(p, encoding="utf-8").read(), "v2-更長嘅內容")
            leftovers = [f for f in os.listdir(os.path.dirname(p)) if ".tmp" in f]
            self.assertEqual(leftovers, [])

    def test_failure_keeps_original_and_cleans_tmp(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "f.xml")
            atomic_write_text(p, "original")
            with mock.patch("feed_clean.os.replace", side_effect=OSError("boom")):
                with self.assertRaises(OSError):
                    atomic_write_text(p, "broken")
            self.assertEqual(open(p, encoding="utf-8").read(), "original")
            self.assertEqual([f for f in os.listdir(d) if ".tmp" in f], [])


class MdUrlEncodeTests(unittest.TestCase):
    def test_space_and_parens_encoded(self):
        # hakkanews 實例：blogger 檔名含空格同括號，唔編碼會令 GitHub render 變殘缺文字
        self.assertEqual(
            md_url_encode("https://e.com/merged-images-stamped (1).png"),
            "https://e.com/merged-images-stamped%20%281%29.png",
        )

    def test_normal_and_preencoded_untouched(self):
        self.assertEqual(md_url_encode("https://e.com/a.jpg?w=800&trim=1"), "https://e.com/a.jpg?w=800&trim=1")
        self.assertEqual(md_url_encode("https://e.com/a%20b.png"), "https://e.com/a%20b.png")


@unittest.skipUnless(HAVE_GENERATED, "generated script deps not installed")
class GeneratedTemplateTests(unittest.TestCase):
    def test_parse_date_rfc2822_and_iso(self):
        self.assertEqual(generated._parse_date("Wed, 09 Dec 2026 01:02:03 +0000").year, 2026)
        self.assertIsNotNone(generated._parse_date("2026-12-09T01:02:03Z"))
        self.assertIsNone(generated._parse_date(""))
        self.assertIsNone(generated._parse_date("唔係日期"))

    def test_rotate_cache_if_oversized(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.httpcache.sqlite3")
            with open(p, "wb") as fh:
                fh.write(b"x" * 100)
            with mock.patch.dict(os.environ, {"HTTP_CACHE_MAX_BYTES": "1000000"}):
                generated._rotate_cache_if_oversized(p)
            self.assertTrue(os.path.exists(p))  # 未超限唔刪
            with mock.patch.dict(os.environ, {"HTTP_CACHE_MAX_BYTES": "16"}):
                generated._rotate_cache_if_oversized(p)
            self.assertFalse(os.path.exists(p))  # 超限輪換

    def test_atomic_write_delegates(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "out.xml")
            generated.atomic_write(p, "data")
            self.assertEqual(open(p, encoding="utf-8").read(), "data")


RSS = """<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>標題</title><link>https://e.com/1</link>{pub}</item>
</channel></rss>"""


def _write_pair(d, pub="<pubDate>Wed, 09 Dec 2026 01:02:03 +0000</pubDate>"):
    for stem in ("demo", "demo_hd"):
        with open(os.path.join(d, stem + ".xml"), "w", encoding="utf-8") as fh:
            fh.write(RSS.format(pub=pub))
        with open(os.path.join(d, stem + ".md"), "w", encoding="utf-8") as fh:
            fh.write("# demo\n")


class ValidateFeedsTests(unittest.TestCase):
    def test_base_slug(self):
        self.assertEqual(validate_feeds._base_slug("demo_hd"), "demo")
        self.assertEqual(validate_feeds._base_slug("demo"), "demo")

    def test_clean_pair_passes(self):
        with tempfile.TemporaryDirectory() as d:
            _write_pair(d)
            bad, stats = validate_feeds.validate(d)
            self.assertEqual(bad, set())
            self.assertEqual(stats["items"], 2)
            self.assertEqual(stats["pubdates"], 2)

    def test_missing_pubdate_and_pair_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            _write_pair(d, pub="")
            bad, _ = validate_feeds.validate(d)
            self.assertEqual(bad, {"demo"})
        with tempfile.TemporaryDirectory() as d:
            _write_pair(d)
            os.remove(os.path.join(d, "demo_hd.md"))
            bad, _ = validate_feeds.validate(d)
            self.assertEqual(bad, {"demo"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
