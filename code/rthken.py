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

try:
    import hishel
    from hishel.httpx import AsyncCacheClient, AsyncCacheTransport
    HESHEL_AVAILABLE = True
except Exception:
    HESHEL_AVAILABLE = False

from rss_imageopt import normalize_original_url, optimize_image_quality, strip_image_transforms, wsrv_base_url, wsrv_base_url_raw
from feed_clean import atomic_write_text, clean_article_html, clean_text_line, clean_title, dedup_items, dedupe_by_link, filter_substance, md_url_encode, unescape_feed_xml, unescape_text_deep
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


class _AlwaysRevalidateTransport(httpx.AsyncBaseTransport):
    def __init__(self, next_transport):
        self.next_transport = next_transport

    async def handle_async_request(self, request):
        response = await self.next_transport.handle_async_request(request)
        cache_control = response.headers.get("Cache-Control", "")
        if "no-store" not in cache_control:
            response.headers["Cache-Control"] = "max-age=0, must-revalidate"
        return response


_STALE_FALLBACK_STATUS = (403, 429, 500, 502, 503, 504)


class _StaleOnFailTransport(httpx.AsyncBaseTransport):
    """Serve the newest cached entry when the origin is down, refused, or erroring."""

    def __init__(self, next_transport, storage):
        self.next_transport = next_transport
        self.storage = storage

    async def _serve_stale(self, request):
        try:
            key = hashlib.sha256(("RFC " + str(request.url)).encode()).hexdigest()
            entries = [e for e in await self.storage.get_entries(key) if e.request.method == request.method]
            if not entries:
                return None
            entry = max(entries, key=lambda e: str(e.response.headers.get("date", "")))
            chunks = []
            async for chunk in entry.response.stream:
                chunks.append(chunk)
            body = b"".join(chunks)
            headers = [(k.encode(), v.encode()) for k in entry.response.headers for v in entry.response.headers.get_list(k) or []]
            resp = httpx.Response(status_code=entry.response.status_code, headers=headers, content=body)
            resp.extensions["served_stale"] = True
            return resp
        except Exception:
            return None

    def _note_stale(self, request):
        with stats_lock:
            COUNTERS["stale_served"] += 1
            STALE_URLS.append(str(request.url))

    async def handle_async_request(self, request):
        try:
            response = await self.next_transport.handle_async_request(request)
        except httpx.HTTPError:
            stale = await self._serve_stale(request)
            if stale is not None:
                self._note_stale(request)
                return stale
            raise
        if response.status_code in _STALE_FALLBACK_STATUS:
            stale = await self._serve_stale(request)
            if stale is not None:
                await response.aclose()
                self._note_stale(request)
                return stale
        return response


_CACHE_WARNED = {"done": False}


def _warn_cache_off(message):
    # 每個 process 只出聲一次，唔會俾每條 worker thread 洗版
    if not _CACHE_WARNED["done"]:
        _CACHE_WARNED["done"] = True
        log("⚠️", message)


def _rotate_cache_if_oversized(db_path):
    """hishel 過期條目唔自動清，DB 會無限大；超過上限就成個輪換重建（內容靠 revalidate 保鮮，刪快取唔影響正確性）。"""
    try:
        limit = int(os.environ.get("HTTP_CACHE_MAX_BYTES", str(128 * 1024 * 1024)))
    except ValueError:
        limit = 128 * 1024 * 1024
    try:
        if limit > 0 and os.path.exists(db_path) and os.path.getsize(db_path) > limit:
            for suffix in ("", "-wal", "-shm"):
                try:
                    os.remove(db_path + suffix)
                except OSError:
                    pass
            log("🧹", f"httpcache 超過 {limit // (1024 * 1024)} MB 已輪換重建：{os.path.basename(db_path)}")
    except Exception:
        pass


def _build_client(db_suffix=""):
    # hishel（RFC 9111）只存 GET／HEAD；POST（如 Cofacts GraphQL）唔入快取，靠 fetch_with_retry，係刻意設計
    if not HESHEL_AVAILABLE:
        _warn_cache_off("hishel 未安裝，今輪無 HTTP 快取（裝返 requirements.txt 即恢復）")
        return httpx.AsyncClient(http2=HTTP2, follow_redirects=True, timeout=TIMEOUT)
    try:
        _rotate_cache_if_oversized(HTTP_CACHE_DB + db_suffix + ".sqlite3")
        storage = hishel.AsyncSqliteStorage(database_path=HTTP_CACHE_DB + db_suffix + ".sqlite3", default_ttl=86400)
        cache_transport = AsyncCacheTransport(
            next_transport=_AlwaysRevalidateTransport(
                httpx.AsyncHTTPTransport(
                    http2=HTTP2,
                    limits=httpx.Limits(max_connections=100, max_keepalive_connections=50),
                )
            ),
            storage=storage,
            rfc=hishel.CacheOptions(allow_stale=True, shared=False),
        )
        return AsyncCacheClient(transport=_StaleOnFailTransport(cache_transport, storage), timeout=TIMEOUT, follow_redirects=True)
    except Exception as exc:
        _warn_cache_off(f"hishel 初始化失敗，今輪無 HTTP 快取：{type(exc).__name__}: {exc}")
        return httpx.AsyncClient(http2=HTTP2, follow_redirects=True, timeout=TIMEOUT)


stats_lock = threading.Lock()
IMAGE_RECORDS = []
_IMG_CHOOSE_CACHE = {}
IMAGE_FAILURES = []
STALE_URLS = []
COUNTERS = {"total": 0, "changed": 0, "http_revalidated": 0, "http_from_cache": 0, "stale_served": 0}
_PENDING = {"n": 0}


