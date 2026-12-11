#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RTHK English News (Hong Kong public broadcaster) 轉載產生器

資料來源：抓取網站 sitemap（非 feed）取得文章連結＋lastmod 排序，再逐篇抓文章頁（og:title／og:description／發布日期／作者＋完整全文）
官方網站：https://news.rthk.hk/rthk/en/
授權條款：Copyright belongs to RTHK (Radio Television Hong Kong)及公眾
轉載條件：RTHK is Hong Kong SAR Government fully-funded public broadcaster; this feed attributes RTHK and links to originals, for information only.
內容深度：完整全文；所有圖片一律改經 wsrv.nl CDN（w=800、webp、q=75）並確保 ≤100 KB；wsrv 失敗時自動改試 wsrv+DDG（external-content.duckduckgo.com/iu）組合，再不行改試 wsrv+i3.wp.com 組合（wp.com 只收無參數圖片）

用法：
    python3 rthken.py

環境變數：
    MAX_ITEMS    最多輸出幾多篇（預設 100）
    TIMEOUT      單一 HTTP 請求逾時秒數（預設 90）
    MAX_RETRIES  每個請求最多重試幾多次（預設 3）
    RSS_WORKERS  worker threads 數目覆蓋（預設自動：free-threaded build 用最多 8 條）
    LOG_FILE     檔案日誌路徑（預設 code/output/rthken.log）
    MAX_SITEMAP_FILES  最多抓幾多個 sitemap 檔（預設 2）

輸出：<repo>/feeds/rthken.xml（RSS 2.0）＋ <repo>/feeds/rthken.md（Markdown 匯總），
      每篇附出處＋授權署名尾註，全部原子寫入；另產 code/output/rthken.log 檔案日誌

HTTP 快取（平價 revalidation，同 rthk.py 一套設計）：
    · hishel（RFC 9111 模式）＋ AsyncSqliteStorage 內嵌 SQLite 快取（code/output/rthken.httpcache*.sqlite3，
      每條 worker thread 獨立一個 DB，免鎖競爭）
    · 所有回應一律改寫成 Cache-Control: max-age=0, must-revalidate（保留 no-store）→ 強制每次重用
      前都要向 origin 做條件式 revalidate（If-None-Match／If-Modified-Since），server 回 304 就直接用返
      快取 body——即係 always_revalidate=True 嘅語義，平＋快＋輕
    · CacheOptions(allow_stale=True, shared=False)：用戶指定嘅 allow_stale 已開啟；RFC 規定 must-revalidate
      回應不得用 stale，所以呢個選項喺呢個組合下係保底性質，唔會反而跳過驗證
    · response.extensions['caching'] 統計 revalidated／from_cache 次數，執行完會印出嚟

執行模式（同 rthk.py 一套設計）：
    · 完全異步：httpx AsyncClient（HTTP/2）＋ asyncio，每個 worker 一條獨立 event loop
    · 自由執行緒：喺 free-threaded build（python3.14t，PEP 703／779）會自動用多條 worker
      threads（每條獨立 client），所有共享統計以 threading.Lock 保護；一般 build 用單一 loop
    · 圖片：全部經 wsrv.nl CDN（w=800、webp），q=75 起步每輪 -5 至 q=1，
      HEAD 檢查確保每張 ≤100 KB，失敗逐張記錄原因；
      wsrv 直連失敗（failed／timed out／refused／denied）時，自動改試
      wsrv+DDG（external-content.duckduckgo.com/iu/?u=）組合，再不行改試
      wsrv+i3.wp.com 組合（wp.com 只收無參數圖片，query 自動剝走）

生產級配置：SIGTERM 優雅關機、UTF-8 輸出重設、指數退避重試、UA 輪換、原子寫入、檔案日誌

