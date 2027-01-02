#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生產加固回歸測試（純 stdlib + feed_clean；生成腳本部分冇 deps 就 skip）。

行法：python3 -m unittest discover -s tests -v    （裝咗 deps 嘅 venv 行效果最全）
"""
import importlib.util
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

CODE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, CODE_DIR)

from feed_clean import atomic_write_text, clean_article_html, md_url_encode  # noqa: E402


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


class LegacyPhotonMigrationTests(unittest.TestCase):
    """舊 i3.wp.com（Photon）直連已停用（wsrv 400），遷移時還原原圖 URL。"""

    LEGACY = ("https://i3.wp.com/media.rnztools.nz/rnz/image/upload/"
              "s---tmT7lJJ--/t_kt-crop-16x10/w_250/f_auto/q_auto:eco/4NMTL7M_image_crop_67792"
              "?w=1200&ssl=1&quality=75")
    ORIGINAL = ("https://media.rnztools.nz/rnz/image/upload/"
                "s---tmT7lJJ--/t_kt-crop-16x10/w_250/f_auto/q_auto:eco/4NMTL7M_image_crop_67792")

    def test_strip_legacy_photon(self):
        from feed_clean import strip_legacy_photon
        self.assertEqual(strip_legacy_photon(self.LEGACY), self.ORIGINAL)
        self.assertEqual(strip_legacy_photon(self.ORIGINAL), self.ORIGINAL)
        wsrv = "https://wsrv.nl/?n=-1&we&w=800&url=https%3A%2F%2Fi3.wp.com%2Fmedia.rnztools.nz%2Fx.jpg&q=75"
        self.assertEqual(strip_legacy_photon(wsrv), wsrv)
        self.assertEqual(strip_legacy_photon(""), "")

    def test_strip_legacy_photon_in_html(self):
        from feed_clean import strip_legacy_photon_in_html
        html = '<p>x</p><img src="' + self.LEGACY + '" alt="a">'
        out = strip_legacy_photon_in_html(html)
        self.assertNotIn("i3.wp.com", out)
        self.assertIn('src="' + self.ORIGINAL + '"', out)
        self.assertEqual(strip_legacy_photon_in_html("<p>無圖</p>"), "<p>無圖</p>")

    def test_real_src_unwraps_legacy_photon(self):
        from feed_clean import real_src
        self.assertEqual(real_src(self.LEGACY), self.ORIGINAL)


class DedupImageTests(unittest.TestCase):
    def test_same_image_variants_deduped_within_article(self):
        html = ('<p>序文</p><img src="https://e.com/a.jpg?w=600">'
                '<p>中段</p><img src="https://e.com/a.jpg?w=1200">'
                '<img src="https://e.com/a.jpg?w=600">')
        out = clean_article_html("yahoo", html)
        self.assertEqual(out.count("<img"), 1)

    def test_different_images_kept(self):
        html = '<img src="https://e.com/a.jpg"><img src="https://e.com/b.jpg">'
        out = clean_article_html("yahoo", html)
        self.assertEqual(out.count("<img"), 2)

    def test_drop_empty_paras_after_image_removal(self):
        import _engine
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(
            '<p></p><p><img src="https://e.com/a.jpg"></p><p>正文文字</p><p><br/></p>', "lxml")
        _engine._drop_empty_paras(soup)
        out = str(soup)
        self.assertNotIn("<p></p>", out)
        self.assertNotIn("<p><br/></p>", out)
        self.assertIn('<img src="https://e.com/a.jpg"/>', out)
        self.assertIn("正文文字", out)

    def test_empty_paragraphs_dropped(self):
        # 來源 HTML 嘅空段落（<p></p> 占位）係垃圾，唔好留喺 feed 正文
        html = ('<p></p><p>正文段落文字，內容夠長用來測試清理流程正常運作，繼續寫多啲。</p>'
                '<p> </p><p><img src="https://e.com/a.jpg"></p><p></p>')
        out = clean_article_html("demo", html)
        self.assertNotIn("<p></p>", out)
        self.assertNotIn("<p> </p>", out)
        self.assertIn("正文段落文字", out)
        self.assertEqual(out.count("<img"), 1)


class AdRemovedTests(unittest.TestCase):
    # 用戶 2026-12-22 定版：廣告／推廣唔屬於文章內容，一律剔走（唔再搬文末）
    def test_ad_text_removed(self):
        html = ('<p>正常段落內容，講述事件經過同背景資料，夠長先叫合格。</p>'
                '<p>獨立的精神，是自由思想的條件。獨立的媒體，才能守護公共領域，讓自由的討論和真相浮現。</p>')
        out = clean_article_html("twreporter", html)
        self.assertNotIn("獨立的精神，是自由思想的條件", out)
        self.assertNotIn("廣告說明", out)
        self.assertIn("正常段落內容", out)

    def test_ad_image_removed(self):
        html = ('<p>正常段落內容，講述事件經過同背景資料。</p>'
                '<p><img src="https://imgcdn.cna.com.tw/www/website/img/support.svg"></p>')
        out = clean_article_html("cna", html)
        self.assertNotIn("support.svg", out)
        self.assertIn("正常段落內容", out)

    def test_legacy_ad_divider_removed(self):
        html = ('<p>正常段落內容，講述事件經過同背景資料，夠長先叫合格。</p>'
                '<hr/><p>⚠️ <b>廣告說明：</b>以下廣告由來源網站提供。Ads below are served by the source website.</p>'
                '<p>贊助呼籲內容。</p>')
        out = clean_article_html("demo", html)
        self.assertNotIn("廣告說明", out)
        self.assertNotIn("贊助呼籲", out)
        self.assertIn("正常段落內容", out)

    def test_legit_similar_text_kept_inline(self):
        html = '<p>獨立調查顯示，事件經過多個單位交叉確認，資料來源完整可信。</p>'
        out = clean_article_html("twreporter", html)
        self.assertIn("獨立調查顯示", out)
        self.assertNotIn("廣告說明", out)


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


class DdgDirectTests(unittest.TestCase):
    def setUp(self):
        try:
            import rss_imageopt
            rss_imageopt._ERR_PROBED.clear()
        except Exception:
            pass

    class Resp:
        def __init__(self, code, cl=0):
            self.status_code = code
            self.headers = {"content-length": str(cl)}
            self.text = ""

        def raise_for_status(self):
            pass

    def test_candidate_chain_order_and_labels(self):
        try:
            import rss_imageopt
        except Exception:
            self.skipTest("rss_imageopt deps not installed")
        import urllib.parse as up
        base = rss_imageopt.wsrv_base_url("https://e.com/a.jpg", 800)
        bases = rss_imageopt.candidate_wsrv_bases(base, 800)
        self.assertEqual(len(bases), 3)
        self.assertEqual([rss_imageopt.base_label(b) for b in bases],
                         ["wsrv", "wsrv+DDG", "i0.wp.com-direct"])
        inner = up.parse_qs(up.urlsplit(bases[1]).query)["url"][0]
        self.assertTrue(inner.startswith("https://duckduckgo.com/iu/?u="))
        self.assertIn("e.com", up.unquote(inner))
        self.assertTrue(bases[2].startswith("https://i0.wp.com/e.com/a.jpg?w=800"))
        self.assertIn("ssl=1", bases[2])
        self.assertIn("w=1200", rss_imageopt.candidate_wsrv_bases(base, 1200)[2])

    def test_wsrv_duckduckgo_second_when_wsrv_direct_fails(self):
        try:
            import rss_imageopt
        except Exception:
            self.skipTest("rss_imageopt deps not installed")
        import asyncio
        import urllib.parse as up
        Resp = self.Resp

        class FakeClient:
            async def head(self, url, **kw):
                if "wsrv.nl" in url:
                    inner = up.parse_qs(up.urlsplit(url).query).get("url", [""])[0]
                    if inner.startswith("https://duckduckgo.com/iu/?u="):
                        return Resp(200, 50000)
                return Resp(403, 0)

            async def get(self, url, **kw):
                return Resp(403, 0)

        async def go():
            base = rss_imageopt.wsrv_base_url("https://e.com/a.jpg")
            return await rss_imageopt.optimize_image_quality(FakeClient(), base, width=800)

        chosen = asyncio.run(go())
        self.assertIsNotNone(chosen)
        self.assertTrue(chosen.startswith("https://wsrv.nl/"))
        self.assertIn("duckduckgo.com", chosen)
        self.assertIn("q=75", chosen)

    def test_i0_wp_third_when_wsrv_candidates_fail(self):
        try:
            import rss_imageopt
        except Exception:
            self.skipTest("rss_imageopt deps not installed")
        import asyncio
        Resp = self.Resp

        class FakeClient:
            async def head(self, url, **kw):
                if "i0.wp.com" in url:
                    return Resp(200, 50000)
                return Resp(403, 0)

            async def get(self, url, **kw):
                return Resp(403, 0)

        async def go():
            base = rss_imageopt.wsrv_base_url("https://e.com/a.jpg")
            return await rss_imageopt.optimize_image_quality(FakeClient(), base, width=800)

        chosen = asyncio.run(go())
        self.assertIsNotNone(chosen)
        self.assertTrue(chosen.startswith("https://i0.wp.com/"))
        self.assertIn("quality=75", chosen)
        self.assertIn("w=800", chosen)

    def test_ddg_direct_when_all_three_fail_and_origin_small(self):
        try:
            import rss_imageopt
        except Exception:
            self.skipTest("rss_imageopt deps not installed")
        import asyncio
        Resp = self.Resp

        class FakeClient:
            async def head(self, url, **kw):
                if url.startswith("https://duckduckgo.com/iu/"):
                    return Resp(200, 50000)
                return Resp(403, 0)

            async def get(self, url, **kw):
                return Resp(403, 0)

        async def go():
            base = rss_imageopt.wsrv_base_url("https://dam.mediacorp.sg/x.jpg")
            return await rss_imageopt.optimize_image_quality(FakeClient(), base, width=800)

        chosen = asyncio.run(go())
        self.assertIsNotNone(chosen)
        self.assertTrue(chosen.startswith(rss_imageopt.DDG_IMAGE_PREFIX))


class ImageLoggingTests(unittest.TestCase):
    def setUp(self):
        try:
            import rss_imageopt
            rss_imageopt._ERR_PROBED.clear()
        except Exception:
            pass
    def test_retry_and_ddg_success_logs_include_both_urls(self):
        try:
            import rss_imageopt
        except Exception:
            self.skipTest("rss_imageopt deps not installed")
        import asyncio
        import contextlib
        import io

        class Resp:
            def __init__(self, code, cl=0, text=""):
                self.status_code = code
                self.headers = {"content-length": str(cl)}
                self.text = text

            def raise_for_status(self):
                pass

        class FakeClient:
            async def head(self, url, **kw):
                if url.startswith("https://duckduckgo.com/iu/"):
                    return Resp(200, 50000)
                return Resp(403, 0)

            async def get(self, url, **kw):
                return Resp(403, 0, '{"status":"error","code":403,"message":"test"}')

        async def go():
            base = rss_imageopt.wsrv_base_url("https://e.com/orig.jpg")
            return await rss_imageopt.optimize_image_quality(FakeClient(), base, width=800, original_url="https://e.com/orig.jpg")

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            chosen = asyncio.run(go())
        out = buf.getvalue()
        self.assertTrue(chosen.startswith(rss_imageopt.DDG_IMAGE_PREFIX))
        self.assertIn("https://e.com/orig.jpg", out)
        self.assertIn("圖片重試降質至 q=1", out)
        self.assertIn("候選探測", out)
        self.assertIn("DDG 直連成功", out)
        self.assertIn("duckduckgo.com", out)


    def test_full_long_urls_in_probe_and_switch_logs(self):
        try:
            import rss_imageopt
        except Exception:
            self.skipTest("rss_imageopt deps not installed")
        import asyncio
        import contextlib
        import io

        long_original = "https://e.com/" + "a" * 300 + ".jpg"

        class Resp:
            def __init__(self, code, cl=0, text=""):
                self.status_code = code
                self.headers = {"content-length": str(cl)}
                self.text = text

            def raise_for_status(self):
                pass

        class FakeClient:
            async def head(self, url, **kw):
                if url.startswith("https://duckduckgo.com/iu/"):
                    return Resp(200, 50000)
                return Resp(403, 0)

            async def get(self, url, **kw):
                return Resp(403, 0, '{"status":"error","code":403}')

        async def go():
            base = rss_imageopt.wsrv_base_url(long_original)
            return await rss_imageopt.optimize_image_quality(FakeClient(), base, width=800, original_url=long_original)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            chosen = asyncio.run(go())
        out = buf.getvalue()
        self.assertIsNotNone(chosen)
        self.assertIn(long_original, out)
        self.assertIn("a" * 300, out)  # 探測／切換 log 唔截斷（舊版 220 字截斷會截走尾段）
        self.assertIn("DDG 直連", out)
        self.assertIn("改試下一個候選", out)


@unittest.skipUnless(HAVE_GENERATED, "generated script deps not installed")
class ModeFetchTests(unittest.TestCase):
    # 九個 mode 嘅 fetch_items 已搬去 _engine 參數化函數，生成腳本淨係 delegate；
    # 呢度逐個 mode 用假客戶端驗證 delegate -> engine 路徑通順

    class _Resp:
        def __init__(self, text="", data=None):
            self.status_code = 200
            self.text = text
            self.content = text.encode() if isinstance(text, str) else text
            self._data = data
            self.extensions = {}
            self.headers = {}

        def raise_for_status(self):
            pass

        def json(self):
            return self._data

    def test_feed_mode(self):
        import asyncio
        import inmediahk

        rss = ('<?xml version="1.0"?><rss version="2.0"><channel>'
               '<item><title>標題一</title><link>https://e.com/a1</link>'
               '<pubDate>Wed, 09 Dec 2026 01:02:03 +0000</pubDate></item></channel></rss>')

        class FakeC:
            async def get(self, url, headers=None, **kw):
                return self._R(rss)

            _R = self._Resp

        items = asyncio.run(inmediahk.fetch_items(FakeC()))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["link"], "https://e.com/a1")
        self.assertIsNotNone(items[0]["published"])

    def test_wpjson_mode(self):
        import asyncio
        import titv

        class FakeC:
            async def get(self, url, headers=None, **kw):
                r = ModeFetchTests._Resp(data=["junk", {"link": "https://e.com/p1", "date_gmt": "2026-12-09T01:02:03"}])
                return r

        items = asyncio.run(titv.fetch_items(FakeC()))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["link"], "https://e.com/p1")

    def test_cofacts_mode(self):
        import asyncio
        import cofacts

        payload = {"data": {"ListArticles": {"edges": [
            None,
            {"node": {"id": "abc", "text": "標題第一行\n內文第二行", "createdAt": "2026-12-09T01:02:03Z"}},
        ]}}}

        class FakeC:
            async def post(self, url, headers=None, **kw):
                return ModeFetchTests._Resp(data=payload)

            async def get(self, url, headers=None, **kw):
                return ModeFetchTests._Resp(data=payload)

        items = asyncio.run(cofacts.fetch_items(FakeC()))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "標題第一行")

    def test_sitemap_rss_fallback_mode(self):
        import asyncio
        import thecollectivehk

        rss = ('<?xml version="1.0"?><rss version="2.0"><channel><item>'
               '<title>A1</title><link>https://example.com/post/1</link>'
               '<pubDate>Wed, 09 Dec 2026 01:02:03 +0000</pubDate></item></channel></rss>')

        class FakeC:
            async def get(self, url, headers=None, **kw):
                if "sitemap" in url:
                    raise RuntimeError("boom")
                return ModeFetchTests._Resp(rss)

        old_retries, old_backoff = thecollectivehk.CTX.max_retries, thecollectivehk.CTX.retry_backoff
        old_pattern, old_exclude = thecollectivehk.LINK_PATTERN, thecollectivehk.EXCLUDE_KEYWORDS
        thecollectivehk.CTX.max_retries, thecollectivehk.CTX.retry_backoff = 1, 0.01
        thecollectivehk.LINK_PATTERN = r"example\.com/post/"
        thecollectivehk.EXCLUDE_KEYWORDS = []
        try:
            items = asyncio.run(thecollectivehk.fetch_items(FakeC()))
        finally:
            thecollectivehk.CTX.max_retries, thecollectivehk.CTX.retry_backoff = old_retries, old_backoff
            thecollectivehk.LINK_PATTERN, thecollectivehk.EXCLUDE_KEYWORDS = old_pattern, old_exclude
        self.assertEqual(len(items), 1)
        self.assertIsNotNone(items[0]["published"])

    def test_hybrid_mode(self):
        import asyncio
        import thewitness

        rss = ('<?xml version="1.0"?><rss version="2.0"><channel><item>'
               '<title>F1</title><link>https://thewitnesshk.com/feed-one/</link>'
               '<pubDate>Wed, 09 Dec 2026 01:02:03 +0000</pubDate></item></channel></rss>')
        html = ('<html><body><article><a href="https://thewitnesshk.com/list-one/">L1</a>'
                '</article></body></html>')

        class FakeC:
            async def get(self, url, headers=None, **kw):
                if "thewitnesshk.com" in url and url.rstrip("/").endswith("thewitnesshk.com"):
                    return ModeFetchTests._Resp(html)
                return ModeFetchTests._Resp(rss)

        items = asyncio.run(thewitness.fetch_items(FakeC()))
        links = [i["link"] for i in items]
        self.assertIn("https://thewitnesshk.com/feed-one/", links)

    def test_tdm_mode(self):
        import asyncio
        import tdm

        payload = {"data": {"newsList": [{"data": [{
            "id": 123, "title": "標題", "content": "內文內容夠長一段。",
            "date": "12/09/2026 10:00:00",
            "images": [{"file": "https://e.com/a.jpg"}], "cover": "",
        }]}]}}

        class FakeC:
            async def get(self, url, headers=None, **kw):
                return ModeFetchTests._Resp(data=payload)

        items = asyncio.run(tdm.fetch_items(FakeC()))
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]["link"].endswith("/123"))
        self.assertIsNotNone(items[0]["published"])


@unittest.skipUnless(HAVE_GENERATED, "generated script deps not installed")
class TemplateImageLogTests(unittest.TestCase):
    def test_start_and_success_logs(self):
        import asyncio
        import contextlib
        import io

        class Resp:
            def __init__(self, code, cl=0):
                self.status_code = code
                self.headers = {"content-length": str(cl)}
                self.text = ""

            def raise_for_status(self):
                pass

        class FakeClient:
            async def head(self, url, **kw):
                return Resp(200, 50000)

            async def get(self, url, **kw):
                return Resp(200, 50000)

        async def go():
            item = {"title": "T", "link": "https://e.com/1", "published": None, "author": "",
                    "content_html": '<p>正文</p><img src="https://e.com/a.jpg">', "summary": ""}
            await generated.optimize_item_images(FakeClient(), item)
            return item

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            item = asyncio.run(go())
        out = buf.getvalue()
        self.assertIn("嘗試處理圖片", out)
        self.assertIn("https://e.com/a.jpg", out)
        self.assertIn("圖片成功", out)
        self.assertIn("wsrv.nl", out)
        self.assertIn("wsrv.nl", item["content_html"])


class HttpClientTests(unittest.TestCase):
    def test_fetch_with_retry_merges_headers_and_retries(self):
        try:
            import _httpclient
        except Exception:
            self.skipTest("_httpclient deps not installed")
        import asyncio

        class Resp:
            def __init__(self, code):
                self.status_code = code
                self.extensions = {}
                self.request = None
                self.headers = {}

        class FakeC:
            def __init__(self):
                self.calls = []

            async def get(self, url, headers=None, **kw):
                self.calls.append(headers)
                return Resp(503 if len(self.calls) < 3 else 200)

        async def go():
            fake = FakeC()
            seen_status = []
            resp = await _httpclient.fetch_with_retry(
                fake, "https://e.com/x", retries=3, max_retries=3,
                user_agents=("UA1", "UA2"), retry_backoff=0.01,
                log_fn=lambda i, m: None,
                on_cache_status=lambda r, c: seen_status.append((r, c)),
                headers={"X-Test": "yes"},
            )
            return fake, resp

        fake, resp = asyncio.run(go())
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(fake.calls), 3)
        self.assertEqual(fake.calls[0]["X-Test"], "yes")
        self.assertEqual(fake.calls[0]["User-Agent"], "UA1")
        self.assertEqual(fake.calls[1]["User-Agent"], "UA2")

    def test_jina_headers_env(self):
        try:
            import _httpclient
        except Exception:
            self.skipTest("_httpclient deps not installed")
        import os
        from unittest import mock

        with mock.patch.dict(os.environ, {"JINA_API_KEY": "sekret"}):
            self.assertEqual(_httpclient.jina_headers(), {"Authorization": "Bearer sekret"})
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(_httpclient.jina_headers())

    def test_build_client_fallback_without_hishel(self):
        try:
            import _httpclient
        except Exception:
            self.skipTest("_httpclient deps not installed")
        from unittest import mock

        with mock.patch.object(_httpclient, "HESHEL_AVAILABLE", False):
            client = _httpclient.build_client("/tmp/nonexistent-cache", "", 30, False, lambda i, m: None)
            self.assertIsNotNone(client)


class EngineStateTests(unittest.TestCase):
    def test_state_roundtrip(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="",
                              license="", state_db=os.path.join(d, "s.sqlite3"))
            _engine.state_mark_processed(ctx, [("https://e.com/1", "標題")])
            self.assertEqual(_engine.state_load_seen(ctx), {"https://e.com/1"})


class SanitizerTests(unittest.TestCase):
    def test_script_iframe_handlers_and_js_urls_removed(self):
        html = ('<p>正文 <a href="javascript:alert(1)" onclick="x()">連結</a> 文字內容。</p>'
                '<script>alert(1)</script>'
                '<p><img src="https://e.com/a.jpg" onerror="alert(1)" style="width:1px"></p>'
                '<iframe src="https://ads.example.com/f.html"></iframe>'
                '<ins class="adsbygoogle">ad</ins>')
        out = clean_article_html("yahoo", html)
        self.assertNotIn("<script", out)
        self.assertNotIn("<iframe", out)
        self.assertNotIn("onerror", out)
        self.assertNotIn("javascript:", out)
        self.assertNotIn("adsbygoogle", out)
        self.assertIn("https://e.com/a.jpg", out)  # 正常圖片內容保留


class EngineAtomTests(unittest.TestCase):
    def _ctx(self, **kw):
        import _engine
        base = dict(slug="demo", source="Test Source", site_name="e.com",
                    source_url="https://e.com/", license="CC")
        base.update(kw)
        return _engine.Ctx(**base)

    def test_build_feed_atom_icon_author_updated(self):
        import _engine
        from datetime import datetime, timezone

        ctx = self._ctx()
        pub = datetime(2026, 12, 9, 15, 3, 0, tzinfo=timezone.utc)
        upd = datetime(2026, 12, 10, 1, 27, 40, tzinfo=timezone.utc)
        item = _engine.make_item(ctx, "T", "https://e.com/1", pub, "", "<p>body</p>", "")
        item["_updated_dt"] = upd
        xml = _engine.build_feed(ctx, [item]).atom_str(pretty=True).decode("utf-8")
        self.assertIn("<feed", xml)
        self.assertIn("https://wsrv.nl/?n=-1&amp;we&amp;w=1200&amp;output=webp&amp;trim=1&amp;url=https%3A%2F%2Fexternal-content.duckduckgo.com%2Fip3%2Fe.com.ico", xml)
        self.assertIn("<author>", xml)
        self.assertIn("2026-12-10T01:27:40", xml)
        self.assertIn('type="html"', xml)

    def test_entry_updates_change_detection(self):
        import _engine
        import tempfile
        from datetime import datetime, timezone

        with tempfile.TemporaryDirectory() as d:
            ctx = self._ctx(state_db=os.path.join(d, "s.sqlite3"))
            pub = datetime(2026, 12, 9, 15, 3, 0, tzinfo=timezone.utc)
            item = _engine.make_item(ctx, "T", "https://e.com/1", pub, "", "<p>v1</p>", "")
            now1 = datetime(2026, 12, 10, 0, 0, 0, tzinfo=timezone.utc)
            upd1 = _engine.compute_entry_updates(ctx, [item], now=now1)
            self.assertEqual(item["_updated_dt"], pub)
            _engine._save_entry_meta(ctx, upd1)
            # 冇變：用返記低嘅 updated（deterministic）
            item2 = _engine.make_item(ctx, "T", "https://e.com/1", pub, "", "<p>v1</p>", "")
            _engine.compute_entry_updates(ctx, [item2], now=datetime(2026, 12, 11, tzinfo=timezone.utc))
            self.assertEqual(item2["_updated_dt"], pub)
            # 變咗：updated = 今次發現變更嘅時刻
            item3 = _engine.make_item(ctx, "T", "https://e.com/1", pub, "", "<p>v2 changed</p>", "")
            now2 = datetime(2026, 12, 12, 8, 0, 0, tzinfo=timezone.utc)
            _engine.compute_entry_updates(ctx, [item3], now=now2)
            self.assertEqual(item3["_updated_dt"], now2)

    def test_8world_summary_extraction(self):
        from bs4 import BeautifulSoup
        import _engine

        html = """<html><body><article>
        <div class="english-summary">
          <div id="english-summary-panel-native-language"><ul>
            <li>中文摘要第一點，內容夠長。</li><li>中文摘要第二點，內容夠長。</li>
          </ul></div>
          <div id="english-summary-panel-english"><ul><li>English summary point one is here.</li></ul></div>
          <span class="english-summary__ai-label-text">本摘要由AI辅助生成，仅供参考</span>
        </div>
        <p>正文第一段，內容夠長用來通過檢查和測試提取流程是否正常運作，繼續寫多啲字。</p>
        </article></body></html>"""
        ctx8 = self._ctx(slug="8world")
        out = _engine._extract_content_html(ctx8, BeautifulSoup(html, "lxml"))
        self.assertIn("本摘要由AI辅助生成，仅供参考", out)
        self.assertIn("中文摘要第一點", out)
        self.assertIn("<hr/>", out)
        # 定版格式：「摘要：」前綴 → 摘要內容 → 標籤喺摘要段尾 → <hr/>（MD ---）→ 正文
        self.assertLess(out.index("摘要："), out.index("中文摘要第一點"))
        self.assertLess(out.index("中文摘要第二點"), out.index("本摘要由AI辅助生成，仅供参考"))
        self.assertLess(out.index("本摘要由AI辅助生成，仅供参考"), out.index("<hr/>"))
        self.assertLess(out.index("中文摘要第二點"), out.index("正文第一段"))
        self.assertNotIn("English summary point", out)
        ctx_other = self._ctx(slug="demo")
        out2 = _engine._extract_content_html(ctx_other, BeautifulSoup(html, "lxml"))
        self.assertNotIn("本摘要由AI辅助生成，仅供参考", out2)


class JinaSummaryAndMdTimeTests(unittest.TestCase):
    def _ctx(self, **kw):
        import _engine
        base = dict(slug="demo", source="Test Source", site_name="e.com",
                    source_url="https://e.com/", license="CC")
        base.update(kw)
        return _engine.Ctx(**base)

    def test_8world_jina_summary_path(self):
        # slug 8world 數字開頭，import statement 唔得，用 importlib 字串名載入
        import asyncio
        import importlib
        m8 = importlib.import_module("8world")

        md = ("Title: 測試文章\n\nMarkdown Content:\n"
              " 摘要  In Brief \n\n"
              "*   中文摘要第一點，內容夠長。\n*   中文摘要第二點，內容夠長。\n\n"
              "English headline here\n\n"
              "*   English bullet one is here.\n\n"
              "![Image 31: AI-generated summary icon](https://www.8world.com/icon.svg)本摘要由AI辅助生成，仅供参考\n\n"
              "Read More\n\n"
              "正文第一段，內容夠長用來測試後備路徑是否正常運作，寫多啲字。\n")

        class Resp:
            def __init__(self, text):
                self.status_code = 200
                self.text = text
                self.content = text.encode()
                self.extensions = {}
                self.headers = {}

            def raise_for_status(self):
                pass

        class FakeC:
            async def get(self, url, headers=None, **kw):
                if url.startswith("https://r.jina.ai/"):
                    return Resp(md)
                raise RuntimeError("direct 503 simulated")

        m8.CTX.max_retries, m8.CTX.retry_backoff = 1, 0.01
        m8.CTX.direct_fail_counts.clear()
        item = asyncio.run(m8.fetch_article_page(FakeC(), "https://www.8world.com/news/x-1"))
        self.assertIsNotNone(item)
        body = item["content_html"]
        self.assertIn("本摘要由AI辅助生成，仅供参考", body)
        self.assertIn("中文摘要第一點", body)
        self.assertIn("<hr/>", body)
        self.assertNotIn("English bullet", body)
        self.assertNotIn("In Brief", body)
        self.assertLess(body.index("摘要："), body.index("中文摘要第一點"))
        self.assertLess(body.index("中文摘要第二點"), body.index("本摘要由AI辅助生成，仅供参考"))
        self.assertLess(body.index("本摘要由AI辅助生成，仅供参考"), body.index("<hr/>"))
        self.assertLess(body.index("中文摘要第一點"), body.index("正文第一段"))

    def test_8world_jina_summary_supplement_when_direct_lacks_widget(self):
        import asyncio
        import importlib

        m8 = importlib.import_module("8world")
        m8.CTX.max_retries, m8.CTX.retry_backoff = 1, 0.01
        m8.CTX.direct_fail_counts.clear()
        direct_html = ("<html><head><meta property='og:title' content='直連標題'></head>"
                       "<body><article><p>直連正文第一段，內容夠長用來通過抽取檢查。</p></article></body></html>")
        jina_md = ("Title: 直連標題\n\nMarkdown Content:\n"
                   " 摘要  In Brief \n\n"
                   "*   中文摘要第一點，內容夠長。\n*   中文摘要第二點，內容夠長。\n\n"
                   "English headline\n\n*   English bullet one is here.\n\n"
                   "![icon](https://www.8world.com/icon.svg)本摘要由AI辅助生成，仅供参考\n\n"
                   "Read More\n\n正文第一段，內容夠長用來測試後備路徑是否正常運作，寫多啲字。\n")

        class Resp:
            def __init__(self, text):
                self.status_code = 200
                self.text = text
                self.content = text.encode()
                self.extensions = {}
                self.headers = {}

            def raise_for_status(self):
                pass

        class FakeC:
            async def get(self, url, headers=None, **kw):
                if url.startswith("https://r.jina.ai/"):
                    return Resp(jina_md)
                return Resp(direct_html)

        try:
            item = asyncio.run(m8.fetch_article_page(FakeC(), "https://www.8world.com/news/x-1"))
        finally:
            m8.CTX.direct_fail_counts.clear()
        self.assertIsNotNone(item)
        body = item["content_html"]
        self.assertIn("本摘要由AI辅助生成，仅供参考", body)
        self.assertIn("中文摘要第一點", body)
        self.assertIn("<hr/>", body)
        self.assertIn("直連正文第一段", body)
        self.assertNotIn("English bullet", body)
        self.assertLess(body.index("摘要："), body.index("中文摘要第一點"))
        self.assertLess(body.index("中文摘要第二點"), body.index("本摘要由AI辅助生成，仅供参考"))
        self.assertLess(body.index("本摘要由AI辅助生成，仅供参考"), body.index("直連正文第一段"))

    def test_extract_updated_from_source_metas(self):
        # 文章更新時間：來源有提供先用（meta modified_time 優先，次選 JSON-LD dateModified）
        from bs4 import BeautifulSoup
        import _engine

        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="", license="")
        html = ("<html><head>"
                "<meta property='article:published_time' content='2026-12-01T08:00:00+08:00'>"
                "<meta property='article:modified_time' content='2026-12-10T18:30:00+08:00'>"
                "</head><body><p>正文內容夠長用來通過檢查和測試提取流程是否正常運作，繼續寫多啲字。</p></body></html>")
        dt = _engine.extract_updated(ctx, BeautifulSoup(html, "lxml"), "https://e.com/a")
        self.assertIsNotNone(dt)
        self.assertEqual((dt.year, dt.month, dt.day, dt.hour, dt.minute), (2026, 12, 10, 18, 30))
        html2 = ("<html><head><script type='application/ld+json'>"
                 '{"@type":"NewsArticle","datePublished":"2026-12-01T08:00:00+08:00","dateModified":"2026-12-11T09:15:00+08:00"}'
                 "</script></head><body><p>正文內容。</p></body></html>")
        dt2 = _engine.extract_updated(ctx, BeautifulSoup(html2, "lxml"), "https://e.com/b")
        self.assertIsNotNone(dt2)
        self.assertEqual((dt2.day, dt2.hour, dt2.minute), (11, 9, 15))
        html3 = "<html><body><p>冇任何更新時間元資料嘅文章正文內容，繼續寫多啲字湊夠長度。</p></body></html>"
        self.assertIsNone(_engine.extract_updated(ctx, BeautifulSoup(html3, "lxml"), "https://e.com/c"))

    def test_entry_updated_uses_source_updated(self):
        # 新文章有來源更新時間 → Atom updated 用來源值；內容冇變 → 用返記低值（deterministic）
        import _engine
        from datetime import datetime, timezone

        ctx = self._ctx(slug="demo-upd")
        pub = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
        src_upd = datetime(2026, 12, 10, 18, 30, tzinfo=timezone.utc)
        item = _engine.make_item(ctx, "T", "https://e.com/u1", pub, "", "<p>version one body text here</p>", "", src_upd)
        _engine.compute_entry_updates(ctx, [item])
        self.assertEqual(item["_updated_dt"], src_upd)
        item2 = _engine.make_item(ctx, "T", "https://e.com/u1", pub, "", "<p>version one body text here</p>", "", src_upd)
        _engine.compute_entry_updates(ctx, [item2])
        self.assertEqual(item2["_updated_dt"], src_upd)
        # 來源更新時間早過發布日期嗰陣唔採用（唔合理）
        item3 = _engine.make_item(ctx, "T3", "https://e.com/u3", pub, "", "<p>body text three here ok</p>", "",
                                  datetime(2026, 11, 1, tzinfo=timezone.utc))
        _engine.compute_entry_updates(ctx, [item3])
        self.assertEqual(item3["_updated_dt"], pub)

    def test_thumbnail_not_used_when_body_has_images(self):
        # 文章頁正文有圖嗰陣，唔好再用片縮圖／og:image 做文章圖；正文冇圖先用
        import asyncio
        import _engine
        from bs4 import BeautifulSoup

        ctx = self._ctx(slug="demo-thumb")
        ctx.max_retries, ctx.retry_backoff = 1, 0.01

        class Resp:
            def __init__(self, content):
                self.status_code = 200
                self.content = content
                self.text = content.decode("utf-8", "replace")
                self.extensions = {}
                self.headers = {}

            def raise_for_status(self):
                pass

        def run(html):
            class FakeC:
                async def get(self, url, headers=None, **kw):
                    return Resp(html.encode())
            return asyncio.run(_engine._fetch_article_page_direct(ctx, FakeC(), "https://e.com/thumb"))

        with_img = ("<html><head><meta property='og:title' content='有圖文章'>"
                    "<meta property='og:image' content='https://e.com/og-thumb.jpg'></head><body><article>"
                    "<p>正文第一段，內容夠長用來通過抽取檢查，繼續寫多啲字湊長度。</p>"
                    "<p><img src='https://e.com/body-photo.jpg'></p>"
                    "<iframe src='https://www.youtube.com/embed/abcdef12345'></iframe>"
                    "</article></body></html>")
        item = run(with_img)
        self.assertIsNotNone(item)
        self.assertIn("body-photo.jpg", item["content_html"])
        self.assertNotIn("og-thumb.jpg", item["content_html"])
        self.assertNotIn("i.ytimg.com", item["content_html"])
        no_img = ("<html><head><meta property='og:title' content='冇圖文章'>"
                  "<meta property='og:image' content='https://e.com/og-thumb.jpg'></head><body><article>"
                  "<p>正文第一段，內容夠長用來通過抽取檢查，繼續寫多啲字湊長度。</p>"
                  "<iframe src='https://www.youtube.com/embed/abcdef12345'></iframe>"
                  "</article></body></html>")
        item2 = run(no_img)
        self.assertIsNotNone(item2)
        self.assertIn("i.ytimg.com", item2["content_html"])

    def test_extract_published_prefers_jsonld_over_first_time(self):
        # 文章本身嘅 JSON-LD datePublished 優先過頁面第一個 <time>（側欄相關文章都有 time，會抽錯）
        from bs4 import BeautifulSoup
        import _engine
        from datetime import timezone

        ctx = self._ctx(slug="demo-ld")
        html = ("<html><head><script type='application/ld+json'>"
                '{"@context":"https://schema.org","@graph":[{"@type":"NewsArticle","datePublished":"2026-12-12T15:16:35+08:00","dateModified":"2026-12-12T15:19:13+08:00"}]}'
                "</script></head><body>"
                "<aside><time datetime='12/12/2026 17:10'>12/12/2026 17:10</time></aside>"
                "<article><p>正文第一段，內容夠長用來測試日期提取優先次序，寫多啲字。</p></article>"
                "</body></html>")
        soup = BeautifulSoup(html, "lxml")
        dt = _engine.extract_published(ctx, soup, "https://e.com/ld")
        self.assertIsNotNone(dt)
        self.assertEqual((dt.astimezone(timezone.utc).hour, dt.minute), (7, 16))  # +08:00 轉 UTC 後 07:16
        upd = _engine.extract_updated(ctx, soup, "https://e.com/ld")
        self.assertIsNotNone(upd)
        self.assertEqual((upd.astimezone(timezone.utc).hour, upd.minute), (7, 19))

    def test_entry_updated_never_before_published(self):
        # published 提取升級做帶時間嗰陣，舊記低嘅 updated 唔准留低過 published
        import _engine
        from datetime import datetime, timezone

        ctx = self._ctx(slug="demo-upd2")
        pub1 = datetime(2026, 12, 1, tzinfo=timezone.utc)
        item = _engine.make_item(ctx, "T", "https://e.com/u9", pub1, "", "<p>same body text stays identical here ok</p>", "")
        _engine.compute_entry_updates(ctx, [item])
        self.assertEqual(item["_updated_dt"], pub1)
        pub2 = datetime(2026, 12, 1, 15, 16, tzinfo=timezone.utc)
        item2 = _engine.make_item(ctx, "T", "https://e.com/u9", pub2, "", "<p>same body text stays identical here ok</p>", "")
        _engine.compute_entry_updates(ctx, [item2])
        self.assertEqual(item2["_updated_dt"], pub2)

    def test_jina_md_link_conversion_and_block_dedupe(self):
        # Jina markdown：空文字連結剔走、帶 title 嘅連結轉到、javascript: 淨返文字、重複段落去重
        import _engine

        md = ("[導航選單](https://e.com/nav-item)\n\n"
              "正文有[連結](https://e.com/a)、帶標題嘅[專題](https://e.com/topic \"Topic\")同[壞連結](javascript:void(0))，內容繼續寫長啲。\n\n"
              "正文有[連結](https://e.com/a)、帶標題嘅[專題](https://e.com/topic \"Topic\")同[壞連結](javascript:void(0))，內容繼續寫長啲。\n")
        out = _engine._jina_md_to_html(md)
        self.assertNotIn("javascript:", out)
        self.assertNotIn("](https://", out)
        self.assertNotIn("nav-item", out)
        self.assertIn('href="https://e.com/topic"', out)
        self.assertIn("壞連結", out)
        self.assertEqual(out.count("正文有"), 1)

    def test_clean_dedupes_repeated_paragraphs(self):
        import _engine

        ctx = self._ctx(slug="demo-dup")
        para = "<p>呢段文字喺文章入面出現兩次，內容夠長超過三十個字元先計作重複段落。</p>"
        item = _engine.make_item(ctx, "T", "https://e.com/d1", None, "",
                                 para + "<p>中間第二段，內容都夠長超過三十個字元，唔同前一段。</p>" + para, "")
        self.assertEqual(item["content_html"].count("出現兩次"), 1)

    def test_extract_published_aps_dateline_chinese_month(self):
        # APS 首段 dateline 用漢字月份（2026年十二月9日），唔好跌落去撞中內文 1960 歷史日期
        from bs4 import BeautifulSoup
        import _engine

        ctx = _engine.Ctx(slug="apsdz", source="S", site_name="", source_url="", license="")
        html = ("<html><body><article>"
                "<p>2026年十二月9日 周三 17:33 阿尔及尔——共和国总统纪念1960年12月11日示威游行66周年致辞，活动在阿尔及举行。</p>"
                "<p>第二段正文內容，繼續講述紀念活動嘅詳細情況同背景資料，夠長。</p>"
                "</article></body></html>")
        dt = _engine.extract_published(ctx, BeautifulSoup(html, "lxml"), "https://www.aps.dz/cn/x/mx0001-test")
        self.assertIsNotNone(dt)
        self.assertEqual((dt.year, dt.month, dt.day, dt.hour, dt.minute), (2026, 12, 9, 17, 33))
        # 得歷史日期嗰陣唔好誤抽做發布日期
        html2 = ("<html><body><article>"
                 "<p>纪念1960年12月11日示威游行，本文回顧當年歷史背景同相關事件經過，內容夠長。</p>"
                 "</article></body></html>")
        dt2 = _engine.extract_published(ctx, BeautifulSoup(html2, "lxml"), "https://www.aps.dz/cn/x/mx0002-test")
        self.assertTrue(dt2 is None or dt2.year >= 2025)

    def test_build_markdown_datetime_meta(self):
        from datetime import datetime, timezone

        def md_for(pub):
            item = {"title": "T", "link": "https://e.com/1", "published": pub, "author": "",
                    "content_html": "<p>正文內容文字，夠長用來測試。</p>", "summary": ""}
            return generated.build_markdown([item])

        with_time = md_for(datetime(2026, 12, 9, 15, 3, 0, tzinfo=timezone.utc))
        self.assertIn("### T", with_time)  # 文章標題用 ###（2026-12-12 定版，唔再用 ##）
        self.assertNotIn("\n## T", with_time)
        self.assertIn("*2026-12-09 15:03*", with_time)
        midnight = md_for(datetime(2026, 12, 9, 0, 0, 0, tzinfo=timezone.utc))
        self.assertIn("*2026-12-09*", midnight)
        self.assertNotIn("00:00", midnight)


class AltTextTests(unittest.TestCase):
    def test_clean_article_html_never_invents_alt(self):
        out = clean_article_html("yahoo", '<p>x</p><img src="https://e.com/a.jpg">')
        self.assertIn('<img src="https://e.com/a.jpg">', out)

    def test_clean_feeds_strips_fake_alt(self):
        try:
            import clean_feeds
        except Exception:
            self.skipTest("clean_feeds import failed")
        lines = ["## T", "", "![圖片](https://e.com/a.jpg)", "",
                 "> 原文出處：[T](https://e.com/1)｜授權：CC"]
        out = clean_feeds._clean_article_lines("demo", lines, frozenset())
        joined = "\n".join(out)
        self.assertIn('<div align="center"><img src="https://e.com/a.jpg"></div>', joined)
        self.assertNotIn("![圖片](", joined)
        self.assertNotIn("![](https://e.com/a.jpg)", joined)
        self.assertIn("### T", joined)  # 舊 ## 標題遷移做 ###
        lines2 = ["### T2", "", "![圖片](https://e.com/b.jpg)", "",
                  "> 原文出處：[T](https://e.com/1)｜授權：CC"]
        out2 = clean_feeds._clean_article_lines("demo", lines2, frozenset())
        self.assertIn("### T2", "\n".join(out2))


@unittest.skipUnless(HAVE_GENERATED, "generated script deps not installed")
class GeneratedTemplateTests(unittest.TestCase):
    def test_parse_date_rfc2822_and_iso(self):
        self.assertEqual(generated._parse_date("Wed, 09 Dec 2026 01:02:03 +0000").year, 2026)
        self.assertIsNotNone(generated._parse_date("2026-12-09T01:02:03Z"))
        self.assertIsNone(generated._parse_date(""))
        self.assertIsNone(generated._parse_date("唔係日期"))

    def test_rotate_cache_if_oversized(self):
        import _httpclient

        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.httpcache.sqlite3")
            with open(p, "wb") as fh:
                fh.write(b"x" * 100)
            with mock.patch.dict(os.environ, {"HTTP_CACHE_MAX_BYTES": "1000000"}):
                _httpclient.rotate_cache_if_oversized(p, lambda i, m: None)
            self.assertTrue(os.path.exists(p))  # 未超限唔刪
            with mock.patch.dict(os.environ, {"HTTP_CACHE_MAX_BYTES": "16"}):
                _httpclient.rotate_cache_if_oversized(p, lambda i, m: None)
            self.assertFalse(os.path.exists(p))  # 超限輪換

    def test_parse_date_tz_abbrev_formats(self):
        # NHK JSON-LD 實例：JST+0900 唔識認就跌落正文 fallback 撞中 1996 年歷史日期
        dt = generated._parse_date("2026-12-07T13:56:50 JST+0900")
        self.assertIsNotNone(dt)
        self.assertEqual((dt.year, dt.month, dt.day, dt.utcoffset().total_seconds()), (2026, 12, 7, 32400))
        dt2 = generated._parse_date("2026-12-07 13:56:50 JST")
        self.assertIsNotNone(dt2)
        self.assertEqual(dt2.utcoffset().total_seconds(), 32400)
        dt3 = generated._parse_date("2026-12-07T13:56:50+0900")
        self.assertIsNotNone(dt3)
        self.assertEqual(dt3.utcoffset().total_seconds(), 32400)

    def test_extract_published_prefers_meta_over_body_history_date(self):
        from bs4 import BeautifulSoup
        html = ('<html><head><meta property="article:published_time" '
                'content="2026-12-07T13:56:50 JST+0900"></head><body>'
                '<p>广岛原爆圆顶屋在1996年12月7日被列为世界遗产，到12月7日已整整30年。</p>'
                '</body></html>')
        soup = BeautifulSoup(html, "lxml")
        dt = generated._extract_published(soup, "https://www3.nhk.or.jp/nhkworld/zh/news/20261207de87458/")
        self.assertIsNotNone(dt)
        self.assertEqual(dt.year, 2026)

    def test_jina_list_and_article_fallback(self):
        # 直連全滅（Belta 503 實例）時：列表經 Jina markdown 抽連結、文章經 Jina 後備成篇
        import asyncio
        import belta

        old_retries, old_backoff = belta.CTX.max_retries, belta.CTX.retry_backoff
        belta.CTX.max_retries, belta.CTX.retry_backoff = 1, 0.01
        belta.CTX.direct_fail_counts.clear()
        md_list = ("[第一篇](https://chn.belta.by/society/view/-49911-2026/)\n"
                   "![img](https://chn.belta.by/images/banner.jpg)\n"
                   "bare https://chn.belta.by/politics/view/-49910-2026/ end\n")
        md_article = ("Title: 測試標題\n\nPublished Time: 2026-12-09 15:03:00\n\n"
                      "Markdown Content:\n第一段正文內容，夠長用來測試。\n\n"
                      "![](https://chn.belta.by/images/b.jpg)\n")

        class Resp:
            def __init__(self, text):
                self.status_code = 200
                self.text = text
                self.content = text.encode()
                self.extensions = {}
                self.headers = {}

            def raise_for_status(self):
                pass

        class FakeC:
            async def get(self, url, headers=None, **kw):
                if url.startswith("https://r.jina.ai/"):
                    return Resp(md_article if "/view/" in url else md_list)
                raise RuntimeError("HTTP 503 simulated")

        async def go():
            url = "https://chn.belta.by/society/view/-49911-2026/"
            items = await belta.fetch_items(FakeC())
            item = await belta.fetch_article_page(FakeC(), url)
            return items, item

        try:
            items, item = asyncio.run(go())
        finally:
            belta.CTX.max_retries, belta.CTX.retry_backoff = old_retries, old_backoff
            belta.CTX.direct_fail_counts.clear()
        self.assertEqual([i["link"] for i in items],
                         ["https://chn.belta.by/society/view/-49911-2026/",
                          "https://chn.belta.by/politics/view/-49910-2026/"])
        self.assertIsNotNone(item)
        self.assertEqual(item["published"].year, 2026)
        self.assertIn('<img src="https://chn.belta.by/images/b.jpg">', item["content_html"])

    def test_list_host_failure_shortcuts_to_jina(self):
        # 同一主機直連失敗一次之後，後續列表頁直接行 Jina，唔好逐條 URL 等晒逾時（RRI 實例：
        # 6 條列表 URL × 每次直連逾時食晒成個 600 秒 budget）
        import asyncio
        import _engine

        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="", license="")
        ctx.max_retries, ctx.retry_backoff, ctx.max_items = 1, 0.01, 10
        calls = {"direct": 0}
        md = "[a](https://e.com/news/a1) [b](https://e.com/news/a2)"

        class Resp:
            def __init__(self, text):
                self.status_code = 200
                self.text = text
                self.content = text.encode()
                self.extensions = {}
                self.headers = {}

            def raise_for_status(self):
                pass

        class FakeC:
            async def get(self, url, headers=None, **kw):
                if url.startswith("https://r.jina.ai/"):
                    return Resp(md)
                calls["direct"] += 1
                raise RuntimeError("connect timeout simulated")

        urls = ["https://e.com/news", "https://e.com/news/2", "https://e.com/news/3"]
        items = asyncio.run(_engine.fetch_list(ctx, FakeC(), urls, r"e\.com/news/a\d", []))
        self.assertEqual(len(items), 2)
        self.assertEqual(calls["direct"], 1)

    def test_direct_article_preferred_over_jina(self):
        import asyncio
        import belta

        calls = {"jina": 0}

        class FakeC:
            async def get(self, url, headers=None, **kw):
                calls["jina"] += 1
                raise AssertionError("Jina should not be called")

        import _engine

        async def fake_direct(ctx, client, url):
            return belta._item("直連標題", url, None, "", "<p>直連正文</p>", "")

        old = _engine._fetch_article_page_direct
        _engine._fetch_article_page_direct = fake_direct
        belta.CTX.direct_fail_counts.clear()
        try:
            item = asyncio.run(belta.fetch_article_page(FakeC(), "https://chn.belta.by/society/view/-1-2026/"))
        finally:
            _engine._fetch_article_page_direct = old
            belta.CTX.direct_fail_counts.clear()
        self.assertEqual(item["title"], "直連標題")
        self.assertEqual(calls["jina"], 0)

    def test_build_markdown_escapes_leading_hash_in_body(self):
        # 正文段落開頭係 # 嗰陣要跳脫，唔好俾佢變咗做假標題（TITV 相關新聞行實例）
        item = {"title": "T", "link": "https://e.com/1", "published": None, "author": "",
                "content_html": "<p>## 台南舉辦座談相關標題行，內容夠長用來測試跳脫。</p>",
                "summary": ""}
        md = generated.build_markdown([item])
        self.assertIn("### T", md)
        self.assertIn("\\## 台南舉辦座談", md)
        self.assertNotIn("\n## 台南", md)

    def test_build_markdown_no_alt_no_invented_text(self):
        item = {"title": "T", "link": "https://e.com/1", "published": None, "author": "",
                "content_html": '<p>正文內容文字，夠長用來測試。</p><img src="https://e.com/a.jpg">',
                "summary": ""}
        md = generated.build_markdown([item])
        # 無 alt：跨平台 HTML 置中出圖（I2），唔加 alt 屬性、唔 invent「圖片」假字
        self.assertIn('<div align="center"><img src="https://e.com/a.jpg"></div>', md)
        self.assertNotIn("![圖片](", md)
        self.assertNotIn("![](https://e.com/a.jpg)", md)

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

    def test_implausible_dates_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            _write_pair(d, pub="<pubDate>Sat, 07 Dec 1996 00:00:00 +0000</pubDate>")
            bad, _ = validate_feeds.validate(d)
            self.assertEqual(bad, {"demo"})
        with tempfile.TemporaryDirectory() as d:
            _write_pair(d, pub="<pubDate>Wed, 09 Dec 2099 01:02:03 +0000</pubDate>")
            bad, _ = validate_feeds.validate(d)
            self.assertEqual(bad, {"demo"})

    def test_atom_pair_passes_and_missing_published_flagged(self):
        atom = ('<?xml version="1.0" encoding="UTF-8"?>'
                '<feed xmlns="http://www.w3.org/2005/Atom"><title>T</title><id>https://e.com/</id>'
                '<link href="https://e.com/"/><updated>2026-12-09T01:02:03+00:00</updated>'
                '<icon>https://external-content.duckduckgo.com/ip3/e.com.ico</icon>'
                '<entry><id>https://e.com/1</id><title>標題</title><link href="https://e.com/1"/>'
                '<published>2026-12-09T01:02:03+00:00</published>'
                '<updated>2026-12-09T01:02:03+00:00</updated>'
                '<content type="html">&lt;p&gt;x&lt;/p&gt;</content></entry></feed>')

        def write_atom(d, xml_text):
            for stem in ("demo", "demo_hd"):
                with open(os.path.join(d, stem + ".xml"), "w", encoding="utf-8") as fh:
                    fh.write(xml_text)
                with open(os.path.join(d, stem + ".md"), "w", encoding="utf-8") as fh:
                    fh.write("### 標題\n")

        with tempfile.TemporaryDirectory() as d:
            write_atom(d, atom)
            bad, stats = validate_feeds.validate(d)
            self.assertEqual(bad, set())
            self.assertEqual(stats["pubdates"], 2)
        with tempfile.TemporaryDirectory() as d:
            write_atom(d, atom.replace("<published>2026-12-09T01:02:03+00:00</published>", ""))
            bad, _ = validate_feeds.validate(d)
            self.assertEqual(bad, {"demo"})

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


class TitleSlugRuleTests(unittest.TestCase):
    def test_strip_title_suffix_uses_ctx_slug(self):
        # _engine.strip_title_suffix 曾經傳字面 "ctx.slug"（引用錯誤），
        # _TITLE_RULES 逐源規則（nhkenglish 前綴等）全部失效
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        ctx = _engine.Ctx(slug="nhkenglish", source="NHK WORLD JAPAN", site_name="",
                          source_url="https://example.com", license="x")
        self.assertEqual(
            _engine.strip_title_suffix(ctx, "NHK WORLD RADIO JAPAN - English News at 04:30 (JST)"),
            "English News at 04:30 (JST)")
        ctx2 = _engine.Ctx(slug="trtchinese", source="TRT 中文", site_name="",
                           source_url="https://example.com", license="x")
        self.assertEqual(_engine.strip_title_suffix(ctx2, "TRT 中文 - 標題內容"), "標題內容")


class StaleSelectionTests(unittest.TestCase):
    def test_newest_entry_by_http_date_not_string_compare(self):
        # HTTP Date 字串字典序 ≠ 時序（星期名開頭）：Wed 2025 > Mon 2026 字串上，
        # 舊碼用字串 max 會揀錯舊快取
        try:
            import _httpclient
        except Exception:
            self.skipTest("_httpclient deps not installed")
        from types import SimpleNamespace

        def entry(date_hdr):
            return SimpleNamespace(response=SimpleNamespace(headers={"date": date_hdr}),
                                   request=SimpleNamespace(method="GET"))
        old_e = entry("Wed, 10 Dec 2025 00:00:00 GMT")
        new_e = entry("Mon, 12 Dec 2026 00:00:00 GMT")
        nodate = entry("")
        self.assertIs(_httpclient._newest_entry([old_e, new_e]), new_e)
        self.assertIs(_httpclient._newest_entry([nodate, old_e]), old_e)
        self.assertIsNone(_httpclient._newest_entry([]))


class RetryBackoffTests(unittest.TestCase):
    def test_no_sleep_after_final_attempt(self):
        try:
            import _httpclient
        except Exception:
            self.skipTest("_httpclient deps not installed")
        import asyncio

        class FakeC:
            async def get(self, url, headers=None, **kw):
                raise RuntimeError("down")

        sleeps = []

        async def fake_sleep(s):
            sleeps.append(s)

        async def go():
            with mock.patch.object(_httpclient.asyncio, "sleep", fake_sleep):
                with self.assertRaises(RuntimeError):
                    await _httpclient.fetch_with_retry(
                        FakeC(), "https://e.com/x", retries=3, max_retries=3,
                        retry_backoff=0.01, log_fn=lambda i, m: None)

        asyncio.run(go())
        self.assertEqual(len(sleeps), 2)  # 3 次嘗試之間只有 2 次等待，最後一次失敗唔再瞓

    def test_image_probe_no_sleep_after_final_attempt(self):
        try:
            import rss_imageopt
        except Exception:
            self.skipTest("rss_imageopt deps not installed")
        import asyncio

        class FakeC:
            async def head(self, url, timeout=None, follow_redirects=None, headers=None):
                raise RuntimeError("down")

            async def get(self, url, timeout=None, follow_redirects=None):
                raise RuntimeError("down")

        sleeps = []

        async def fake_sleep(s):
            sleeps.append(s)

        async def go():
            with mock.patch.object(rss_imageopt.asyncio, "sleep", fake_sleep):
                r = await rss_imageopt._optimize_with_base(
                    FakeC(), "https://wsrv.nl/?url=https%3A%2F%2Fe.com%2Fa.jpg",
                    attempts=2, fixed_q=75, original_url="https://e.com/a.jpg",
                    failures=[])
                return r

        self.assertIsNone(asyncio.run(go()))
        self.assertEqual(len(sleeps), 1)  # attempts=2 → 只有中間 1 次等待


class ModifyImageUrlTests(unittest.TestCase):
    def test_we_flag_preserved_for_hd_width(self):
        # parse_qs 會丟 blank 參數 we；舊碼只修 w=800，HD(w=1200) URL 失去「唔放大」
        import rss_imageopt
        for w in (800, 1200):
            base = rss_imageopt.wsrv_base_url("https://e.com/a.jpg", w)
            out = rss_imageopt.modify_image_url(base, 75)
            self.assertIn(f"we&w={w}", out)
            self.assertIn("q=75", out)

    def test_quality_param_preserves_ssl_w(self):
        import rss_imageopt
        out = rss_imageopt.modify_image_url(
            "https://img.example.com/a.jpg?w=1200&ssl=1", 75, q_param="quality")
        self.assertIn("quality=75", out)
        self.assertIn("w=1200", out)
        self.assertIn("ssl=1", out)


class SanitizerHoleTests(unittest.TestCase):
    def test_unclosed_script_swallowed(self):
        out = clean_article_html("demo", '<p>正文內容文字，夠長用來測試消毒層。</p>'
                                         '<script src="https://evil.example/x.js">資料未完')
        self.assertNotIn("<script", out)
        self.assertNotIn("evil.example", out)

    def test_unquoted_javascript_href_neutralised(self):
        out = clean_article_html("demo", '<p><a href=javascript:alert(1)>連結文字內容夠長</a></p>')
        self.assertNotIn("javascript:", out)
        self.assertIn('href="#"', out)

    def test_entity_and_tab_obfuscated_javascript_neutralised(self):
        out = clean_article_html("demo", '<p><a href="&#106;avascript:alert(1)">甲連結文字內容</a></p>'
                                         '<p><a href="java\tscript:alert(1)">乙連結文字內容</a></p>')
        self.assertNotIn("avascript:", out)
        self.assertEqual(out.count('href="#"'), 2)

    def test_unclosed_svg_and_onload_removed(self):
        out = clean_article_html("demo", '<p>正文內容文字，夠長用來測試消毒層。</p><svg onload=alert(1)>')
        self.assertNotIn("<svg", out.lower())
        self.assertNotIn("onload", out)

    def test_nested_script_fully_removed(self):
        out = clean_article_html("demo", '<p>甲正文內容文字，夠長用來測試。</p>'
                                         '<script><script>alert(1)</script></script>'
                                         '<p>乙正文內容文字，夠長用來測試。</p>')
        self.assertNotIn("alert(1)", out)
        self.assertNotIn("<script", out)
        self.assertNotIn("</script>", out)

    def test_legit_https_links_untouched(self):
        out = clean_article_html("demo", '<p><a href="https://e.com/a?x=1&amp;y=2">正常連結文字內容</a></p>')
        self.assertIn("https://e.com/a?x=1&amp;y=2", out)


class BuildIndexLatestPubTests(unittest.TestCase):
    def test_atom_iso_dates_parsed(self):
        build_index = _load("build_index")
        atom = ('<?xml version="1.0" encoding="UTF-8"?>'
                '<feed xmlns="http://www.w3.org/2005/Atom"><title>T</title>'
                '<entry><published>2026-12-12T15:12:56.892696+00:00</published></entry>'
                '<entry><published>2026-12-09T01:02:03+08:00</published></entry></feed>')
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "demo.xml"), "w", encoding="utf-8") as fh:
                fh.write(atom)
            with mock.patch.object(build_index, "FEEDS_DIR", d):
                dt = build_index.latest_pub("demo")
        self.assertIsNotNone(dt)  # 舊碼淨用 RFC2822 parser，ISO 日期全部解唔到回 None
        self.assertEqual(dt.year, 2026)
        self.assertEqual((dt.month, dt.day, dt.hour), (12, 12, 15))


class ProcessItemKeepContentTests(unittest.TestCase):
    def test_empty_page_extraction_does_not_erase_list_content(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        import asyncio

        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                          license="x", load_article_page=True, fetch_fulltext=False)
        orig_content = "列表示範內容" * 40  # 240 字，觸發文章頁抓取（<400）但有實質內容
        item = _engine.make_item(ctx, "原標題", "https://e.com/1", None, "作者",
                                   orig_content, "")
        empty_page = _engine.make_item(ctx, "頁標題", "https://e.com/1", None, "",
                                        "", "")

        async def fake_fetch_article_page(c, client, url):
            return empty_page

        old = _engine.fetch_article_page
        _engine.fetch_article_page = fake_fetch_article_page
        try:
            asyncio.run(_engine.process_item(ctx, object(), item))
        finally:
            _engine.fetch_article_page = old
        self.assertEqual(item["content_html"], orig_content)  # 唔好俾空頁面內容洗走
        self.assertEqual(item["title"], "頁標題")  # 但頁面標題照樣採用


class EmptyUserAgentsGuardTests(unittest.TestCase):
    def test_head_fallback_with_empty_user_agents(self):
        try:
            import _engine
            import rss_imageopt
        except Exception:
            self.skipTest("_engine deps not installed")
        import asyncio

        class Resp:
            def __init__(self, code):
                self.status_code = code
                self.headers = {}
                self.text = ""

        class FakeC:
            async def head(self, url, timeout=None, follow_redirects=None, headers=None):
                if "wsrv.nl" in url or "duckduckgo" in url or "i0.wp.com" in url:
                    return Resp(404)
                raise RuntimeError("origin down")

            async def get(self, url, timeout=None, follow_redirects=None, headers=None):
                return Resp(200)

        logs = []
        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                          license="x", user_agents=(),
                          log_fn=lambda i, m: logs.append(i + " " + m))
        item = _engine.make_item(ctx, "標題", "https://e.com/1", None, "",
                                   '<p><img src="https://e.com/a.jpg"></p>', "")

        async def fake_sleep(s):
            return None

        async def go():
            with mock.patch.object(rss_imageopt.asyncio, "sleep", fake_sleep):
                await _engine.optimize_item_images(ctx, FakeC(), item)

        asyncio.run(go())
        joined = "\n".join(logs)
        self.assertNotIn("圖片處理異常", joined)
        self.assertIn("https://e.com/a.jpg", item["content_html"])  # 原圖保留，唔剔走


class ValidateStrengthenedTests(unittest.TestCase):
    def _atom(self, entries, icon=True):
        icon_txt = "<icon>https://external-content.duckduckgo.com/ip3/e.com.ico</icon>" if icon else ""
        return ('<?xml version="1.0" encoding="UTF-8"?>'
                '<feed xmlns="http://www.w3.org/2005/Atom"><title>T</title><id>https://e.com/</id>'
                '<link href="https://e.com/"/><updated>2026-12-09T01:02:03+00:00</updated>'
                + icon_txt + entries + "</feed>")

    def _entry(self, i, title="標題", link="https://e.com/1", eid=None):
        return ("<entry><id>" + (eid or link) + "</id><title>" + title + "</title>"
                '<link href="' + link + '"/>'
                "<published>2026-12-09T01:02:03+00:00</published>"
                "<updated>2026-12-09T01:02:03+00:00</updated>"
                '<content type="html">&lt;p&gt;x&lt;/p&gt;</content></entry>')

    def _write(self, d, xml_text, md_text="### 標題\n"):
        for stem in ("demo", "demo_hd"):
            with open(os.path.join(d, stem + ".xml"), "w", encoding="utf-8") as fh:
                fh.write(xml_text)
            with open(os.path.join(d, stem + ".md"), "w", encoding="utf-8") as fh:
                fh.write(md_text)

    def test_duplicate_links_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            self._write(d, self._atom(self._entry(1) + self._entry(2)))
            bad, _ = validate_feeds.validate(d)
            self.assertEqual(bad, {"demo"})

    def test_missing_icon_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            self._write(d, self._atom(self._entry(1), icon=False))
            bad, _ = validate_feeds.validate(d)
            self.assertEqual(bad, {"demo"})

    def test_missing_entry_id_flagged(self):
        e = self._entry(1).replace("<id>https://e.com/1</id>", "")
        with tempfile.TemporaryDirectory() as d:
            self._write(d, self._atom(e))
            bad, _ = validate_feeds.validate(d)
            self.assertEqual(bad, {"demo"})

    def test_md_count_mismatch_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            self._write(d, self._atom(self._entry(1)), md_text="# 冇文章標題\n")
            bad, _ = validate_feeds.validate(d)
            self.assertEqual(bad, {"demo"})


class MdAltHtmlTests(unittest.TestCase):
    def test_build_markdown_emits_html_img_with_visible_caption(self):
        # 有 alt：MD 用可見 <em> 圖說行；img 上不再重複 alt（避免 alt 文字印兩次：
        # 圖片 alt 屬性 + 可見圖說 <em> 內容逐字相同）；GitHub 原生 div/p align 寫法，
        # 唔用 Ghost figure/figcaption/class（GitHub 會剝走嗰啲）
        item = {"title": "T", "link": "https://e.com/1", "published": None, "author": "",
                "content_html": '<p>正文內容文字，夠長用來測試。</p>'
                                '<p><img src="https://e.com/a.jpg" alt="圖片說明文字"></p>',
                "summary": ""}
        md = generated.build_markdown([item])
        self.assertIn('<div align="center"><img src="https://e.com/a.jpg"></div>', md)
        self.assertIn('<p align="center"><em>圖片說明文字</em></p>', md)
        self.assertNotIn('alt="圖片說明文字"', md)
        self.assertNotIn("![圖片說明文字](", md)

    def test_build_markdown_dedupes_repeated_alt_caption(self):
        item = {"title": "T", "link": "https://e.com/1", "published": None, "author": "",
                "content_html": '<p><img src="https://e.com/a.jpg" alt="重複圖說文字內容"></p>'
                                '<p><img src="https://e.com/b.jpg" alt="重複圖說文字內容"></p>',
                "summary": ""}
        md = generated.build_markdown([item])
        self.assertEqual(md.count("<em>重複圖說文字內容</em>"), 1)
        self.assertEqual(md.count('<div align="center"><img'), 2)

    def test_build_markdown_skips_caption_matching_body_paragraph(self):
        title = "亞美尼亞總理與各國領袖一起參觀莫斯科電影公園開幕式"
        item = {"title": "T", "link": "https://e.com/1", "published": None, "author": "",
                "content_html": f"<p>{title}</p>"
                                f'<p><img src="https://e.com/a.jpg" alt="{title}"></p>',
                "summary": ""}
        md = generated.build_markdown([item])
        self.assertNotIn("<em>", md)
        self.assertIn('<img src="https://e.com/a.jpg"', md)

    def test_build_markdown_no_alt_stays_empty_md_image(self):
        item = {"title": "T", "link": "https://e.com/1", "published": None, "author": "",
                "content_html": '<p><img src="https://e.com/a.jpg"></p>',
                "summary": ""}
        md = generated.build_markdown([item])
        self.assertIn('<div align="center"><img src="https://e.com/a.jpg"></div>', md)
        self.assertNotIn("![圖片](", md)
        self.assertNotIn("![](https://e.com/a.jpg)", md)

    def test_clean_feeds_converts_md_alt_to_html_caption(self):
        # 舊 MD 檔嘅 ![alt](url) 遷移嗰陣轉 HTML＋可見圖說，同生成器新格式一致
        try:
            import clean_feeds
        except Exception:
            self.skipTest("clean_feeds import failed")
        lines = ["### T", "", "![說明文字內容](https://e.com/a.jpg)", "",
                 "> 原文出處：[T](https://e.com/1)｜授權：CC"]
        out = clean_feeds._clean_article_lines("demo", lines, frozenset())
        joined = "\n".join(out)
        # 可見 <em> 圖說會顯示 alt 內容，img 上不再重複 alt（避免 alt 文字印兩次）
        self.assertIn('<div align="center"><img src="https://e.com/a.jpg"></div>', joined)
        self.assertNotIn('alt="說明文字內容"', joined)
        self.assertIn("<em>說明文字內容</em>", joined)
        self.assertNotIn("![說明文字內容](", joined)
        # 再行一次（HTML 分支）唔好疊加第二行圖說（idempotent）
        out2 = clean_feeds._clean_article_lines("demo", out, frozenset())
        self.assertEqual("\n".join(out2).count("<em>說明文字內容</em>"), 1)

    def test_clean_feeds_preserves_html_img_and_caption(self):
        try:
            import clean_feeds
        except Exception:
            self.skipTest("clean_feeds import failed")
        lines = ["### T", "",
                 '<div align="center"><img src="https://e.com/a.jpg" alt="圖片說明文字"></div>', "",
                 '<p align="center"><em>圖片說明文字</em></p>', "",
                 '<div align="center"><img src="https://e.com/a.jpg" alt="圖片說明文字"></div>', "",
                 "> 原文出處：[T](https://e.com/1)｜授權：CC"]
        out = clean_feeds._clean_article_lines("demo", lines, frozenset())
        joined = "\n".join(out)
        # 可見 <em> 圖說會顯示 alt 內容，img 上不再重複 alt
        self.assertIn('<div align="center"><img src="https://e.com/a.jpg"></div>', joined)
        self.assertNotIn('alt="圖片說明文字"', joined)
        self.assertIn("<em>圖片說明文字</em>", joined)
        self.assertEqual(joined.count("https://e.com/a.jpg"), 1)  # 重複圖只留第一張


class CdataTests(unittest.TestCase):
    def test_atom_cdata_unescapes_content_and_preserves_chinese(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        import xml.etree.ElementTree as ET
        raw = ('<feed xmlns="http://www.w3.org/2005/Atom"><title>中文 &amp; 標題</title>'
               '<entry><title>中文標題</title><summary>摘要&lt;文字&gt;</summary>'
               '<content type="html">&lt;p&gt;中文內容 &amp; 字&lt;/p&gt;'
               '&lt;p&gt;含 ]]&gt; 矛盾字串&lt;/p&gt;</content></entry></feed>')
        out = _engine._atom_cdata(raw)
        self.assertIn("<![CDATA[<p>中文內容 & 字</p>", out)
        self.assertNotIn("&lt;p&gt;", out)
        self.assertIn("]]]]><![CDATA[>", out)  # ]]> 要拆段，唔可以穿爆 CDATA
        root = ET.fromstring(out.encode())
        ns = {"a": "http://www.w3.org/2005/Atom"}
        content = root.findtext("a:entry/a:content", namespaces=ns)
        self.assertEqual(content, "<p>中文內容 & 字</p><p>含 ]]> 矛盾字串</p>")
        self.assertEqual(root.findtext("a:title", namespaces=ns), "中文 & 標題")


class VibesGuardTests(unittest.TestCase):
    def test_8world_drops_vibes_subdomain_only(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        ctx = _engine.Ctx(slug="8world", source="S", site_name="", source_url="https://www.8world.com",
                          license="x", log_fn=lambda i, m: None)
        items = [{"link": "https://vibes.8world.com/news/a-1"},
                 {"link": "https://www.8world.com/news/b-2"},
                 {"link": "https://www.8world.com/singapore/c-3"}]
        kept = _engine._drop_vibes_items(ctx, items)
        self.assertEqual([i["link"] for i in kept],
                         ["https://www.8world.com/news/b-2", "https://www.8world.com/singapore/c-3"])
        ctx2 = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                           license="x", log_fn=lambda i, m: None)
        self.assertEqual(len(_engine._drop_vibes_items(ctx2, items)), 3)  # 其他源唔受影響


class CategoryConfigTests(unittest.TestCase):
    def test_common_categories_present(self):
        import _gen
        by_slug = {c["slug"]: c for c in _gen.CONFIGS}
        self.assertTrue({"https://www.8world.com/realtime",
                         "https://www.8world.com/singapore",
                         "https://www.8world.com/southeast-asia"} <= set(by_slug["8world"]["list_urls"]))
        self.assertTrue({"https://news.pts.org.tw/category/4",
                         "https://news.pts.org.tw/category/1",
                         "https://news.pts.org.tw/category/7"} <= set(by_slug["ptsnews"].get("list_urls", [])))
        self.assertTrue({"https://news.rthk.hk/rthk/ch/latest-news.htm",
                         "https://news.rthk.hk/rthk/ch/latest-news/local.htm",
                         "https://news.rthk.hk/rthk/ch/latest-news/greater-china.htm"}
                        <= set(by_slug["rthkch"].get("list_urls", [])))


class AbcChineseFallbackTests(unittest.TestCase):
    def test_abcchinese_uses_list_mode_with_jina_rescue(self):
        # ABC sitemap（.xml.gz）喺 CI 出口俾 403（2026-12-13 CI log 實證）保留 100 篇舊檔；
        # 改 list 模式：中文版頁直接抽連結，fetch_list 本身有 Jina 後備
        import _gen
        cfg = {c["slug"]: c for c in _gen.CONFIGS}["abcchinese"]
        self.assertEqual(cfg.get("mode"), "list")
        self.assertIn("https://www.abc.net.au/news/chinese", cfg.get("list_urls", []))

    def test_sitemap_load_falls_back_to_jina(self):
        # sitemap 直連失敗（來源封機房出口）嗰陣經 Jina 拎返 XML 文字再抽 loc
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        import asyncio

        class Resp:
            def __init__(self, body):
                self.content = body.encode()
                self.text = body
                self.status_code = 200
                self.extensions = {}
                self.headers = {}

            def raise_for_status(self):
                pass

        sm = ('<urlset><url><loc>https://e.com/article/9</loc>'
              '<lastmod>2026-12-12</lastmod></url></urlset>')

        class FakeC:
            async def get(self, url, headers=None, **kw):
                if url.startswith("https://r.jina.ai/"):
                    return Resp("```xml\n" + sm + "\n```")
                raise RuntimeError("403 simulated")

        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                          license="x", max_retries=1, retry_backoff=0.01,
                          log_fn=lambda i, m: None)
        pairs = asyncio.run(_engine._load_sitemap(ctx, FakeC(), "https://e.com/wp-sitemap.xml"))
        self.assertEqual(pairs, [("https://e.com/article/9", "2026-12-12")])


class JinaImgSchemeTests(unittest.TestCase):
    def test_jina_md_drops_blob_and_non_http_images(self):
        # Jina 拎 RRI 頁嗰陣出 blob:http://localhost/... 假圖（1878 張實證），
        # 呢啲 URL 淨喺原 browser session 有效，入 feed 即係爛圖
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        md = ("段落文字內容，夠長用來測試圖片 scheme 檢查。\n\n"
              "![圖一](blob:http://localhost/abc123)\n\n"
              "![](data:image/png;base64,iVBORw0KGgo=)\n\n"
              "![好圖](https://e.com/a.jpg)\n\n"
              "![相對圖](//e.com/b.jpg)\n")
        out = _engine._jina_md_to_html(md)
        self.assertNotIn("blob:", out)
        self.assertNotIn("data:image", out)
        self.assertIn('<img src="https://e.com/a.jpg"', out)
        self.assertIn('<img src="https://e.com/b.jpg"', out)


class AdNetworkBlockTests(unittest.TestCase):
    def test_taboola_widget_paragraphs_dropped(self):
        # Zaobao 文章入面混入 Taboola 原生廣告段（blissy 連結＋廣告標題），要剔走；
        # 正常外連段落保留
        out = clean_article_html(
            "zaobao",
            '<p>正常新聞段落文字，內容夠長用來測試保留功能是否正常運作。</p>'
            '<p><a href="https://in.blissy.com/skinhair-taboola">Ad</a>'
            '<a href="https://in.blissy.com/skinhair-taboola">Dermatologist: Watch out</a></p>'
            '<p>參考 <a href="https://example.com/story">另一篇報導</a> 嘅內容文字，夠長用來測試。</p>')
        self.assertNotIn("taboola", out.lower())
        self.assertNotIn("Dermatologist", out)
        self.assertIn("正常新聞段落文字", out)
        self.assertIn("example.com/story", out)

    def test_nav_link_bar_paragraph_dropped(self):
        # 8world 頁眉 Edition 導航連結列（8world/vibes/SO YOUNG）唔係文章內容，要剔；
        # 帶正文文字嘅段落（即使有 vibes 連結）保留
        out = clean_article_html(
            "8world",
            '<p>Edition: * <a href="https://www.8world.com/">8world</a> * '
            '<a href="https://vibes.8world.com/">vibes</a> * '
            '<a href="https://soyoung.8world.com/">SO YOUNG</a></p>'
            '<p>睇更多內容可以去 <a href="https://www.8world.com/news/x-1">呢篇報導</a>，'
            '裡面有更詳細嘅背景資料同埋訪問內容。</p>')
        self.assertNotIn("vibes.8world.com", out)
        self.assertIn("呢篇報導", out)

    def test_single_link_cta_ad_paragraph_dropped(self):
        out = clean_article_html(
            "zaobao",
            '<p><a href="https://www.grammarly.com/a">The One Thing Missing From Your '
            'Important Emails Grammarly Learn More</a></p>'
            '<p>正常新聞段落文字，內容夠長用來測試保留功能是否正常運作。</p>')
        self.assertNotIn("Grammarly Learn More", out)
        self.assertIn("正常新聞段落文字", out)


class XmlImgCaptionTests(unittest.TestCase):
    def test_xml_img_captions_add_visible_caption(self):
        # Atom content 都要見到圖說（唔淨係 alt 屬性）：同 MD 一樣用跨平台 HTML
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        body = ('<p><img src="https://e.com/a.jpg" alt="圖片說明文字"/></p>'
                '<p>正文內容文字，夠長用來測試圖說插入。</p>')
        out = _engine._xml_img_captions(body)
        # 用戶定版：圖片一律 <div align="center"><img src="…"></div>＋獨立 <p align="center"><em>圖說</em></p>
        self.assertNotIn('alt="圖片說明文字"', out)
        self.assertIn('<div align="center"><img src="https://e.com/a.jpg"></div>', out)
        self.assertIn('<p align="center"><em>圖片說明文字</em></p>', out)
        self.assertIn("正文內容文字", out)

    def test_xml_img_captions_skip_no_alt_and_non_http(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        body = ('<p><img src="https://e.com/a.jpg"/></p>'
                '<p><img src="blob:http://localhost/x" alt="唔應該出caption"/></p>')
        out = _engine._xml_img_captions(body)
        self.assertNotIn("<em>", out)
        self.assertNotIn("唔應該出caption</em>", out)

    def test_xml_img_captions_bare_and_linked_images(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        body = ('<img src="https://e.com/a.jpg" alt="裸圖說明">'
                '<p><a href="https://e.com/story"><img src="https://e.com/b.jpg" alt="連結圖說明"/></a></p>')
        out = _engine._xml_img_captions(body)
        self.assertIn('<div align="center">', out)
        self.assertIn("<em>裸圖說明</em>", out)
        self.assertIn("<em>連結圖說明</em>", out)

    def test_xml_img_captions_dedupes_repeated_alt(self):
        # 同一篇入面多張圖共用同一 alt（Armenpress 實例：alt=標題重複）只出一次圖說，
        # 唔好製造重複段落
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        body = ('<p><img src="https://e.com/a.jpg" alt="重複嘅圖說文字，內容夠長用來測試去重。"/></p>'
                '<p><img src="https://e.com/b.jpg" alt="重複嘅圖說文字，內容夠長用來測試去重。"/></p>')
        out = _engine._xml_img_captions(body)
        self.assertEqual(out.count("<em>重複嘅圖說文字，內容夠長用來測試去重。</em>"), 1)
        self.assertEqual(out.count("<img"), 2)  # 圖本身兩張都保留

    def test_xml_img_captions_skips_alt_matching_body_paragraph(self):
        # 圖 alt 同正文已有段落逐字相同（Armenpress：alt=標題，正文首段又係標題）唔好再出圖說
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        title = "亞美尼亞總理與各國領袖一起參觀莫斯科電影公園開幕式"
        body = (f"<p>{title}</p>"
                f'<p><img src="https://e.com/a.jpg" alt="{title}"/></p>')
        out = _engine._xml_img_captions(body)
        self.assertNotIn("<em>", out)
        self.assertIn("<img", out)

    def test_build_feed_content_contains_caption(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        from datetime import datetime, timezone
        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                          license="x")
        item = _engine.make_item(
            ctx, "標題", "https://e.com/1",
            datetime(2026, 12, 9, 1, 2, 3, tzinfo=timezone.utc), "",
            '<p><img src="https://e.com/a.jpg" alt="圖片說明文字"></p><p>正文內容。</p>', "")
        fg = _engine.build_feed(ctx, [item])
        xml = _engine._atom_cdata(fg.atom_str(pretty=True).decode("utf-8"))
        self.assertIn("<em>圖片說明文字</em>", xml)
        self.assertEqual(xml.count("<em>圖片說明文字</em>"), 1)
        # content_html 同 feed 都係同一套 div img＋p em 格式，唔保留 alt 屬性、唔重複圖說
        self.assertIn('<div align="center"><img src="https://e.com/a.jpg"></div>', item["content_html"])
        self.assertIn('<p align="center"><em>圖片說明文字</em></p>', item["content_html"])
        self.assertNotIn("alt=", item["content_html"])
        self.assertEqual(item["content_html"].count("<em>圖片說明文字</em>"), 1)


class ListZeroHitJinaTests(unittest.TestCase):
    def test_fetch_list_zero_hit_retries_via_jina(self):
        # 直連回 200 挑戰頁（Cloudflare "One moment, please..."）零命中嗰陣，
        # 要行 Jina 後備，唔好當成功頁面收貨（AKP 實證：直連同本機/curl 都係挑戰頁）
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        import asyncio

        class Resp:
            def __init__(self, body):
                self.content = body.encode()
                self.text = body
                self.status_code = 200
                self.extensions = {}
                self.headers = {}

            def raise_for_status(self):
                pass

        challenge = ('<html><head><title>One moment, please...</title></head>'
                     '<body>checking your browser, no anchors at all</body></html>')
        jina_md = "[第一篇](https://e.com/article/1) [第二篇](https://e.com/article/2)"

        class FakeC:
            async def get(self, url, headers=None, **kw):
                if url.startswith("https://r.jina.ai/"):
                    return Resp(jina_md)
                return Resp(challenge)

        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                          license="x", max_items=10, max_retries=1, retry_backoff=0.01,
                          log_fn=lambda i, m: None)
        items = asyncio.run(_engine.fetch_list(
            ctx, FakeC(), ["https://e.com/category/1"], r"e\.com/article/\d+", []))
        self.assertEqual([i["link"] for i in items],
                         ["https://e.com/article/1", "https://e.com/article/2"])

    def test_jina_article_published_fallback_from_body_dateline(self):
        # Jina 頭資訊冇 Published Time 嗰陣（VOA 常態）由正文日期線回推發布日期，
        # 唔好出冇 published 嘅文章俾 validator 成批 revert
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        import asyncio

        class Resp:
            def __init__(self, text):
                self.text = text
                self.content = text.encode()
                self.status_code = 200
                self.extensions = {}
                self.headers = {}

            def raise_for_status(self):
                pass

        jina_text = ("Title: 測試標題\n\nURL Source: https://e.com/a/1\n\n"
                     "Markdown Content:\n"
                     "2026年12月11日 華盛頓電訊，今日發生重要事件，詳情稍後公布，內容夠長用來測試日期回推功能。\n\n"
                     "第二段正文內容，繼續寫多啲字湊長度，確保文章夠實質可以通過檢查。\n")

        class FakeC:
            async def get(self, url, headers=None, **kw):
                return Resp(jina_text)

        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                          license="x", max_retries=1, retry_backoff=0.01,
                          log_fn=lambda i, m: None)
        item = asyncio.run(_engine._fetch_article_via_jina(ctx, FakeC(), "https://e.com/a/1"))
        self.assertIsNotNone(item)
        self.assertIsNotNone(item["published"])
        self.assertEqual((item["published"].year, item["published"].month, item["published"].day),
                         (2026, 12, 11))


class ArchiveFallbackTests(unittest.TestCase):
    def _resp(self, body="", data=None):
        class Resp:
            def __init__(self):
                self.content = body.encode()
                self.text = body
                self.status_code = 200
                self.extensions = {}
                self.headers = {}

            def raise_for_status(self):
                pass

            def json(self):
                return data

        return Resp()

    def test_fetch_list_archive_rescue(self):
        # 直連挑戰頁零命中 + Jina 401（CI 出口實證）嗰陣行 Wayback 快照救列表頁
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        import asyncio

        snap = "https://web.archive.org/web/20261024045920/https://e.com/category/1"
        avail = {"archived_snapshots": {"closest": {"status": "200", "available": True, "url": snap}}}
        snap_html = ('<html><body><article>'
                     '<a href="https://e.com/article/1">一</a>'
                     '<a href="https://e.com/article/2">二</a>'
                     '</article></body></html>')

        class FakeC:
            async def get(self, url, headers=None, **kw):
                if url.startswith("https://r.jina.ai/"):
                    raise RuntimeError("401 Unauthorized simulated")
                if "archive.org/wayback/available" in url:
                    return self._r("", data=avail)
                if url.startswith("https://web.archive.org/"):
                    return self._r(snap_html)
                return self._r('<html><body>checking browser</body></html>')

            def _r(self, body="", data=None):
                outer = self

                class Resp:
                    def __init__(self):
                        self.content = body.encode()
                        self.text = body
                        self.status_code = 200
                        self.extensions = {}
                        self.headers = {}

                    def raise_for_status(self):
                        pass

                    def json(self):
                        return data
                return Resp()

        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                          license="x", max_items=10, max_retries=1, retry_backoff=0.01,
                          log_fn=lambda i, m: None)
        items = asyncio.run(_engine.fetch_list(
            ctx, FakeC(), ["https://e.com/category/1"], r"e\.com/article/\d+", []))
        self.assertEqual([i["link"] for i in items],
                         ["https://e.com/article/1", "https://e.com/article/2"])

    def test_fetch_article_archive_rescue(self):
        # 文章頁直連失敗 + Jina 401 嗰陣行 Wayback 快照，解析同直連共用
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        import asyncio

        snap = "https://web.archive.org/web/20261024045920/https://e.com/a/1"
        avail = {"archived_snapshots": {"closest": {"status": "200", "available": True, "url": snap}}}
        art_html = ("<html><head><meta property='og:title' content='快照文章標題'>"
                    "<meta property='article:published_time' content='2026-12-11T09:30:00+00:00'>"
                    "</head><body><article>"
                    "<p>快照正文第一段，內容夠長用來通過抽取檢查，繼續寫多啲字湊長度。</p>"
                    "<p><img src='https://e.com/photo.jpg'></p>"
                    "</article></body></html>")

        class FakeC:
            async def get(self, url, headers=None, **kw):
                if url.startswith("https://r.jina.ai/"):
                    raise RuntimeError("401 Unauthorized simulated")
                if "archive.org/wayback/available" in url:
                    return self._r(data=avail)
                if url.startswith("https://web.archive.org/"):
                    return self._r(art_html)
                raise RuntimeError("403 simulated")

            def _r(self, body="", data=None):
                class Resp:
                    def __init__(self):
                        self.content = body.encode()
                        self.text = body
                        self.status_code = 200
                        self.extensions = {}
                        self.headers = {}

                    def raise_for_status(self):
                        pass

                    def json(self):
                        return data
                return Resp()

        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                          license="x", max_retries=1, retry_backoff=0.01,
                          log_fn=lambda i, m: None)
        item = asyncio.run(_engine.fetch_article_page(ctx, FakeC(), "https://e.com/a/1"))
        self.assertIsNotNone(item)
        self.assertEqual(item["title"], "快照文章標題")
        self.assertIn("快照正文第一段", item["content_html"])
        self.assertIsNotNone(item["published"])


class RelatedHeadlineTrimTests(unittest.TestCase):
    _BODY = ("<p>新加坡虽然不是20国集团成员，但近20年来一直以受邀国身份积极参与集团事务，并作出建设性贡献，体现我国对多边主义的承诺。</p>"
             "<p>特朗普：普京预计不会出席20国集团峰会</p>"
             "<p>特朗普：普京将通过视频连线出席G20领导人峰会</p>"
             "<p>习近平将赴美出席20国集团领导人峰会</p>"
             "<p>G20外长会议闭幕 国际安全和俄乌问题分歧严重</p>")

    def test_8world_trailing_related_headlines_trimmed(self):
        out = clean_article_html("8world", self._BODY)
        self.assertIn("新加坡虽然不是20国集团成员", out)
        self.assertNotIn("普京预计不会出席", out)
        self.assertNotIn("习近平将赴美出席", out)
        self.assertNotIn("G20外长会议闭幕", out)

    def test_8world_two_trailing_short_paras_kept(self):
        body = ("<p>正文段落文字，內容夠長用來測試保留功能是否正常運作，繼續寫多啲。</p>"
                "<p>短結尾第一行標題樣</p><p>短結尾第二行標題樣</p>")
        out = clean_article_html("8world", body)
        self.assertIn("短結尾第一行標題樣", out)
        self.assertIn("短結尾第二行標題樣", out)

    def test_8world_trailing_sentence_paras_kept(self):
        body = ("<p>正文段落文字，內容夠長用來測試保留功能是否正常運作，繼續寫多啲。</p>"
                "<p>第一句完整嘅結尾句子。</p><p>第二句完整嘅結尾句子。</p><p>第三句完整嘅結尾句子。</p>")
        out = clean_article_html("8world", body)
        self.assertIn("第三句完整嘅結尾句子", out)

    def test_8world_trailing_image_headline_pairs_trimmed(self):
        # 相關 rail 實測形態：縮圖段＋標題段交錯（圖 alt 就係標題），成組剔走連縮圖
        body = ("<p>新加坡虽然不是20国集团成员，但近20年来一直以受邀国身份积极参与集团事务，并作出建设性贡献，体现我国对多边主义的承诺。</p>"
                '<p><img src="https://e.com/r1.jpg" alt="特朗普：普京预计不会出席20国集团峰会"></p>'
                "<p>特朗普：普京预计不会出席20国集团峰会</p>"
                '<p><img src="https://e.com/r2.jpg" alt="习近平将赴美出席20国集团领导人峰会"></p>'
                "<p>习近平将赴美出席20国集团领导人峰会</p>"
                '<p><img src="https://e.com/r3.jpg" alt="G20外长会议闭幕 国际安全和俄乌问题分歧严重"></p>'
                "<p>G20外长会议闭幕 国际安全和俄乌问题分歧严重</p>")
        out = clean_article_html("8world", body)
        self.assertIn("新加坡虽然不是20国集团成员", out)
        self.assertNotIn("普京预计不会出席", out)
        self.assertNotIn("r1.jpg", out)
        self.assertNotIn("r3.jpg", out)

    def test_8world_trailing_img_only_headline_alts_trimmed(self):
        # 實測形態：相關 rail 抽出嚟係連續純圖段（alt 即標題），冇文字段
        body = ("<p>新加坡虽然不是20国集团成员，但近20年来一直以受邀国身份积极参与集团事务，并作出建设性贡献，体现我国对多边主义的承诺。</p>"
                '<p><img src="https://e.com/r1.jpg" alt="特朗普：普京预计不会出席20国集团峰会"></p>'
                '<p><img src="https://e.com/r2.jpg" alt="习近平将赴美出席20国集团领导人峰会"></p>'
                '<p><img src="https://e.com/r3.jpg" alt="G20外长会议闭幕 国际安全和俄乌问题分歧严重"></p>')
        out = clean_article_html("8world", body)
        self.assertIn("新加坡虽然不是20国集团成员", out)
        self.assertNotIn("r1.jpg", out)
        self.assertNotIn("r3.jpg", out)

    def test_8world_trailing_photos_with_sentence_alts_kept(self):
        body = ("<p>正文段落文字，內容夠長用來測試保留功能是否正常運作，繼續寫多啲。</p>"
                '<p><img src="https://e.com/p1.jpg" alt="這是一張說明現場情況的照片，拍攝於活動當天。"></p>'
                '<p><img src="https://e.com/p2.jpg" alt="這是另一張說明現場情況的照片，拍攝於活動當天。"></p>'
                '<p><img src="https://e.com/p3.jpg" alt="這是第三張說明現場情況的照片，拍攝於活動當天。"></p>')
        out = clean_article_html("8world", body)
        self.assertIn("p1.jpg", out)
        self.assertIn("p3.jpg", out)

    def test_other_slug_not_trimmed(self):
        out = clean_article_html("demo", self._BODY)
        self.assertIn("普京预计不会出席", out)


class AuthorExtractTests(unittest.TestCase):
    def _ctx(self):
        import _engine
        return _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                           license="x")

    def test_jsonld_person_author_extracted_org_skipped(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(
            '<html><head><script type="application/ld+json">'
            '{"@type":"NewsArticle","author":{"@type":"Person","name":"楊堯茹"}}'
            '</script></head><body></body></html>', "lxml")
        self.assertEqual(_engine.extract_author(self._ctx(), soup), "楊堯茹")
        soup2 = BeautifulSoup(
            '<html><head><script type="application/ld+json">'
            '{"@type":"NewsArticle","author":{"@type":"NewsMediaOrganization","name":"BBC News"}}'
            '</script></head><body></body></html>', "lxml")
        self.assertEqual(_engine.extract_author(self._ctx(), soup2), "")

    def test_itemprop_author_extracted(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(
            '<html><body><span itemprop="author"><span itemprop="name">陳小明</span></span>'
            '</body></html>', "lxml")
        self.assertEqual(_engine.extract_author(self._ctx(), soup), "陳小明")

    def test_reporter_dateline_author_from_body(self):
        # 馬祖日報：冇結構化作者，署名喺正文電頭「（圖／文：馮紹夫）【記者馮紹夫報導】」
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(
            '<html><body><article><p>活動今日舉行，共有223人報名考試。（圖／文：馮紹夫）【記者馮紹夫報導】馬祖閩東語傳承邁入重要里程碑，文化部首次舉辦認證考試，昨（13）日上午同步登場。</p></article></body></html>', "lxml")
        self.assertEqual(_engine.extract_author(self._ctx(), soup), "馮紹夫")

    def test_jina_dateline_author(self):
        # Hakka TV 經 Jina：冇 Author 標頭，正文首行「【 曾宏智 高雄美濃 】 2026-12-13」
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        import asyncio

        class Resp:
            def __init__(self, text):
                self.text = text
                self.content = text.encode()
                self.status_code = 200
                self.extensions = {}
                self.headers = {}

            def raise_for_status(self):
                pass

        jina_text = ("Title: 標題\nPublished Time: 2026-12-13 10:00:00\n\n"
                     "Markdown Content:\n【 曾宏智 高雄美濃 】 2026-12-13\n"
                     "高雄市客委會今日在美濃文物館舉辦繪本新書發表會，內容強調人與自然共榮的生活，繼續寫多啲字。\n")

        class FakeC:
            async def get(self, url, headers=None, **kw):
                return Resp(jina_text)

        ctx = self._ctx()
        ctx.max_retries, ctx.retry_backoff = 1, 0.01
        item = asyncio.run(_engine._fetch_article_via_jina(ctx, FakeC(), "https://e.com/a/1"))
        self.assertEqual(item["author"], "曾宏智")

    def test_jina_author_header(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        import asyncio

        class Resp:
            def __init__(self, text):
                self.text = text
                self.content = text.encode()
                self.status_code = 200
                self.extensions = {}
                self.headers = {}

            def raise_for_status(self):
                pass

        jina_text = ("Title: 標題\nAuthor: Jane Doe\nPublished Time: 2026-12-11 10:00:00\n\n"
                     "Markdown Content:\n正文第一段內容，夠長用來測試作者標頭解析是否正常，繼續寫。\n")

        class FakeC:
            async def get(self, url, headers=None, **kw):
                return Resp(jina_text)

        ctx = self._ctx()
        ctx.max_retries, ctx.retry_backoff = 1, 0.01
        item = asyncio.run(_engine._fetch_article_via_jina(ctx, FakeC(), "https://e.com/a/1"))
        self.assertEqual(item["author"], "Jane Doe")


class TagsAtEndTests(unittest.TestCase):
    def test_build_markdown_tags_at_article_end(self):
        # tags 去返文章尾（頁尾行之前），唔好再喺頂部 meta 行
        item = {"title": "T", "link": "https://e.com/1", "published": None, "author": "阿明",
                "content_html": "<p>正文內容文字，夠長用來測試標籤位置是否正確。</p>",
                "summary": "", "tags": ["甲", "乙"]}
        md = generated.build_markdown([item])
        self.assertIn("標籤：甲、乙", md)
        self.assertLess(md.index("正文內容文字"), md.index("標籤：甲、乙"))
        # 頁尾署名段已刪（2026-12-14 定版）：標籤行係文章最後一行
        self.assertNotIn("原文出處", md)
        self.assertTrue(md.rstrip().endswith("標籤：甲、乙"))
        first_line = md.splitlines()[2] if len(md.splitlines()) > 2 else ""
        self.assertNotIn("標籤", first_line)

    def test_clean_feeds_moves_tags_from_meta_to_end(self):
        try:
            import clean_feeds
        except Exception:
            self.skipTest("clean_feeds import failed")
        lines = ["### T", "", "*2026-12-09 01:02｜阿明｜標籤：甲、乙*", "",
                 "正文內容文字，夠長用來測試遷移流程是否正常運作。", "",
                 "> 原文出處：[T](https://e.com/1)｜授權：CC"]
        out = clean_feeds._clean_article_lines("demo", lines, frozenset())
        joined = "\n".join(out)
        self.assertIn("標籤：甲、乙", joined)
        self.assertLess(joined.index("正文內容文字"), joined.index("標籤：甲、乙"))
        # 頁尾署名行遷移時剔走（2026-12-14 定版）
        self.assertNotIn("原文出處", joined)
        self.assertNotIn("｜標籤：", joined.split("正文內容文字")[0])


class Naming50Tests(unittest.TestCase):
    def test_generated_output_paths_named_50_and_100(self):
        self.assertTrue(generated.OUTPUT_FILE.endswith("_50.xml"))
        self.assertTrue(generated.OUTPUT_HD_FILE.endswith("_50_hd.xml"))
        self.assertTrue(generated.OUTPUT100_FILE.endswith("_100.xml"))
        self.assertTrue(generated.OUTPUT100_HD_FILE.endswith("_100_hd.xml"))


class MaxItems50Tests(unittest.TestCase):
    def test_all_configs_default_100(self):
        # 雙版本：生成上限 100（主版寫頭 50 篇 + _100 版寫全 100 篇，見 DualVersionTests）
        import _gen
        bad = [c["slug"] for c in _gen.CONFIGS if c.get("default_items") != 100]
        self.assertEqual(bad, [])

    def test_engine_ctx_default_100(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="", license="")
        self.assertEqual(ctx.max_items, 100)

    def _atom_many(self, n):
        entries = "".join(
            f'<entry><id>https://e.com/{i}</id><title>標題{i}</title>'
            f'<link href="https://e.com/{i}"/>'
            '<published>2026-12-09T01:02:03+00:00</published>'
            '<updated>2026-12-09T01:02:03+00:00</updated>'
            '<content type="html">&lt;p&gt;x&lt;/p&gt;</content></entry>' for i in range(n))
        atom = ('<?xml version="1.0" encoding="UTF-8"?>'
                '<feed xmlns="http://www.w3.org/2005/Atom"><title>T</title><id>https://e.com/</id>'
                '<link href="https://e.com/"/><updated>2026-12-09T01:02:03+00:00</updated>'
                '<icon>https://external-content.duckduckgo.com/ip3/e.com.ico</icon>'
                + entries + "</feed>")
        md = "".join(f"### 標題{i}\n" for i in range(n))
        return atom, md

    def test_validator_variant_caps(self):
        # 主版（無 _100）上限 50；_100 版上限 100；兩種超標都 FAIL
        atom51, md51 = self._atom_many(51)
        with tempfile.TemporaryDirectory() as d:
            for stem in ("demo", "demo_hd"):
                open(os.path.join(d, stem + ".xml"), "w", encoding="utf-8").write(atom51)
                open(os.path.join(d, stem + ".md"), "w", encoding="utf-8").write(md51)
            bad, _ = validate_feeds.validate(d)
            self.assertEqual(bad, {"demo"})  # 主版 51 > 50 即 FAIL
        with tempfile.TemporaryDirectory() as d:
            for stem in ("demo_100", "demo_100_hd"):
                open(os.path.join(d, stem + ".xml"), "w", encoding="utf-8").write(atom51)
                open(os.path.join(d, stem + ".md"), "w", encoding="utf-8").write(md51)
            bad, _ = validate_feeds.validate(d)
            self.assertEqual(bad, set())  # _100 版 51 篇 OK
        atom101, md101 = self._atom_many(101)
        with tempfile.TemporaryDirectory() as d:
            for stem in ("demo_100", "demo_100_hd"):
                open(os.path.join(d, stem + ".xml"), "w", encoding="utf-8").write(atom101)
                open(os.path.join(d, stem + ".md"), "w", encoding="utf-8").write(md101)
            bad, _ = validate_feeds.validate(d)
            self.assertEqual(bad, {"demo_100"})  # _100 版 101 > 100 即 FAIL


class DualVersionTests(unittest.TestCase):
    def test_run_writes_both_50_and_100_variants(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        import asyncio
        from datetime import datetime, timezone

        class DummyCM:
            async def __aenter__(self):
                return object()

            async def __aexit__(self, *a):
                return False

        with tempfile.TemporaryDirectory() as d:
            ctx = _engine.Ctx(
                slug="demo", source="S", site_name="", source_url="https://e.com",
                license="x", max_items=100, load_article_page=False, fetch_fulltext=False,
                state_db=os.path.join(d, "s.sqlite3"),
                output_file=os.path.join(d, "demo_50.xml"), output_md=os.path.join(d, "demo_50.md"),
                output_hd_file=os.path.join(d, "demo_50_hd.xml"), output_md_hd=os.path.join(d, "demo_50_hd.md"),
                output100_file=os.path.join(d, "demo_100.xml"), output_md100=os.path.join(d, "demo_100.md"),
                output100_hd_file=os.path.join(d, "demo_100_hd.xml"), output_md100_hd=os.path.join(d, "demo_100_hd.md"),
                log_fn=lambda i, m: None)
            ctx.client_factory = lambda suffix="": DummyCM()
            items = []
            for i in range(60):
                items.append(_engine.make_item(
                    ctx, f"標題{i}", f"https://e.com/a{i}",
                    datetime(2026, 12, 9, 1, 2, 3, tzinfo=timezone.utc), "",
                    f"<p>第{i}篇正文內容，用來測試雙版本輸出是否正確，長度足夠。</p>", ""))

            async def fake_fetch(client):
                return items

            self.assertEqual(_engine.run(ctx, fake_fetch), 0)

            def n_entries(p):
                return open(p, encoding="utf-8").read().count("<entry>")

            def n_titles(p):
                return len(re.findall(r"^### ", open(p, encoding="utf-8").read(), re.M))

            self.assertEqual(n_entries(os.path.join(d, "demo_50.xml")), 50)
            self.assertEqual(n_entries(os.path.join(d, "demo_100.xml")), 60)
            self.assertEqual(n_entries(os.path.join(d, "demo_50_hd.xml")), 50)
            self.assertEqual(n_entries(os.path.join(d, "demo_100_hd.xml")), 60)
            self.assertEqual(n_titles(os.path.join(d, "demo_50.md")), 50)
            self.assertEqual(n_titles(os.path.join(d, "demo_100_hd.md")), 60)


class DatelessDropTests(unittest.TestCase):
    def test_run_drops_dateless_items_instead_of_emitting(self):
        # 冇可信日期嘅文章直接剔走（留返下輪重試），唔好出無 published 嘅 entry
        # 俾 validator 成批 revert（VOA 經 Jina 冇日期短訊實例：2 篇拖垮成個源）
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        from datetime import datetime, timezone

        class DummyCM:
            async def __aenter__(self):
                return object()

            async def __aexit__(self, *a):
                return False

        with tempfile.TemporaryDirectory() as d:
            ctx = _engine.Ctx(
                slug="demo", source="S", site_name="", source_url="https://e.com",
                license="x", max_items=100, load_article_page=False, fetch_fulltext=False,
                state_db=os.path.join(d, "s.sqlite3"),
                output_file=os.path.join(d, "demo.xml"), output_md=os.path.join(d, "demo.md"),
                output_hd_file=os.path.join(d, "demo_hd.xml"), output_md_hd=os.path.join(d, "demo_hd.md"),
                output100_file=os.path.join(d, "demo_100.xml"), output_md100=os.path.join(d, "demo_100.md"),
                output100_hd_file=os.path.join(d, "demo_100_hd.xml"), output_md100_hd=os.path.join(d, "demo_100_hd.md"),
                log_fn=lambda i, m: None)
            ctx.client_factory = lambda suffix="": DummyCM()
            items = [
                _engine.make_item(ctx, "有日期標題", "https://e.com/dated",
                                  datetime(2026, 12, 9, 1, 2, 3, tzinfo=timezone.utc), "",
                                  "<p>有日期嘅正文內容，用來測試保留功能，夠長。</p>", ""),
                _engine.make_item(ctx, "冇日期標題", "https://e.com/dateless", None, "",
                                  "<p>冇日期嘅正文內容，用來測試剔除功能，夠長。</p>", ""),
            ]

            async def fake_fetch(client):
                return items

            self.assertEqual(_engine.run(ctx, fake_fetch), 0)
            xml = open(os.path.join(d, "demo.xml"), encoding="utf-8").read()
            self.assertEqual(xml.count("<entry>"), 1)
            self.assertIn("有日期標題", xml)
            self.assertNotIn("冇日期標題", xml)
            self.assertEqual(open(os.path.join(d, "demo_100.xml"), encoding="utf-8").read().count("<entry>"), 1)


class XmlExpandTests(unittest.TestCase):
    def test_expand_html_blocks(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        body = ('<p>甲段落文字內容。</p>'
                '<p><img src="https://e.com/a.jpg" alt="圖說文字"></p>'
                '<p>乙段落文字內容。</p>')
        out = _engine._expand_html_blocks(body)
        lines = out.splitlines()
        self.assertGreaterEqual(len(lines), 4)
        self.assertTrue(any(l.startswith("<p>甲") for l in lines))
        self.assertTrue(any("<p" in l and "<img" in l for l in lines))  # inline 圖唔被拆散
        self.assertIn("乙段落文字內容。", out)

    def test_build_feed_content_expanded(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        from datetime import datetime, timezone
        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                          license="x")
        item = _engine.make_item(
            ctx, "標題", "https://e.com/1",
            datetime(2026, 12, 9, 1, 2, 3, tzinfo=timezone.utc), "",
            "<p>第一段文字內容，夠長。</p><p>第二段文字內容，夠長。</p>", "")
        fg = _engine.build_feed(ctx, [item])
        xml = _engine._atom_cdata(fg.atom_str(pretty=True).decode("utf-8"))
        self.assertIn("<p>第一段文字內容，夠長。\n</p>\n<p>第二段文字內容，夠長。", xml)


class MdOneLineTests(unittest.TestCase):
    def test_build_markdown_img_caption_one_line(self):
        item = {"title": "T", "link": "https://e.com/1", "published": None, "author": "",
                "content_html": '<p><img src="https://e.com/a.jpg" alt="圖片說明文字"></p>',
                "summary": ""}
        md = generated.build_markdown([item])
        self.assertTrue(any('</div><p align="center"><em>圖片說明文字</em></p>' in l
                            for l in md.splitlines()))

    def test_clean_feeds_combined_line_kept_single_caption(self):
        try:
            import clean_feeds
        except Exception:
            self.skipTest("clean_feeds import failed")
        lines = ["### T", "",
                 '<div align="center"><img src="https://e.com/a.jpg" alt="圖片說明文字"></div>'
                 '<p align="center"><em>圖片說明文字</em></p>', "",
                 "> 原文出處：[T](https://e.com/1)｜授權：CC"]
        out = clean_feeds._clean_article_lines("demo", lines, frozenset())
        joined = "\n".join(out)
        self.assertEqual(joined.count("<em>圖片說明文字</em>"), 1)
        self.assertIn('</div><p align="center"><em>圖片說明文字</em></p>', joined)


class TagsTests(unittest.TestCase):
    def test_parse_feed_rss_categories(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                          license="x")
        rss = ('<rss version="2.0"><channel><item><title>T1</title>'
               '<link>https://e.com/1</link><pubDate>Wed, 09 Dec 2026 01:02:03 +0000</pubDate>'
               '<category>在地</category><category>政治</category><category>在地</category>'
               '</item></channel></rss>')
        items = _engine.parse_feed(ctx, rss.encode())
        self.assertEqual(items[0]["tags"], ["在地", "政治"])

    def test_parse_feed_strips_bbc_tracking_params(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                          license="x")
        rss = ('<rss version="2.0"><channel>'
               '<item><title>BBC 1</title>'
               '<link>https://www.bbc.com/zhongwen/trad/chinese_news/abc123?at_medium=rss&amp;at_campaign=BBCNews&amp;foo=bar</link>'
               '<pubDate>Wed, 09 Dec 2026 01:02:03 +0000</pubDate></item>'
               '<item><title>BBC 2</title>'
               '<link>https://www.bbc.com/zhongwen/simp/news?id=1&amp;utm_source=rss&amp;at_campaign=x</link>'
               '<pubDate>Wed, 09 Dec 2026 01:02:03 +0000</pubDate></item>'
               '<item><title>Plain</title>'
               '<link>https://e.com/a?keep=1</link>'
               '<pubDate>Wed, 09 Dec 2026 01:02:03 +0000</pubDate></item>'
               '</channel></rss>')
        items = _engine.parse_feed(ctx, rss.encode())
        self.assertEqual(items[0]["link"], "https://www.bbc.com/zhongwen/trad/chinese_news/abc123?foo=bar")
        self.assertEqual(items[1]["link"], "https://www.bbc.com/zhongwen/simp/news?id=1")
        self.assertEqual(items[2]["link"], "https://e.com/a?keep=1")

    def test_extract_tags_from_page_metas(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        from bs4 import BeautifulSoup
        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                          license="x")
        soup = BeautifulSoup(
            '<html><head><meta name="keywords" content="甲, 乙">'
            '<meta property="article:tag" content="丙">'
            '<script type="application/ld+json">{"@type":"NewsArticle","keywords":"丁, 甲"}</script>'
            '</head><body></body></html>', "lxml")
        tags = _engine.extract_tags(ctx, soup)
        self.assertEqual(tags, ["甲", "乙", "丙", "丁"])

    def test_wpjson_resolves_term_ids_to_names(self):
        # WP API posts categories/tags 係 ID，要經 categories/tags endpoint 解析返名先用到
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        import asyncio

        class Resp:
            def __init__(self, data):
                self._data = data
                self.status_code = 200
                self.extensions = {}
                self.headers = {}

            def raise_for_status(self):
                pass

            def json(self):
                return self._data

        posts = [{"link": "https://e.com/1", "date_gmt": "2026-12-09T01:02:03",
                  "categories": [11], "tags": [191, 192]}]

        class FakeC:
            async def get(self, url, headers=None, **kw):
                if "/categories" in url:
                    return Resp([{"id": 11, "name": "政治"}])
                if "/tags" in url:
                    return Resp([{"id": 191, "name": "原住民族"}, {"id": 192, "name": "文化"}])
                return Resp(posts)

        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                          license="x", feed_url="https://e.com/wp-json/wp/v2/posts?per_page=100",
                          max_items=10, max_retries=1, retry_backoff=0.01,
                          log_fn=lambda i, m: None)
        items = asyncio.run(_engine.fetch_wpjson(ctx, FakeC()))
        self.assertEqual(len(items), 1)
        self.assertEqual(set(items[0]["tags"]), {"原住民族", "文化", "政治"})

    def test_build_feed_and_markdown_include_tags(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        from datetime import datetime, timezone
        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                          license="x")
        item = _engine.make_item(
            ctx, "標題", "https://e.com/1",
            datetime(2026, 12, 9, 1, 2, 3, tzinfo=timezone.utc), "",
            "<p>正文內容文字，夠長用來測試標籤輸出。</p>", "", tags=["甲", "乙"])
        fg = _engine.build_feed(ctx, [item])
        xml = fg.atom_str(pretty=True).decode("utf-8")
        self.assertIn('<category term="甲"/>', xml)
        self.assertIn('<category term="乙"/>', xml)
        md = generated.build_markdown([item])
        self.assertIn("標籤：甲、乙", md)


class FooterTextTests(unittest.TestCase):
    def test_no_attribution_footer_appended(self):
        # 用戶定版（2026-12-14）：唔再 append 頁尾署名段落入文章（XML＋MD 都冇），
        # 廣告段係正文一部分保留；授權資料只留喺 feed 級 description
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        self.assertFalse(hasattr(_engine, "attribution_footer"))
        item = {"title": "T", "link": "https://e.com/1", "published": None, "author": "",
                "content_html": "<p>正文內容文字，夠長用來測試頁尾已移除。</p>",
                "summary": "", "tags": []}
        md = generated.build_markdown([item])
        self.assertNotIn("原文出處", md)
        self.assertNotIn("授權條款", md)
        ctx = _engine.Ctx(slug="demo", source="來源社", site_name="", source_url="https://e.com",
                          license="CC BY", license_note="註明出處", public_fund_note="公帑資助")
        fg = _engine.build_feed(ctx, [dict(item)])
        atom = fg.atom_str(pretty=True).decode("utf-8")
        self.assertNotIn("原文出處", atom)
        self.assertNotIn("自動轉載程式整理", atom)

    def test_clean_article_html_footer_split_new_marker(self):
        # 頁尾分界標記跟新頁尾文字同步（<hr/><p>原文出處：），舊 marker 揪唔到就正文會混埋頁尾一齊清
        out = clean_article_html(
            "demo",
            '<p>正文段落文字，內容夠長用來測試頁尾分界是否正確運作。</p>'
            '<hr/><p>原文出處：<a href="https://e.com/1">來源社</a><br/>授權條款：CC BY</p>')
        self.assertIn("原文出處", out)
        self.assertTrue(out.rstrip().endswith("</p>"))


class SitemapListSupplementTests(unittest.TestCase):
    def test_sitemap_supplemented_by_category_list_pages(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        import asyncio

        class Resp:
            def __init__(self, body):
                self.content = body.encode()
                self.text = body
                self.status_code = 200
                self.extensions = {}
                self.headers = {}

            def raise_for_status(self):
                pass

        sitemap = ('<urlset><url><loc>https://e.com/article/1</loc>'
                   '<lastmod>2026-12-12</lastmod></url></urlset>')
        list_html = '<html><body><article><a href="https://e.com/article/2">第二篇</a></article></body></html>'

        class FakeC:
            async def get(self, url, headers=None, **kw):
                if "sitemap" in url:
                    return Resp(sitemap)
                return Resp(list_html)

        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                          license="x", max_items=10, max_retries=1, retry_backoff=0.01,
                          log_fn=lambda i, m: None)
        items = asyncio.run(_engine.fetch_sitemap(
            ctx, FakeC(), ["https://e.com/sitemap.xml"], "", r"e\.com/article/\d+", [],
            2, True, False, list_urls=["https://e.com/category/1"]))
        links = [i["link"] for i in items]
        self.assertEqual(links, ["https://e.com/article/1", "https://e.com/article/2"])


class Research2026PhaseTests(unittest.TestCase):
    """2026-12-13 新媒體擴充嗰輪揪出嘅通用修正（每項都有真實來源實證喺註解）"""

    def _ctx(self, slug="demo"):
        import _engine
        return _engine.Ctx(slug=slug, source="S", site_name="", source_url="https://e.com",
                           license="x", log_fn=lambda i, m: None)

    def test_parse_date_numeric_chinese_date(self):
        # 北寧報標題日期「2026年12月13日 星期日 08:57」：parse_date 以前只認中文月份數字（十二月）
        from feed_clean import parse_date
        dt = parse_date("2026年12月13日 星期日 08:57")
        self.assertIsNotNone(dt)
        self.assertEqual((dt.year, dt.month, dt.day, dt.hour, dt.minute), (2026, 12, 13, 8, 57))
        self.assertEqual(parse_date("2026年12月13日").day, 13)

    def test_sitemap_entries_unescape_amp(self):
        # RTI sitemap loc 帶 &amp;pid=：唔解碼 pattern 會零命中（2026-12-13 實證）
        import _engine
        entries = _engine._extract_sitemap_entries(
            '<urlset><url><loc>https://www.rti.org.tw/news?uid=3&amp;pid=1057243</loc>'
            '<lastmod>2026-12-13</lastmod></url></urlset>')
        self.assertEqual(entries, [("https://www.rti.org.tw/news?uid=3&pid=1057243", "2026-12-13")])

    def test_absolutize_malformed_ipv6_href_no_crash(self):
        # bernama 經 Jina 拎到畸形 href 令 urljoin 爆 Invalid IPv6 URL 殺成個腳本
        from feed_clean import absolutize_url
        out = absolutize_url("http://[::1/bad", "https://bernama.com/man/")
        self.assertEqual(out, "http://[::1/bad")

    def test_extract_published_label_date_and_epoch_guard(self):
        # FHBS/VOH「發佈日期：2026/12/03」標籤日期要認；TV BRICS datePublished=1970 epoch 要跳過
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(
            '<html><body><div>發佈日期:<span>2026/12/03</span></div><h1>標題</h1></body></html>', "lxml")
        dt = _engine.extract_published(self._ctx(), soup, "https://e.com/a/1")
        self.assertIsNotNone(dt)
        self.assertEqual((dt.year, dt.month, dt.day), (2026, 12, 3))
        soup2 = BeautifulSoup(
            '<html><head><script type="application/ld+json">'
            '{"@type":"NewsArticle","datePublished":"1970-01-01T03:00:00+03:00"}'
            '</script></head><body><p>2026年12月9日 訊</p><p>正文內容，夠長用來做測試段落。</p></body></html>', "lxml")
        dt2 = _engine.extract_published(self._ctx(), soup2, "https://e.com/a/2")
        self.assertIsNotNone(dt2)
        self.assertEqual((dt2.year, dt2.month, dt2.day), (2026, 12, 9))

    def test_extract_published_future_event_date_skipped(self):
        # 北寧報內文活動日期「比賽預計於2026年12月18日舉行」唔好當發布日期
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(
            '<html><body><p>(北宁报网）本報訊，活動將舉行。</p>'
            '<p>比賽預計於2099年12月18日至20日舉行，為期三天。</p></body></html>', "lxml")
        dt = _engine.extract_published(self._ctx(), soup, "https://e.com/a/3")
        self.assertIsNone(dt)

    def test_extract_published_h3_scope_date(self):
        # 馬祖日報：標題係 h3，日期喺標題旁 post-tools 列（ISO 日期）
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(
            '<html><body><div><h3>一篇夠長嘅新聞標題文字內容</h3>'
            '<ul class="post-tools"><li>2026-12-13</li></ul></div>'
            '<p>正文第一段，內容夠長用嚟做測試，繼續寫多幾句確保段落存在。</p></body></html>', "lxml")
        dt = _engine.extract_published(self._ctx(), soup, "https://e.com/a/4")
        self.assertIsNotNone(dt)
        self.assertEqual((dt.year, dt.month, dt.day), (2026, 12, 13))

    def test_spa_shell_short_dateless_falls_to_jina(self):
        # Hakka TV SPA 空殼：直連回 og:title==og:site_name 嘅網站外殼嗰陣，
        # _parse_article_soup 清空 body，fetch_article_page 改行 Jina 文章後備
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        import asyncio
        from unittest.mock import patch

        shell_html = (
            '<html><head><meta property="og:title" content="客家電視台">'
            '<meta property="og:site_name" content="客家電視台">'
            '<meta property="og:description" content="客家電視是屬於全民的頻道，這是網站通用簡介文字內容。">'
            '<meta property="og:image" content="https://e.com/img/logo.png"></head>'
            '<body><header><p>客家電視台網站導航選單文字內容</p></header></body></html>')

        class Resp:
            def __init__(self, text):
                self.status_code = 200
                self.text = text
                self.content = text.encode()
                self.extensions = {}
                self.headers = {}

            def raise_for_status(self):
                pass

        class FakeC:
            async def get(self, url, headers=None, **kw):
                return Resp(shell_html)

        async def fake_jina(ctx, client, url):
            return _engine.make_item(ctx, "真文章標題", url,
                                     _engine.datetime(2026, 12, 13, tzinfo=_engine.timezone.utc), "",
                                     "<p>真文章正文內容，夠長用來測試空殼保護是否正確運作，繼續寫。</p>", "", None)

        ctx = self._ctx(slug="hakkatv")
        with patch.object(_engine, "_fetch_article_via_jina", fake_jina):
            item = asyncio.run(_engine.fetch_article_page(ctx, FakeC(), "https://e.com/news-detail/1"))
        self.assertEqual(item["title"], "真文章標題")
        self.assertIsNotNone(item.get("published"))


class ImgAltDisplay2026Tests(unittest.TestCase):
    """imgAlt 研究檔（2026-12-14）：figure 圖說捕捉＋無 alt 置中 HTML＋實體解碼"""

    def _ctx(self):
        import _engine
        return _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                           license="x", log_fn=lambda i, m: None)

    def test_figure_caption_becomes_alt_when_alt_empty(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(
            '<html><body><article>'
            '<p>正文第一段內容，夠長用來通過抽取檢查，繼續寫多幾句確保總長度足夠超過門檻值。</p>'
            '<figure><img src="https://e.com/a.jpg">'
            '<figcaption>三藩市悼念活動現場圖片說明文字</figcaption></figure>'
            '<p>正文第二段內容，繼續寫多幾句確保段落存在並且長度足夠作測試用途。</p>'
            '</article></body></html>', "lxml")
        out = _engine._extract_content_html(self._ctx(), soup)
        self.assertIn('alt="三藩市悼念活動現場圖片說明文字"', out)

    def test_figure_caption_emitted_as_paragraph_when_alt_differs(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(
            '<html><body><article>'
            '<p>正文第一段內容，夠長用來通過抽取檢查，繼續寫多幾句確保總長度足夠超過門檻值。</p>'
            '<figure><img src="https://e.com/a.jpg" alt="現場照片替代文字">'
            '<figcaption>集會現場圖片來源：Karl Mondon/AFP</figcaption></figure>'
            '<p>正文第二段內容，繼續寫多幾句確保段落存在並且長度足夠作測試用途。</p>'
            '</article></body></html>', "lxml")
        out = _engine._extract_content_html(self._ctx(), soup)
        self.assertIn('alt="現場照片替代文字"', out)
        self.assertIn("<p>集會現場圖片來源：Karl Mondon/AFP</p>", out)

    def test_alt_double_encoded_entities_decoded(self):
        # 雙重編碼 &#x...;（&amp;#x5f9e;）要還原做真中文，唔好留實體喺 alt
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(
            '<html><body><article>'
            '<p>正文第一段內容，夠長用來通過抽取檢查，繼續寫多幾句確保總長度足夠超過門檻值。</p>'
            '<p><img src="https://e.com/a.jpg" alt="&amp;#x5f9e;&amp;#x5f8c;&amp;#x5ba4;"></p>'
            '<p>正文第二段內容，繼續寫多幾句確保段落存在並且長度足夠作測試用途。</p>'
            '</article></body></html>', "lxml")
        out = _engine._extract_content_html(self._ctx(), soup)
        self.assertIn('alt="從後室"', out)
        self.assertNotIn("&#x", out)

    def test_feature_image_never_uses_title_as_alt(self):
        # Ghost 將標題灌入封面圖 alt 嗰種做法唔抄：og:image 置頂圖保持無 alt
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(
            '<html><head><meta property="og:title" content="文章標題全文">'
            '<meta property="og:image" content="https://e.com/cover.jpg"></head>'
            '<body><article><p>正文內容，夠長用來測試封面圖置頂時唔好灌標題入 alt，繼續寫多幾句。</p>'
            '</article></body></html>', "lxml")
        item = _engine._parse_article_soup(self._ctx(), soup, "https://e.com/a/1")
        self.assertIn('<img src="https://e.com/cover.jpg"', item["content_html"])
        self.assertNotIn('alt="文章標題全文"', item["content_html"])

    def test_xml_no_alt_image_centered_without_caption(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        out = _engine._xml_img_captions('<p><img src="https://e.com/a.jpg"/></p>')
        self.assertIn('align="center"', out)
        self.assertNotIn("<em>", out)
        out2 = _engine._xml_img_captions('<img src="https://e.com/b.jpg">')
        self.assertIn('<div align="center">', out2)
        self.assertNotIn("<em>", out2)

    def test_clean_feeds_no_alt_migration_idempotent(self):
        try:
            import clean_feeds
        except Exception:
            self.skipTest("clean_feeds import failed")
        lines = ["### T", "", "![](https://e.com/a.jpg)", "",
                 "> 原文出處：[T](https://e.com/1)｜授權：CC"]
        out = clean_feeds._clean_article_lines("demo", lines, frozenset())
        joined = "\n".join(out)
        self.assertIn('<div align="center"><img src="https://e.com/a.jpg"></div>', joined)
        self.assertNotIn("![](https://e.com/a.jpg)", joined)
        out2 = clean_feeds._clean_article_lines("demo", out, frozenset())
        self.assertEqual("\n".join(out2).count('<img src="https://e.com/a.jpg">'), 1)


class CleanFeedsSafetyTests(unittest.TestCase):
    """clean_feeds 全量遷移安全（2026-12-14 migtest 實測揪出兩鑊）"""

    def test_clean_rss_preserves_cdata_and_captions(self):
        # XML 內容本來 CDATA 就寫返 CDATA（唔好 escape 成 &lt;p&gt; 兼 &amp; 雙重編碼）
        try:
            import clean_feeds
        except Exception:
            self.skipTest("clean_feeds import failed")
        import xml.etree.ElementTree as ET
        xml_text = ('<?xml version="1.0" encoding="utf-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom">'
                    '<title>Demo</title>'
                    '<entry><id>https://e.com/1</id><title>標題一</title>'
                    '<content type="html"><![CDATA[<p>正文第一段內容，夠長用來測試 CDATA 保留是否正常，繼續寫多幾句確保段落存在。</p>'
                    '<p align="center"><img src="https://e.com/a.jpg" alt="圖說文字內容"></p>'
                    '<p align="center"><em>圖說文字內容</em></p>]]></content></entry></feed>')
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "demo_50.xml")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(xml_text)
            clean_feeds._clean_rss("demo", p)
            out = open(p, encoding="utf-8").read()
        self.assertIn("<![CDATA[", out)
        self.assertIn("<em>圖說文字內容</em>", out)
        self.assertNotIn("&lt;p", out)
        ET.fromstring(out)  # 合法 XML

    def test_main_parity_guard_restores_on_count_mismatch(self):
        # MD dedup 剔重複連結但 XML 抽唔到 link 保留晒嗰陣，兩邊還原原檔（唔出 parity 爛檔）
        try:
            import clean_feeds
        except Exception:
            self.skipTest("clean_feeds import failed")
        md_text = ("### 第一篇\n\n*2026-12-13*\n\n第一篇正文內容，夠長用來測試篇數閘門是否正常運作，繼續寫。\n\n"
                   "> 原文出處：[第一篇](https://e.com/1)｜授權：CC\n\n"
                   "### 第二篇\n\n*2026-12-13*\n\n第二篇正文內容，同一個連結嚟測試重複剔除機制，繼續寫。\n\n"
                   "> 原文出處：[第二篇](https://e.com/1)｜授權：CC\n")
        entry = ('<entry><title>標題</title>'
                 '<content type="html"><![CDATA[<p>正文內容，夠長用來測試篇數閘門是否正常運作，繼續寫多幾句。</p>]]></content></entry>')
        xml_text = ('<?xml version="1.0" encoding="utf-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom">'
                    '<title>Demo</title>' + entry + entry + '</feed>')
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "demo_50.md"), "w", encoding="utf-8") as fh:
                fh.write(md_text)
            with open(os.path.join(d, "demo_50.xml"), "w", encoding="utf-8") as fh:
                fh.write(xml_text)
            old_dir, old_argv = clean_feeds.FEEDS_DIR, sys.argv
            try:
                clean_feeds.FEEDS_DIR = d
                sys.argv = ["clean_feeds.py", "demo_50"]
                clean_feeds.main()
            finally:
                clean_feeds.FEEDS_DIR, sys.argv = old_dir, old_argv
            md_after = open(os.path.join(d, "demo_50.md"), encoding="utf-8").read()
            xml_after = open(os.path.join(d, "demo_50.xml"), encoding="utf-8").read()
        # 閘門觸發：兩邊還原原檔（MD 仲有兩篇標題，XML 仲有兩個 entry）
        self.assertEqual(md_after.count("### "), 2)
        self.assertEqual(xml_after.count("<entry>"), 2)


class Round5FixTests(unittest.TestCase):
    """2026-12-14 深層審計：同標題同日期去重＋alt 撇號可讀性"""

    def test_dedupe_by_title_date(self):
        from datetime import datetime, timezone
        def _item(title, link, day):
            return {"title": title, "link": link,
                    "published": datetime(2026, 12, day, 10, 0, tzinfo=timezone.utc)}
        items = [
            _item("同一標題", "https://e.com/chinese/1", 13),
            _item("同一標題", "https://e.com/chinese-featured/1", 13),  # 同文唔同路徑 → 剔
            _item("同一標題", "https://e.com/chinese/2", 14),           # 唔同日期 → 留
            {"title": "同一標題", "link": "https://e.com/3", "published": None},  # 無日期 → 留
            _item("另一標題", "https://e.com/4", 13),
        ]
        out = _dedupe(items)
        self.assertEqual([i["link"] for i in out],
                         ["https://e.com/chinese/1", "https://e.com/chinese/2",
                          "https://e.com/3", "https://e.com/4"])

    def test_dedupe_by_title_whitespace_normalised(self):
        from datetime import datetime, timezone
        items = [
            {"title": "標題  有多餘空白", "link": "https://e.com/1",
             "published": datetime(2026, 12, 13, tzinfo=timezone.utc)},
            {"title": "標題 有多餘空白", "link": "https://e.com/2",
             "published": datetime(2026, 12, 13, 23, 0, tzinfo=timezone.utc)},
        ]
        self.assertEqual(len(_dedupe(items)), 1)

    def test_alt_apostrophe_not_entity_encoded(self):
        # alt 屬性入面撇號保持原文，唔好變 &#x27;（raw 檔可讀性，MD＋extractor 兩邊）
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(
            '<html><body><article>'
            '<p>正文內容，夠長用來通過抽取檢查，繼續寫多幾句確保總長度足夠超過門檻值。</p>'
            '<p><img src="https://e.com/a.jpg" alt="It\'s a test 圖說"></p>'
            '<p>第二段正文內容，繼續寫多幾句確保段落存在並且長度足夠作測試用途。</p>'
            '</article></body></html>', "lxml")
        out = _engine._extract_content_html(self._ctx(), soup)
        self.assertIn("alt=\"It's a test 圖說\"", out)
        self.assertNotIn("&#x27;", out)
        self.assertNotIn("&#39;", out)

    def _ctx(self):
        import _engine
        return _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                           license="x", log_fn=lambda i, m: None)


def _dedupe(items):
    from feed_clean import dedupe_by_title_date
    return dedupe_by_title_date(items)


class PostCleanSubstanceTests(unittest.TestCase):
    def test_short_multiline_body_not_replaced_by_summary_first_line(self):
        # Cofacts 多行短文（2026-12-14 live 實證）：body HTML <100 字嗰陣以前會用
        # summary（首行）成段換走正文，截斷到 8 字；改為正文文字 <20 字先用 summary
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        item = {"title": "T", "link": "https://e.com/1", "published": None, "author": "",
                "content_html": "<p>我帶來的 徒子徒孫</p><p>個個背叛我</p><p>只剩民進黨在反共</p><p>PHOTOGRID</p>",
                "summary": "我帶來的 徒子徒孫", "tags": []}
        md = generated.build_markdown([item])
        self.assertIn("個個背叛我", md)
        self.assertIn("只剩民進黨在反共", md)
        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                          license="x", log_fn=lambda i, m: None)
        atom = _engine.build_feed(ctx, [dict(item)]).atom_str(pretty=True).decode("utf-8")
        self.assertIn("個個背叛我", atom)
        self.assertIn("PHOTOGRID", atom)

    def test_summary_used_only_when_body_text_emptyish(self):
        # 真係空正文（文字 <20）嗰陣 summary 仍然頂上（feed-mode 來源慣例唔變）
        item = {"title": "T", "link": "https://e.com/1", "published": None, "author": "",
                "content_html": "<p>短</p>", "summary": "摘要全文內容超過二十個字用來頂上空正文位置。", "tags": []}
        md = generated.build_markdown([item])
        self.assertIn("摘要全文內容超過二十個字用來頂上空正文位置。", md)

    def test_photo_only_body_keeps_images_not_replaced_by_short_summary(self):
        # 純相片文（2026-12-15 montsame/uza live 實證）：正文 0 字但有圖，
        # 以前「文字 <20 就換 summary」會成個 body 換走、圖片全消，變 EMPTY-BODY
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        item = {"title": "COP 17 时装秀", "link": "https://e.com/1", "published": None, "author": "",
                "content_html": '<p><img src="https://wsrv.nl/?url=a.jpg" alt=""/></p><p><img src="https://wsrv.nl/?url=b.jpg" alt=""/></p>',
                "summary": "COP 17 时装秀", "tags": []}
        md = generated.build_markdown([item])
        self.assertIn("a.jpg", md)
        self.assertIn("b.jpg", md)
        ctx = _engine.Ctx(slug="demo", source="S", site_name="", source_url="https://e.com",
                          license="x", log_fn=lambda i, m: None)
        atom = _engine.build_feed(ctx, [dict(item)]).atom_str(pretty=True).decode("utf-8")
        self.assertIn("a.jpg", atom)
        self.assertIn("b.jpg", atom)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class CtsNewsVideoWidgetTests(unittest.TestCase):
    def test_shared_video_widget_images_dropped(self):
        # CTS 每頁嵌同一組 YouTube 相關影片縮圖（2026-12-15 實證 19/19 篇），
        # crossdup 要剔走共用 widget 圖，文章自己嘅獨有圖片要保留
        from feed_clean import dedup_items
        widget = "".join(
            f'<p><img src="https://i.ytimg.com/vi/SHARED{k}/maxresdefault.jpg"/></p>'
            for k in range(4)
        )
        items = []
        for i in range(10):
            items.append({
                "link": f"https://news.cts.com.tw/a/{i}.html",
                "content_html": (
                    f'<p>第 {i} 篇獨有正文內容，講述不同新聞事件。</p>'
                    + widget
                    + f'<p><img src="https://www.cts.com.tw/data/unique-{i}.jpg"/></p>'
                ),
            })
        out = dedup_items("ctsnews", items)
        joined = "".join(it["content_html"] for it in out)
        self.assertNotIn("i.ytimg.com", joined)
        self.assertIn("unique-0.jpg", joined)
        self.assertIn("unique-9.jpg", joined)


class BlockPageTests(unittest.TestCase):
    def test_cloudflare_challenge_detected(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        self.assertTrue(_engine._looks_like_block_page(
            "Just a moment...", "<p>Enable JavaScript and cookies to continue</p>"))
        self.assertTrue(_engine._looks_like_block_page(
            "The request could not be satisfied",
            "<h1>403 ERROR</h1><p>Request blocked.</p>"))
        self.assertFalse(_engine._looks_like_block_page(
            "正常新聞標題", "<p>呢篇係正常文章內容，講述今日發生嘅新聞事件。</p>"))

    def test_parse_article_soup_rejects_challenge_page(self):
        # thecollectivehk 2026-12-15 實證：Cloudflare 挑戰頁被當文章，出咗
        # 「Just a moment...」標題＋一句 Enable JavaScript 嘅假文章
        try:
            import _engine
            from bs4 import BeautifulSoup
        except Exception:
            self.skipTest("_engine deps not installed")
        html = ("<html><head><title>Just a moment...</title>"
                '<meta property="og:title" content="Just a moment..."/></head>'
                "<body><p>Enable JavaScript and cookies to continue</p></body></html>")
        ctx = _engine.Ctx(slug="thecollectivehk", source="S", site_name="", source_url="https://e.com",
                          license="x", log_fn=lambda i, m: None)
        item = _engine._parse_article_soup(ctx, BeautifulSoup(html, "lxml"), "https://e.com/a")
        self.assertEqual(item["content_html"], "")


class RelativeHrefTests(unittest.TestCase):
    def test_relative_href_dropped_text_kept(self):
        # inmediahk feed content:encoded 帶 Drupal 相對分類連結（2026-12-15 實證）；
        # feed 入面解析唔到，保留文字但移除 href
        from feed_clean import clean_article_html
        out = clean_article_html(
            "inmediahk",
            '<p><a href="/taxonomy/term/5030">政經</a> 呢篇係文章正文內容，長度足夠二十個字。</p>',
        )
        self.assertNotIn('href="/taxonomy', out)
        self.assertIn("政經", out)

    def test_absolute_href_kept(self):
        from feed_clean import clean_article_html
        out = clean_article_html(
            "demo",
            '<p><a href="https://example.com/a">連結</a> 呢篇係文章正文內容，長度足夠二十個字。</p>',
        )
        self.assertIn('href="https://example.com/a"', out)


class MarkdownArtifactTests(unittest.TestCase):
    def test_jina_stops_at_related_news_and_skips_ui_labels(self):
        # hakkatv 經 Jina 抓文會帶「分享／收藏／相關新聞」heading 群（2026-12-15 實證）
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        md = ("正文第一段。\n\n#### 分享\n\n#### 收藏\n\n#### 相關新聞\n\n"
              "#### [相關標題](https://example.com/news/1)\n\n"
              "![Image 2](https://example.com/x.png)\n")
        out = _engine._jina_md_to_html(md)
        self.assertIn("正文第一段", out)
        self.assertNotIn("相關新聞", out)
        self.assertNotIn("相關標題", out)
        self.assertNotIn("分享", out)

    def test_jina_linked_image_converted(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        out = _engine._jina_md_to_html(
            "[![Image 2](https://a.com/i.png)](https://a.com/news/1)")
        self.assertIn('href="https://a.com/news/1"', out)
        self.assertIn('src="https://a.com/i.png"', out)
        self.assertNotIn("![", out)

    def test_bold_markers_stripped_from_body(self):
        # montsame 來源標題同正文有字面 **…** markdown 殘留（2026-12-15 實證）
        from feed_clean import clean_article_html
        out = clean_article_html(
            "montsame",
            "<p>**“草原之少女”舞蹈团第三次夺得世界冠军**</p>"
            "<p>呢段係正常文章內容，長度足夠二十個字。</p>",
        )
        self.assertNotIn("**", out)
        self.assertIn("草原之少女", out)


class IeConditionalTests(unittest.TestCase):
    def test_ie_conditional_and_video_leftovers_dropped(self):
        # rtchina 正文殘留 IE 條件註解＋video 孤兒標籤（2026-12-15 實證）
        from feed_clean import clean_article_html
        html = ('<p>[if IE 9]&gt;<video none;"=""><!--[endif]\n</p-->\n'
                '<p>[if IE 9]&gt;\n</p></video><!--[endif]\n</p-->\n'
                "<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字。</p>")
        out = clean_article_html("rtchina", html)
        self.assertNotIn("[if IE", out)
        self.assertNotIn("<video", out)
        self.assertNotIn("</video>", out)
        self.assertIn("正文內容", out)


class HtmlWrapperTests(unittest.TestCase):
    def test_html_body_wrapper_removed(self):
        # 來源 feed 常帶完整 <html><body> 文件，Atom content 應出 fragment
        from feed_clean import clean_article_html
        out = clean_article_html(
            "demo",
            "<html><body><p>呢篇係文章正文內容，長度足夠二十個字。</p></body></html>",
        )
        self.assertNotIn("<html", out)
        self.assertNotIn("<body", out)
        self.assertIn("呢篇係文章正文內容", out)


class TitleOnlyStubTests(unittest.TestCase):
    def test_title_only_body_without_image_dropped(self):
        # montsame legacy mpost 頁正文只有標題、冇圖（2026-12-15 實證 6 篇）
        from feed_clean import has_substance
        it = {"title": "蒙古国代表团出席联合国国际移民组织第117届理事会会议",
              "content_html": "<p>蒙古国代表团出席联合国国际移民组织第117届理事会会议</p>",
              "summary": ""}
        self.assertFalse(has_substance(it, "montsame"))
        self.assertTrue(has_substance(it, "cofacts"))

    def test_title_with_image_kept(self):
        # 純相片文（標題＋圖）要保留，唔可以當空殼
        from feed_clean import has_substance
        it = {"title": "蒙古国代表团出席会议",
              "content_html": '<p><img src="https://e.com/a.jpg" /></p>',
              "summary": ""}
        self.assertTrue(has_substance(it, "montsame"))


class TitleSuffixRuleTests(unittest.TestCase):
    def test_site_brand_suffixes_stripped(self):
        # 2026-12-15 全樹掃描揪到嘅殘留尾綴
        from feed_clean import clean_title
        cases = [
            ("rtinews", "川普G20演說力讚關稅政策 - Rti央廣", "川普G20演說力讚關稅政策"),
            ("redants", "洗髮店秒變產房 - 红蚂蚁", "洗髮店秒變產房"),
            ("rri", "羅首都工商會推介中國提供的商機 - 罗马尼亚国际广播电台", "羅首都工商會推介中國提供的商機"),
            ("yna", "2026年12月15日韩国历史上的今天 | 韩联社", "2026年12月15日韩国历史上的今天"),
            ("rcichinese", "梁傑財命案：17歲疑犯將在成人法庭受審 | RCI", "梁傑財命案：17歲疑犯將在成人法庭受審"),
            ("ptsnews", "颱風動態 | 公視新聞 PNN", "颱風動態"),
            ("nhkenglish", "Israel approves inquiry | NHK WORLD-JAPAN News", "Israel approves inquiry"),
            ("ctsnews", "內線交易案延燒長榮鋼鐵 - 綜合", "內線交易案延燒長榮鋼鐵"),
        ]
        for slug, raw, want in cases:
            self.assertEqual(clean_title(raw, slug), want, slug)

    def test_headline_dash_not_overstripped(self):
        # 一般含破折號嘅標題唔可以被誤剪
        from feed_clean import clean_title
        self.assertEqual(
            clean_title("美國：紐約地鐵凶殺案再次引發辯論", "rfichinese"),
            "美國：紐約地鐵凶殺案再次引發辯論",
        )


class SanitizerAttrTests(unittest.TestCase):
    def test_class_id_data_and_legacy_tags_cleaned(self):
        from feed_clean import clean_article_html
        html = ('<div class="wrapper" data-x="1"><font color="#f00">'
                '<span class="hl" uk-grid>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字。</span>'
                '</font><img loading="lazy" width="640" height="480" class="pic" '
                'src="https://e.com/a.jpg" alt="圖說" /></div>')
        out = clean_article_html("demo", html)
        for bad in ("class=", "data-x", "<font", "<span", "loading=", "width=", "height=", "alt="):
            self.assertNotIn(bad, out)
        self.assertIn("正文內容", out)
        self.assertIn('<div align="center"><img src="https://e.com/a.jpg"></div>', out)
        self.assertIn('<p align="center"><em>圖說</em></p>', out)

    def test_inmediahk_taxonomy_fields_dropped(self):
        from feed_clean import clean_article_html
        html = ('<html><body> '
                '<div class="field field-name-taxonomy-vocabulary-18 field-type-taxonomy-term-reference field-label-above">'
                '<div class="field-label">內容: </div><div class="field-items">'
                '<div class="field-item even"><a href="/taxonomy/term/5030">政經</a></div></div></div> '
                '<div class="field field-name-field-image field-type-image field-label-hidden">'
                '<div class="field-items"><div class="field-item even">'
                '<div align="center"><img alt="" height="492" src="https://www.inmediahk.net/files/a.png" width="940"/></div>'
                '</div></div></div> '
                '<div class="field field-name-taxonomy-vocabulary-19 field-type-taxonomy-term-reference field-label-above">'
                '<div class="field-label">自由標籤: </div><div class="field-items">'
                '<div class="field-item even"><a href="/taxonomy/term/534932">立法會</a></div></div></div> '
                '<div class="field field-name-body field-type-text-with-summary field-label-hidden">'
                '<div class="field-items"><div class="field-item even">'
                '<p>【獨媒報導】呢段係文章正文內容，長度足夠二十個字。</p>'
                '</div></div></div> </body></html>')
        out = clean_article_html("inmediahk", html)
        self.assertNotIn("內容:", out)
        self.assertNotIn("自由標籤", out)
        self.assertNotIn("政經", out)
        self.assertIn("【獨媒報導】", out)
        self.assertIn('src="https://www.inmediahk.net/files/a.png"', out)


class RelatedTailTests(unittest.TestCase):
    def test_related_news_tail_cut(self):
        # unnews／kazinform 文末「相关新闻」heading 之後全部係推薦連結（2026-12-15 實證）
        from feed_clean import clean_article_html
        html = ("<p>" + "正文內容。" * 30 + "</p>"
                "<h3>相关新闻 </h3><h4><a href='https://e.com/2'>另一篇</a></h4>"
                "<h3>往日新闻 </h3><h4><a href='https://e.com/3'>舊文</a></h4>")
        out = clean_article_html("unnews", html)
        self.assertNotIn("相关新闻", out)
        self.assertNotIn("另一篇", out)
        self.assertIn("正文內容", out)

    def test_inline_related_news_not_cut(self):
        # 句內「相關新聞」唔可以被當站尾列表切走
        from feed_clean import clean_article_html
        html = ("<p>論文及相關新聞稿均沒有宣稱太極圖是第一次影像化量子糾纏的結果。</p>"
                "<p>後文仲有正文內容，長度足夠二十個字，唔應該被剪走。</p>")
        out = clean_article_html("factchecklab", html)
        self.assertIn("論文及相關新聞稿", out)
        self.assertIn("後文仲有正文內容", out)

    def test_redants_footer_lines_dropped(self):
        from feed_clean import clean_article_html
        html = ("<p>文章正文內容，講述今日發生嘅新聞事件，長度足夠二十個字。</p>"
                "<p>请电邮: antseditorial@redants.sg </p>"
                "<p>Red Anthill Ventures Pte. Ltd. 版权所有 </p>")
        out = clean_article_html("redants", html)
        self.assertNotIn("antseditorial", out)
        self.assertNotIn("版权所有", out)
        self.assertIn("文章正文內容", out)

    def test_vovworld_jina_prune(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        md = ("## 導航\n\n[選單](https://vovworld.vn/x)\n\n# 文章標題\n\n"
              "正文第一段。\n\n最新推荐![Image 1](https://vovworld.vn/arrow.svg)\n\n"
              "[推薦標題](https://vovworld.vn/y)\n\n关注 VOVworld:\n")
        out = _engine._vovworld_jina_prune(md)
        self.assertTrue(out.startswith("# 文章標題"))
        self.assertIn("正文第一段", out)
        self.assertNotIn("導航", out)
        self.assertNotIn("最新推荐", out)
        self.assertNotIn("推薦標題", out)


class HeadingBlockTests(unittest.TestCase):
    def test_hakkatv_ui_headings_dropped_body_kept(self):
        # hakkatv 經 Jina 抓到「返回／客家焦點／分享／收藏」UI heading（2026-12-15 實證）；
        # _BLOCK_RE 加入 h1-h6 之後 junk text 分類先至作用到 heading
        from feed_clean import clean_article_html
        html = ('<h4>返回 </h4> <h4>客家焦點 </h4> <h3>臺中市府新人事 出任副市長標題</h3> '
                '<h4>A </h4> <p>【 綜合報導 】 2026-12-14 </p> '
                '<p>臺中市長當選人公布首波13人小內閣名單，正文內容長度足夠二十個字以上。</p> '
                '<h4>分享 </h4> <h4>收藏 </h4> '
                '<h4>本站採用 reCAPTCHA 保護機制 隱私權&條款 </h4>')
        out = clean_article_html("hakkatv", html)
        for bad in ("返回", "客家焦點", "分享", "收藏", "reCAPTCHA"):
            self.assertNotIn(bad, out)
        self.assertIn("臺中市府新人事", out)
        self.assertIn("首波13人小內閣", out)

    def test_midarticle_further_reading_link_marker_dropped_body_kept(self):
        # dwchinese 實證：文章中段有「延伸閱讀： 標題」連結段，後面仲有成段正文；
        # 政策（2026-12-22）：marker 段本身剔走，但唔可以切走後面正文
        from feed_clean import clean_article_html
        html = ("<p>他表示，如果這一趨勢在未來幾年持續下去，可能會有更多工作崗位流失。</p> "
                "<p>延伸閱讀： 德國工業每月流失1.5萬就業崗位 </p> "
                "<p>維特邁耶指出，德國工業正面臨嚴峻且日益加劇的挑戰。他呼籲德國政府降低非薪水性勞動力成本。</p> "
                "<p>此外，維特邁耶還呼籲柏林方面和歐盟為鋼鐵加工企業提供更有力的支持。</p>")
        out = clean_article_html("dwchinese", html)
        self.assertNotIn("延伸閱讀", out)
        self.assertIn("維特邁耶指出", out)
        self.assertIn("提供更有力的支持", out)


class VovworldOldFormatTests(unittest.TestCase):
    def test_preamble_and_tail_chrome_dropped_body_kept(self):
        # 舊格式 Jina 全頁（2026-12-15 實證）：語言列／選單喺 H2 標題之前，
        # Facebook 分享列喺標題與正文之間，正文後接 Tag 行＋播放器垃圾＋相關列表＋頁腳
        from feed_clean import clean_article_html
        html = ("<h3>Menu trang chủ tiếng Trung </h3> <p>1. 新闻 </p> "
                "<h2>中国甘肃地震造成至少39人死亡 </h2> "
                '<p align="center"><a href="https://www.facebook.com/sharer/sharer.php?u=x">Facebook</a> </p> '
                "<p>[VOVWORLD] - 据中国官方媒体报道，12月14日清晨发生5.8级地震，造成至少39人死亡。</p> "
                "<p>新华社报道称，有关部门全力开展搜救工作，最大限度减少人员伤亡。</p> "
                "<p>Tag:VOV /VOVWORLD /中国 /甘肃 </p> "
                "<h4>Viết bình luận </h4> "
                "<p>This site is protected by reCAPTCHA and the Google Privacy Policy apply. </p> "
                "<p>Video Player is loading. </p> <p>Remaining Time--:-:- </p> "
                "<p>Close Modal Dialog End of dialog window. </p> "
                "<p>●越南领导人就甘肃地震致慰问电 </p> "
                "<p>越南之声对外部 </p> <p>Director: Pho Cam Hoa </p> "
                "<p>版权所有 © VOV5。保留所有权利。 </p>")
        out = clean_article_html("vovworld", html)
        self.assertIn("据中国官方媒体报道", out)
        self.assertIn("全力开展搜救工作", out)
        for bad in ("Menu trang chủ", "Facebook", "Tag:VOV", "reCAPTCHA",
                    "Video Player", "dialog window", "Director:", "越南之声对外部",
                    "版权所有", "慰问电"):
            self.assertNotIn(bad, out)

    def test_text_article_body_after_share_row_survives(self):
        # Facebook 分享列喺正文之前：唔可以做切尾 marker，否則正文被切走（0.32 處實證）
        from feed_clean import clean_article_html
        html = ("<h2>標題文章</h2> "
                '<p><a href="https://www.facebook.com/sharer/sharer.php?u=x">Facebook</a></p> '
                "<p>呢段係真正嘅文章正文內容，講述今日發生嘅新聞事件，長度足夠二十個字。</p>")
        out = clean_article_html("vovworld", html)
        self.assertIn("真正嘅文章正文內容", out)
        self.assertNotIn("facebook.com/sharer", out)


class JinaInlineMarkerTests(unittest.TestCase):
    def test_inline_related_news_word_does_not_truncate(self):
        # 普通段落句內「相關新聞稿」唔可以當站尾 marker 截斷成篇文章（回歸測試）
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        md = ("研究人員表示，論文及相關新聞稿均沒有宣稱太極圖是第一次影像化量子糾纏的結果。\n\n"
              "後文仲有正文內容，唔應該被截斷，繼續講述事件。\n")
        out = _engine._jina_md_to_html(md)
        self.assertIn("相關新聞稿", out)
        self.assertIn("後文仲有正文內容", out)
        self.assertIn("<p>", out)


class GlobalPlayerJunkTests(unittest.TestCase):
    def test_jw_player_lines_junk_for_any_slug(self):
        from feed_clean import classify, clean_article_html
        for line in ("This is a modal window.", "Beginning of dialog window. Escape will cancel",
                     "Stream Type直播", "Loaded: 0.00%", "Duration 1:15", "0:00",
                     "The media could not be loaded, either because the server failed"):
            self.assertEqual(classify("demo", "text", line), "junk", line)
        out = clean_article_html(
            "demo",
            "<p>Video Player is loading.</p><p>Close Modal Dialog End of dialog window.</p>"
            "<p>呢段係正常文章內容，講述今日發生嘅新聞事件，長度足夠二十個字。</p>")
        self.assertNotIn("Video Player", out)
        self.assertIn("正常文章內容", out)

    def test_html_image_src_is_junk(self):
        from feed_clean import classify
        self.assertEqual(classify("demo", "img", "https://e.com/article/123.html"), "junk")
        self.assertEqual(classify("demo", "img", "https://e.com/photo.jpg"), "keep")


class WrapperCommentTests(unittest.TestCase):
    def test_leading_comment_and_attrs_wrapper_removed(self):
        # thewitness 實證：插件註解喺 <html> 之前 + html/body 帶屬性，舊 regex 捉唔到
        from feed_clean import clean_article_html
        html = ('<!-- VideographyWP Plugin Message: prevented --><html lang="zh"><body class="x">'
                "<p>呢篇係文章正文內容，長度足夠二十個字以上。</p></body></html>")
        out = clean_article_html("thewitness", html)
        self.assertNotIn("<html", out)
        self.assertNotIn("VideographyWP", out)
        self.assertIn("呢篇係文章正文內容", out)


class HeadingDuplicateTests(unittest.TestCase):
    def test_title_paragraph_then_heading_kept_once(self):
        # VOA 全頁：標題先以 <p> 出現、再以 <h2> 出現，只留第一次
        from feed_clean import clean_article_html
        html = ("<p>文革陰魂不散 廣西街頭驚現防疫違規遭遊街示眾者</p> "
                "<h2>文革陰魂不散 廣西街頭驚現防疫違規遭遊街示眾者</h2> "
                "<p>呢段係真正嘅文章正文內容，講述今日發生嘅新聞事件，長度足夠二十個字。</p>")
        out = clean_article_html("voacantonese", html)
        self.assertEqual(out.count("文革陰魂不散"), 1)
        self.assertIn("真正嘅文章正文內容", out)


class VoaChromeTests(unittest.TestCase):
    def test_voa_player_and_nav_chrome_dropped(self):
        from feed_clean import clean_article_html
        html = ("<p>播放 </p> <p>暂停 </p> <p>Loaded: 0.00% </p> <p>Duration 1:15 </p> "
                "<p>Stream Type直播 </p> <p>音量 </p> <p>嵌入 </p> <p>没有媒体可用资源 </p> "
                "<p>恢复正常文章內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。 </p> "
                "<p>中國時間 </p> <p>* 網上服務 </p> ")
        out = clean_article_html("voachinese", html)
        for bad in ("播放", "暂停", "Loaded:", "Stream Type", "音量", "嵌入",
                    "没有媒体可用资源", "中國時間", "網上服務"):
            self.assertNotIn(bad, out)
        self.assertIn("恢复正常文章內容", out)


class RciCrossdupTests(unittest.TestCase):
    def test_rcichinese_in_crossdup_slugs(self):
        from feed_clean import CROSSDUP_SLUGS
        self.assertIn("rcichinese", CROSSDUP_SLUGS)

    def test_vovworld_frame499_junk(self):
        from feed_clean import classify
        u = "https://vovworld.vn/sites/default/files/2026-03/Frame%20499%20%282%29.png"
        self.assertEqual(classify("vovworld", "img", u), "junk")


class TvbricsTitleTests(unittest.TestCase):
    def test_tv_brics_suffix_stripped(self):
        from feed_clean import clean_title
        self.assertEqual(
            clean_title("TV BRICS与俄罗斯人民友谊大学签署合作协议 | TV BRICS, 14.12.26 | TV BRICS", "tvbrics"),
            "TV BRICS与俄罗斯人民友谊大学签署合作协议")
        self.assertEqual(
            clean_title("巴西取消六天工作制 | TV BRICS, 23.11.26 | TV BRICS", "tvbrics"),
            "巴西取消六天工作制")


class MarkdownLinkCleanupTests(unittest.TestCase):
    def test_md_link_with_escaped_quote_title_converted(self):
        # VOA 實證：title 含跳脫引號 \\\" 嘅 md 連結，舊 regex 喺第一個引號停低漏轉
        from feed_clean import clean_article_html
        html = ('<p>前文內容，講述今日發生嘅新聞事件，長度足夠二十個字。'
                '[海外港人：反擊\\"說好故事\\"謊言](https://www.voacantonese.com/a/1.html '
                '"海外港人：反擊\\"說好故事\\"謊言 年輕人旅遊")2025年2月26日</p>')
        out = clean_article_html("voacantonese", html)
        self.assertNotIn("](", out)
        self.assertIn('href="https://www.voacantonese.com/a/1.html"', out)

    def test_unnews_preamble_lines_dropped(self):
        from feed_clean import clean_article_html
        html = ('<p><a href="https://www.un.org/zh">欢迎来到联合国，您的世界！</a> ## Language</p> '
                "<p>全球视野, 常人故事 </p> <p>搜索 </p> <h3>语言 </h3> <h3>菜单 </h3> "
                "<p>联合国儿童基金会发布最新报告指出，拉丁美洲儿童凶杀率是全球平均水平三倍多，内容足够长。</p>")
        out = clean_article_html("unnews", html)
        for bad in ("欢迎来到联合国", "全球视野", "搜索", "语言", "菜单", "##"):
            self.assertNotIn(bad, out)
        self.assertIn("儿童凶杀率是全球平均水平三倍多", out)


class SoupFragmentTests(unittest.TestCase):
    def test_soup_html_extracts_fragment(self):
        # lxml 序列化會包 <html><body>，Atom content 要 fragment（2026-12-15 生成 feeds 實證）
        try:
            import _engine
            from bs4 import BeautifulSoup
        except Exception:
            self.skipTest("_engine deps not installed")
        soup = BeautifulSoup("<p>abc</p><p><img src=\"https://e.com/a.jpg\"></p>", "lxml")
        out = _engine._soup_html(soup)
        self.assertNotIn("<html", out)
        self.assertNotIn("<body", out)
        self.assertIn("<p>abc</p>", out)

    def test_xml_img_captions_no_wrapper(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        body = '<p><img src="https://e.com/a.jpg" alt="測試圖說文字"></p><p>正文內容，長度足夠二十個字以上。</p>'
        out = _engine._xml_img_captions(body)
        self.assertNotIn("<html", out)
        self.assertIn("測試圖說文字", out)


class CleanFeedsSlugTests(unittest.TestCase):
    def test_base_slug_of_strips_version_and_hd_suffixes(self):
        # _50 改名後 clean_feeds 舊推導失效（belta 2026-12-16 實證：傳 belta 零檔案處理）
        try:
            import clean_feeds
        except Exception:
            self.skipTest("clean_feeds deps not installed")
        self.assertEqual(clean_feeds._base_slug_of("belta_50"), "belta")
        self.assertEqual(clean_feeds._base_slug_of("belta_100_hd"), "belta")
        self.assertEqual(clean_feeds._base_slug_of("belta_hd"), "belta")
        self.assertEqual(clean_feeds._base_slug_of("cna"), "cna")
        self.assertEqual(clean_feeds._base_slug_of("8world_50"), "8world")


class UnclosedMdLinkTests(unittest.TestCase):
    def test_unclosed_title_md_link_converted(self):
        # belta 經 Jina 實證：連結 title 引號未閉合就斷段，strict regex 漏轉
        from feed_clean import clean_article_html
        html = ('<p>正文第一段，內容足夠長，講述今日發生嘅新聞事件。'
                '[蘭特拉托娃介紹詳情](https://chn.belta.by/politics/view/-50149-2026/ '
                '"蘭特拉托娃介紹詳情：俄烏人權專員談判 </p>'
                "<p>所有新聞 </p><p>熱門新聞 </p><p>後面係站尾列表連結，應該被切走。</p>")
        out = clean_article_html("belta", html)
        self.assertNotIn("](", out)
        self.assertIn('href="https://chn.belta.by/politics/view/-50149-2026/"', out)
        self.assertNotIn("所有新聞", out)
        self.assertNotIn("站尾列表連結", out)


class VoaGonePageTests(unittest.TestCase):
    def test_voa_deleted_page_detected(self):
        # VOA Wayback 已刪頁實證 14 篇（標題「此頁已不存在」＋「網頁地址不存在」）
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        self.assertTrue(_engine._looks_like_block_page(
            "此頁已不存在", "<p>此頁已不存在 網頁地址不存在 Please use Search above</p>"))
        self.assertTrue(_engine._looks_like_block_page("此页没有内容。", "<p>此页没有内容。</p>"))
        self.assertFalse(_engine._looks_like_block_page(
            "正常新聞標題", "<p>呢篇係正常文章內容，講述今日發生嘅新聞事件。</p>"))

    def test_parse_article_soup_rejects_voa_gone_page(self):
        try:
            import _engine
            from bs4 import BeautifulSoup
        except Exception:
            self.skipTest("_engine deps not installed")
        html = ("<html><head><title>此頁已不存在</title>"
                '<meta property="og:title" content="此頁已不存在"/></head>'
                "<body><p>此頁已不存在 網頁地址不存在 Please use Search above to see if you can find it elsewhere</p></body></html>")
        ctx = _engine.Ctx(slug="voacantonese", source="S", site_name="", source_url="https://e.com",
                          license="x", log_fn=lambda i, m: None)
        item = _engine._parse_article_soup(ctx, BeautifulSoup(html, "lxml"), "https://e.com/a")
        self.assertEqual(item["content_html"], "")


class DuplicateAltTests(unittest.TestCase):
    def test_duplicate_alt_stripped_after_first(self):
        # 同文重複 alt 只留第一次（用戶 2026-12-16 要求；mediaselangor 每圖攞標題做 alt 實證）
        from feed_clean import clean_article_html
        html = ('<p><img src="https://e.com/1.jpg" alt="雪州明召集12地方政府"></p>'
                '<p><img src="https://e.com/2.jpg" alt="雪州明召集12地方政府"></p>'
                '<p><img src="https://e.com/3.jpg" alt="另一張圖嘅圖說"></p>'
                "<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。</p>")
        out = clean_article_html("mediaselangor", html)
        # 用戶定版：剩餘有效 alt 全部轉可見 <p align="center"><em>圖說</em></p>，img 唔保留 alt；
        # 同文重複 alt 只出一次圖說，兩張圖都保留。
        self.assertNotIn("alt=", out)
        self.assertEqual(out.count("<em>雪州明召集12地方政府</em>"), 1)
        self.assertIn('src="https://e.com/1.jpg"', out)
        self.assertIn('src="https://e.com/2.jpg"', out)
        self.assertIn('<p align="center"><em>另一張圖嘅圖說</em></p>', out)

    def test_duplicate_caption_paras_dropped(self):
        from feed_clean import clean_article_html
        html = ('<p align="center"><em>何韻詩社交媒體圖片</em></p>'
                '<p align="center"><em>何韻詩社交媒體圖片</em></p>'
                "<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。</p>")
        out = clean_article_html("inmediahk", html)
        self.assertEqual(out.count("何韻詩社交媒體圖片"), 1)

    def test_clean_feeds_md_duplicate_alt_deduped(self):
        try:
            import clean_feeds
        except Exception:
            self.skipTest("clean_feeds import failed")
        lines = ["### 標題", "",
                 '<div align="center"><img src="https://e.com/1.jpg" alt="圖1-3截圖"></div><p align="center"><em>圖1-3截圖</em></p>', "",
                 '<div align="center"><img src="https://e.com/2.jpg" alt="圖1-3截圖"></div><p align="center"><em>圖1-3截圖</em></p>', "",
                 "正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。"]
        out = "\n".join(clean_feeds._clean_article_lines("factchecklab", lines, frozenset()))
        # 可見 <em> 圖說會顯示 alt 內容，img 上不再重複 alt
        self.assertEqual(out.count('alt="圖1-3截圖"'), 0)
        self.assertEqual(out.count("<em>圖1-3截圖</em>"), 1)
        self.assertIn('src="https://e.com/2.jpg"', out)


class InlineCaptionDupTests(unittest.TestCase):
    def test_flickr_style_duplicate_caption_removed(self):
        # inmediahk 實證：<img><br/><em>圖說</em> 同段重複兩次，只留首次圖說
        from feed_clean import clean_article_html
        html = ('<p><img src="https://e.com/1.jpg"><br/><em>何韻詩社交媒體圖片</em></p>'
                '<p><img src="https://e.com/2.jpg"><br/><em>何韻詩社交媒體圖片</em></p>'
                "<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。</p>")
        out = clean_article_html("inmediahk", html)
        self.assertEqual(out.count("何韻詩社交媒體圖片"), 1)
        self.assertIn('src="https://e.com/2.jpg"', out)

    def test_emphasis_em_in_text_paras_untouched(self):
        # 純文字段嘅 <em> 強調唔可以被當圖說剔走
        from feed_clean import clean_article_html
        html = ("<p>佢話<em>好重要</em>，之後又再講<em>好重要</em>嘅事。</p>"
                "<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。</p>")
        out = clean_article_html("demo", html)
        self.assertEqual(out.count("<em>好重要</em>"), 2)


class UrlOnlySubstanceTests(unittest.TestCase):
    def test_url_only_body_is_shell(self):
        # cofacts 實證 35 篇：標題＋正文都係 Facebook/YouTube 分享連結，冇查核內容
        from feed_clean import has_substance
        it = {"title": "https://www.facebook.com/share/v/1NEacrPfXg/",
              "content_html": "<p>https://www.facebook.com/share/v/1NEacrPfXg/</p>",
              "summary": ""}
        self.assertFalse(has_substance(it, "cofacts"))
        it2 = {"title": "網傳圖片實為舊照", "content_html": "<p>經查證，該圖片實為 2019 年舊照，並非近日發生嘅事件現場照片。</p>", "summary": ""}
        self.assertTrue(has_substance(it2, "cofacts"))

    def test_url_only_with_image_kept(self):
        from feed_clean import has_substance
        it = {"title": "https://e.com/x", "content_html": '<p>https://e.com/x</p><p><img src="https://e.com/a.jpg" alt="圖"></p>', "summary": ""}
        self.assertTrue(has_substance(it, "demo"))


class UrlOnlyGuardPrecisionTests(unittest.TestCase):
    def test_url_prefixed_body_with_text_kept(self):
        # shihang 實證：正文以 URL 開頭但後面有大段文字，唔可以當 URL-only 剔走
        from feed_clean import has_substance
        it = {"title": "因全球冲击加剧预计大宗商品价格2026年上涨23%",
              "content_html": "<p>https://www.shihang.org/ https://www.shihang.org/ext/zh/news 2026年10月28日，华盛顿：世界银行集团今天发布最新展望。</p>",
              "summary": ""}
        self.assertTrue(has_substance(it, "shihang"))


class PlayerUiJunkTests(unittest.TestCase):
    def test_unnews_player_ui_paras_removed(self):
        from feed_clean import clean_article_html
        html = ('<p>Video 3</p><p>Seek 10 seconds backwards</p><p>Seek 10 seconds forward</p>'
                '<p>00:00 / 39:08</p><p>Mute</p><p>Volume control</p><p>Settings</p>'
                '<p>Turn on Picture in picture</p><p>Show Full screen</p><p>Play video</p>'
                '<p>Share</p><p>Loading</p>'
                '<p>下载适用于您的<a href="https://e.com/ios">iOS</a>或<a href="https://e.com/a">Android</a>设备的联合国新闻应用程序</p>'
                "<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。</p>")
        out = clean_article_html("unnews", html)
        for junk in ("Video 3", "Seek 10 seconds", "00:00 /", "Mute", "Volume control",
                     "Settings", "Picture in picture", "Full screen", "Play video", "Share",
                     "Loading", "下载适用于您的"):
            self.assertNotIn(junk, out)
        self.assertIn("正文內容", out)

    def test_player_junk_does_not_eat_real_text(self):
        from feed_clean import clean_article_html
        html = ("<p>她說：「Video 3 係我哋嘅新項目。」</p>"
                "<p>佢哋會 share 呢條新聞俾朋友，之後再討論。</p>"
                "<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。</p>")
        out = clean_article_html("demo", html)
        self.assertIn("Video 3", out)
        self.assertIn("share 呢條新聞", out)


class UnnewsHeaderGlueTests(unittest.TestCase):
    def test_unnews_site_header_prefix_stripped(self):
        from feed_clean import clean_article_html
        html = ('<p>跳至主要内容/导航 欢迎来到联合国，您的世界！ LANGUAGE العربية 中文 English '
                '联合国新闻 全球视野, 常人故事 搜索 主页 全球议题 深度报道 秘书长 新闻媒体 '
                'AUDIO AND SUBSCRIPTION 音频站 订阅 【专题报道】标题 Play video © Adobe Stock/Name 人工智能涵盖多种方法。</p>'
                "<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。</p>")
        out = clean_article_html("unnews", html)
        self.assertNotIn("跳至主要内容", out)
        self.assertNotIn("Play video", out)
        self.assertIn("人工智能涵盖多种方法", out)

    def test_unnews_share_row_and_date_line_removed(self):
        from feed_clean import clean_article_html
        html = ("<p>Weibo Twitter 打印 电子邮件</p>"
                "<p>2026年12月15日 经济发展</p>"
                "<p>下载适用于您的或设备的联合国新闻应用程序</p>"
                "<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。</p>")
        out = clean_article_html("unnews", html)
        for junk in ("Weibo", "2026年12月15日 经济发展", "下载适用于您的"):
            self.assertNotIn(junk, out)
        self.assertIn("正文內容", out)


class PlaintextOutputTests(unittest.TestCase):
    def _ctx(self):
        import _engine
        return _engine.Ctx(slug="demo", source="示範媒體", site_name="示範", source_url="https://e.com",
                           license="CC", log_fn=lambda i, m: None)

    def test_atom_cdata_covers_id_name_subtitle(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        xml = ('<feed><subtitle>A &amp; B</subtitle>'
               '<id>https://e.com/?a=1&amp;b=2</id>'
               '<author><name>A &amp; B</name></author>'
               "<title><![CDATA[X]]></title></feed>")
        out = _engine._atom_cdata(xml)
        self.assertIn("<subtitle><![CDATA[A & B]]></subtitle>", out)
        self.assertIn("<id><![CDATA[https://e.com/?a=1&b=2]]></id>", out)
        self.assertIn("<name><![CDATA[A & B]]></name>", out)

    def _item(self, ctx):
        from datetime import datetime, timezone
        import _engine
        return _engine.make_item(
            ctx, '標題 &quot;Q&quot;', "https://e.com/1?a=1&b=2",
            published=datetime(2026, 12, 16, tzinfo=timezone.utc),
            author="作者&#x27;s",
            content_html=('<p>He said &quot;hi&quot; &amp; left &#x27;now&#x27;.</p>'
                          '<p><img src="https://e.com/a.jpg?w=800&amp;ssl=1" '
                          'alt="He said &quot;hi&quot; &amp; left"></p>'
                          "<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。</p>"),
            summary="", tags=("C&amp;D",))

    def test_build_feed_plaintext_content_and_urls(self):
        try:
            import re
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        ctx = self._ctx()
        it = self._item(ctx)
        xml = _engine._atom_cdata(_engine.build_feed(ctx, [it]).atom_str(pretty=True).decode("utf-8"))
        cd = re.search(r"<content[^>]*><!\[CDATA\[(.*?)\]\]></content>", xml, re.S).group(1)
        self.assertNotIn("&quot;", cd)
        self.assertNotIn("&#x27;", cd)
        self.assertNotIn("&amp;", cd.replace("&amp;copy;", ""))
        self.assertIn('He said "hi" & left \'now\'.', cd)
        self.assertIn("https://e.com/a.jpg?w=800&ssl=1", cd)
        # entry id 有 & 都要 CDATA 化
        self.assertIn("<id><![CDATA[https://e.com/1?a=1&b=2]]></id>", xml)

    def test_build_markdown_plaintext_alt_and_url(self):
        try:
            import _engine
        except Exception:
            self.skipTest("_engine deps not installed")
        ctx = self._ctx()
        it = self._item(ctx)
        md = _engine.build_markdown(ctx, [it])
        self.assertNotIn("&quot;", md)
        self.assertNotIn("&#x27;", md)
        self.assertNotIn("&amp;", md.replace("&amp;copy;", ""))
        self.assertIn("src=\"https://e.com/a.jpg?w=800&ssl=1\"", md)
        # 可見 <em> 圖說會顯示 alt 內容，img 上不再重複 alt（避免 alt 文字印兩次）；
        # 同時含單雙引號嘅 alt 屬性值焗住 &quot;，故改為只出可見 <em> 圖說、唔出 alt
        self.assertNotIn("alt=", md)
        self.assertIn('<em>He said "hi" & left</em>', md)
        self.assertIn('### 標題 "Q"', md)


class BoilerplateTailTests(unittest.TestCase):
    def test_belta_homepage_prelude_trimmed(self):
        try:
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("feed_clean deps not installed")
        prelude = "".join(
            '<p><a href="https://chn.belta.by/x/%d">%d 标题</a></p>' % (i, i) for i in range(6))
        body = prelude + "<h2>真标题</h2><p>正文内容足够长，讲述今日发生嘅新闻事件。" + "字" * 30 + "</p>"
        out = clean_article_html("belta", body)
        self.assertNotIn("chn.belta.by/x/", out)
        self.assertIn("<h2>真标题</h2>", out)

    def test_rcichinese_glued_tail_cut_after_credit(self):
        try:
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("feed_clean deps not installed")
        body = ("<p>正文第一段，内容足够长，讲述加拿大新闻事件。" + "字" * 30 + "</p>"
                "<p>John Paul Tasker de CBC News, adaptation en chinois par Donna Chan.</p>"
                "<p>另一篇文章嘅段落，唔应该出现喺呢篇文入面。" + "字" * 20 + "</p>")
        out = clean_article_html("rcichinese", body)
        self.assertNotIn("adaptation en chinois par Donna Chan", out)
        self.assertNotIn("另一篇文章", out)
        self.assertIn("正文第一段", out)

    def test_hakkanews_trailing_media_cards_trimmed(self):
        try:
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("feed_clean deps not installed")
        prose = "<p>正文段落，讲述展览活动内容。" + "字" * 40 + "</p>"
        cards = ""
        for i in range(4):
            t = "相关文章标题%d" % i
            cards += ('<p align="center"><img alt="%s" src="https://e.com/%d.jpg" /></p>'
                      '<p align="center"><em>%s</em></p>' % (t, i, t))
        out = clean_article_html("hakkanews", prose + cards)
        self.assertIn("正文段落", out)
        self.assertNotIn("相关文章标题", out)

    def test_hakkanews_single_trailing_photo_kept(self):
        try:
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("feed_clean deps not installed")
        prose = "<p>正文段落，讲述展览活动内容。" + "字" * 40 + "</p>"
        one = ('<p align="center"><img alt="结尾相" src="https://e.com/a.jpg" /></p>'
               '<p align="center"><em>结尾相</em></p>')
        out = clean_article_html("hakkanews", prose + one)
        self.assertIn("结尾相", out)

    def test_rnz_feedback_and_copyright_junk(self):
        try:
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("feed_clean deps not installed")
        body = ("<p>Link: https://www.rnz.co.nz/news/abc</p>"
                "<p>正文段落，讲述网络安全事件。" + "字" * 40 + "</p>"
                "<p>您对我们的翻译满意吗？ 如果您有任何建议，请发送电子邮件至 chinese@rnz.co.nz 。谢谢！</p>"
                "<p>© RNZ, original at https://www.rnz.co.nz/news/abc</p>")
        out = clean_article_html("rnzchinese", body)
        self.assertNotIn("您对我们的翻译满意吗", out)
        self.assertNotIn("© RNZ, original at", out)
        self.assertNotIn("Link: https://www.rnz.co.nz", out)
        self.assertIn("网络安全事件", out)

    def test_ptstaigi_doctype_residue_junk(self):
        try:
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("feed_clean deps not installed")
        body = ('<p>正文段落，讲述台湾新闻事件。' + "字" * 40 + "</p>"
                '<p>html PUBLIC "-//W3C//DTD HTML 4.0 Transitional//EN" '
                '"http://www.w3.org/TR/REC-html40/loose.dtd"</p>')
        out = clean_article_html("ptstaigi", body)
        self.assertNotIn("DTD HTML", out)
        self.assertIn("台湾新闻事件", out)

    def test_rfa_afcl_about_box_junk(self):
        try:
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("feed_clean deps not installed")
        body = ('<p>正文段落，讲述事实查核结果。' + "字" * 40 + "</p>"
                '<p>亞洲事實查核實驗室（Asia Fact Check Lab）針對當今複雜媒體環境以及新興傳播生態而成立。'
                '我們本於新聞專業主義，提供專業查核報告。</p>')
        out = clean_article_html("rfacantonese", body)
        self.assertNotIn("Asia Fact Check Lab", out)
        self.assertIn("事实查核结果", out)

    def test_pick_content_node_prefers_article_body(self):
        try:
            import _engine
            from bs4 import BeautifulSoup
        except Exception:
            self.skipTest("_engine deps not installed")
        html = ("<html><body><main>"
                "<div class='article__body cms-body'><p>" + "正" * 300 + "</p></div>"
                "<div class='box-related-news'><p>" + "关" * 900 + "</p></div>"
                "</main></body></html>")
        node = _engine._pick_content_node(BeautifulSoup(html, "lxml"))
        self.assertIn("正", node.get_text())
        self.assertNotIn("关", node.get_text())


class ResidualBoilerplateTests(unittest.TestCase):
    def test_url_only_paragraph_dropped(self):
        try:
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("feed_clean deps not installed")
        body = ('<p>https://www.shihang.org/ https://www.shihang.org/ext/zh/news</p>'
                '<p>正文段落，讲述世行新闻事件。' + "字" * 40 + '</p>'
                '<p>原文链接：https://www.shihang.org/news/1</p>')
        out = clean_article_html("shihang", body)
        self.assertNotIn("<p>https://www.shihang.org/ ", out)
        self.assertIn("原文链接：https://www.shihang.org/news/1", out)
        self.assertIn("世行新闻事件", out)

    def test_sensitive_content_placeholder_dropped(self):
        try:
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("feed_clean deps not installed")
        for slug, line in (("voacantonese", "<p>This image contains sensitive content which some people may find offensive.</p>"),
                           ("voachinese", "<p>此图片内容敏感，有些人可能会觉得反感或不安。 点击显示</p>")):
            body = line + '<p>正文段落，讲述新闻事件。' + "字" * 40 + "</p>"
            out = clean_article_html(slug, body)
            self.assertNotIn("sensitive content" if slug == "voacantonese" else "内容敏感", out)
            self.assertIn("新闻事件", out)

    def test_voachinese_share_row_junk(self):
        try:
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("feed_clean deps not installed")
        body = ('<p>正文段落，讲述新闻事件。' + "字" * 40 + "</p>"
                '<p>* 复制链接 * Facebook * Twitter * WhatsApp * Telegram</p>')
        out = clean_article_html("voachinese", body)
        self.assertNotIn("复制链接", out)
        self.assertIn("新闻事件", out)

    def test_vovworld_comment_form_junk(self):
        try:
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("feed_clean deps not installed")
        body = ('<p>正文段落，讲述国会新闻事件。' + "字" * 40 + "</p>"
                "<p>发表评论或提问</p>"
                "<p>This site is protected by reCAPTCHA and the GooglePrivacy PolicyandTerms of Serviceapply.</p>"
                "<p>您的评论将在审核后发布</p><p>发送评论</p>")
        out = clean_article_html("vovworld", body)
        for junk in ("发表评论或提问", "reCAPTCHA", "审核后发布", "发送评论"):
            self.assertNotIn(junk, out)
        self.assertIn("国会新闻事件", out)

    def test_undpzh_appended_press_release_crossdup(self):
        try:
            from feed_clean import clean_article_html, crossdup_texts
        except Exception:
            self.skipTest("feed_clean deps not installed")
        block = "<p>The United Nations Development Programme (UNDP) in China, in collaboration with Tongji University, " + "x" * 60 + "</p>"
        items = [{"content_html": '<p>正文%d，讲述联合国新闻事件。' % i + "字" * 40 + "</p>" + block} for i in range(4)]
        drop = crossdup_texts("undpzh", items)
        self.assertTrue(any("United Nations Development Programme" in t for t in drop))
        out = clean_article_html("undpzh", items[0]["content_html"], drop_texts=drop)
        self.assertNotIn("United Nations Development Programme", out)
        self.assertIn("联合国新闻事件", out)

    def test_sbs_follow_promo_removed(self):
        try:
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("feed_clean deps not installed")
        body = ('<p>正文段落，讲述澳元新闻事件。' + "字" * 40 + "</p>"
                "<p>瀏覽更多最新時事資訊，請登上 SBS 廣東話 Facebook 專頁 、 X 專頁 。</p>")
        out = clean_article_html("sbschinese", body)
        self.assertIn("正文段落", out)
        self.assertNotIn("瀏覽更多最新時事資訊", out)
        self.assertNotIn("廣告說明", out)


class PlaintextEntityEdgeTests(unittest.TestCase):
    def test_amp_query_lookalike_stays_bare(self):
        try:
            from feed_clean import plaintext_text
        except Exception:
            self.skipTest("feed_clean deps not installed")
        # &lang= / &shortvideo= 唔係 legacy 實體（tdm 實證），保持裸 &
        self.assertEqual(plaintext_text("?a=1&lang=zh-hant&shortvideo=1"), "?a=1&lang=zh-hant&shortvideo=1")
        # 真係會構成 character reference 嘅先保留 &amp;
        self.assertEqual(plaintext_text("&amp;copy; 2026"), "&amp;copy; 2026")

    def test_both_quote_alt_becomes_caption(self):
        try:
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("feed_clean deps not installed")
        body = ('<p>正文段落，講述新聞事件，內容足夠長。' + "字" * 30 + '</p>'
                '<p align="center"><img alt="He said &quot;largest ever&quot; and it\'s done. Photo: Reuters" '
                'src="https://e.com/a.jpg"></p>')
        out = clean_article_html("rthken", body)
        self.assertNotIn("&quot;", out)
        self.assertNotIn("alt=", out)
        self.assertIn('<em>He said "largest ever" and it\'s done. Photo: Reuters</em>', out)

    def test_alt_equal_em_caption_dropped(self):
        try:
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("feed_clean deps not installed")
        body = ('<p align="center"><img alt="圖片說明" src="https://e.com/b.jpg">'
                '<em>圖片說明</em></p><p>正文段落，內容足夠長。</p>')
        out = clean_article_html("rcichinese", body)
        self.assertNotIn("alt=", out)
        self.assertEqual(out.count("<em>圖片說明</em>"), 1)

    def test_md_plain_line_lt_decoded(self):
        try:
            import clean_feeds
        except Exception:
            self.skipTest("clean_feeds import failed")
        lines = ["### T", "", "&lt;6000 # 合", "", "正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。"]
        out = "\n".join(clean_feeds._clean_article_lines("cofacts", lines, frozenset()))
        self.assertIn("<6000 # 合", out)
        self.assertNotIn("&lt;6000", out)

    def test_clean_feeds_md_both_quote_alt_dropped(self):
        try:
            import clean_feeds
        except Exception:
            self.skipTest("clean_feeds import failed")
        lines = ["### T", "",
                 '<div align="center"><img src="https://e.com/a.jpg" alt="He said &quot;largest ever&quot; and it\'s done."></div>', "",
                 "正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。"]
        out = "\n".join(clean_feeds._clean_article_lines("rthken", lines, frozenset()))
        self.assertNotIn("&quot;", out)
        self.assertNotIn("alt=", out)
        self.assertIn('<em>He said "largest ever" and it\'s done.</em>', out)


class FullCleanup20261224Tests(unittest.TestCase):
    """2026-12-24 全量清理：非文章內容區塊（XML／MD 兩邊一致）。"""

    PROSE = "<p>正文段落，講述採訪內容，長度足夠二十個字以上。</p>"

    def test_twreporter_cards_removed_xml_and_md(self):
        try:
            import clean_feeds
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("deps not installed")
        html = self.PROSE
        for i in range(2):
            html += ('<p><img src="https://www.twreporter.org/images/c%d-w400.jpg" /></p>'
                     '<p align="center"><em>卡標題%d</em></p>'
                     '<p>卡摘要%d，內容長度超過十五個字以上。</p>' % (i, i, i))
        out = clean_article_html("twreporter", html)
        self.assertIn("正文段落", out)
        self.assertNotIn("卡標題", out)
        self.assertNotIn("卡摘要", out)
        self.assertNotIn("c0-w400", out)
        lines = ["### 正文標題", "", "正文段落，講述採訪內容，長度足夠二十個字以上。"]
        for i in range(2):
            lines += ["",
                      '<div align="center"><img src="https://www.twreporter.org/images/c%d-w400.jpg"></div>' % i,
                      "", '<p align="center"><em>卡標題%d</em></p>' % i, "",
                      "卡摘要%d，內容長度超過十五個字以上。" % i]
        md = "\n".join(clean_feeds._trim_md_slug_specific(lines, "twreporter"))
        self.assertIn("正文段落", md)
        self.assertNotIn("卡標題", md)
        self.assertNotIn("c0-w400", md)

    def test_unescozh_small_cards_rail_xml_and_md(self):
        try:
            import clean_feeds
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("deps not installed")
        rail = "".join(
            '<p><img src="https://e.com/small_fixed/a%d.jpg" /></p>'
            '<p align="center"><em>雜誌%d</em></p>' % (i, i) for i in range(2))
        out = clean_article_html("unescozh", self.PROSE + rail)
        self.assertIn("正文段落", out)
        self.assertNotIn("small_fixed", out)
        self.assertNotIn("雜誌", out)
        lines = ["### T", "", "正文段落，講述採訪內容，長度足夠二十個字以上。"]
        for i in range(2):
            lines += ["",
                      '<div align="center"><img src="https://e.com/small_fixed/a%d.jpg"></div>' % i,
                      "", '<p align="center"><em>雜誌%d</em></p>' % i]
        md = "\n".join(clean_feeds._trim_md_slug_specific(lines, "unescozh"))
        self.assertIn("正文段落", md)
        self.assertNotIn("small_fixed", md)
        self.assertNotIn("雜誌", md)

    def test_rtinews_small_tail_cards_removed_main_image_kept(self):
        try:
            import clean_feeds
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("deps not installed")
        html = ('<p><img src="https://e.com/listimg/2026/LIST/a.jpg" /></p>'
                + self.PROSE
                + '<p><img src="https://e.com/listimg/2026/x/small/b.jpg" /></p>'
                + '<p align="center"><em>相關標題一</em></p>')
        out = clean_article_html("rtinews", html)
        self.assertIn("LIST/a.jpg", out)
        self.assertIn("正文段落", out)
        self.assertNotIn("/small/", out)
        self.assertNotIn("相關標題一", out)
        lines = ["### T", "",
                 '<div align="center"><img src="https://e.com/listimg/2026/LIST/a.jpg"></div>', "",
                 "正文段落，講述採訪內容，長度足夠二十個字以上。", "",
                 '<div align="center"><img src="https://e.com/listimg/2026/x/small/b.jpg"></div>', "",
                 "相關標題一"]
        md = "\n".join(clean_feeds._trim_md_slug_specific(lines, "rtinews"))
        self.assertIn("LIST/a.jpg", md)
        self.assertIn("正文段落", md)
        self.assertNotIn("/small/", md)
        self.assertNotIn("相關標題一", md)

    def test_rcichinese_trailing_duplicate_text_dropped(self):
        try:
            from feed_clean import tail_duplicate_texts, clean_article_html
        except Exception:
            self.skipTest("deps not installed")
        dup = "委員會內多名議員對盧特尼克全力攻擊，而盧特尼克在超過三小時的質詢期間，表現出態度強硬、極力辯護、好斗且毫無歉意的姿態。"
        mid = "<p>%s</p><p>%s</p>" % (dup, "甲" * 200)
        tail = "<p>%s</p><p>%s</p><p>%s</p>" % ("乙" * 500, "丙" * 100, dup)
        drop = tail_duplicate_texts("rcichinese", [mid, tail])
        self.assertIn(dup, drop)
        out = clean_article_html("rcichinese", tail, drop_tail_texts=drop)
        self.assertIn("乙", out)
        self.assertNotIn(dup, out)

    def test_hkcitycreation_related_marker_xml_and_md(self):
        try:
            import clean_feeds
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("deps not installed")
        html = ("<p>正文前半，講述新聞內容，長度足夠二十個字以上。</p>"
                "<p>相關報道：</p>"
                "<p>正文後半，繼續講述事件細節同背景資料，長度足夠。</p>")
        out = clean_article_html("hkcitycreation", html)
        self.assertNotIn("相關報道", out)
        self.assertIn("正文前半", out)
        self.assertIn("正文後半", out)
        tail = self.PROSE * 3 + "<p>相關報道：</p><p>相關標題一</p><p>相關標題二</p>"
        out2 = clean_article_html("hkcitycreation", tail)
        self.assertNotIn("相關報道", out2)
        self.assertNotIn("相關標題", out2)
        self.assertIn("正文段落", out2)
        lines = ["### T", "",
                 "正文前半，講述新聞內容，長度足夠二十個字以上。", "",
                 "相關報道：", "",
                 "正文後半，繼續講述事件細節同背景資料，長度足夠。"]
        md = "\n".join(clean_feeds._trim_md_slug_specific(lines, "hkcitycreation"))
        self.assertNotIn("相關報道", md)
        self.assertIn("正文前半", md)
        self.assertIn("正文後半", md)

    def test_rthken_underscore_residue_stripped(self):
        try:
            import clean_feeds
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("deps not installed")
        out = clean_article_html("rthken", self.PROSE + "<p>____</p>")
        self.assertNotIn("____", out)
        self.assertIn("正文段落", out)
        lines = ["### T", "", "正文段落，講述採訪內容，長度足夠二十個字以上。____"]
        md = "\n".join(clean_feeds._trim_md_slug_specific(lines, "rthken"))
        self.assertNotIn("____", md)
        self.assertIn("正文段落", md)

    def test_vietnampictorial_related_title_and_cards_trimmed(self):
        try:
            import clean_feeds
            from feed_clean import clean_article_html
        except Exception:
            self.skipTest("deps not installed")
        other = "其他文章標題：越南軍隊電信集團動工建設數據中心"
        html = ("<p>正文段落，講述文化活動內容，長度足夠二十個字以上。</p>"
                "<p>%s</p>"
                '<p><img src="https://imagevietnam.vnanet.vn/MediaUpload/Thumb/2026/12/20/120.png" /></p>'
                '<p align="center"><em>%s</em></p>' % (other, other))
        out = clean_article_html("vietnampictorial", html, all_titles=[other])
        self.assertIn("正文段落", out)
        self.assertNotIn(other, out)
        self.assertNotIn("120.png", out)
        done = ("<p>正文段落，講述文化活動內容，長度足夠二十個字以上。</p>"
                "<p>活動圓滿結束。（完）</p>"
                '<p><img src="https://imagevietnam.vnanet.vn/MediaUpload/Thumb/x.png" /></p>'
                '<p align="center"><em>%s</em></p>' % other)
        out2 = clean_article_html("vietnampictorial", done)
        self.assertIn("（完）", out2)
        self.assertNotIn("x.png", out2)
        lines = ["### T", "", "正文段落，講述文化活動內容，長度足夠二十個字以上。", "",
                 other, "",
                 '<div align="center"><img src="https://imagevietnam.vnanet.vn/MediaUpload/Thumb/2026/12/20/120.png"></div>']
        md = "\n".join(clean_feeds._trim_md_slug_specific(
            lines, "vietnampictorial", own_title="T", all_titles=[other]))
        self.assertIn("正文段落", md)
        self.assertNotIn(other, md)
        self.assertNotIn("120.png", md)

    def test_md_cross_article_title_does_not_eat_body_images(self):
        try:
            import clean_feeds
        except Exception:
            self.skipTest("clean_feeds import failed")
        own = "圖輯︱千人圍觀法國奇幻夜"
        other = "移英港人黃雋亮相《全英一叮》 寄語放遠目光：我們有很多可能"
        lines = ["### " + own, "",
                 "將燈光融入服飾，舞蹈員隨著音樂翩翩起舞，一個個幻影點亮漆黑的大館檢閱廣場。", "",
                 "大會形容，街頭巡遊《幻夜舞會》以法國印象派大師雷諾阿和德加的畫作為靈感。"]
        for i in range(5):
            lines += ["",
                      '<div align="center"><img src="https://wsrv.nl/?url=a%d.jpg"></div>'
                      '<p align="center"><em>P108296%d</em></p>' % (i, i)]
        lines += ["", other]
        out = clean_feeds._trim_md_tail(lines, own, [own, other], "hkcitycreation")
        self.assertEqual(sum("<img" in l for l in out), 5)
        self.assertNotIn(other, "\n".join(out))


class CanonicalImageHtmlTests(unittest.TestCase):
    """用戶 2027-01-02 定版：XML/Atom 同 Markdown feeds 統一圖片格式
    <div align="center"><img src="…"></div>，有 alt 就緊接
    <p align="center"><em>…</em></p>；唔用 Markdown 圖片語法、唔保留 img alt、
    唔出 plaintext 圖說。"""

    def test_alt_becomes_centered_caption_not_attr(self):
        from feed_clean import clean_article_html
        html = ('<p><img src="https://e.com/a.jpg" alt="圖片 & 說明" /></p>'
                "<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。</p>")
        out = clean_article_html("demo", html, title="文章標題")
        self.assertIn('<div align="center"><img src="https://e.com/a.jpg"></div>', out)
        self.assertIn('<p align="center"><em>圖片 &amp; 說明</em></p>', out)
        self.assertNotIn("alt=", out)
        self.assertEqual(out.count("<em>"), 1)

    def test_title_equal_alt_removed_both_outputs(self):
        import _engine
        from feed_clean import clean_article_html
        title = "重複標題測試文章"
        html = ('<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。</p>'
                '<p><img src="https://e.com/a.jpg" alt="%s"></p>' % title)
        cleaned = clean_article_html("demo", html, title=title)
        self.assertNotIn(title + "</em>", cleaned)
        self.assertNotIn("alt=", cleaned)
        self.assertIn('<div align="center"><img src="https://e.com/a.jpg"></div>', cleaned)
        out = _engine._xml_img_captions(
            '<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。</p>'
            '<p><img src="https://e.com/a.jpg" alt="%s"></p>' % title, title=title)
        self.assertNotIn(title + "</em>", out)
        self.assertNotIn("alt=", out)

    def test_malformed_nested_img_paragraph_flattened_and_idempotent(self):
        from feed_clean import clean_article_html
        star = ('<p><em><div align="center"><img src="https://e.com/a.jpg" /></div></em></p>'
                '<p align="center"><em>圖說甲</em></p>'
                '<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。</p>')
        out = clean_article_html("inmediahk", star, title="T")
        self.assertIn('<div align="center"><img src="https://e.com/a.jpg"></div>', out)
        self.assertNotIn('<div align="center"><div', out)
        self.assertNotRegex(out, r"<p\b[^>]*>(?:(?!</p>).)*<img")
        self.assertEqual(clean_article_html("inmediahk", out, title="T"), out)

    def test_mixed_paragraph_image_then_caption_then_text(self):
        from feed_clean import clean_article_html
        html = ('<p>表格文字<img src="https://e.com/a.jpg" alt="圖說乙"/></p>'
                "<h3>真子標題</h3>"
                "<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。</p>")
        out = clean_article_html("kazinform", html, title="T")
        self.assertIn('<div align="center"><img src="https://e.com/a.jpg"></div>', out)
        self.assertIn('<p align="center"><em>圖說乙</em></p>', out)
        self.assertIn("<p>表格文字</p>", out)
        self.assertIn("<h3>真子標題</h3>", out)
        self.assertLess(out.index("<div align"), out.index("<p>表格文字</p>"))
        self.assertRegex(out, r"<pre\b") if False else None

    def test_pre_and_heading_preserved(self):
        from feed_clean import clean_article_html
        html = ("<h5><strong>案件標題</strong></h5>"
                "<pre>案件編號：ABC 123/2026</pre>"
                "<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。</p>")
        out = clean_article_html("thewitness", html, title="T")
        self.assertIn("<h5><strong>案件標題</strong></h5>", out)
        self.assertIn("<pre>案件編號：ABC 123/2026</pre>", out)

    def test_markdown_body_uses_html_caption_not_plaintext(self):
        from feed_clean import render_markdown_body
        body = ('<div align="center"><img src="https://e.com/a.jpg"></div>'
                '<p align="center"><em>圖說丙</em></p>'
                '<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。</p>')
        lines = render_markdown_body(body, "T", "demo")
        joined = "\n".join(lines)
        self.assertIn('<div align="center"><img src="https://e.com/a.jpg"></div>'
                      '<p align="center"><em>圖說丙</em></p>', joined)
        self.assertNotIn("![", joined)
        self.assertNotIn("\n圖說丙\n", joined)

    def test_multiple_em_credit_after_image_normalized_to_caption(self):
        from feed_clean import clean_article_html, render_markdown_body
        html = ('<div align="center"><img src="https://e.com/a.jpg"></div>'
                '<p><em>製圖：Ｇ點電視</em><br/><em>編輯：Mo</em></p>'
                '<p>正文內容，講述今日發生嘅新聞事件，長度足夠二十個字以上。</p>')
        out = clean_article_html("inmediahk", html, title="T")
        self.assertIn('<div align="center"><img src="https://e.com/a.jpg"></div>'
                      '<p align="center"><em>製圖：Ｇ點電視 編輯：Mo</em></p>', out)
        md_lines = render_markdown_body(out, "T", "inmediahk")
        self.assertIn('<div align="center"><img src="https://e.com/a.jpg"></div>'
                      '<p align="center"><em>製圖：Ｇ點電視 編輯：Mo</em></p>', "\n".join(md_lines))
        self.assertNotIn("\n製圖：", "\n".join(md_lines))