def _parse_date(raw):
    if not raw:
        return None
    raw = raw.strip()
    if raw.isdigit():
        # 純數字緊湊日期（RTHK livetime 202612092219 之類）要優先行 strptime，
        # parsedate_to_datetime 會將佢誤讀成另一時間；按位數揀格式，
        # 因為 strptime 會寬鬆將 12 位字串錯拆做 %H%M%S
        fmt = {14: "%Y%m%d%H%M%S", 12: "%Y%m%d%H%M", 8: "%Y%m%d"}.get(len(raw))
        if fmt:
            try:
                return datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                pass
    try:
        dt = parsedate_to_datetime(raw)
        if dt:
            # 無時區嘅解析結果補 UTC，否則 build_feed 會當冇日期丟棄
            return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
    except Exception:
        pass
    # JST+0900 類「時區縮寫+offset」格式（NHK JSON-LD）：標準 parser 都唔認縮寫，
    # 剝走縮寫、offset 補冒號再試；唔修會跌落正文日期線 fallback 撞中內文歷史日期（1996 年事件）
    norm = re.sub(r"\s*([A-Z]{2,5})([+-]\d{2}:?\d{2}(?::\d{2})?)\s*$", r"\2", raw)
    norm = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", norm)
    if norm != raw:
        try:
            dt = datetime.fromisoformat(norm.replace("Z", "+00:00"))
            return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
        except Exception:
            pass
    # 淨縮寫冇 offset：只認無歧義嘅亞洲時區縮寫（CST 有歧義唔好亂估）
    m_abbr = re.match(r"^(\d{4}-\d{1,2}-\d{1,2})[T ](\d{1,2}:\d{2}(?::\d{2})?)\s+([A-Z]{2,5})$", raw)
    _TZ_ABBR = {"JST": "+09:00", "KST": "+09:00", "UTC": "+00:00", "GMT": "+00:00"}
    if m_abbr and m_abbr.group(3) in _TZ_ABBR:
        try:
            dt = datetime.fromisoformat(m_abbr.group(1) + "T" + m_abbr.group(2) + _TZ_ABBR[m_abbr.group(3)])
            return dt
        except Exception:
            pass
    raw = re.sub(r"(\d)\s+(年|月|日)", r"\1\2", raw)
    raw = re.sub(r"(年|月)\s+(\d)", r"\1\2", raw)
    m_cn = re.search(r"((?:19|20)\d\d)年([一二三四五六七八九十]{1,3})月(\d{1,2})日", raw)
    if m_cn:
        cn_months = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "十一": 11, "十二": 12}
        if m_cn.group(2) in cn_months:
            t_m = re.search(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", raw[m_cn.end():])
            hh, mm, ss = (int(t_m.group(1)), int(t_m.group(2)), int(t_m.group(3) or 0)) if t_m else (0, 0, 0)
            try:
                return datetime(int(m_cn.group(1)), cn_months[m_cn.group(2)], int(m_cn.group(3)), hh, mm, ss, tzinfo=timezone.utc)
            except ValueError:
                pass
    for fmt in (
        "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M",
        "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y",
        "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y/%m/%d",
        "%d %b %Y %H:%M:%S %z", "%d %b %Y %H:%M", "%d %b %Y",
        "%B %d, %Y %H:%M", "%B %d, %Y",
        "%d/%m/%Y %I:%M:%S %p", "%d/%m/%Y %I:%M %p",
        "%Y-%m-%d %I:%M:%S %p", "%Y-%m-%d %I:%M %p",
        "%Y%m%d%H%M%S", "%Y%m%d%H%M", "%Y%m%d",
    ):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


async def fetch_with_retry(client, url, method="GET", retries=None, **kwargs):
    last_err = None
    total_attempts = retries if retries is not None else MAX_RETRIES
    _extra_headers = kwargs.pop("headers", None)
    for attempt in range(1, total_attempts + 1):
        headers = {
            "User-Agent": USER_AGENTS[(attempt - 1) % len(USER_AGENTS)],
            "Accept-Language": "zh-Hant,zh-HK;q=0.9,zh-TW;q=0.8,en;q=0.7",
        }
        if _extra_headers:
            headers.update(_extra_headers)
        try:
            if method == "GET":
                resp = await client.get(url, headers=headers, **kwargs)
            else:
                resp = await client.post(url, headers=headers, **kwargs)
            if resp.status_code in (403, 429, 500, 502, 503, 504, 520, 521, 522, 523, 525):
                raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
            try:
                status = resp.extensions.get("caching")
                if status:
                    if isinstance(status, dict):
                        revalidated = bool(status.get("revalidated"))
                        from_cache = bool(status.get("from_cache"))
                    else:
                        revalidated = bool(getattr(status, "revalidated", False))
                        from_cache = bool(getattr(status, "from_cache", False))
                    if revalidated:
                        with stats_lock:
                            COUNTERS["http_revalidated"] += 1
                    elif from_cache:
                        with stats_lock:
                            COUNTERS["http_from_cache"] += 1
            except Exception:
                pass
            return resp
        except Exception as exc:
            last_err = exc
            wait = RETRY_BACKOFF * attempt
            log("🔁", f"第 {attempt}/{total_attempts} 次重試 {url}（{type(exc).__name__}: {exc}），{wait:.0f} 秒後再試")
            await asyncio.sleep(wait)
    raise last_err


def _jina_headers():
    # Jina Reader 匿名由部分機房出口會撞 401；有 key 嗰陣帶 Authorization（環境變數 JINA_API_KEY）
    key = os.environ.get("JINA_API_KEY", "")
    return {"Authorization": "Bearer " + key} if key else None


_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SITEKIT_TEXT_RE = re.compile(r"^\[?googlesitekit[-a-z0-9_]*\]?$", re.IGNORECASE)


def _strip_title_suffix(t):
    return clean_title(t, "'rthken'", TITLE_SUFFIXES, SITE_NAME, SOURCE)


def _is_junk_text(t):
    return bool(_SITEKIT_TEXT_RE.match(t.strip()))


def _item(title, link, published=None, author="", content_html="", summary=""):
    author = _CTRL_CHARS_RE.sub("", author).strip()
    if author.startswith("http"):
        author = ""
    content_html = clean_article_html('rthken', _CTRL_CHARS_RE.sub("", content_html or ""))
    return {
        "title": _strip_title_suffix(unescape_text_deep(_CTRL_CHARS_RE.sub("", title.strip()))) or link,
        "link": link,
        "published": published,
        "author": author,
        "content_html": content_html,
        "summary": unescape_text_deep(_CTRL_CHARS_RE.sub("", summary or "")),
    }


def parse_feed(raw_bytes):
    root = ET.fromstring(raw_bytes)
    items = []
    if root.tag.rstrip().endswith("RDF"):
        rss_ns = "{http://purl.org/rss/1.0/}"
        for entry in root.findall(rss_ns + "item"):
            title = (entry.findtext(rss_ns + "title", "") or "").strip()
            link = (entry.findtext(rss_ns + "link", "") or "").strip()
            published = _parse_date(entry.findtext("{http://purl.org/dc/elements/1.1/}date", "") or "")
            content = (entry.findtext("{http://purl.org/rss/1.0/modules/content/}encoded", "") or "").strip()
            summary = (entry.findtext(rss_ns + "description", "") or "").strip()
            items.append(_item(title, link, published, "", content, summary))
        return items
    if root.tag.rstrip().endswith("feed"):
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        for entry in root.findall("atom:entry", ns):
            title = (entry.findtext("atom:title", "", ns) or "").strip()
            link = ""
            for lnk in entry.findall("atom:link", ns):
                if lnk.get("rel") in (None, "alternate"):
                    link = lnk.get("href", "")
                    break
            content = entry.findtext("atom:content", "", ns) or ""
            summary = entry.findtext("atom:summary", "", ns) or ""
            published = _parse_date(entry.findtext("atom:published", "", ns) or entry.findtext("atom:updated", "", ns))
            author_el = entry.find("atom:author/atom:name", ns)
            author = author_el.text.strip() if author_el is not None and author_el.text else ""
            items.append(_item(title, link, published, author, content.strip(), summary.strip()))
        return items
    channel = root.find("channel")
    if channel is None:
        raise ValueError("找不到 channel／entry，不是有效的 RSS/ATOM feed")
    for entry in channel.findall("item"):
        title = entry.findtext("title", "") or ""
        link = (entry.findtext("link", "") or "").strip()
        if not link:
            guid = (entry.findtext("guid", "") or "").strip()
            if guid.startswith("http"):
                link = guid
        published = _parse_date(entry.findtext("pubDate", "") or entry.findtext("{http://purl.org/dc/elements/1.1/}date", ""))
        author = (entry.findtext("{http://purl.org/dc/elements/1.1/}creator", "") or entry.findtext("author", "") or "").strip()
        content = (entry.findtext("{http://purl.org/rss/1.0/modules/content/}encoded", "") or "").strip()
        summary = (entry.findtext("description", "") or "").strip()
        items.append(_item(title, link, published, author, content, summary))
    return items


JUNK_IMAGE_MARKERS = (
    "unslider", "/media/system/", "prev.png", "next.png",
    "spacer.gif", "blank.gif", "pixel.gif", "/icons/", "tracking",
)


def _is_junk_image_url(src):
    s = (src or "").lower()
    return any(marker in s for marker in JUNK_IMAGE_MARKERS)


def _img_src(el):
    for attr in ("src", "data-src", "data-url", "data-original"):
        src = (el.get(attr) or "").strip()
        if src and not src.startswith("data:"):
            if "${" in src:
                src = re.sub(r"\$\{[^}]*\}", "605", src)
            if src.startswith("//"):
                src = "https:" + src
            return src
    return ""


def _clean_soup_for_content(soup):
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "iframe", "noscript", "button"]):
        tag.decompose()
    for tag in soup.select("[class*='googlesitekit'], [id*='googlesitekit']"):
        tag.decompose()
    for el in list(soup.find_all("img")):
        if _is_junk_image_url(_img_src(el)):
            el.decompose()
    for el in list(soup.find_all(string=True)):
        if re.match(r"^\w[\w ]{0,30}:\s*https?://\S+$", str(el).strip()):
            el.extract()
    return soup