離開代碼：0 成功；2 無任何文章；130 使用者中斷（SIGINT／SIGTERM）"""
import asyncio
import html as html_mod
import json as json_mod
import os
import re
import signal
import sqlite3
import sys
import threading
import warnings as warnings_mod
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

# lxml 6.x 喺 free-threaded build 上 import 時會重新啟用 GIL 並發 RuntimeWarning；
# 唔好強制 PYTHON_GIL，等日後 lxml 7.0（真正支援 GIL-disabled）自動受惠 free-threading
warnings_mod.filterwarnings("ignore", message="The global interpreter lock.*")
from email.utils import parsedate_to_datetime
import hashlib

import httpx
from bs4 import BeautifulSoup
from feedgen.feed import FeedGenerator
from urllib.parse import urljoin, urlsplit

from rss_imageopt import normalize_original_url, optimize_image_quality, strip_image_transforms, wsrv_base_url, wsrv_base_url_raw
from feed_clean import absolutize_url, atomic_write_text, clean_article_html, clean_text_line, clean_title, dedup_items, dedupe_by_link, filter_substance, img_identity, md_url_encode, og_text as _og_text, parse_date as _parse_date, unescape_feed_xml, unescape_text_deep
from _engine import Ctx as EngineCtx, make_item as _make_item_impl
from _engine import (build_feed as _build_feed_impl, build_markdown as _build_markdown_impl,
                    extract_published as _extract_published_impl, fetch_article_page as _fetch_article_page_impl,
                    optimize_item_images as _optimize_impl, parse_feed as _parse_feed_impl,
                    print_image_stats as _print_stats_impl, process_item as _process_item_impl,
                    run as _run_impl, state_load_seen as _state_load_impl,
                    state_mark_processed as _state_mark_impl, strip_title_suffix as _strip_title_impl,
                    video_thumbnail_html as _video_thumbnail_impl, is_junk_text as _is_junk_text_impl,
                    _img_src)
from _httpclient import build_client as _make_client_impl, fetch_with_retry as _fetch_impl, jina_headers as _jina_headers
from _concurrency import detect_cpu_cores, worker_count

SOURCE = 'RTHK English News (Hong Kong public broadcaster)'
SITE_NAME = 'news.rthk.hk'
SOURCE_URL = 'https://news.rthk.hk/rthk/en/'
FEED_URL = 'https://news.rthk.hk/sitemap.xml（using sitemap, not RSS）'
LICENSE = 'Copyright belongs to RTHK (Radio Television Hong Kong)及公眾'
LICENSE_NOTE = 'RTHK is Hong Kong SAR Government fully-funded public broadcaster; this feed attributes RTHK and links to originals, for information only.'
PUBLIC_FUND_NOTE = "RTHK is fully funded by Hong Kong taxpayers; this media source uses public funds, aka people's money; therefore, people get to use its contents for non-profit use cases."
TITLE_SUFFIXES = (' - RTHK', '｜RTHK')
NO_IMAGES = False
FETCH_FULLTEXT = False
LOAD_ARTICLE_PAGE = True
OUTPUT_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "feeds", 'rthken' + ".xml")
OUTPUT_MD = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "feeds", 'rthken' + ".md")
OUTPUT_HD_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "feeds", 'rthken' + "_hd.xml")
OUTPUT_MD_HD = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "feeds", 'rthken' + "_hd.md")
LOG_FILE = os.environ.get("LOG_FILE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "output", 'rthken' + ".log"))
HTTP_CACHE_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output", 'rthken' + ".httpcache")
STATE_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output", 'rthken' + ".state.sqlite3")

MAX_ITEMS = int(os.environ.get("MAX_ITEMS", '100'))
HTTP2 = True
TIMEOUT = float(os.environ.get("TIMEOUT", '90'))
MAX_RETRIES = int(os.environ.get("MAX_RETRIES", "3"))
RETRY_BACKOFF = float(os.environ.get("RETRY_BACKOFF", "2"))

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:137.0) Gecko/20100101 Firefox/137.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.6 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:136.0) Gecko/20100101 Firefox/136.0",
]


def _now_str():
    return datetime.now().strftime("%m-%d %H:%M:%S")


_log_lock = threading.Lock()


def log(icon, message):
    line = f"{icon} {_now_str()} │ {message}"
    print(line, flush=True)
    try:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with _log_lock:
            with open(LOG_FILE, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
    except OSError:
        pass


# worker 數偵測（detect_free_threading／detect_cpu_cores／worker_count）已抽去 _concurrency 模組


def _handle_sigterm(signum, frame):
    raise KeyboardInterrupt


def _note_stale(request):
    with stats_lock:
        COUNTERS["stale_served"] += 1
        STALE_URLS.append(str(request.url))


def _cache_status(revalidated, from_cache):
    with stats_lock:
        if revalidated:
            COUNTERS["http_revalidated"] += 1
        elif from_cache:
            COUNTERS["http_from_cache"] += 1


def _build_client(db_suffix=""):
    # hishel（RFC 9111）只存 GET／HEAD；POST（如 Cofacts GraphQL）唔入快取，靠 fetch_with_retry，係刻意設計
    # 客戶端工廠本體喺共用模組 _httpclient.py（強制 revalidate＋stale-on-error＋cache 輪換）
    return _make_client_impl(HTTP_CACHE_DB, db_suffix, TIMEOUT, HTTP2, log, on_stale=_note_stale)


stats_lock = threading.Lock()
IMAGE_RECORDS = []
_IMG_CHOOSE_CACHE = {}
IMAGE_FAILURES = []
STALE_URLS = []
COUNTERS = {"total": 0, "changed": 0, "http_revalidated": 0, "http_from_cache": 0, "stale_served": 0}
_PENDING = {"n": 0}


# 共用引擎（_engine.py）嘅 context：由本腳本常數組裝，集合直接引用全域同一批物件
CTX = EngineCtx(
    slug='rthken', source=SOURCE, site_name=SITE_NAME, source_url=SOURCE_URL,
    license=LICENSE, license_note=LICENSE_NOTE, public_fund_note=PUBLIC_FUND_NOTE,
    title_suffixes=tuple(TITLE_SUFFIXES), no_images=NO_IMAGES,
    fetch_fulltext=FETCH_FULLTEXT, load_article_page=LOAD_ARTICLE_PAGE,
    output_file=OUTPUT_FILE, output_md=OUTPUT_MD,
    output_hd_file=OUTPUT_HD_FILE, output_md_hd=OUTPUT_MD_HD,
    state_db=STATE_DB, max_items=MAX_ITEMS, timeout=TIMEOUT,
    max_retries=MAX_RETRIES, retry_backoff=RETRY_BACKOFF,
    user_agents=tuple(USER_AGENTS), log_fn=log, stats_lock=stats_lock,
    image_records=IMAGE_RECORDS, image_failures=IMAGE_FAILURES,
    counters=COUNTERS, img_choose_cache=_IMG_CHOOSE_CACHE,
    stale_urls=STALE_URLS, pending=_PENDING,
    cache_status_fn=_cache_status,
    client_factory=lambda db_suffix="": _build_client(db_suffix),
)


async def fetch_with_retry(client, url, method="GET", retries=None, **kwargs):
    return await _fetch_impl(
        client, url, method=method, retries=retries,
        max_retries=MAX_RETRIES, user_agents=USER_AGENTS,
        retry_backoff=RETRY_BACKOFF, log_fn=log,
        on_cache_status=_cache_status, **kwargs,
    )




def atomic_write(path, text):
    # 共用實現放喺 feed_clean.atomic_write_text（tmp＋fsync＋os.replace＋失敗清理）
    atomic_write_text(path, text)


STATE_SCHEMA = "CREATE TABLE IF NOT EXISTS processed (url TEXT PRIMARY KEY, title TEXT, first_seen TEXT)"


SITEMAP_URLS = ['https://news.rthk.hk/sitemap.xml']
SITEMAP_CHILD_PATTERN = ''
LINK_PATTERN = 'news\\.rthk\\.hk/rthk/en/component/k2/\\d+-2\\d{7}\\.htm'
EXCLUDE_KEYWORDS = []
MAX_SITEMAP_FILES = int(os.environ.get("MAX_SITEMAP_FILES", "2"))
SORT_POSTS = True
REVERSE_SITEMAP = False


def _extract_sitemap_entries(text):
    pairs = []
    for match in re.finditer(r"<loc>\s*([^<]+?)\s*</loc>\s*(?:<lastmod>\s*([^<]+?)\s*</lastmod>)?", text):
        pairs.append((match.group(1).strip(), (match.group(2) or "").strip()))
    return pairs


def _is_post_url(url):
    if LINK_PATTERN and not re.search(LINK_PATTERN, url):
        return False
    return not any(keyword in url for keyword in EXCLUDE_KEYWORDS)


async def _load_sitemap(client, url):
    resp = await fetch_with_retry(client, url)
    resp.raise_for_status()
    return _extract_sitemap_entries(resp.content.decode("utf-8", "replace"))


async def fetch_items(client):
    posts = {}
    files_used = 0
    for seed in SITEMAP_URLS:
        if files_used >= MAX_SITEMAP_FILES or len(posts) >= MAX_ITEMS:
            break
        try:
            entries = await _load_sitemap(client, seed)
        except Exception as exc:
            log("⚠️", f"sitemap 抓取失敗 {seed}（{type(exc).__name__}: {exc}）")
            continue
        files_used += 1
        children = []
        if SITEMAP_CHILD_PATTERN:
            children = [loc for loc, _ in entries if re.search(SITEMAP_CHILD_PATTERN, loc)]
        if REVERSE_SITEMAP:
            children = list(reversed(children))
        if children:
            log("📡", f"sitemap index 內有 {len(children)} 個子 sitemap")
            for child in children:
                if files_used >= MAX_SITEMAP_FILES or len(posts) >= MAX_ITEMS:
                    break
                try:
                    child_entries = await _load_sitemap(client, child)
                except Exception as exc:
                    log("⚠️", f"子 sitemap 抓取失敗 {child}（{type(exc).__name__}: {exc}）")
                    continue
                files_used += 1
                if REVERSE_SITEMAP:
                    child_entries = list(reversed(child_entries))
                for loc, lastmod in child_entries:
                    if _is_post_url(loc):
                        posts[loc] = lastmod
        else:
            for loc, lastmod in entries:
                if _is_post_url(loc):
                    posts[loc] = lastmod
    def _date_key(pair):
        url, lastmod = pair
        m = re.search(r"(2\d{3})[-/](\d{1,2})[-/](\d{1,2})", url)
        if m:
            return m.group(1) + f"{int(m.group(2)):02d}" + f"{int(m.group(3)):02d}"
        m = re.search(r"(?<!\d)(2\d{3})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)", url)
        if m:
            return m.group(1) + m.group(2) + m.group(3)
        m = re.search(r"(?<!\d)(2\d{3})[-/](\d{1,2})(?!\d)", url)
        if m:
            return m.group(1) + f"{int(m.group(2)):02d}" + "00"
        return re.sub(r"\D", "", lastmod)[:8]

    if SORT_POSTS:
        ranked = sorted(posts.items(), key=_date_key, reverse=True)
    else:
        ranked = list(posts.items())
    links = [url for url, _ in ranked]
    log("📡", f"sitemap 共搵到 {len(links)} 篇文章（用咗 {files_used} 個 sitemap 檔）")
    fallback_pub = {}
    if not links and FEED_URL:
        log("⚠️", f"sitemap 抓唔到任何文章，改用 RSS 後備：{FEED_URL}")
        try:
            resp = await fetch_with_retry(client, FEED_URL)
            resp.raise_for_status()
            for match in re.finditer(r"<item\b[^>]*>(.*?)</item>", resp.content.decode("utf-8", "replace"), re.S | re.I):
                block = match.group(1)
                m = re.search(r"<link>\s*([^<]+?)\s*</link>", block, re.I)
                if not m:
                    m = re.search(r"<guid[^>]*>\s*([^<]+?)\s*</guid>", block, re.I)
                if not m:
                    continue
                url = m.group(1).strip().replace("<![CDATA[", "").replace("]]>", "").strip()
                if _is_post_url(url) and url not in links:
                    links.append(url)
                    pm = re.search(r"<pubDate>\s*([^<]+?)\s*</pubDate>", block, re.I)
                    fallback_pub[url] = pm.group(1).strip() if pm else ""
            log("ℹ️", f"RSS 後備搵到 {len(links)} 篇文章")
        except Exception as exc:
            log("⚠️", f"RSS 後備都失敗（{type(exc).__name__}: {exc}）")
    by_url = dict(ranked)
    by_url.update(fallback_pub)
    return [_item("", url, _parse_date(by_url.get(url, ""))) for url in links[:MAX_ITEMS]]



def _item(title, link, published=None, author="", content_html="", summary=""):
    return _make_item_impl(CTX, title, link, published, author, content_html, summary)


def _strip_title_suffix(t):
    return _strip_title_impl(CTX, t)


def _is_junk_text(t):
    return _is_junk_text_impl(t)


def parse_feed(raw_bytes):
    return _parse_feed_impl(CTX, raw_bytes)


def _extract_published(soup, url):
    return _extract_published_impl(CTX, soup, url)


def _video_thumbnail_html(soup, page_url=""):
    return _video_thumbnail_impl(CTX, soup, page_url)


async def fetch_article_page(client, url):
    return await _fetch_article_page_impl(CTX, client, url)


async def process_item(client, item):
    return await _process_item_impl(CTX, client, item)


async def optimize_item_images(client, item, width=800, fixed_q=None, record_stats=True):
    return await _optimize_impl(CTX, client, item, width=width, fixed_q=fixed_q, record_stats=record_stats)


def build_feed(items, hd=False):
    return _build_feed_impl(CTX, items, hd=hd)


def build_markdown(items, hd=False):
    return _build_markdown_impl(CTX, items, hd=hd)


def print_image_stats(records, failures):
    return _print_stats_impl(CTX, records, failures)


def state_load_seen():
    return _state_load_impl(CTX)


def state_mark_processed(pairs):
    return _state_mark_impl(CTX, pairs)


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    signal.signal(signal.SIGTERM, _handle_sigterm)
    try:
        return _run_impl(CTX, fetch_items)
    except KeyboardInterrupt:
        log("🛑", "收到中斷訊號，結束")
        sys.stdout.flush()
        os._exit(130)


if __name__ == "__main__":
    sys.exit(main())
