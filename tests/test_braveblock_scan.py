#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scan_blocked_urls 單元測試（FakeEngine 唔使 braveblock）：圖片豁免、非圖片過濾、原文連結唔郁。"""
import os
import sys
import tempfile
import unittest

CODE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "code")
sys.path.insert(0, CODE_DIR)

import scan_blocked_urls as scan  # noqa: E402

BLOCK = {
    "https://track.example.com/pixel.gif",
    "https://bit.ly/abc123",
    "https://bit.ly/xyz999",
    "https://ads.example.com/f.html",
}


class FakeEngine:
    def check_network_urls(self, url=None, source_url=None, request_type=None):
        return url in BLOCK


ENGINE = FakeEngine()

MD_FIXTURE = """## 標題一

*2026-12-09*

![廣告圖](https://track.example.com/pixel.gif)

內文 [特價](https://bit.ly/abc123) 同裸址 https://bit.ly/xyz999 完。

> 原文出處：[標題一](https://source.example.com/article/1)｜授權：CC
"""

XML_FIXTURE = """<?xml version="1.0"?><rss xmlns:content="http://purl.org/rss/1.0/modules/content/" version="2.0"><channel>
<item><title>T</title><link>https://source.example.com/article/1</link>
<content:encoded><![CDATA[<p>Text <a href="https://bit.ly/abc123">sale</a> <img src="https://track.example.com/pixel.gif"> <iframe src="https://ads.example.com/f.html"></iframe> bare https://bit.ly/xyz999 end</p><p><a href="https://source.example.com/article/1">source</a></p>]]></content:encoded></item>
</channel></rss>"""


class ScanMdTests(unittest.TestCase):
    def test_categories(self):
        found = scan.scan_md(ENGINE, "demo", MD_FIXTURE)
        self.assertEqual(found["images"], ["https://track.example.com/pixel.gif"])
        self.assertEqual(found["links"], ["https://bit.ly/abc123", "https://bit.ly/xyz999"])

    def test_apply_md_keeps_image_and_attribution(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "demo.md")
            open(p, "w", encoding="utf-8").write(MD_FIXTURE)
            n = scan.apply_md(ENGINE, "demo", p)
            out = open(p, encoding="utf-8").read()
            self.assertEqual(n, 2)
            self.assertIn("https://track.example.com/pixel.gif", out)  # 圖片豁免
            self.assertIn("特價", out)
            self.assertNotIn("bit.ly/abc123", out)
            self.assertNotIn("bit.ly/xyz999", out)
            self.assertIn("bit.ly", out)  # 裸址變主機名
            self.assertIn("https://source.example.com/article/1", out)  # 原文連結唔郁


class ScanXmlTests(unittest.TestCase):
    def test_categories(self):
        found = scan.scan_xml(ENGINE, "demo", XML_FIXTURE)
        self.assertEqual(found["images"], ["https://track.example.com/pixel.gif"])
        self.assertIn("https://bit.ly/abc123", found["links"])
        self.assertIn("https://ads.example.com/f.html", found["links"])
        self.assertIn("https://bit.ly/xyz999", found["links"])
        self.assertNotIn("https://source.example.com/article/1", found["links"])

    def test_apply_xml_unwraps_and_keeps_image_permalink(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "demo.xml")
            open(p, "w", encoding="utf-8").write(XML_FIXTURE)
            n = scan.apply_xml(ENGINE, "demo", p)
            out = open(p, encoding="utf-8").read()
            self.assertGreaterEqual(n, 3)
            self.assertIn("Text sale", out)
            self.assertNotIn('<a href="https://bit.ly/abc123"', out)
            self.assertNotIn("bit.ly/abc123", out)
            self.assertNotIn("ads.example.com/f.html", out)
            self.assertIn("https://track.example.com/pixel.gif", out)  # 圖片豁免
            self.assertIn("<link>https://source.example.com/article/1</link>", out)
            self.assertIn('<a href="https://source.example.com/article/1">source</a>', out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