def _pick_content_node(soup):
    candidates = []
    for selector in ("div[class*='post-content']", "div[class*='entry-content']", "div[class*='theme-post-content']", "article", "main"):
        try:
            candidates.extend(soup.select(selector))
        except Exception:
            continue
    if not candidates:
        return soup.body or soup
    return max(candidates, key=lambda el: len(el.get_text(" ", strip=True)))


def _extract_content_html(soup):
    if NO_IMAGES:
        for img_tag in soup.find_all("img"):
            img_tag.decompose()
    node = _pick_content_node(_clean_soup_for_content(soup))
    paras = []
    seen_srcs = set()
    for el in node.find_all(["p", "img"]):
        if getattr(el, "name", "") == "img":
            src = _img_src(el)
            if not src or src.startswith("data:") or src in seen_srcs:
                continue
            if not src.startswith("http"):
                continue
            seen_srcs.add(src)
            alt_txt = re.sub(r"[\[\]]", "", (el.get("alt") or "").strip())
            alt_attr = (' alt="' + html_mod.escape(alt_txt, quote=True) + '"') if alt_txt else ""
            paras.append('<p><img src="' + html_mod.escape(src, quote=True) + '"' + alt_attr + ' /></p>')
            continue
        text = unescape_text_deep(el.get_text(" ", strip=True))
        if len(text) >= 20 and not _is_junk_text(text):
            paras.append("<p>" + html_mod.escape(text) + "</p>")

    def _total_text(chunks):
        return sum(len(re.sub(r"<[^>]+>", "", chunk)) for chunk in chunks)

    if _total_text(paras) < 400:
        paras = []
        seen_srcs = set()
        seen_texts = set()
        for el in node.find_all(True):
            name = getattr(el, "name", "")
            if name == "img":
                src = _img_src(el)
                if not src or src.startswith("data:") or src in seen_srcs:
                    continue
                if not src.startswith("http"):
                    continue
                seen_srcs.add(src)
                alt_txt = re.sub(r"[\[\]]", "", (el.get("alt") or "").strip())
                alt_attr = (' alt="' + html_mod.escape(alt_txt, quote=True) + '"') if alt_txt else ""
                paras.append('<p><img src="' + html_mod.escape(src, quote=True) + '"' + alt_attr + ' /></p>')
                continue
            direct = "".join(el.find_all(string=True, recursive=False)).strip()
            direct = re.sub(r"\s+", " ", direct)
            direct = unescape_text_deep(direct)
            if len(direct) >= 20 and direct not in seen_texts and not _is_junk_text(direct):
                seen_texts.add(direct)
                paras.append("<p>" + html_mod.escape(direct) + "</p>")
    return "\n".join(paras)


def _og_text(soup, prop):
    tag = soup.find("meta", attrs={"property": prop})
    if tag is None:
        tag = soup.find("meta", attrs={"name": prop})
    return (tag.get("content") or "").strip() if tag else ""


