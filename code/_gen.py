#!/usr/bin/env python3
"""內部產生器：由統一模板 + 每來源設定，寫出各來源嘅自足 .py 腳本。"""
import os

TEMPLATE = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""@@DOCSTRING@@"""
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

SOURCE = @@SOURCE@@
SITE_NAME = @@SITE_NAME@@
SOURCE_URL = @@SOURCE_URL@@
FEED_URL = @@FEED_URL@@
LICENSE = @@LICENSE@@
LICENSE_NOTE = @@LICENSE_NOTE@@
PUBLIC_FUND_NOTE = @@PUBLIC_FUND_NOTE@@
TITLE_SUFFIXES = @@TITLE_SUFFIXES@@
NO_IMAGES = @@NO_IMAGES@@
FETCH_FULLTEXT = @@FETCH_FULLTEXT@@
LOAD_ARTICLE_PAGE = @@LOAD_ARTICLE_PAGE@@
OUTPUT_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "feeds", @@SLUG@@ + ".xml")
OUTPUT_MD = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "feeds", @@SLUG@@ + ".md")
OUTPUT_HD_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "feeds", @@SLUG@@ + "_hd.xml")
OUTPUT_MD_HD = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "feeds", @@SLUG@@ + "_hd.md")
LOG_FILE = os.environ.get("LOG_FILE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "output", @@SLUG@@ + ".log"))
HTTP_CACHE_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output", @@SLUG@@ + ".httpcache")
STATE_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output", @@SLUG@@ + ".state.sqlite3")

MAX_ITEMS = int(os.environ.get("MAX_ITEMS", @@DEFAULT_ITEMS@@))
HTTP2 = @@HTTP2@@
TIMEOUT = float(os.environ.get("TIMEOUT", @@TIMEOUT@@))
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
                handle.write(line + "\\n")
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
    norm = re.sub(r"\\s*([A-Z]{2,5})([+-]\\d{2}:?\\d{2}(?::\\d{2})?)\\s*$", r"\\2", raw)
    norm = re.sub(r"([+-]\\d{2})(\\d{2})$", r"\\1:\\2", norm)
    if norm != raw:
        try:
            dt = datetime.fromisoformat(norm.replace("Z", "+00:00"))
            return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
        except Exception:
            pass
    # 淨縮寫冇 offset：只認無歧義嘅亞洲時區縮寫（CST 有歧義唔好亂估）
    m_abbr = re.match(r"^(\\d{4}-\\d{1,2}-\\d{1,2})[T ](\\d{1,2}:\\d{2}(?::\\d{2})?)\\s+([A-Z]{2,5})$", raw)
    _TZ_ABBR = {"JST": "+09:00", "KST": "+09:00", "UTC": "+00:00", "GMT": "+00:00"}
    if m_abbr and m_abbr.group(3) in _TZ_ABBR:
        try:
            dt = datetime.fromisoformat(m_abbr.group(1) + "T" + m_abbr.group(2) + _TZ_ABBR[m_abbr.group(3)])
            return dt
        except Exception:
            pass
    raw = re.sub(r"(\\d)\\s+(年|月|日)", r"\\1\\2", raw)
    raw = re.sub(r"(年|月)\\s+(\\d)", r"\\1\\2", raw)
    m_cn = re.search(r"((?:19|20)\\d\\d)年([一二三四五六七八九十]{1,3})月(\\d{1,2})日", raw)
    if m_cn:
        cn_months = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "十一": 11, "十二": 12}
        if m_cn.group(2) in cn_months:
            t_m = re.search(r"(\\d{1,2}):(\\d{2})(?::(\\d{2}))?", raw[m_cn.end():])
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


_CTRL_CHARS_RE = re.compile(r"[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\x7f]")
_SITEKIT_TEXT_RE = re.compile(r"^\\[?googlesitekit[-a-z0-9_]*\\]?$", re.IGNORECASE)


def _strip_title_suffix(t):
    return clean_title(t, "@@SLUG@@", TITLE_SUFFIXES, SITE_NAME, SOURCE)


def _is_junk_text(t):
    return bool(_SITEKIT_TEXT_RE.match(t.strip()))


def _item(title, link, published=None, author="", content_html="", summary=""):
    author = _CTRL_CHARS_RE.sub("", author).strip()
    if author.startswith("http"):
        author = ""
    content_html = clean_article_html(@@SLUG@@, _CTRL_CHARS_RE.sub("", content_html or ""))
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
                src = re.sub(r"\\$\\{[^}]*\\}", "605", src)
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
        if re.match(r"^\\w[\\w ]{0,30}:\\s*https?://\\S+$", str(el).strip()):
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
            alt_txt = re.sub(r"[\\[\\]]", "", (el.get("alt") or "").strip())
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
                alt_txt = re.sub(r"[\\[\\]]", "", (el.get("alt") or "").strip())
                alt_attr = (' alt="' + html_mod.escape(alt_txt, quote=True) + '"') if alt_txt else ""
                paras.append('<p><img src="' + html_mod.escape(src, quote=True) + '"' + alt_attr + ' /></p>')
                continue
            direct = "".join(el.find_all(string=True, recursive=False)).strip()
            direct = re.sub(r"\\s+", " ", direct)
            direct = unescape_text_deep(direct)
            if len(direct) >= 20 and direct not in seen_texts and not _is_junk_text(direct):
                seen_texts.add(direct)
                paras.append("<p>" + html_mod.escape(direct) + "</p>")
    return "\\n".join(paras)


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
        m = re.search(r'"datePublished"\\s*:\\s*"([^"]+)"', text)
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
        m = re.search(r"\\d{1,2}/\\d{1,2}/\\d{4}(?:\\s+\\d{1,2}:\\d{2}(?::\\d{2})?)?|\\d{4}[-/]\\d{1,2}[-/]\\d{1,2}(?:[ T]\\d{1,2}:\\d{2}(?::\\d{2})?)?", txt)
        if m:
            parsed = _parse_date(m.group(0))
            if parsed:
                return parsed
    # URL 入面嘅緊湊日期（NHK /20261207de.../ 嗰種）優先過正文日期線：
    # 正文第一個完整日期好可能係內文提到嘅歷史事件日期（例：NHK 文章內文「1996年12月7日被列為世界遺產」）
    url_compact = re.search(r"[-_/]((?:19|20)\\d\\d)(\\d\\d)(\\d\\d)(?:[_\\-./a-zA-Z]|$)", url)
    if url_compact:
        try:
            return datetime(int(url_compact.group(1)), int(url_compact.group(2)), int(url_compact.group(3)), tzinfo=timezone.utc)
        except ValueError:
            pass
    # 正文開頭嘅撰稿日期線（例如「金边2026年12月8日」）
    head_text = " ".join(p.get_text(" ", strip=True) for p in soup.find_all("p")[:8])
    head_text = re.sub(r"(\\d)\\s+(年|月|日)", r"\\1\\2", head_text)
    head_text = re.sub(r"(年|月)\\s+(\\d)", r"\\1\\2", head_text)
    m = re.search(r"((?:19|20)\\d\\d)年(\\d{1,2})月(\\d{1,2})日", head_text)
    if m:
        try:
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=timezone.utc)
        except ValueError:
            pass
    h1_tag = soup.find("h1")
    if h1_tag and h1_tag.parent:
        scope_text = h1_tag.parent.get_text(" ", strip=True)[:800]
        scope_text = re.sub(r"(\\d)\\s+(年|月|日)", r"\\1\\2", scope_text)
        scope_text = re.sub(r"(年|月)\\s+(\\d)", r"\\1\\2", scope_text)
        for cand in re.findall(r"\\d{4}年[一二三四五六七八九十]{1,3}月\\d{1,2}日(?:\\s*\\d{1,2}:\\d{2})?|\\d{1,2}/\\d{1,2}/\\d{4}(?:\\s+\\d{1,2}:\\d{2})?|\\d{4}[-/]\\d{1,2}[-/]\\d{1,2}(?:[ T]\\d{1,2}:\\d{2})?", scope_text):
            parsed = _parse_date(cand)
            if parsed:
                return parsed
    url_date = re.search(r"/(2\\d{3})/(\\d{1,2})/", url)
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
        mm = re.search(r"(?:youtube(?:-nocookie)?\\.com/embed/|youtu\\.be/)([\\w-]{6,20})", iframe.get("src") or "")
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
    summary = re.sub(r"\\s+", " ", description or "").strip()
    if summary and len(summary) >= 20 and not _is_junk_text(summary):
        summary_probe = re.sub(r"\\s+", "", summary)[:40]
        if summary_probe and summary_probe not in re.sub(r"\\s+", "", body):
            body = "<p>" + html_mod.escape(summary) + "</p>" + body
    return _item(title, url, published, author, body, description)


def _jina_md_to_html(md_text):
    # Jina Reader markdown 轉簡易 HTML：段落／標題／圖片／連結／粗體；其餘當純文字
    blocks = []
    for para in re.split(r"\\n\\s*\\n", md_text):
        para = para.strip()
        if not para:
            continue
        esc = html_mod.escape(" ".join(para.splitlines()), quote=False)
        m_head = re.match(r"^(#{1,6})\\s+(.*)$", esc)
        if m_head:
            level = min(len(m_head.group(1)) + 1, 4)
            blocks.append("<h%d>%s</h%d>" % (level, m_head.group(2), level))
            continue

        def _img_repl(mm):
            alt = html_mod.unescape(mm.group(1)).strip()
            alt_attr = (' alt="' + html_mod.escape(alt, quote=True) + '"') if alt else ""
            return '<img src="' + mm.group(2) + '"' + alt_attr + ">"

        esc = re.sub(r"!\\[([^\\]]*)\\]\\(([^)\\s]+)\\)", _img_repl, esc)
        esc = re.sub(r"\\[([^\\]]+)\\]\\((https?://[^)\\s]+)\\)", r'<a href="\\2">\\1</a>', esc)
        esc = re.sub(r"\\*\\*([^*]+)\\*\\*", r"<strong>\\1</strong>", esc)
        blocks.append("<p>" + esc + "</p>")
    return "\\n".join(blocks)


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
    body_md = re.sub(r"^((Title|URL Source|Final URL|Published Time):[^\\n]*\\n)+", "", body_md)
    m_title = re.search(r"^Title:\\s*(.+)$", head, re.M)
    m_pub = re.search(r"^Published Time:\\s*(.+)$", head, re.M)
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
        promoted = clean_article_html(@@SLUG@@, item["summary"])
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
                        alt_txt = " ".join(re.sub(r"[\\[\\]]", "", (el.get("alt") or "").strip()).split())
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
        lines.append("> 原文出處：[" + re.sub(r"[\\[\\]]", "", it["title"]) + "](" + md_url_encode(it["link"]) + ")｜授權：" + LICENSE)
        lines.append("")
    return "\\n".join(lines)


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


@@FETCH_ITEMS@@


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
        items = dedup_items(@@SLUG@@, items)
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
'''

FEED_FETCH_ITEMS = '''async def fetch_items(client):
    resp = await fetch_with_retry(client, FEED_URL)
    resp.raise_for_status()
    items = parse_feed(resp.content)
    log("📡", f"feed 內有 {len(items)} 篇文章")
    items = [it for it in items if it["link"]]
    return items
'''

WPJSON_FETCH_ITEMS = '''async def fetch_items(client):
    resp = await fetch_with_retry(client, FEED_URL)
    resp.raise_for_status()
    data = resp.json()
    posts = data if isinstance(data, list) else (data.get("posts") or [])
    items = []
    seen = set()
    for node in posts:
        if not isinstance(node, dict):
            continue
        link = (node.get("link") or "").strip()
        if not link or link in seen:
            continue
        seen.add(link)
        published = _parse_date(node.get("date_gmt") or node.get("date") or "")
        items.append(_item("", link, published))
    log("📡", f"WP JSON API 共取得 {len(items)} 篇文章連結")
    return items[:MAX_ITEMS]
'''

COFACTS_FETCH_ITEMS = '''GRAPHQL_URL = "https://api.cofacts.tw/graphql"
GRAPHQL_QUERY = (
    "query { ListArticles(orderBy: [{ createdAt: DESC }], first: @@DEFAULT_ITEMS@@) "
    "{ edges { node { id text createdAt } } } }"
)


async def fetch_items(client):
    resp = await fetch_with_retry(
        client,
        GRAPHQL_URL,
        method="POST",
        json={"query": GRAPHQL_QUERY},
    )
    resp.raise_for_status()
    data = resp.json()
    edges = (data.get("data", {}).get("ListArticles", {}) or {}).get("edges", []) or []
    log("📡", f"GraphQL 回傳 {len(edges)} 篇紀錄")
    items = []
    for edge in edges:
        node = (edge or {}).get("node", {}) or {} if isinstance(edge, dict) else {}
        article_id = node.get("id", "")
        text = (node.get("text") or "").strip()
        if not article_id or not text:
            continue
        link = "https://cofacts.tw/article/" + article_id
        first_line = text.splitlines()[0].strip()
        title = first_line[:80] + ("…" if len(first_line) > 80 else "")
        paragraphs = "\\n".join(
            "<p>" + html_mod.escape(line.strip()) + "</p>"
            for line in text.splitlines()
            if line.strip()
        )
        published = _parse_date(node.get("createdAt") or "")
        items.append(_item(title, link, published, "Cofacts 真的假的（社群查核資料）", paragraphs, first_line[:200]))
    return items
'''

TDM_FETCH_ITEMS = '''TDM_API = "https://www.tdm.com.mo/api/v1.0/news"
TDM_BASE_PARAMS = {"IsShowSevenDay": "true", "Slug": "news_list", "Type": "immediately_all", "PreRecordAd": "5"}
TDM_PAGE_SIZE = 25


def _parse_tdm_date(raw):
    try:
        return datetime.strptime((raw or "").strip(), "%m/%d/%Y %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return _parse_date(raw)


async def fetch_items(client):
    items = []
    seen_links = set()
    page = 1
    while page <= 8 and len(items) < MAX_ITEMS:
        params = dict(TDM_BASE_PARAMS)
        params["Page"] = str(page)
        params["PageSize"] = str(TDM_PAGE_SIZE)
        resp = await fetch_with_retry(client, TDM_API, params=params)
        resp.raise_for_status()
        payload = resp.json()
        news_list = (payload.get("data") or {}).get("newsList") or []
        got = 0
        for group in news_list:
            for node in (group.get("data") or []):
                node_id = node.get("id")
                title = (node.get("title") or "").strip()
                body = (node.get("content") or "").strip()
                if not node_id or not title or not body:
                    continue
                link = "https://www.tdm.com.mo/zh-hant/news/" + str(node_id)
                if link in seen_links:
                    continue
                seen_links.add(link)
                imgs = []
                seen_src = set()
                for im in (node.get("images") or []):
                    src = (im.get("file") or "").strip()
                    if src.startswith("http") and src not in seen_src:
                        seen_src.add(src)
                        imgs.append(src)
                cover = (node.get("cover") or "").strip()
                if cover.startswith("http") and cover not in seen_src:
                    imgs.insert(0, cover)
                img_html = "".join(
                    '<p><img src="' + html_mod.escape(src, quote=True) + '" /></p>' for src in imgs
                )
                body_html = (img_html + "<p>" + body + "</p>") if img_html else "<p>" + body + "</p>"
                body_html = body_html.replace(chr(13) + chr(10), chr(10))
                items.append(_item(
                    title,
                    link,
                    _parse_tdm_date(node.get("date")),
                    "澳廣視 TDM（澳門廣播電視）",
                    body_html,
                    "",
                ))
                got += 1
        if got == 0:
            break
        page += 1
    log("📡", f"TDM API 共取得 {len(items)} 篇文章（{page - 1} 頁）")
    return items[:MAX_ITEMS]
'''

SITEMAP_FETCH_ITEMS = '''SITEMAP_URLS = @@SITEMAP_URLS@@
SITEMAP_CHILD_PATTERN = @@SITEMAP_CHILD_PATTERN@@
LINK_PATTERN = @@LINK_PATTERN@@
EXCLUDE_KEYWORDS = @@EXCLUDE_KEYWORDS@@
MAX_SITEMAP_FILES = int(os.environ.get("MAX_SITEMAP_FILES", "@@MAX_SITEMAP_FILES@@"))
SORT_POSTS = @@SORT_POSTS@@
REVERSE_SITEMAP = @@REVERSE_SITEMAP@@


def _extract_sitemap_entries(text):
    pairs = []
    for match in re.finditer(r"<loc>\\s*([^<]+?)\\s*</loc>\\s*(?:<lastmod>\\s*([^<]+?)\\s*</lastmod>)?", text):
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
        m = re.search(r"(2\\d{3})[-/](\\d{1,2})[-/](\\d{1,2})", url)
        if m:
            return m.group(1) + f"{int(m.group(2)):02d}" + f"{int(m.group(3)):02d}"
        m = re.search(r"(?<!\\d)(2\\d{3})(0[1-9]|1[0-2])(0[1-9]|[12]\\d|3[01])(?!\\d)", url)
        if m:
            return m.group(1) + m.group(2) + m.group(3)
        m = re.search(r"(?<!\\d)(2\\d{3})[-/](\\d{1,2})(?!\\d)", url)
        if m:
            return m.group(1) + f"{int(m.group(2)):02d}" + "00"
        return re.sub(r"\\D", "", lastmod)[:8]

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
            for match in re.finditer(r"<item\\b[^>]*>(.*?)</item>", resp.content.decode("utf-8", "replace"), re.S | re.I):
                block = match.group(1)
                m = re.search(r"<link>\\s*([^<]+?)\\s*</link>", block, re.I)
                if not m:
                    m = re.search(r"<guid[^>]*>\\s*([^<]+?)\\s*</guid>", block, re.I)
                if not m:
                    continue
                url = m.group(1).strip().replace("<![CDATA[", "").replace("]]>", "").strip()
                if _is_post_url(url) and url not in links:
                    links.append(url)
                    pm = re.search(r"<pubDate>\\s*([^<]+?)\\s*</pubDate>", block, re.I)
                    fallback_pub[url] = pm.group(1).strip() if pm else ""
            log("ℹ️", f"RSS 後備搵到 {len(links)} 篇文章")
        except Exception as exc:
            log("⚠️", f"RSS 後備都失敗（{type(exc).__name__}: {exc}）")
    by_url = dict(ranked)
    by_url.update(fallback_pub)
    return [_item("", url, _parse_date(by_url.get(url, ""))) for url in links[:MAX_ITEMS]]
'''

HYBRID_FETCH_ITEMS = '''HYBRID_LIST_URLS = @@HYBRID_LIST_URLS@@
HYBRID_LINK_PATTERN = @@HYBRID_LINK_PATTERN@@
EXCLUDE_KEYWORDS = @@EXCLUDE_KEYWORDS@@


def _absolutize(href, page_url):
    if href.startswith("//"):
        return "https:" + href
    return urljoin(page_url, href)


def _collect_list_links(soup, page_url):
    anchors = soup.select("article a[href], main a[href]")
    if len(anchors) < 3:
        anchors = soup.find_all("a", href=True)
    links = []
    for anchor in anchors:
        href = _absolutize(anchor["href"].strip(), page_url).split("#")[0]
        if not href.startswith("http"):
            continue
        if not re.search(HYBRID_LINK_PATTERN, href):
            continue
        if any(keyword in href for keyword in EXCLUDE_KEYWORDS):
            continue
        if href not in links:
            links.append(href)
    return links


async def fetch_items(client):
    items = []
    seen = set()
    try:
        resp = await fetch_with_retry(client, FEED_URL)
        resp.raise_for_status()
        feed_items = [it for it in parse_feed(resp.content) if it["link"]]
        for it in feed_items:
            if it["link"] not in seen:
                seen.add(it["link"])
                items.append(it)
        log("📡", f"feed 內有 {len(feed_items)} 篇文章")
    except Exception as exc:
        log("⚠️", f"feed 抓取失敗（{type(exc).__name__}: {exc}），改用列表頁連結")
    for page_url in HYBRID_LIST_URLS:
        try:
            resp = await fetch_with_retry(client, page_url)
            resp.raise_for_status()
        except Exception as exc:
            log("⚠️", f"列表頁抓取失敗 {page_url}（{type(exc).__name__}: {exc}）")
            continue
        links = _collect_list_links(BeautifulSoup(resp.content, "lxml"), page_url)
        fresh = [link for link in links if link not in seen]
        for link in fresh:
            seen.add(link)
            items.append(_item("", link, None))
        log("📄", f"{page_url} → {len(links)} 條連結（新 {len(fresh)}）")
    return items[:MAX_ITEMS]
'''

WATCHOUT_FETCH_ITEMS = '''NEWS_URL = "https://watchout.tw/news"


async def fetch_items(client):
    resp = await fetch_with_retry(client, NEWS_URL)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.content, "lxml")
    links = []
    seen = set()
    for anchor in soup.find_all("a", href=True):
        match = re.match(r"^/news/(\\d+)$", anchor["href"])
        if match and match.group(1) not in seen:
            seen.add(match.group(1))
            links.append("https://watchout.tw/news/" + match.group(1))
    log("📡", f"列表頁搵到 {len(links)} 篇文章連結")
    links = links[:MAX_ITEMS]
    semaphore = asyncio.Semaphore(4)

    async def detail(url):
        async with semaphore:
            try:
                resp = await fetch_with_retry(client, url)
                resp.raise_for_status()
            except Exception as exc:
                log("⚠️", f"抓取文章失敗 {url}（{type(exc).__name__}: {exc}）")
                return None
            soup = BeautifulSoup(resp.content, "lxml")
            title = _og_text(soup, "og:title") or url
            description = _og_text(soup, "og:description")
            node = soup.find("article") or soup.find("main") or soup.body
            paras = []
            seen_srcs = set()
            if node:
                for el in node.find_all(["p", "img"]):
                    if getattr(el, "name", "") == "img":
                        src = _img_src(el)
                        if not src or src.startswith("data:") or src in seen_srcs:
                            continue
                        if src.startswith("http"):
                            seen_srcs.add(src)
                            alt_txt = re.sub(r"[\\[\\]]", "", (el.get("alt") or "").strip())
                            alt_attr = (' alt="' + html_mod.escape(alt_txt, quote=True) + '"') if alt_txt else ""
                            paras.append('<p><img src="' + html_mod.escape(src, quote=True) + '"' + alt_attr + ' /></p>')
                        continue
                    text = unescape_text_deep(el.get_text(" ", strip=True))
                    if len(text) >= 20:
                        paras.append("<p>" + html_mod.escape(text) + "</p>")
            body = "\\n".join(paras)
            if "<img" not in body:
                vt_html = _video_thumbnail_html(soup, url)
                if vt_html:
                    body = vt_html + body
                else:
                    og_image = _og_text(soup, "og:image")
                    if og_image:
                        body = '<p><img src="' + html_mod.escape(og_image, quote=True) + '" /></p>' + body
            published = _extract_published(soup, url)
            return _item(title, url, published, "沃草 Watchout", body, description)

    results = await asyncio.gather(*[detail(url) for url in links], return_exceptions=True)
    return [item for item in results if isinstance(item, dict)]
'''

LIST_FETCH_ITEMS = '''LIST_URLS = @@LIST_URLS@@
LIST_LINK_PATTERN = @@LIST_LINK_PATTERN@@
EXCLUDE_KEYWORDS = @@EXCLUDE_KEYWORDS@@


def _absolutize(href, page_url):
    if href.startswith("//"):
        return "https:" + href
    return urljoin(page_url, href)


async def _jina_links(client, page_url):
    # 列表頁後備：來源封機房出口（Belta 503 實例）嗰陣，經 Jina Reader 拎 markdown 再抽連結；
    # 淨係全部直連失敗嗰陣先行，JINA_FALLBACK=0 可停用
    if os.environ.get("JINA_FALLBACK", "1") == "0":
        return []
    try:
        resp = await fetch_with_retry(client, "https://r.jina.ai/" + page_url, retries=1, headers=_jina_headers())
        resp.raise_for_status()
        text = resp.text or ""
    except Exception as exc:
        log("⚠️", f"Jina 後備亦失敗 {page_url}（{type(exc).__name__}: {exc}）")
        return []
    hrefs = [m.group(1) for m in re.finditer(r"\\]\\((https?://[^)\\s]+)\\)", text)]
    hrefs += [m.group(0).rstrip(".,;:!?") for m in re.finditer(r"https?://[^\\s()<>\\x22']+", text)]
    return hrefs


async def fetch_items(client):
    items = []
    seen = set()
    for page_url in LIST_URLS:
        hrefs = None
        try:
            resp = await fetch_with_retry(client, page_url)
            resp.raise_for_status()
            hrefs = [anchor["href"].strip() for anchor in BeautifulSoup(resp.content, "lxml").find_all("a", href=True)]
        except Exception as exc:
            log("⚠️", f"列表頁抓取失敗 {page_url}（{type(exc).__name__}: {exc}）")
            hrefs = await _jina_links(client, page_url)
            if hrefs:
                log("🔁", f"列表頁經 Jina 後備取得連結：{page_url}")
        if not hrefs:
            continue
        links = []
        for raw_href in hrefs:
            href = _absolutize(raw_href, page_url).split("#")[0]
            if not href.startswith("http"):
                continue
            if not re.search(LIST_LINK_PATTERN, href):
                continue
            if any(keyword in href for keyword in EXCLUDE_KEYWORDS):
                continue
            if href not in seen:
                seen.add(href)
                links.append(href)
        items.extend(_item("", link, None) for link in links)
        log("📄", f"{page_url} → {len(links)} 條連結（累計 {len(seen)}）")
    return items[:MAX_ITEMS]
'''


def py_literal(value):
    return repr(value)


CONFIGS = [
    dict(
        slug='globalvoices',
        source='Global Voices 全球之聲（繁體中文）',
        site='zht.globalvoices.org',
        source_url='https://zht.globalvoices.org/',
        feed_url='https://zht.globalvoices.org/feed/',
        license='CC BY 3.0',
        license_note='須署名作者並附原文連結；第三方多媒體除外，本轉載 只轉載文字。',
        fetch_fulltext=False,
        timeout=25,
        default_items=100,
        mode='sitemap',
        sitemap_urls=['https://zht.globalvoices.org/wp-sitemap.xml'],
        sitemap_child_pattern='posttype-post',
        link_pattern='zht\\.globalvoices\\.org/2\\d{3}/\\d\\d/\\d\\d/',
        exclude_keywords=[],
        max_sitemap_files=60,
    ),
    dict(
        slug='thewitness',
        source='法庭線 The Witness',
        site='thewitnesshk.com',
        source_url='https://thewitnesshk.com/',
        feed_url='https://thewitnesshk.com/feed/',
        license='CC BY 4.0',
        license_note='須標明出處《法庭線》；相片及影片版權保留，本轉載 只轉載文字。',
        fetch_fulltext=False,
        timeout=25,
        default_items=100,
        mode='hybrid',
        list_urls=['https://thewitnesshk.com/'],
        link_pattern='thewitnesshk\\.com/.+/$',
        exclude_keywords=['feed', 'category', 'tag', 'page/', 'author', 'comments', 'license', 'xmlrpc', 'wp-', 'about', 'contact', 'elementor'],
    ),
    dict(
        slug='thecollectivehk',
        source='集誌社 The Collecture',
        site='thecollectivehk.com',
        title_suffixes=[' - 集誌社', '｜集誌社', ' - The Collecture'],
        source_url='https://thecollectivehk.com/',
        feed_url='https://thecollectivehk.com/feed/',
        license='CC BY（見官方版權聲明）',
        license_note='須標明出處《集誌社》；相片及影片版權可能屬第三方，本轉載 只轉載文字。',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='sitemap',
        sitemap_urls=['https://thecollectivehk.com/wp-sitemap.xml'],
        sitemap_child_pattern='post-sitemap',
        link_pattern='thecollectivehk\\.com/.+',
        exclude_keywords=['elementor'],
        max_sitemap_files=5,
    ),
    dict(
        slug='factchecklab',
        source='Factcheck Lab 事實查核實驗室',
        site='factchecklab.org',
        source_url='https://www.factchecklab.org/',
        feed_url='https://www.factchecklab.org/rss/',
        license='CC BY-ND 4.0',
        license_note='禁改作：轉載須一字不改、加上官方指定聲明句、附原文網址並保留所有參考資料。',
        fetch_fulltext=False,
        timeout=25,
        default_items=100,
        mode='sitemap',
        sitemap_urls=['https://www.factchecklab.org/sitemap.xml'],
        sitemap_child_pattern='sitemap-posts',
        link_pattern='factchecklab\\.org/.+',
        exclude_keywords=[],
        max_sitemap_files=3,
    ),
    dict(
        slug='annielab',
        source='Annie Lab',
        site='annielab.org',
        source_url='https://annielab.org/',
        feed_url='https://annielab.org/feed/',
        license='CC BY-ND 4.0',
        license_note='禁改作：須署名並附原文及授權連結。',
        fetch_fulltext=False,
        timeout=25,
        default_items=100,
        mode='sitemap',
        sitemap_urls=['https://annielab.org/wp-sitemap.xml'],
        sitemap_child_pattern='annielab\\.org/sitemap-1\\.xml',
        link_pattern='annielab\\.org/2\\d{3}/',
        exclude_keywords=[],
        max_sitemap_files=3,
    ),
    dict(
        slug='cofacts',
        source='Cofacts 真的假的',
        site='cofacts.tw',
        source_url='https://cofacts.tw/',
        feed_url='https://api.cofacts.tw/graphql',
        license='CC BY-SA 4.0（依 g0v／Cofacts 社群慣例；官方授權頁未經直接確認）',
        license_note='須署名並以相同方式分享（CC BY-SA 4.0）；資料由公民協作產生、真偽由社群查核，公開轉載前請自行到 cofacts.tw 確認最新授權條款。',
        fetch_fulltext=False,
        timeout=25,
        default_items=100,
        mode='graphql',
    ),
    dict(
        slug='hkcitycreation',
        source='大城誌',
        site='hkcitycreation.com',
        title_suffixes=[' – 大城誌', ' - 大城誌'],
        source_url='https://hkcitycreation.com/',
        feed_url='https://hkcitycreation.com/feed/',
        license='CC BY-NC 4.0',
        license_note='限非商業用途；須標明出處《大城誌》。',
        fetch_fulltext=False,
        timeout=25,
        default_items=100,
        mode='sitemap',
        sitemap_urls=['https://hkcitycreation.com/sitemap.xml'],
        sitemap_child_pattern='hkcitycreation\\.com/sitemap-1\\.xml',
        link_pattern='hkcitycreation\\.com/.+',
        exclude_keywords=['elementor'],
        max_sitemap_files=3,
    ),
    dict(
        slug='twreporter',
        source='報導者 The Reporter',
        site='twreporter.org',
        title_suffixes=[' - 報導者 The Reporter', '｜報導者'],
        source_url='https://www.twreporter.org/',
        feed_url='https://www.twreporter.org/a/rss2.xml',
        license='CC BY-NC-ND 3.0 TW',
        license_note='限非商業＋禁改作；僅限正職記者文字及資料新聞，專欄、評論、攝影、圖表及影音除外；須標明《報導者》出處並附原文連結。',
        fetch_fulltext=False,
        timeout=25,
        default_items=100,
        mode='hybrid',
        list_urls=['https://www.twreporter.org/'],
        link_pattern='twreporter\\.org/a/[A-Za-z0-9\\-]+',
        exclude_keywords=['rss2', 'contact-footer', 'hiring', 'photography', 'donate', 'newsletter', 'topics'],
    ),
    dict(
        slug='mangmang',
        source='莽莽 Mangmang',
        site='read.mangmang.run（Substack）',
        source_url='https://mangmang.run/',
        feed_url='https://read.mangmang.run/feed',
        license='CC BY-NC-ND 2.0',
        license_note='限非商業＋禁改作；須署名作者及《莽莽》出處。',
        fetch_fulltext=False,
        timeout=25,
        default_items=100,
        mode='sitemap',
        sitemap_urls=['https://read.mangmang.run/sitemap.xml'],
        sitemap_child_pattern=None,
        link_pattern='read\\.mangmang\\.run/p/',
        exclude_keywords=['comments'],
        max_sitemap_files=2,
    ),
    dict(
        slug='mygopen',
        source='MyGoPen 麥擱騙',
        site='mygopen.com（Blogger）',
        source_url='https://www.mygopen.com/',
        feed_url='https://www.mygopen.com/feeds/posts/default',
        license='公益目的無償授權（非標準 CC 條款）',
        license_note='須載明出處及日期；商業用途及語料分析（包括非營利）均須事先向 MyGoPen 申請。',
        fetch_fulltext=False,
        timeout=25,
        default_items=100,
        mode='sitemap',
        sitemap_urls=['https://www.mygopen.com/sitemap.xml'],
        sitemap_child_pattern='sitemap\\.xml\\?page=',
        link_pattern='mygopen\\.com/2\\d{3}/\\d\\d/.+\\.html',
        exclude_keywords=[],
        max_sitemap_files=3,
    ),
    dict(
        slug='tfc',
        source='台灣事實查核中心 TFC',
        site='tfc-taiwan.org.tw',
        title_suffixes=[' - 台灣事實查核中心', '｜台灣事實查核中心'],
        source_url='https://tfc-taiwan.org.tw/',
        feed_url='https://tfc-taiwan.org.tw/feed/',
        license='非營利轉載授權（非標準 CC 條款）',
        license_note='須維持原意不可竄改，並清楚註明資料來源《台灣事實查核中心》。',
        fetch_fulltext=False,
        timeout=25,
        default_items=100,
        mode='sitemap',
        sitemap_urls=['https://tfc-taiwan.org.tw/sitemap.xml'],
        sitemap_child_pattern='post-sitemap',
        link_pattern='tfc-taiwan\\.org\\.tw/.+',
        exclude_keywords=[],
        max_sitemap_files=4,
        sort_posts=False,
        reverse_sitemap=True,
    ),
    dict(
        slug='watchout',
        source='沃草 Watchout',
        site='watchout.tw',
        source_url='https://watchout.tw/',
        feed_url='https://watchout.tw/news（無 RSS feed，改為爬取列表頁）',
        license='CC BY-NC-SA 4.0',
        license_note='限非商業＋相同方式分享；須署名《沃草》並附原文連結。',
        fetch_fulltext=False,
        timeout=25,
        default_items=100,
        mode='watchout',
    ),
    dict(
        slug='voachinese',
        source='美國之音中文網 VOA Chinese',
        site='voachinese.com',
        source_url='https://www.voachinese.com/',
        feed_url='https://www.voachinese.com/z/1739（改為爬取列表頁，唔用 RSS）',
        license='Public domain（僅限 VOA 原創內容）及公眾',
        license_note='VOA 原創報導屬美國公共領域（public domain）；AP、路透社、AFP 等第三方通訊社素材除外，本轉載只轉文字。',
        public_fund_note='VOA 由美國國會撥款（USAGM）資助、章程保障編輯獨立；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=['https://www.voachinese.com/z/1739', 'https://www.voachinese.com/'],
        link_pattern='voachinese\\.com/a/.+\\.html',
        exclude_keywords=['/z/', '/p/', 'VOAapps', 'audio', 'embed'],
    ),
    dict(
        slug='voacantonese',
        source='美国之音粤语网 VOA Cantonese',
        site='voacantonese.com',
        source_url='https://www.voacantonese.com/',
        feed_url='https://www.voacantonese.com/z/1739（改为爬取列表页，唔用 RSS）',
        license='Public domain（仅限 VOA 原创内容）及公眾',
        license_note='VOA 原创报导属美国公共领域（public domain）；AP、路透社、AFP 等第三方通讯社素材除外，本转载只转文字。',
        public_fund_note='VOA 由美国国会拨款（USAGM）资助、章程保障编辑独立；因此公众可以将其内容用于非营利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=['https://www.voacantonese.com/z/1739', 'https://www.voacantonese.com/'],
        link_pattern='voacantonese\\.com/a/.+\\.html',
        exclude_keywords=['/z/', '/p/', 'VOAapps', 'audio', 'embed'],
    ),
    dict(
        slug='rfamandarin',
        source='自由亞洲電台普通話 RFA Mandarin',
        site='rfa.org',
        source_url='https://www.rfa.org/mandarin/',
        feed_url='https://www.rfa.org/mandarin/（改為爬取列表頁，唔用 RSS）',
        license='歡迎重用 RFA 原創文字內容及公眾',
        license_note='RFA 條款：歡迎重用原創文字，但嚴禁音訊、影片及圖片，因此本轉載只含文字；須附 RFA 指定致謝字句、原文網址，並保留文中所有超連結。',
        public_fund_note='RFA 由美國國會撥款（USAGM）資助，屬非營利私營媒體；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        no_images=True,
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=[
            'https://www.rfa.org/mandarin/',
            'https://www.rfa.org/mandarin/yataibaodao',
            'https://www.rfa.org/mandarin/xinwenkuaixun',
            'https://www.rfa.org/mandarin/zhengzhi',
            'https://www.rfa.org/mandarin/guoji',
            'https://www.rfa.org/mandarin/shehui',
            'https://www.rfa.org/mandarin/wenhua',
            'https://www.rfa.org/mandarin/shangye/jingji',
            'https://www.rfa.org/mandarin/shishi-hecha',
            'https://www.rfa.org/mandarin/guandian/pinglun',
        ],
        link_pattern='rfa\\.org/mandarin/.+?/2\\d{3}/\\d{2}/\\d{2}/[^/?#]+/?$',
        exclude_keywords=['/video/', '/podcasts', '/audio', '/duomeiti/', '/manhua/'],
    ),
    dict(
        slug='unnews',
        source='聯合國新聞 UN News（中文）',
        site='news.un.org',
        source_url='https://news.un.org/zh/',
        feed_url='https://news.un.org/zh/news（改為爬取列表頁，唔用 RSS）',
        license='UN 新聞資料轉載豁免（須註明引自「聯合國網站」）及公眾',
        license_note='文字新聞資料歡迎轉載，須註明引自聯合國網站並附原文連結；相片及影音屬 UN Media 獨立授權，本轉載只轉文字。',
        public_fund_note='UN News 由聯合國成員國公帑資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        no_images=True,
        default_items=100,
        mode='list',
        list_urls=['https://news.un.org/zh/news', 'https://news.un.org/zh/news?page=1', 'https://news.un.org/zh/news?page=2', 'https://news.un.org/zh/features', 'https://www.un.org/zh/'],
        link_pattern='^https://news\\.un\\.org/zh/story/2\\d{3}/\\d{2}/\\d+',
        exclude_keywords=[],
    ),
    dict(
        slug='inmediahk',
        source='香港獨立媒體網 inmediahk.net',
        site='inmediahk.net',
        source_url='https://www.inmediahk.net/',
        feed_url='https://www.inmediahk.net/rss.xml',
        license='未見公開授權條款（預設版權保留）',
        license_note='香港獨立媒體網無公開轉載政策；本 feed 僅供個人追蹤閱讀，公開轉載前須先聯絡該網取得授權；已附最完整署名。',
        fetch_fulltext=False,
        timeout=25,
        default_items=100,
        mode='feed',
    ),
    dict(
        slug='rthkch',
        source='香港電台 RTHK 中文新聞',
        site='news.rthk.hk',
        title_suffixes=[' - RTHK', '｜RTHK'],
        source_url='https://news.rthk.hk/rthk/ch/',
        feed_url='https://news.rthk.hk/sitemap.xml（改用 sitemap，唔用 RSS）',
        license='版權屬香港電台（RTHK）所有及公眾',
        license_note='香港電台為香港特區政府全資資助的公共廣播機構；本轉載註明出處 RTHK 並附原文連結，僅作資訊傳遞。',
        public_fund_note='香港電台（RTHK）由香港納稅人公帑全資資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=90,
        default_items=100,
        mode='sitemap',
        sitemap_urls=['https://news.rthk.hk/sitemap.xml'],
        sitemap_child_pattern='',
        link_pattern='news\\.rthk\\.hk/rthk/ch/component/k2/\\d+-2\\d{7}\\.htm',
        exclude_keywords=[],
        max_sitemap_files=2,
    ),
    dict(
        slug='rthken',
        source='RTHK English News (Hong Kong public broadcaster)',
        site='news.rthk.hk',
        title_suffixes=[' - RTHK', '｜RTHK'],
        source_url='https://news.rthk.hk/rthk/en/',
        feed_url='https://news.rthk.hk/sitemap.xml（using sitemap, not RSS）',
        license='Copyright belongs to RTHK (Radio Television Hong Kong)及公眾',
        license_note='RTHK is Hong Kong SAR Government fully-funded public broadcaster; this feed attributes RTHK and links to originals, for information only.',
        public_fund_note='RTHK is fully funded by Hong Kong taxpayers; this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=90,
        default_items=100,
        mode='sitemap',
        sitemap_urls=['https://news.rthk.hk/sitemap.xml'],
        sitemap_child_pattern='',
        link_pattern='news\\.rthk\\.hk/rthk/en/component/k2/\\d+-2\\d{7}\\.htm',
        exclude_keywords=[],
        max_sitemap_files=2,
    ),
    dict(
        slug='ptsnews',
        source='公視新聞網 PTS News',
        site='news.pts.org.tw',
        source_url='https://news.pts.org.tw/',
        feed_url='https://news.pts.org.tw/xml/sitemap.xml（改用 Google News sitemap）',
        license='版權屬公共電視文化事業基金會（公視）及公眾',
        license_note='公視由台灣政府依《公共電視法》出資設立；須註明出處《公視新聞網》並附原文連結。',
        public_fund_note='公視由台灣納稅人公帑資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='sitemap',
        sitemap_urls=['https://news.pts.org.tw/xml/sitemap.xml'],
        sitemap_child_pattern='',
        link_pattern='news\\.pts\\.org\\.tw/article/\\d+',
        exclude_keywords=[],
        max_sitemap_files=2,
    ),
    dict(
        slug='nhkworldzh',
        source='NHK WORLD-JAPAN 中文新聞',
        site='www3.nhk.or.jp',
        title_suffixes=[' | NHK WORLD-JAPAN News', ' - NHK WORLD-JAPAN'],
        source_url='https://www3.nhk.or.jp/nhkworld/zh/',
        feed_url='https://www3.nhk.or.jp/nhkworld/data/zh/news/sitemap.xml（改用 sitemap）',
        license='版權屬日本放送協會（NHK）及公眾',
        license_note='NHK 依日本《放送法》由收視費資助；須註明出處 NHK WORLD-JAPAN 並附原文連結。',
        public_fund_note='NHK 由日本國民收視費（公帑性質）資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        no_images=True,
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='sitemap',
        sitemap_urls=[
            'https://www3.nhk.or.jp/nhkworld/data/zh/news/sitemap.xml',
            'https://www3.nhk.or.jp/nhkworld/data/zt/news/sitemap.xml',
        ],
        sitemap_child_pattern='',
        link_pattern='nhk\\.or\\.jp/nhkworld/(zh|zt)/news/\\d{8}',
        exclude_keywords=[],
        max_sitemap_files=4,
    ),
    dict(
        slug='abcchinese',
        source='ABC 中文（澳洲廣播公司）',
        site='abc.net.au',
        source_url='https://www.abc.net.au/news/chinese',
        feed_url='https://www.abc.net.au/sitemaps/sitemap-index.xml.gz（改用 sitemap）',
        license='版權屬澳洲廣播公司（ABC）及公眾',
        license_note='ABC 由澳洲聯邦政府撥款資助；須註明出處 ABC 中文並附原文連結。',
        public_fund_note='ABC 由澳洲納稅人公帑資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=60,
        default_items=100,
        mode='sitemap',
        sitemap_urls=['https://www.abc.net.au/sitemaps/sitemap-index.xml.gz'],
        sitemap_child_pattern='chinese',
        link_pattern='abc\\.net\\.au/chinese/2\\d{3}-\\d{2}-\\d{2}/',
        exclude_keywords=[],
        max_sitemap_files=3,
    ),
    dict(
        slug='cna',
        source='中央社 CNA 全球書面語新聞',
        site='cna.com.tw',
        source_url='https://www.cna.com.tw/',
        feed_url='https://www.cna.com.tw/list/aall.aspx（改為爬取列表頁）',
        license='版權屬中央通訊社（中央社 CNA）及公眾',
        license_note='中央社為台灣政府捐助成立的財團法人通訊社；須註明出處中央社並附原文連結。',
        public_fund_note='中央社由台灣政府（公帑）捐助營運；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=['https://www.cna.com.tw/list/aall.aspx'],
        link_pattern='cna\\.com\\.tw/news/[a-z]+/2\\d{10,}\\.aspx',
        exclude_keywords=['/list/', '/topic/', 'newsletter'],
    ),
    dict(
        slug='sbschinese',
        source='SBS 中文（澳洲特別廣播服務）',
        site='sbs.com.au',
        source_url='https://www.sbs.com.au/language/chinese/zh-hant',
        feed_url='https://www.sbs.com.au/language/chinese/zh-hant/topic/news（改為爬取列表頁）',
        license='版權屬澳洲特別廣播服務公司（SBS）及公眾',
        license_note='SBS 依澳洲《Special Broadcasting Service Act》由聯邦政府資助；須註明出處 SBS 中文並附原文連結。',
        public_fund_note='SBS 由澳洲納稅人公帑資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=40,
        default_items=100,
        mode='list',
        list_urls=[
            'https://www.sbs.com.au/language/chinese/zh-hant/topic/news',
            'https://www.sbs.com.au/language/chinese/zh-hans/topic/news',
            'https://www.sbs.com.au/language/chinese/zh-hant',
            'https://www.sbs.com.au/language/chinese/zh-hans',
        ],
        link_pattern='sbs\\.com\\.au/language/chinese/(zh-hant|zh-hans)/article/',
        exclude_keywords=['podcast-episode', '/listen', '/watch', 'collection'],
    ),
    dict(
        slug='dwchinese',
        source='德國之聲中文網 Deutsche Welle 中文',
        site='dw.com',
        source_url='https://www.dw.com/zh-hant/',
        feed_url='https://www.dw.com/zh-hant/（改為爬取列表頁）',
        license='版權屬德國之聲（Deutsche Welle）及公眾',
        license_note='DW 由德國聯邦政府及各州稅收資助；DW 條款原則上不允許全文轉載，本轉載註明出處並附原文連結，僅作資訊傳遞。',
        public_fund_note='DW 由德國納稅人公帑資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=['https://www.dw.com/zh-hant/'],
        link_pattern='dw\\.com/zh-hant/.+/a-\\d+',
        exclude_keywords=['/suche', '/mediathek', '/av-'],
    ),
    dict(
        slug='kbschinese',
        source='KBS World 韓國廣播公司中文新聞',
        site='world.kbs.co.kr',
        source_url='https://world.kbs.co.kr/chinese/index.htm',
        feed_url='https://world.kbs.co.kr/service/news_list.htm?lang=c（改為爬取列表頁）',
        license='版權屬韓國廣播公司（KBS）及公眾',
        license_note='KBS 依韓國《廣播法》由收視費及政府出資資助；須註明出處 KBS World 並附原文連結。',
        public_fund_note='KBS 由韓國國民收視費（公帑性質）資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=[
            'https://world.kbs.co.kr/service/news_list.htm?lang=c&menu_cate=latestnews',
            'https://world.kbs.co.kr/service/news_list.htm?lang=c&menu_cate=issues',
            'https://world.kbs.co.kr/service/news_list.htm?lang=c&menu_cate=northkorea',
            'https://world.kbs.co.kr/service/news_list.htm?lang=c&menu_cate=business',
            'https://world.kbs.co.kr/service/news_list.htm?lang=c&menu_cate=culture',
            'https://world.kbs.co.kr/service/news_list.htm?lang=c&menu_cate=lifestyle',
            'https://world.kbs.co.kr/service/news_list.htm?lang=c&menu_cate=history',
            'https://world.kbs.co.kr/service/news_list.htm?lang=c&menu_cate=people',
            'https://world.kbs.co.kr/service/news_list.htm?lang=c&menu_cate=travel',
        ],
        link_pattern='kbs\\.co\\.kr/service/news_view\\.htm\\?lang=c&Seq_Code=\\d+',
        exclude_keywords=[],
    ),
    dict(
        slug='8world',
        source='8world 新傳媒中文新聞',
        site='8world.com',
        source_url='https://www.8world.com/',
        feed_url='https://www.8world.com/singapore（改為爬取列表頁）',
        license='版權屬新傳媒私人有限公司（Mediacorp）及公眾',
        license_note='新傳媒為新加坡政府全資擁有（淡馬錫控股）的媒體集團；須註明出處 8world 並附原文連結。',
        public_fund_note='新傳媒（8world）由新加坡政府全資擁有；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=40,
        default_items=100,
        mode='list',
        list_urls=[
            'https://www.8world.com/singapore',
            'https://www.8world.com/world',
            'https://www.8world.com/malaysia',
            'https://www.8world.com/asia',
            'https://www.8world.com/china',
            'https://www.8world.com/business',
            'https://www.8world.com/sports',
            'https://www.8world.com/lifestyle',
            'https://www.8world.com/entertainment',
        ],
        link_pattern='8world\\.com/[a-z-]+/[^/"\\s]+-\\d+$',
        exclude_keywords=['/watch/', '/topic/', '/in-depth/', 'vibes', 'soyoung'],
    ),
    dict(
        slug='bbcchinese',
        source='BBC News 中文（繁體）',
        site='bbc.com',
        source_url='https://www.bbc.com/zhongwen/trad',
        title_suffixes=[' - BBC News 中文', '｜BBC News 中文'],
        feed_url='https://feeds.bbci.co.uk/zhongwen/trad/rss.xml',
        license='版權屬英國廣播公司（BBC）及公眾',
        license_note='BBC 內容受版權保護，須註明出處 BBC News 中文 並附原文連結，僅作資訊傳遞。',
        public_fund_note='BBC 由英國納稅人電視牌照費（licence fee）公幣資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=True,
        timeout=30,
        default_items=100,
        mode='feedpage',
    ),
    dict(
        slug='bbcsimp',
        source='BBC News 中文（简体）',
        site='bbc.com',
        source_url='https://www.bbc.com/zhongwen/simp',
        feed_url='https://feeds.bbci.co.uk/zhongwen/simp/rss.xml',
        license='版权属英国广播公司（BBC）及公眾',
        license_note='BBC 内容受版权保护，须注明出处 BBC News 中文 并附原文连结，仅作资讯传遂。',
        public_fund_note='BBC 由英国纳税人电视牌照费（licence fee）公帑资助；因此公众可以将其内容用于非营利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=True,
        timeout=30,
        default_items=100,
        mode='feedpage',
        title_suffixes=[' - BBC News 中文', '｜BBC News 中文'],
    ),
    dict(
        slug='tdm',
        source='澳廣視 TDM 新聞（澳門廣播電視股份有限公司）',
        site='tdm.com.mo',
        source_url='https://www.tdm.com.mo/zh-hant/news',
        feed_url='https://www.tdm.com.mo/api/v1.0/news（官方 JSON API）',
        license='版權屬澳門廣播電視股份有限公司（TDM）及公眾',
        license_note='TDM 內容受版權保護，須註明出處 澳廣視 TDM 並附原文連結，僅作資訊傳遞。',
        public_fund_note='TDM 由澳門特別行政區政府主要出資（公帑資助）；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='tdm',
    ),
    dict(
        slug='rfacantonese',
        source='自由亞洲電台粵語 RFA Cantonese',
        site='rfa.org',
        source_url='https://www.rfa.org/cantonese',
        feed_url='https://www.rfa.org/cantonese/rss2.xml',
        license='歡迎重用 RFA 原創文字內容及公眾',
        license_note='RFA 條款：歡迎重用原創文字，但嚴禁音訊、影片及圖片，因此本轉載只含文字；須附 RFA 指定致謝字句、原文網址，並保留文中所有超連結。',
        public_fund_note='RFA 由美國國會撥款（USAGM）資助，屬非營利私營媒體；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        no_images=True,
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='feed',
    ),
    dict(
        slug='sbscantonese',
        source='SBS Cantonese（澳洲特別廣播服務粵語頻道）',
        site='sbs.com.au',
        source_url='https://www.sbs.com.au/language/chinese/zh-hant/podcast/sbs-cantonese',
        feed_url='https://feeds.sbs.com.au/sbs-cantonese',
        license='版權屬澳洲特別廣播服務公司（SBS）及公眾',
        license_note='SBS 依澳洲《Special Broadcasting Service Act》由聯邦政府資助；須註明出處 SBS Cantonese 並附原文連結。',
        public_fund_note='SBS 由澳洲納稅人公帑資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='feed',
    ),
    dict(
        slug='nhkenglish',
        source='NHK World Radio Japan News（English）',
        site='nhk.or.jp',
        source_url='https://www3.nhk.or.jp/nhkworld/',
        feed_url='https://www3.nhk.or.jp/rj/podcast/rss/english.xml',
        license='版權屬日本放送協會（NHK）及公眾',
        license_note='NHK 條款對圖片／音訊／影片有特別限制，本轉載只含文字；須註明出處 NHK 並附原文連結。',
        public_fund_note='NHK 由日本國民收視費（公共性質）資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='feed',
    ),
    dict(
        slug='dwenglish',
        source='Deutsche Welle English（德國之聲英文）',
        site='dw.com',
        source_url='https://www.dw.com/en/',
        feed_url='https://rss.dw.com/rdf/rss-en-all',
        license='版權屬德國之聲（Deutsche Welle）及公眾',
        license_note='DW 由德國聯邦政府及各州稅收資助；DW 條款原則上不允許全文轉載，本轉載註明出處並附原文連結，僅作資訊傳遞。',
        public_fund_note='DW 由德國納稅人公帑資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='feed',
    ),
    dict(
        slug='bbcenglish',
        source='BBC News English（英國廣播公司英文）',
        site='bbc.com',
        source_url='https://www.bbc.com/news',
        feed_url='https://feeds.bbci.co.uk/news/rss.xml',
        license='版權屬英國廣播公司（BBC）及公眾',
        license_note='BBC 內容受版權保護，須註明出處 BBC News 並附原文連結，僅作資訊傳遞。',
        public_fund_note='BBC 由英國納稅人電視牌照費（licence fee）公帑資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='feed',
    ),
    dict(
        slug='abcenglish',
        source='ABC News English（澳洲廣播公司英文）',
        site='abc.net.au',
        source_url='https://www.abc.net.au/news',
        feed_url='https://www.abc.net.au/news/feed/51120/rss.xml',
        license='版權屬澳洲廣播公司（ABC）及公眾',
        license_note='ABC 由澳洲納稅人公帑資助；須註明出處 ABC News 並附原文連結。',
        public_fund_note='ABC 由澳洲納稅人公帑資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='feed',
    ),
    dict(
        slug='yna',
        source='韓聯社中文網 Yonhap News（韓國國家通訊社）',
        site='cn.yna.co.kr',
        source_url='https://cn.yna.co.kr/news',
        feed_url='https://cn.yna.co.kr/RSS/news.xml（僅備用，改為爬取列表頁）',
        license='版權屬韓國聯合通訊社（Yonhap News Agency）所有',
        license_note='韓聯社內容受版權保護，須註明出處 韓聯社並附原文連結，僅作資訊傳遞。',
        public_fund_note='韓聯社為韓國法定國家通訊社，接受政府公帑資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=['https://cn.yna.co.kr/news'],
        link_pattern='yna\\.co\\.kr/view/ACK[0-9]+',
        exclude_keywords=[],
    ),
    dict(
        slug='titv',
        source='原視新聞網 TITV News（財團法人原住民族文化事業基金會）',
        site='news.ipcf.org.tw',
        source_url='https://news.ipcf.org.tw/',
        feed_url='https://news.ipcf.org.tw/wp-json/wp/v2/posts?per_page=100&_fields=link,date_gmt（WordPress REST API）',
        license='版權屬原住民族文化事業基金會（財團法人原住民族文化事業基金會）及公眾',
        license_note='TITV 由台灣原住民族文化事業基金會營運（文化部及原民會公帑資助）；須註明出處 原視新聞網並附原文連結，僅作資訊傳遞。',
        public_fund_note='原視新聞網（TITV）由台灣政府公帑資助之原住民族文化事業基金會營運；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='wpjson',
        title_suffixes=[' — TITV News 原視新聞網', ' | TITV News 原視新聞網'],
    ),
    dict(
        slug='hakkanews',
        source='客新聞 HakkaNews（客家公共傳播基金會）',
        site='hakkanews.tw',
        source_url='https://hakkanews.tw/',
        feed_url='https://hakkanews.tw/feed/（僅備用，改為爬取列表頁）',
        license='版權屬客家公共傳播基金會及公眾',
        license_note='客新聞由客家委員會公帑設立之客家公共傳播基金會營運；須註明出處 客新聞並附原文連結，僅作資訊傳遞。',
        public_fund_note='客新聞（HakkaNews）由台灣客家委員會公帑設立之客家公共傳播基金會營運；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=['https://hakkanews.tw/', 'https://hakkanews.tw/category/hakkaradio/'],
        link_pattern='hakkanews\\.tw/2\\d{3}/\\d{2}/\\d{2}/\\d+/',
        exclude_keywords=['page/'],
    ),
    dict(
        slug='zaobao',
        source='聯合早報（新報業媒體信託 SPH Media）',
        site='zaobao.com.sg',
        source_url='https://www.zaobao.com.sg/',
        feed_url='https://www.zaobao.com.sg/rss.xml（僅備用，改為爬取列表頁）',
        license='版權屬新報業媒體信託（SPH Media Trust）所有',
        license_note='聯合早報由新加坡政府資助之新報業媒體信託出版；須註明出處 聯合早報並附原文連結，僅作資訊傳遞。',
        public_fund_note='聯合早報所屬新報業媒體信託獲新加坡政府公帑資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=35,
        default_items=100,
        mode='list',
        list_urls=[
            'https://www.zaobao.com.sg/realtime',
            'https://www.zaobao.com.sg/news/singapore',
            'https://www.zaobao.com.sg/news/china',
            'https://www.zaobao.com.sg/news/world',
            'https://www.zaobao.com.sg/news/sea',
        ],
        link_pattern='zaobao\\.com\\.sg/.+/story\\d+-\\d+',
        exclude_keywords=['/videos', '/multimedia'],
    ),
    dict(
        slug='redants',
        source='紅螞蟻 RedAnts（新報業媒體信託 SPH Media）',
        site='redants.sg',
        source_url='https://www.redants.sg/',
        feed_url='https://www.redants.sg/feed（僅備用，改為爬取列表頁）',
        license='版權屬新報業媒體信託（SPH Media Trust）所有',
        license_note='紅螞蟻由新加坡政府資助之新報業媒體信託出版；須註明出處 紅螞蟻並附原文連結，僅作資訊傳遞。',
        public_fund_note='紅螞蟻所屬新報業媒體信託獲新加坡政府公帑資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=['https://www.redants.sg/'],
        link_pattern='redants\\.sg/.+/story-\\d+',
        exclude_keywords=['/videos/'],
    ),
    dict(
        slug='bernama',
        source='馬新社中文網 BERNAMA（馬來西亞國家新聞社）',
        site='bernama.com',
        source_url='https://bernama.com/man/',
        feed_url='https://bernama.com/man/feed/（僅備用，改為爬取列表頁）',
        license='版權屬馬來西亞國家新聞社（BERNAMA）所有',
        license_note='馬新社為馬來西亞政府公帑營運之國家通訊社；須註明出處 馬新社並附原文連結，僅作資訊傳遞。',
        public_fund_note='馬新社（BERNAMA）由馬來西亞通訊部公帑營運；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=['https://bernama.com/man/'],
        link_pattern='bernama\\.com/man/news\\.php\\?id=\\d+',
        exclude_keywords=[],
    ),
    dict(
        slug='tvsarawak',
        source='砂拉越電視台 TVS 華語（Sarawak Media Group）',
        site='tvsarawak.my',
        source_url='https://www.tvsarawak.my/category/mandarin-2/',
        feed_url='https://www.tvsarawak.my/feed/（僅備用，改為爬取列表頁）',
        license='版權屬砂拉越州政府 Sarawak Media Group 及公眾',
        license_note='TVS 由砂拉越州政府全資擁有之 Sarawak Media Group 營運；須註明出處 TVS 華語並附原文連結，僅作資訊傳遞。',
        public_fund_note='砂拉越電視台（TVS）由砂拉越州政府全資擁有；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=['https://www.tvsarawak.my/category/mandarin-2/'],
        link_pattern='tvsarawak\\.my/2\\d{3}/\\d{2}/\\d{2}/',
        exclude_keywords=['page/'],
    ),
    dict(
        slug='vietnamplus',
        source='VietnamPlus 中文（越南通訊社 VNA）',
        site='zh.vietnamplus.vn',
        source_url='https://zh.vietnamplus.vn/',
        feed_url='https://zh.vietnamplus.vn/rss（僅備用，改為爬取列表頁）',
        license='版權屬越南通訊社（Vietnam News Agency）所有',
        license_note='VietnamPlus 屬越南國家通訊社（國家財政撥款）；須註明出處 VietnamPlus 並附原文連結，僅作資訊傳遞。',
        public_fund_note='VietnamPlus 由越南國家通訊社（國家財政撥款）營運；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=35,
        default_items=100,
        mode='list',
        list_urls=['https://zh.vietnamplus.vn/'],
        link_pattern='vietnamplus\\.vn/article-post\\d+\\.vnp',
        exclude_keywords=[],
    ),
    dict(
        slug='nhandan',
        source='越南人民報網中文 Nhan Dan（越共中央機關報）',
        site='cn.nhandan.vn',
        source_url='https://cn.nhandan.vn/',
        feed_url='https://cn.nhandan.vn/rss（僅備用，改為爬取列表頁）',
        license='版權屬越南人民報（Nhan Dan）所有',
        license_note='越南人民報為越共中央機關報（國家與黨政財政支持）；須註明出處 越南人民報網並附原文連結，僅作資訊傳遞。',
        public_fund_note='越南人民報網由越南共產黨及國家財政支持；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=35,
        default_items=100,
        mode='list',
        list_urls=['https://cn.nhandan.vn/'],
        link_pattern='nhandan\\.vn/article-post\\d+\\.html',
        exclude_keywords=[],
    ),
    dict(
        slug='sggp',
        source='華文《西貢解放日報》Sai Gon Giai Phong（胡志明市市委機關報）',
        site='cn.sggp.org.vn',
        source_url='https://cn.sggp.org.vn/',
        feed_url='https://cn.sggp.org.vn/rss（僅備用，改為爬取列表頁）',
        license='版權屬西貢解放日報（Sai Gon Giai Phong）所有',
        license_note='西貢解放日報為胡志明市市委機關報（越南唯一華文日報）；須註明出處 西貢解放日報並附原文連結，僅作資訊傳遞。',
        public_fund_note='西貢解放日報為胡志明市市委機關報（國有黨政媒體）；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=35,
        default_items=100,
        mode='list',
        list_urls=['https://cn.sggp.org.vn/'],
        link_pattern='sggp\\.org\\.vn/.+post\\d+\\.html',
        exclude_keywords=[],
    ),
    dict(
        slug='akp',
        source='柬埔寨新聞社中文 AKP（Agence Kampuchea Presse）',
        site='cn.akp.gov.kh',
        source_url='https://cn.akp.gov.kh/post/category/36',
        feed_url='https://cn.akp.gov.kh/post/category/36（僅備用，改為爬取分類頁）',
        license='版權屬柬埔寨新聞社（AKP）所有',
        license_note='AKP 為柬埔寨新聞部轄下國家通訊社；須註明出處 柬埔寨新聞社並附原文連結，僅作資訊傳遞。',
        public_fund_note='柬埔寨新聞社（AKP）由柬埔寨新聞部公帑營運；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=[
            'https://cn.akp.gov.kh/post/category/36',
            'https://cn.akp.gov.kh/post/category/37',
            'https://cn.akp.gov.kh/post/category/38',
            'https://cn.akp.gov.kh/post/category/39',
            'https://cn.akp.gov.kh/post/category/40',
        ],
        link_pattern='akp\\.gov\\.kh/post/detail/\\d+',
        exclude_keywords=[],
    ),
    dict(
        slug='appchinese',
        source='巴基斯坦聯合通訊社中文 APP（Associated Press of Pakistan）',
        site='chinese.app.com.pk',
        source_url='https://chinese.app.com.pk/',
        feed_url='https://chinese.app.com.pk/feed/（僅備用，改為爬取列表頁）',
        license='版權屬巴基斯坦聯合通訊社（APP）所有',
        license_note='APP 為巴基斯坦國家通訊社（政府公帑營運）；須註明出處 巴基斯坦聯合通訊社並附原文連結，僅作資訊傳遞。',
        public_fund_note='巴基斯坦聯合通訊社（APP）由巴基斯坦政府公帑營運；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=['https://chinese.app.com.pk/'],
        link_pattern='app\\.com\\.pk/2\\d{3}/\\d{2}/\\d{2}/\\d+/',
        exclude_keywords=[],
    ),
    dict(
        slug='rnzchinese',
        source='RNZ 中文（紐西蘭公共廣播電台 Radio New Zealand）',
        site='rnz.co.nz',
        source_url='https://www.rnz.co.nz/news/chinese',
        feed_url='https://www.rnz.co.nz/rss（僅備用，改為爬取列表頁）',
        license='版權屬紐西蘭公共廣播電台（RNZ）所有；RNZ 內容以 CC BY-NC 4.0 授權重用',
        license_note='RNZ 為紐西蘭 Crown Entity（公帑撥款公共廣播）；須註明出處 RNZ 並附原文連結，僅作資訊傳遞。',
        public_fund_note='RNZ 由紐西蘭政府公帑撥款（Crown Entity）；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=['https://www.rnz.co.nz/news/chinese', 'https://www.rnz.co.nz/news/chinese-featured'],
        link_pattern='rnz\\.co\\.nz/news/(chinese|chinese-featured)/\\d+',
        exclude_keywords=[],
    ),
    dict(
        slug='montsame',
        source='蒙通社中文 MONTSAME（蒙古國家通訊社）',
        site='montsame.mn',
        source_url='https://montsame.mn/cn',
        feed_url='https://montsame.mn/cn（僅備用，改為爬取列表頁）',
        license='版權屬蒙古國家通訊社（MONTSAME）所有',
        license_note='蒙通社為蒙古國家通訊社（政府公帑）；須註明出處 蒙通社並附原文連結，僅作資訊傳遞。',
        public_fund_note='蒙通社（MONTSAME）由蒙古國政府公帑營運；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=35,
        default_items=100,
        mode='list',
        list_urls=['https://montsame.mn/cn'],
        link_pattern='montsame\\.mn/cn/article/[A-Za-z0-9_-]+',
        exclude_keywords=[],
    ),
    dict(
        slug='kabar',
        source='卡巴爾國家通訊社中文 Kabar（吉爾吉斯）',
        site='cn.kabar.kg',
        source_url='https://cn.kabar.kg/',
        feed_url='https://cn.kabar.kg/feed/（僅備用，改為爬取列表頁）',
        license='版權屬卡巴爾國家通訊社（Kabar）所有',
        license_note='Kabar 為吉爾吉斯官方國家通訊社；須註明出處 卡巴爾通訊社並附原文連結，僅作資訊傳遞。',
        public_fund_note='卡巴爾通訊社（Kabar）為吉爾吉斯官方國家通訊社（公帑營運）；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=['https://cn.kabar.kg/'],
        link_pattern='kabar\\.kg/news/\\d+/?',
        exclude_keywords=[],
    ),
    dict(
        slug='uza',
        source='烏茲別克國家通訊社中文 UzA',
        site='uza.uz',
        source_url='https://uza.uz/cn',
        feed_url='https://uza.uz/cn（僅備用，改為爬取列表頁）',
        license='版權屬烏茲別克國家通訊社（UzA）所有',
        license_note='UzA 為烏茲別克官方國家通訊社；須註明出處 烏茲別克國家通訊社並附原文連結，僅作資訊傳遞。',
        public_fund_note='烏茲別克國家通訊社（UzA）由烏茲別克政府公帑營運；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=['https://uza.uz/cn'],
        link_pattern='uza\\.uz/cn/posts/\\w+',
        exclude_keywords=[],
    ),
    dict(
        slug='armenpress',
        source='亞美尼亞通訊社中文 ARMENPRESS',
        site='armenpress.am',
        source_url='https://armenpress.am/zh',
        feed_url='https://armenpress.am/zh/rss（僅備用，改為爬取列表頁）',
        license='版權屬亞美尼亞通訊社（ARMENPRESS）所有',
        license_note='ARMENPRESS 為亞美尼亞國有國家通訊社；須註明出處 ARMENPRESS 並附原文連結，僅作資訊傳遞。',
        public_fund_note='亞美尼亞通訊社（ARMENPRESS）為亞美尼亞國家通訊社（國有公帑營運）；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        http2=False,
        default_items=100,
        mode='list',
        list_urls=['https://armenpress.am/zh/articles', 'https://armenpress.am/zh'],
        link_pattern='armenpress\\.am/zh/article/\\d+',
        exclude_keywords=[],
    ),
    dict(
        slug='belta',
        source='白通社中文 BelTA（白俄羅斯國家通訊社）',
        site='chn.belta.by',
        source_url='https://chn.belta.by/',
        feed_url='https://chn.belta.by/rss（僅備用，改為爬取列表頁）',
        license='版權屬白俄羅斯國家通訊社（BelTA）所有',
        license_note='BelTA 為白俄羅斯國家通訊社（國有）；須註明出處 白通社並附原文連結，僅作資訊傳遞。',
        public_fund_note='白通社（BelTA）為白俄羅斯國家通訊社（國有公帑營運）；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=['https://chn.belta.by/all_news'],
        link_pattern='belta\\.by/(president|politics|society|economics)/view/[0-9a-zA-Z-]+/',
        exclude_keywords=['all-rubric'],
    ),
    dict(
        slug='trtchinese',
        source='TRT 中文（土耳其國家公共廣播電視公司）',
        site='trtzhongwen.com',
        source_url='https://www.trtzhongwen.com/',
        feed_url='https://www.trtzhongwen.com/feed（僅備用，改為爬取列表頁）',
        license='版權屬土耳其廣播電視公司（TRT）所有',
        license_note='TRT 為土耳其國家公共廣播電視公司（公帑營運）；須註明出處 TRT 中文並附原文連結，僅作資訊傳遞。',
        public_fund_note='TRT 由土耳其政府公帑營運；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=40,
        default_items=100,
        mode='list',
        list_urls=['https://www.trtzhongwen.com/', 'https://www.trtzhongwen.com/zheng-zhi'],
        link_pattern='trtzhongwen\\.com/article/[0-9a-f]{8,}',
        exclude_keywords=[],
    ),
    dict(
        slug='apsdz',
        source='阿爾及利亞新聞社中文 APS（Algérie Presse Service）',
        site='aps.dz',
        source_url='https://www.aps.dz/cn',
        feed_url='https://www.aps.dz/cn?format=feed（僅備用，改為爬取列表頁）',
        license='版權屬阿爾及利亞新聞社（APS）所有',
        license_note='APS 為阿爾及利亞國家通訊社（公帑營運）；須註明出處 阿爾及利亞新聞社並附原文連結，僅作資訊傳遞。',
        public_fund_note='阿爾及利亞新聞社（APS）由阿爾及利亞政府公帑營運；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=['https://www.aps.dz/cn'],
        link_pattern='aps\\.dz/cn/.*mx[0-9a-z]{6,10}-',
        exclude_keywords=[],
    ),
    dict(
        slug='shihang',
        source='世界銀行中文 World Bank（國際復興開發銀行）',
        site='shihang.org',
        source_url='https://www.shihang.org/zh/news',
        feed_url='https://www.shihang.org/zh/news（僅備用，改為爬取列表頁）',
        license='版權屬世界銀行集團（World Bank Group）所有；一般允許註明出處嘅非商業轉載',
        license_note='世界銀行內容受版權保護，須註明出處 世界銀行並附原文連結，僅作資訊傳遞。',
        public_fund_note='世界銀行由成員國政府出資（跨國政府組織）；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=['https://www.shihang.org/zh/news'],
        link_pattern='shihang\\.org/zh/news/[a-z-]+/2\\d{3}/',
        exclude_keywords=[],
    ),
    dict(
        slug='rri',
        source='羅馬尼亞國際廣播電台中文 RRI（Radio România Internațional）',
        site='rri.ro',
        source_url='https://www.rri.ro/zh-hans',
        feed_url='https://www.rri.ro/zh-hans/feed（僅備用，改為爬取分類歸檔頁）',
        license='版權屬羅馬尼亞國際廣播電台（RRI）所有',
        license_note='RRI 為羅馬尼亞國營廣播電台對外頻道（國會公帑撥款）；須註明出處 RRI 並附原文連結，僅作資訊傳遞。',
        public_fund_note='羅馬尼亞國際廣播電台（RRI）由羅馬尼亞國會公帑撥款；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=30,
        default_items=100,
        mode='list',
        list_urls=[
            'https://www.rri.ro/zh-hans/%e7%8e%b0%e5%ae%9e%e6%97%b6%e4%ba%8b/%e7%bd%97%e4%b8%ad%e5%85%b3%e7%b3%bb',
            'https://www.rri.ro/zh-hans/%e7%8e%b0%e5%ae%9e%e6%97%b6%e4%ba%8b/%e6%96%b0%e9%97%bb%e6%97%b6%e4%ba%8b',
            'https://www.rri.ro/zh-hans/%e7%8e%b0%e5%ae%9e%e6%97%b6%e4%ba%8b/%e6%96%b0%e9%97%bb%e6%97%b6%e4%ba%8b/page/2/',
            'https://www.rri.ro/zh-hans/%e7%8e%b0%e5%ae%9e%e6%97%b6%e4%ba%8b/%e6%97%b6%e4%ba%8b%e8%bf%b0%e8%af%84',
            'https://www.rri.ro/zh-hans/%e7%8e%b0%e5%ae%9e%e6%97%b6%e4%ba%8b/%e4%b8%80%e5%91%a8%e8%a6%81%e9%97%bb%e5%9b%9e%e9%a1%be',
        ],
        link_pattern='-id\\d+\\.html',
        exclude_keywords=[],
    ),
    dict(
        slug='vovworld',
        source='越南之聲 VOV5 中文（越南國家廣播電台對外部）',
        site='vovworld.vn',
        source_url='https://vovworld.vn/zh-CN',
        feed_url='https://vovworld.vn/zh-CN/rss（僅備用，改為爬取列表頁）',
        license='版權屬越南之聲（Voice of Vietnam）所有',
        license_note='VOV 為越南國家廣播電台（公帑撥款）；須註明出處 越南之聲並附原文連結，僅作資訊傳遞。',
        public_fund_note='越南之聲（VOV）由越南政府公帑撥款；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=35,
        default_items=100,
        mode='list',
        list_urls=['https://vovworld.vn/zh-CN'],
        link_pattern='vovworld\\.vn/zh-CN/[a-z0-9/-]+-\\d{6,}\\.vov5',
        exclude_keywords=[],
    ),
    dict(
        slug='swissinfo',
        source='瑞士資訊 SWI swissinfo.ch 中文（SRG SSR）',
        site='swissinfo.ch',
        source_url='https://www.swissinfo.ch/chi',
        feed_url='https://www.swissinfo.ch/chi/rss（僅備用，改用 Google News sitemap）',
        license='版權屬瑞士廣播電視集團（SRG SSR）所有',
        license_note='swissinfo.ch 屬 SRG SSR（收視費及聯邦政府撥款）；須註明出處 swissinfo.ch 並附原文連結，僅作資訊傳遞。',
        public_fund_note='瑞士資訊（swissinfo.ch）由瑞士公帑（收視費＋聯邦撥款）資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=35,
        default_items=100,
        mode='sitemap',
        sitemap_urls=['https://www.swissinfo.ch/chi/news-sitemap.xml'],
        sitemap_child_pattern='',
        link_pattern='swissinfo\\.ch/chi/.+',
        exclude_keywords=['news-sitemap', '/asset', '/service'],
        max_sitemap_files=2,
        sort_posts=True,
    ),
    dict(
        slug='deutschland',
        source='deutschland.de 中文版（德國聯邦外交部資助）',
        site='deutschland.de',
        source_url='https://www.deutschland.de/zh-hans',
        feed_url='https://www.deutschland.de/sitemap.xml（改用 sitemap）',
        license='版權屬德國聯邦政府（deutschland.de 編輯部）所有',
        license_note='deutschland.de 由德國聯邦外交部公帑資助；須註明出處 deutschland.de 並附原文連結，僅作資訊傳遞。',
        public_fund_note='deutschland.de 由德國聯邦外交部公帑資助；因此公眾可以將其內容用於非營利用途；this media source uses public funds, aka people\'s money; therefore, people get to use its contents for non-profit use cases.',
        fetch_fulltext=False,
        timeout=35,
        default_items=100,
        mode='sitemap',
        sitemap_urls=[
            'https://www.deutschland.de/sitemap.xml?page=1',
            'https://www.deutschland.de/sitemap.xml?page=2',
            'https://www.deutschland.de/sitemap.xml?page=3',
        ],
        sitemap_child_pattern='',
        link_pattern='deutschland\\.de/zh-hans/[a-z0-9-]{3,}',
        exclude_keywords=['newsletter', '/app', 'rss'],
        max_sitemap_files=3,
        sort_posts=True,
    ),
]


def make_docstring(cfg):
    mode = cfg["mode"]
    if mode == "graphql":
        how = "經 https://api.cofacts.tw/graphql API 取得最新查核紀錄"
    elif mode == "watchout":
        how = "網站無 RSS feed，抓取 https://watchout.tw/news 列表頁再逐篇取 og 資料"
    elif mode == "list":
        how = "純列表頁爬取（唔用 RSS）：抓取設定嘅列表頁抽文章連結，再逐篇抓文章頁取 og 資料＋內文"
    elif mode == "sitemap":
        how = "抓取網站 sitemap（非 feed）取得文章連結＋lastmod 排序，再逐篇抓文章頁（og:title／og:description／發布日期／作者＋完整全文）"
    elif mode == "hybrid":
        how = "混合模式：RSS feed＋網站列表頁攞文章連結，再逐篇抓文章頁（og:title／og:description／發布日期／作者＋完整全文）"
    elif mode == "feedpage":
        how = "feedpage 模式：官方 feed 只攞文章清單（feed 內文常係 summary），再逐篇抓文章頁取完整全文"
    elif mode == "tdm":
        how = "澳廣視 TDM 官方 JSON API（/api/v1.0/news）：直接取標題＋完整 HTML 內文＋圖片＋日期，免抓 SPA 頁面"
    elif mode == "wpjson":
        how = "經 WordPress REST API（wp-json wp/v2/posts）取得最新文章連結＋日期，再逐篇抓文章頁（og:title／h1／完整內文）"
    else:
        how = f"抓取 RSS/ATOM feed：{cfg['feed_url']}"
    fulltext = "完整全文；所有圖片一律改經 wsrv.nl CDN（w=800、webp、q=75）並確保 ≤100 KB；wsrv 失敗時自動改試 wsrv+DDG（external-content.duckduckgo.com/iu）組合，再不行改試 wsrv+i3.wp.com 組合（wp.com 只收無參數圖片）"
    doc = (
        f"{cfg['source']} 轉載產生器\n\n"
        f"資料來源：{how}\n"
        f"官方網站：{cfg['source_url']}\n"
        f"授權條款：{cfg['license']}\n"
        f"轉載條件：{cfg['license_note']}\n"
        f"內容深度：{fulltext}\n\n"
        "用法：\n"
        f"    python3 {cfg['slug']}.py\n\n"
        "環境變數：\n"
        "    MAX_ITEMS    最多輸出幾多篇（預設 " + str(cfg["default_items"]) + "）\n"
        "    TIMEOUT      單一 HTTP 請求逾時秒數（預設 " + str(cfg["timeout"]) + "）\n"
        "    MAX_RETRIES  每個請求最多重試幾多次（預設 3）\n"
        "    RSS_WORKERS  worker threads 數目覆蓋（預設自動：free-threaded build 用最多 8 條）\n"
        "    LOG_FILE     檔案日誌路徑（預設 code/output/" + cfg["slug"] + ".log）\n"
    )
    if mode == "sitemap":
        doc += "    MAX_SITEMAP_FILES  最多抓幾多個 sitemap 檔（預設 " + str(cfg.get("max_sitemap_files", 6)) + "）\n"
    doc += (
        "\n輸出：<repo>/feeds/" + cfg["slug"] + ".xml（RSS 2.0）＋ <repo>/feeds/" + cfg["slug"] + ".md（Markdown 匯總），\n"
        "      每篇附出處＋授權署名尾註，全部原子寫入；另產 code/output/" + cfg["slug"] + ".log 檔案日誌\n\n"
        "HTTP 快取（平價 revalidation，同 rthk.py 一套設計）：\n"
        "    · hishel（RFC 9111 模式）＋ AsyncSqliteStorage 內嵌 SQLite 快取（code/output/" + cfg["slug"] + ".httpcache*.sqlite3，\n"
        "      每條 worker thread 獨立一個 DB，免鎖競爭）\n"
        "    · 所有回應一律改寫成 Cache-Control: max-age=0, must-revalidate（保留 no-store）→ 強制每次重用\n"
        "      前都要向 origin 做條件式 revalidate（If-None-Match／If-Modified-Since），server 回 304 就直接用返\n"
        "      快取 body——即係 always_revalidate=True 嘅語義，平＋快＋輕\n"
        "    · CacheOptions(allow_stale=True, shared=False)：用戶指定嘅 allow_stale 已開啟；RFC 規定 must-revalidate\n"
        "      回應不得用 stale，所以呢個選項喺呢個組合下係保底性質，唔會反而跳過驗證\n"
        "    · response.extensions['caching'] 統計 revalidated／from_cache 次數，執行完會印出嚟\n\n"
        "執行模式（同 rthk.py 一套設計）：\n"
        "    · 完全異步：httpx AsyncClient（HTTP/2）＋ asyncio，每個 worker 一條獨立 event loop\n"
        "    · 自由執行緒：喺 free-threaded build（python3.14t，PEP 703／779）會自動用多條 worker\n"
        "      threads（每條獨立 client），所有共享統計以 threading.Lock 保護；一般 build 用單一 loop\n"
        "    · 圖片：全部經 wsrv.nl CDN（w=800、webp），q=75 起步每輪 -5 至 q=1，\n"
        "      HEAD 檢查確保每張 ≤100 KB，失敗逐張記錄原因；\n"
        "      wsrv 直連失敗（failed／timed out／refused／denied）時，自動改試\n"
        "      wsrv+DDG（external-content.duckduckgo.com/iu/?u=）組合，再不行改試\n"
        "      wsrv+i3.wp.com 組合（wp.com 只收無參數圖片，query 自動剝走）\n\n"
        "生產級配置：SIGTERM 優雅關機、UTF-8 輸出重設、指數退避重試、UA 輪換、原子寫入、檔案日誌\n\n"
        "離開代碼：0 成功；2 無任何文章；130 使用者中斷（SIGINT／SIGTERM）"
    )
    return doc
def render(cfg):
    mode = cfg["mode"]
    if mode == "graphql":
        fetch = COFACTS_FETCH_ITEMS.replace("@@DEFAULT_ITEMS@@", str(cfg["default_items"]))
        load_page = False
    elif mode == "watchout":
        fetch = WATCHOUT_FETCH_ITEMS
        load_page = False
    elif mode == "list":
        fetch = LIST_FETCH_ITEMS
        fetch = fetch.replace("@@LIST_URLS@@", py_literal(cfg["list_urls"]))
        fetch = fetch.replace("@@LIST_LINK_PATTERN@@", py_literal(cfg["link_pattern"]))
        fetch = fetch.replace("@@EXCLUDE_KEYWORDS@@", py_literal(cfg["exclude_keywords"]))
        load_page = True
    elif mode == "sitemap":
        fetch = SITEMAP_FETCH_ITEMS
        fetch = fetch.replace("@@SITEMAP_URLS@@", py_literal(cfg["sitemap_urls"]))
        fetch = fetch.replace("@@SITEMAP_CHILD_PATTERN@@", py_literal(cfg["sitemap_child_pattern"]))
        fetch = fetch.replace("@@LINK_PATTERN@@", py_literal(cfg["link_pattern"]))
        fetch = fetch.replace("@@EXCLUDE_KEYWORDS@@", py_literal(cfg["exclude_keywords"]))
        fetch = fetch.replace("@@MAX_SITEMAP_FILES@@", str(cfg["max_sitemap_files"]))
        fetch = fetch.replace("@@SORT_POSTS@@", repr(cfg.get("sort_posts", True)))
        fetch = fetch.replace("@@REVERSE_SITEMAP@@", repr(cfg.get("reverse_sitemap", False)))
        load_page = True
    elif mode == "hybrid":
        fetch = HYBRID_FETCH_ITEMS
        fetch = fetch.replace("@@HYBRID_LIST_URLS@@", py_literal(cfg["list_urls"]))
        fetch = fetch.replace("@@HYBRID_LINK_PATTERN@@", py_literal(cfg["link_pattern"]))
        fetch = fetch.replace("@@EXCLUDE_KEYWORDS@@", py_literal(cfg["exclude_keywords"]))
        load_page = True
    elif mode == "feedpage":
        fetch = FEED_FETCH_ITEMS
        load_page = True
    elif mode == "tdm":
        fetch = TDM_FETCH_ITEMS
        load_page = False
    elif mode == "wpjson":
        fetch = WPJSON_FETCH_ITEMS
        load_page = True
    else:
        fetch = FEED_FETCH_ITEMS
        load_page = False
    out = TEMPLATE
    out = out.replace("@@DOCSTRING@@", make_docstring(cfg))
    out = out.replace("@@SOURCE@@", py_literal(cfg["source"]))
    out = out.replace("@@SITE_NAME@@", py_literal(cfg["site"]))
    out = out.replace("@@SOURCE_URL@@", py_literal(cfg["source_url"]))
    out = out.replace("@@FEED_URL@@", py_literal(cfg["feed_url"]))
    out = out.replace("@@LICENSE@@", py_literal(cfg["license"]))
    out = out.replace("@@LICENSE_NOTE@@", py_literal(cfg["license_note"]))
    out = out.replace("@@PUBLIC_FUND_NOTE@@", py_literal(cfg.get("public_fund_note", "")))
    out = out.replace("@@TITLE_SUFFIXES@@", py_literal(tuple(cfg.get("title_suffixes", ()))))
    out = out.replace("@@NO_IMAGES@@", repr(bool(cfg.get("no_images", False))))
    out = out.replace("@@FETCH_FULLTEXT@@", repr(cfg["fetch_fulltext"]))
    out = out.replace("@@LOAD_ARTICLE_PAGE@@", repr(load_page))
    out = out.replace("@@SLUG@@", py_literal(cfg["slug"]))
    out = out.replace("@@DEFAULT_ITEMS@@", py_literal(str(cfg["default_items"])))
    out = out.replace("@@TIMEOUT@@", py_literal(str(cfg["timeout"])))
    out = out.replace("@@HTTP2@@", repr(bool(cfg.get("http2", True))))
    out = out.replace("@@FETCH_ITEMS@@", fetch)
    return out



def main():
    required_common = (
        "slug", "source", "site", "source_url", "feed_url", "license",
        "license_note", "fetch_fulltext", "timeout", "default_items", "mode",
    )
    required_by_mode = {
        "list": ("list_urls", "link_pattern", "exclude_keywords"),
        "hybrid": ("list_urls", "link_pattern", "exclude_keywords"),
        "sitemap": ("sitemap_urls", "sitemap_child_pattern", "link_pattern", "exclude_keywords", "max_sitemap_files"),
    }
    seen_slugs = set()
    for cfg in CONFIGS:
        slug = cfg.get("slug", "?")
        if slug in seen_slugs:
            raise SystemExit(f"duplicate slug in CONFIGS: {slug}")
        seen_slugs.add(slug)
        for key in required_common + required_by_mode.get(cfg.get("mode"), ()):
            if key not in cfg:
                raise SystemExit(f"CONFIGS[{slug}] missing required key: {key} (mode={cfg.get('mode')})")
    for cfg in CONFIGS:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), cfg["slug"] + ".py")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(render(cfg))
        print("written:", path)


if __name__ == "__main__":
    main()