def _extract_published(soup, url):
    parsed = _parse_date(_og_text(soup, "article:published_time"))
    if parsed:
        return parsed
    time_tag = soup.find("time")
    if time_tag:
        parsed = _parse_date(time_tag.get("datetime") or time_tag.get_text(strip=True))
        if parsed:
            return parsed
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json_mod.loads(script.string or "")
        except Exception:
            continue
        if isinstance(data, dict):
            parsed = _parse_date(data.get("datePublished") or "")
            if parsed:
                return parsed
    for script in soup.find_all("script"):
        text = script.string or ""
        if "datePublished" not in text:
            continue
        m = re.search(r'"datePublished"\s*:\s*"([^"]+)"', text)
        if m:
            parsed = _parse_date(m.group(1))
            if parsed:
                return parsed
    # 站方自訂日期 meta（RTHK livetime=YYYYMMDDHHMM 等）
    for meta_name in ("livetime", "date", "publishdate", "pubdate", "published_at"):
        parsed = _parse_date(_og_text(soup, meta_name))
        if parsed:
            if meta_name == "livetime":
                # RTHK livetime 係香港時間（UTC+8）牆上時間，要標返 +08:00 先係正確時刻
                parsed = parsed.replace(tzinfo=timezone(timedelta(hours=8)))
            return parsed
    # class 含 date 嘅元素（VOV 嗰種「星期三, 18:56, 09/12/2026」）
    for el in soup.find_all(True, class_=re.compile(r"date", re.I)):
        txt = el.get_text(" ", strip=True)
        m = re.search(r"\d{1,2}/\d{1,2}/\d{4}(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?|\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?", txt)
        if m:
            parsed = _parse_date(m.group(0))
            if parsed:
                return parsed
    # URL 入面嘅緊湊日期（NHK /20261207de.../ 嗰種）優先過正文日期線：
    # 正文第一個完整日期好可能係內文提到嘅歷史事件日期（例：NHK 文章內文「1996年12月7日被列為世界遺產」）
    url_compact = re.search(r"[-_/]((?:19|20)\d\d)(\d\d)(\d\d)(?:[_\-./a-zA-Z]|$)", url)
    if url_compact:
        try:
            return datetime(int(url_compact.group(1)), int(url_compact.group(2)), int(url_compact.group(3)), tzinfo=timezone.utc)
        except ValueError:
            pass
    # 正文開頭嘅撰稿日期線（例如「金边2026年12月8日」）
    head_text = " ".join(p.get_text(" ", strip=True) for p in soup.find_all("p")[:8])
    head_text = re.sub(r"(\d)\s+(年|月|日)", r"\1\2", head_text)
    head_text = re.sub(r"(年|月)\s+(\d)", r"\1\2", head_text)
    m = re.search(r"((?:19|20)\d\d)年(\d{1,2})月(\d{1,2})日", head_text)
    if m:
        try:
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=timezone.utc)
        except ValueError:
            pass
    h1_tag = soup.find("h1")
    if h1_tag and h1_tag.parent:
        scope_text = h1_tag.parent.get_text(" ", strip=True)[:800]
        scope_text = re.sub(r"(\d)\s+(年|月|日)", r"\1\2", scope_text)
        scope_text = re.sub(r"(年|月)\s+(\d)", r"\1\2", scope_text)
        for cand in re.findall(r"\d{4}年[一二三四五六七八九十]{1,3}月\d{1,2}日(?:\s*\d{1,2}:\d{2})?|\d{1,2}/\d{1,2}/\d{4}(?:\s+\d{1,2}:\d{2})?|\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[ T]\d{1,2}:\d{2})?", scope_text):
            parsed = _parse_date(cand)
            if parsed:
                return parsed
    url_date = re.search(r"/(2\d{3})/(\d{1,2})/", url)
    if url_date:
        try:
            return datetime(int(url_date.group(1)), int(url_date.group(2)), 1, tzinfo=timezone.utc)
        except ValueError:
            pass
    return None


async def fetch_fulltext_html(client, url):
    try:
        resp = await fetch_with_retry(client, url)
        resp.raise_for_status()
    except Exception as exc:
        log("⚠️", f"抓取全文失敗 {url}（{type(exc).__name__}: {exc}），改用 feed 內容")
        return ""
    soup = BeautifulSoup(resp.content, "lxml")
    full = _extract_content_html(soup)
    if len(full) < 400:
        return ""
    return full


def _video_thumbnail_html(soup, page_url=""):
    for iframe in soup.find_all("iframe"):
        mm = re.search(r"(?:youtube(?:-nocookie)?\.com/embed/|youtu\.be/)([\w-]{6,20})", iframe.get("src") or "")
        if mm:
            return '<p><img src="https://i.ytimg.com/vi/' + mm.group(1) + '/hqdefault.jpg" /></p>'
    video_tag = soup.find("video", attrs={"poster": True})
    if video_tag:
        poster = (video_tag.get("poster") or "").strip()
        if poster:
            if page_url:
                poster = urljoin(page_url, poster)
            if poster.startswith("http"):
                return '<p><img src="' + html_mod.escape(poster, quote=True) + '" /></p>'
    og_video_thumb = _og_text(soup, "og:video:image")
    if og_video_thumb.startswith("http"):
        return '<p><img src="' + html_mod.escape(og_video_thumb, quote=True) + '" /></p>'
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json_mod.loads(script.string or "")
        except Exception:
            continue
        for obj in (data if isinstance(data, list) else [data]):
            if isinstance(obj, dict) and obj.get("thumbnailUrl"):
                tu = obj["thumbnailUrl"]
                tu = tu[0] if isinstance(tu, list) and tu else tu
                if isinstance(tu, str) and tu.startswith("http"):
                    return '<p><img src="' + html_mod.escape(tu, quote=True) + '" /></p>'
    return ""


async def _fetch_article_page_direct(client, url):
    try:
        resp = await fetch_with_retry(client, url)
        resp.raise_for_status()
    except Exception as exc:
        log("⚠️", f"抓取文章頁失敗 {url}（{type(exc).__name__}: {exc}）")
        return None
    soup = BeautifulSoup(resp.content, "lxml")
    title = _og_text(soup, "og:title")
    if not title:
        h1_tag = soup.find("h1")
        if h1_tag:
            title = h1_tag.get_text(" ", strip=True)
    if not title and soup.title is not None:
        title = _strip_title_suffix(soup.title.get_text(strip=True))
    title = title or url
    description = _og_text(soup, "og:description")
    author = _og_text(soup, "article:author")
    published = _extract_published(soup, url)
    vt_html = "" if NO_IMAGES else _video_thumbnail_html(soup, url)
    body = _extract_content_html(soup)
    if not NO_IMAGES and "<img" not in body:
        # 文章有片、有片縮圖、正文冇圖 → 用片縮圖做文章圖（優先過 og:image）
        if vt_html:
            body = vt_html + body
        else:
            og_image = _og_text(soup, "og:image")
            if og_image:
                body = '<p><img src="' + html_mod.escape(og_image, quote=True) + '" /></p>' + body
    summary = re.sub(r"\s+", " ", description or "").strip()
    if summary and len(summary) >= 20 and not _is_junk_text(summary):
        summary_probe = re.sub(r"\s+", "", summary)[:40]
        if summary_probe and summary_probe not in re.sub(r"\s+", "", body):
            body = "<p>" + html_mod.escape(summary) + "</p>" + body
    return _item(title, url, published, author, body, description)


def _jina_md_to_html(md_text):
    # Jina Reader markdown 轉簡易 HTML：段落／標題／圖片／連結／粗體；其餘當純文字
    blocks = []
    for para in re.split(r"\n\s*\n", md_text):
        para = para.strip()
        if not para:
            continue
        esc = html_mod.escape(" ".join(para.splitlines()), quote=False)
        m_head = re.match(r"^(#{1,6})\s+(.*)$", esc)
        if m_head:
            level = min(len(m_head.group(1)) + 1, 4)
            blocks.append("<h%d>%s</h%d>" % (level, m_head.group(2), level))
            continue

        def _img_repl(mm):
            alt = html_mod.unescape(mm.group(1)).strip()
            alt_attr = (' alt="' + html_mod.escape(alt, quote=True) + '"') if alt else ""
            return '<img src="' + mm.group(2) + '"' + alt_attr + ">"

        esc = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", _img_repl, esc)
        esc = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', esc)
        esc = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", esc)
        blocks.append("<p>" + esc + "</p>")
    return "\n".join(blocks)


async def _fetch_article_via_jina(client, url):
    # 文章頁後備：來源封機房出口（Belta 503 實例）嗰陣經 Jina Reader 拎 markdown；
    # 標題／發布時間用 Jina 頭資訊（Title:/Published Time:），正文轉簡易 HTML 行返 pipeline
    if os.environ.get("JINA_FALLBACK", "1") == "0":
        return None
    try:
        resp = await fetch_with_retry(client, "https://r.jina.ai/" + url, retries=1, headers=_jina_headers())
        resp.raise_for_status()
        text = resp.text or ""
    except Exception as exc:
        log("⚠️", f"Jina 文章後備失敗 {url}（{type(exc).__name__}: {exc}）")
        return None
    if "Markdown Content:" in text:
        head, body_md = text.split("Markdown Content:", 1)
    else:
        head, body_md = text, text
    body_md = re.sub(r"^((Title|URL Source|Final URL|Published Time):[^\n]*\n)+", "", body_md)
    m_title = re.search(r"^Title:\s*(.+)$", head, re.M)
    m_pub = re.search(r"^Published Time:\s*(.+)$", head, re.M)
    title = _strip_title_suffix(m_title.group(1).strip()) if m_title else url
    published = _parse_date(m_pub.group(1).strip()) if m_pub else None
    body = _jina_md_to_html(body_md)
    if not body:
        return None
    log("🔁", f"文章頁經 Jina 後備取得：{url}")
    return _item(title, url, published, "", body, "")


_DIRECT_FAIL_COUNTS = {}


async def fetch_article_page(client, url):
    host = urlsplit(url).netloc
    if _DIRECT_FAIL_COUNTS.get(host, 0) >= 3 and os.environ.get("JINA_FALLBACK", "1") != "0":
        # 同一主機直連連續失敗三次：唔好每篇再燒 3 次重試（CI 600 秒上限），直行 Jina
        return await _fetch_article_via_jina(client, url)
    item = await _fetch_article_page_direct(client, url)
    if item is not None and item["content_html"]:
        _DIRECT_FAIL_COUNTS[host] = 0
        return item
    _DIRECT_FAIL_COUNTS[host] = _DIRECT_FAIL_COUNTS.get(host, 0) + 1
    jina_item = await _fetch_article_via_jina(client, url)
    return jina_item if jina_item is not None else item


async def process_item(client, item):
    if LOAD_ARTICLE_PAGE and len(item["content_html"]) < 400:
        page = await fetch_article_page(client, item["link"])
        if page:
            keep_pub = item.get("published")
            item.update(page)
            if item.get("published") is None and keep_pub is not None:
                item["published"] = keep_pub
        else:
            with stats_lock:
                IMAGE_FAILURES.append({
                    "url": item["link"],
                    "article": item["title"][:60] if item["title"] != item["link"] else "(未取得標題)",
                    "category": "",
                    "reason": "文章頁抓取失敗（列表來源）",
                    "error": "",
                })
    if FETCH_FULLTEXT and len(item["content_html"]) < 400:
        full = await fetch_fulltext_html(client, item["link"])
        if full:
            item["content_html"] = full
    if len(item["content_html"] or "") < 400 and ("<p" in (item.get("summary") or "") or "<img" in (item.get("summary") or "")):
        # 有啲 feed 冇 content:encoded，全文 HTML 放喺 description（summary）：
        # 提升做正文先行清理同圖片優化，唔好等到組 feed 後備路徑先原封塞入去
        promoted = clean_article_html('rthken', item["summary"])
        if len(promoted) > len(item["content_html"] or ""):
            item["content_html"] = promoted
    orig_content = item["content_html"]
    await optimize_item_images(client, item)
    sd_content = item["content_html"]
    if NO_IMAGES or "<img" not in (orig_content or ""):
        item["content_hd"] = sd_content
    else:
        # 高清版：由原圖重新以固定 w=1200、q=75 處理；單張失敗就用返省流版張圖
        item["content_html"] = orig_content
        await optimize_item_images(client, item, width=1200, fixed_q=75, record_stats=False)
        item["content_hd"] = _merge_hd_fallback(item["content_html"], sd_content)
        item["content_html"] = sd_content


def _image_identity(src):
    parts = urlsplit(strip_image_transforms(src))
    return (parts.netloc.lower().removeprefix("www."), parts.path)


def _merge_hd_fallback(hd_html, sd_html):
    # 高清版個別圖失敗（仲係原圖 URL）就用返省流版張圖；兩邊圖順序一致（同一批原圖、同一去重）
    if not hd_html or not sd_html:
        return hd_html
    hd_soup = BeautifulSoup(hd_html, "lxml")
    sd_soup = BeautifulSoup(sd_html, "lxml")
    hd_imgs = [t for t in hd_soup.find_all("img") if (t.get("src") or "").startswith("http")]
    sd_imgs = [t for t in sd_soup.find_all("img") if (t.get("src") or "").startswith("http")]
    for hd_img, sd_img in zip(hd_imgs, sd_imgs):
        hd_src = hd_img.get("src") or ""
        sd_src = sd_img.get("src") or ""
        if hd_src != sd_src and not any(m in hd_src for m in ("wsrv.nl", "weserv", "i3.wp.com")) and any(m in sd_src for m in ("wsrv.nl", "weserv", "i3.wp.com")):
            hd_img["src"] = sd_src
    return str(hd_soup)


async def optimize_item_images(client, item, width=800, fixed_q=None, record_stats=True):
    body = item["content_html"]
    if not body:
        return
    if NO_IMAGES:
        soup = BeautifulSoup(body, "lxml")
        for img_tag in soup.find_all("img"):
            img_tag.decompose()
        item["content_html"] = str(soup)
        return
    soup = BeautifulSoup(body, "lxml")
    semaphore = asyncio.Semaphore(4)
    tasks = []
    seen_image_ids = set()

    async def process_img(img, src):
        dead = False
        async with semaphore:
            original = normalize_original_url(src)
            # 跨文章快取同一原圖嘅揀圖結果（banner/logo 逐篇重試三級候選太慢，Belta 曾因此逾時）
            cache_key = (_image_identity(src), width, fixed_q)
            cached = _IMG_CHOOSE_CACHE.get(cache_key)
            if cached is not None:
                chosen, dead = cached
            else:
                log("🖼️", f"嘗試處理圖片（{'高清' if fixed_q else '省流'}）：{original}（文章：{item['title'][:40]}）")
                chosen = await optimize_image_quality(
                    client,
                    wsrv_base_url(original, width),
                    article=item["title"][:60],
                    records=IMAGE_RECORDS if record_stats else None,
                    failures=None,
                    lock=stats_lock,
                    width=width,
                    fixed_q=fixed_q,
                    original_url=original,
                )
                if chosen is None:
                    chosen = await optimize_image_quality(
                        client,
                        wsrv_base_url_raw(original, width),
                        article=item["title"][:60],
                        records=IMAGE_RECORDS if record_stats else None,
                        failures=IMAGE_FAILURES if record_stats else None,
                        lock=stats_lock,
                        width=width,
                        fixed_q=fixed_q,
                        original_url=original,
                    )
                    if chosen is None:
                        # 代理候選全部失敗：直接 HEAD 原圖，只有明確 404（原圖已下線）
                        # 先剔除張圖；403／連唔到／405 保留原圖（可能只係對機房 IP 唔友善）。
                        # 爆發式請求可能觸發來源限流回非 404，加 UA 同一次重試避開誤判。
                        for attempt in range(2):
                            try:
                                resp = await client.head(
                                    original, timeout=15, follow_redirects=True,
                                    headers={"User-Agent": USER_AGENTS[attempt % len(USER_AGENTS)]},
                                )
                                if resp.status_code == 404:
                                    dead = True
                                break
                            except Exception as _exc:
                                if attempt == 0:
                                    log("🔁", f"原圖 HEAD 重試（{type(_exc).__name__}）：{original}（{'高清' if fixed_q else '省流'}）")
                                    await asyncio.sleep(2)
                _IMG_CHOOSE_CACHE[cache_key] = (chosen, dead)
        with stats_lock:
            if dead:
                img.decompose()
                log("❌", f"圖片失敗已剔除（原圖404）：{original}（{'高清' if fixed_q else '省流'}）")
                if record_stats:
                    COUNTERS["dead_dropped"] = COUNTERS.get("dead_dropped", 0) + 1
            elif chosen:
                img["src"] = chosen
                img["loading"] = "lazy"
                log("✅", f"圖片成功：{original} → {chosen}（{'高清' if fixed_q else '省流'}）")
                if record_stats:
                    COUNTERS["changed"] += 1
            else:
                log("⚠️", f"圖片所有候選失敗，保留原圖：{original}（{'高清' if fixed_q else '省流'}）")
            if not dead:
                for attr in ("srcset", "sizes"):
                    if img.attrs and attr in img.attrs:
                        del img.attrs[attr]
            if record_stats:
                COUNTERS["total"] += 1

    for img in soup.find_all("img"):
        src = (img.get("src") or img.get("data-src") or "").strip()
        if src.startswith("//"):
            src = "https:" + src
        if src.startswith("data:") or not src.startswith("http"):
            continue
        identity = _image_identity(src)
        if identity in seen_image_ids:
            img.decompose()
            continue
        seen_image_ids.add(identity)
        tasks.append(process_img(img, src))
    if tasks:
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for r in results:
            if isinstance(r, Exception):
                log("⚠️", f"圖片處理異常（{type(r).__name__}: {r}）")
        item["content_html"] = str(soup)


ITEM_CONCURRENCY = max(4, detect_cpu_cores())


async def _worker_main(worker_index, chunk):
    async with _build_client(f"_t{worker_index}") as client:
        semaphore = asyncio.Semaphore(int(os.environ.get("RSS_ITEM_CONCURRENCY", "") or ITEM_CONCURRENCY))

        async def _process_one(item):
            async with semaphore:
                try:
                    await process_item(client, item)
                except Exception as exc:
                    with stats_lock:
                        IMAGE_FAILURES.append({
                            "url": item["link"],
                            "article": item["title"][:60] or "(未知標題)",
                            "category": "",
                            "reason": "文章處理失敗（全文／圖片階段）",
                            "error": f"{type(exc).__name__}: {exc}",
                        })
                    log("⚠️", f"文章處理失敗 {item['link']}（{type(exc).__name__}: {exc}）")
                with stats_lock:
                    _PENDING["n"] -= 1
                    pending = _PENDING["n"]
                log("⏳", f"剩 {pending} 篇待抓（{SOURCE}）｜{item['title'][:40] or item['link']}")

        await asyncio.gather(*[_process_one(item) for item in chunk])


def _thread_worker(worker_index, chunk):
    asyncio.run(_worker_main(worker_index, chunk))


def print_image_stats(records, failures):
    if records:
        total_original = sum(r["original_size"] for r in records)
        total_final = sum(r["final_size"] for r in records)
        saved = total_original - total_final
        if total_original:
            log("📊", f"圖片 {len(records)} 張：原始 {total_original / 1048576:.2f} MB → 最終 {total_final / 1048576:.2f} MB，總共慳咗 {saved / 1048576:.2f} MB（{saved / total_original * 100:.1f}%）")
        q_counts = {}
        for r in records:
            q_counts[r["final_q"]] = q_counts.get(r["final_q"], 0) + 1
        for q in sorted(q_counts, reverse=True):
            n = q_counts[q]
            log("📊", f"q={q:<3}: {n} 張（{n / len(records) * 100:.2f}%）")
        not_default = [r for r in records if r["final_q"] != 75]
        if not_default:
            log("ℹ️", f"非預設品質（非 q=75）圖片：共 {len(not_default)} 張")
            for i, r in enumerate(not_default[:20], 1):
                log("  ", f"#{i} {r['article'][:40]} ─ q={r['final_q']} ─ {r['final_size'] / 1024:.1f} KB ─ {r.get('original') or '(未知)'} → {r['url']}")
    if failures:
        log("⚠️", f"圖片失敗：共 {len(failures)} 張")
        for i, f in enumerate(failures[:20], 1):
            log("⚠️", f"#{i} {f['article'][:40]} ─ {f['reason']} ─ {f['error'] or ''} ─ {f.get('original') or '(未知)'} → {f['url']}")


def attribution_footer(link):
    parts = [
        '<hr/><p>📄 原文出處：<a href="' + html_mod.escape(link, quote=True) + '">' + SOURCE + "</a><br/>",
        "⚖️ 授權條款：" + html_mod.escape(LICENSE),
    ]
    if LICENSE_NOTE:
        parts.append("<br/>" + LICENSE_NOTE)
    if PUBLIC_FUND_NOTE:
        parts.append("<br/>🏛️ 公帑資助聲明：" + html_mod.escape(PUBLIC_FUND_NOTE))
    parts.append("<br/>本文由程式自動整理轉載，如有出入一律以原文為準。</p>")
    return "".join(parts)


def _latest_pub(items):
    stamps = [it["published"] for it in items if it["published"] and it["published"].tzinfo is not None]
    return max(stamps) if stamps else datetime.now(timezone.utc)


def build_feed(items, hd=False):
    fg = FeedGenerator()
    fg.id(SOURCE_URL)
    fg.title(SOURCE)
    fg.link(href=SOURCE_URL)
    fg.description(SOURCE + " 自動轉載 ─ 授權：" + LICENSE)
    fg.language("zh-Hant")
    fg.generator("rss_sources pipeline")
    for it in items:
        fe = fg.add_entry()
        fe.id(it["link"])
        fe.title(it["title"])
        fe.link(href=it["link"])
        if it["published"] and it["published"].tzinfo is not None:
            fe.published(it["published"])
            fe.updated(it["published"])
        if it["author"]:
            fe.author({"name": it["author"]})
        body = it.get("content_hd") if hd and it.get("content_hd") is not None else it["content_html"]
        if len(body) < 100 and it["summary"]:
            body = "<p>" + it["summary"] + "</p>"
        if not body:
            body = "<p>請到原文閱讀全文。</p>"
        fe.content(body + attribution_footer(it["link"]), type="CDATA")
        if it["summary"]:
            fe.summary(it["summary"])
    return fg


def build_markdown(items, hd=False):
    lines = []
    for idx, it in enumerate(items):
        if idx:
            lines.append("")
            lines.append("---")
        meta = []
        if it["published"] and it["published"].tzinfo is not None:
            meta.append(it["published"].strftime("%Y-%m-%d"))
        if it["author"]:
            meta.append(it["author"])
        lines.append("## " + it["title"])
        if meta:
            lines.append("")
            lines.append("*" + "｜".join(meta) + "*")
        body = it.get("content_hd") if hd and it.get("content_hd") is not None else it["content_html"]
        if len(body) < 100 and it["summary"]:
            body = "<p>" + it["summary"] + "</p>"
        if body:
            soup = BeautifulSoup(body, "lxml")
            emitted = 0
            for el in soup.find_all(["p", "img", "hr"]):
                emitted += 1
                if getattr(el, "name", "") == "hr":
                    lines.append("")
                    lines.append("---")
                elif getattr(el, "name", "") == "img":
                    img_src = (el.get("src") or el.get("data-src") or "").strip()
                    if img_src.startswith("//"):
                        img_src = "https:" + img_src
                    if img_src.startswith("http"):
                        alt_txt = " ".join(re.sub(r"[\[\]]", "", (el.get("alt") or "").strip()).split())
                        lines.append("")
                        # 冇 alt 就唔好加字：出空 alt（![](url)），唔好invent「圖片」呢類假替代文字
                        lines.append("![" + alt_txt + "](" + md_url_encode(img_src) + ")")
                else:
                    text = clean_text_line(el.get_text(" ", strip=True))
                    if text and not _is_junk_text(text):
                        lines.append("")
                        lines.append(text)
            if not emitted:
                # 正文冇 <p>/<img>/<hr>（例如只有 <br/> 分行嘅裸文字）→ 直接出文字行，唔好丟失
                bare = clean_text_line(soup.get_text(" "))
                if bare and not _is_junk_text(bare):
                    lines.append("")
                    lines.append(bare)
        lines.append("")
        lines.append("> 原文出處：[" + re.sub(r"[\[\]]", "", it["title"]) + "](" + md_url_encode(it["link"]) + ")｜授權：" + LICENSE)
        lines.append("")
    return "\n".join(lines)


def atomic_write(path, text):
    # 共用實現放喺 feed_clean.atomic_write_text（tmp＋fsync＋os.replace＋失敗清理）
    atomic_write_text(path, text)


STATE_SCHEMA = "CREATE TABLE IF NOT EXISTS processed (url TEXT PRIMARY KEY, title TEXT, first_seen TEXT)"


def state_load_seen():
    try:
        os.makedirs(os.path.dirname(STATE_DB), exist_ok=True)
        conn = sqlite3.connect(STATE_DB)
        try:
            conn.execute(STATE_SCHEMA)
            rows = conn.execute("SELECT url FROM processed").fetchall()
        finally:
            conn.close()
        return {row[0] for row in rows}
    except Exception:
        return set()


def state_mark_processed(pairs):
    if not pairs:
        return
    try:
        os.makedirs(os.path.dirname(STATE_DB), exist_ok=True)
        conn = sqlite3.connect(STATE_DB)
        try:
            with conn:
                conn.execute(STATE_SCHEMA)
                conn.executemany(
                    "INSERT OR IGNORE INTO processed (url, title, first_seen) VALUES (?, ?, ?)",
                    [
                        (url, title[:200], datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))
                        for url, title in pairs
                    ],
                )
        finally:
            conn.close()
    except Exception as exc:
        log("⚠️", f"狀態 DB 寫入失敗（照樣繼續）：{type(exc).__name__}: {exc}")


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



def _fetch_all_items():
    async def _run():
        async with _build_client() as client:
            return await fetch_items(client)

    return asyncio.run(_run())


def _spawn_and_join(chunks):
    threads = [
        threading.Thread(target=_thread_worker, args=(index, chunk), name=f"rss-worker-{index}")
        for index, chunk in enumerate(chunks)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


def main():
    started = datetime.now()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    signal.signal(signal.SIGTERM, _handle_sigterm)
    try:
        log("🚀", f"{SOURCE} 轉載器啟動（最多 {MAX_ITEMS} 篇，逾時 {TIMEOUT:.0f} 秒）")
        items = _fetch_all_items()
        deduped = dedupe_by_link(items)
        if len(deduped) != len(items):
            log("🧹", f"剔除 {len(items) - len(deduped)} 篇重複連結文章（同一 URL 只保留第一篇）")
        items = deduped
        if not items:
            log("❌", "完全抓唔到任何文章，不寫出檔案")
            return 2
        seen_urls = state_load_seen()
        if len(items) > MAX_ITEMS and seen_urls:
            unseen = [it for it in items if it["link"] not in seen_urls]
            known = [it for it in items if it["link"] in seen_urls]
            log("🗂️", f"狀態 DB：{len(unseen)} 篇未處理過優先，{len(known)} 篇已見過補位")
            items = (unseen + known)[:MAX_ITEMS]
        else:
            items = items[:MAX_ITEMS]
        log("✅", f"共取得 {len(items)} 篇文章")
        _PENDING["n"] = len(items)
        workers = worker_count(len(items))
        if workers > 1:
            log("🧵", f"自由執行緒模式：{workers} 條 worker threads，每條獨立 event loop＋httpx client")
        else:
            log("🧵", "單一 event loop 模式（GIL build 或文章量少）")
        _spawn_and_join([items[i::workers] for i in range(workers)])
        kept = filter_substance(items)
        if len(kept) != len(items):
            log("🧹", f"剔除 {len(items) - len(kept)} 篇冇實質內容嘅空殼文章（抓取失敗／提取唔到內文）")
        items = kept
        if not items:
            log("❌", "全部文章都係空殼，不寫出檔案（保留上輪 feed）")
            return 2
        log("🖼️", f"圖片優化完成：共 {COUNTERS['total']} 張，{COUNTERS['changed']} 張經 wsrv.nl 壓縮至 ≤100 KB（q=75 起步，每輪 -5 至 q=1）")
        if COUNTERS.get("dead_dropped"):
            log("🧹", f"剔除 {COUNTERS['dead_dropped']} 張原圖已下線（HEAD 404）嘅圖片")
        items = dedup_items('rthken', items)
        dateless = sum(1 for it in items if not it["published"])
        if dateless:
            log("⚠️", f"{dateless} 篇文章冇可信發布日期，將無 pubDate 出 feed（來源頁缺日期資料）")
        fg = build_feed(list(reversed(items)))
        xml_text = fg.rss_str(pretty=True).decode("utf-8")
        xml_text = unescape_feed_xml(xml_text)
        xml_text = chr(10).join(line for line in xml_text.splitlines() if "<lastBuildDate>" not in line and "<docs>" not in line)
        atomic_write(OUTPUT_FILE, xml_text)
        size = os.path.getsize(OUTPUT_FILE)
        atomic_write(OUTPUT_MD, build_markdown(items))
        fg_hd = build_feed(list(reversed(items)), hd=True)
        xml_hd = fg_hd.rss_str(pretty=True).decode("utf-8")
        xml_hd = unescape_feed_xml(xml_hd)
        xml_hd = chr(10).join(line for line in xml_hd.splitlines() if "<lastBuildDate>" not in line and "<docs>" not in line)
        atomic_write(OUTPUT_HD_FILE, xml_hd)
        atomic_write(OUTPUT_MD_HD, build_markdown(items, hd=True))
        elapsed = (datetime.now() - started).total_seconds()
        log("💾", f"已寫入 {OUTPUT_FILE}（{size} bytes）")
        log("💾", f"已寫入 {OUTPUT_MD}（{os.path.getsize(OUTPUT_MD)} bytes）")
        log("💾", f"已寫入 {OUTPUT_HD_FILE}（{os.path.getsize(OUTPUT_HD_FILE)} bytes）")
        log("💾", f"已寫入 {OUTPUT_MD_HD}（{os.path.getsize(OUTPUT_MD_HD)} bytes）")
        print_image_stats(IMAGE_RECORDS, IMAGE_FAILURES)
        failed_links = {f.get("url") for f in IMAGE_FAILURES}
        done_items = [it for it in items if it["link"] not in failed_links]
        state_mark_processed([(it["link"], it["title"]) for it in done_items])
        log("🗂️", f"狀態 DB 已更新：{len(done_items)} 篇標記為已處理（失敗嘅留返下輪重試）")
        log("♻️", f"HTTP 快取：條件式 revalidate {COUNTERS['http_revalidated']} 次（304 用返快取 body），直接命中 {COUNTERS['http_from_cache']} 次")
        if COUNTERS["stale_served"]:
            log("🧯", f"Stale 兜底：{COUNTERS['stale_served']} 次因 origin 掛咗／被拒／錯誤而用返過期快取：")
            for su in STALE_URLS[:10]:
                log("🧯", "   " + su)
        log("🏁", f"完成：{len(items)} 篇文章，共用 {elapsed:.1f} 秒")
        return 0
    except KeyboardInterrupt:
        log("🛑", "收到中斷訊號，結束")
        sys.stdout.flush()
        os._exit(130)


if __name__ == "__main__":
    sys.exit(main())
