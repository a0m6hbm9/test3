#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""_engine ─ 全 pipeline 共用引擎（由 _gen.py template 第二階段抽出，2026-12-11）。

全部生成腳本（code/<slug>.py）經 template 嘅薄包裝呼叫呢度嘅函數，唔好喺單個腳本
複製呢套邏輯。每個源嘅常數（SOURCE／LICENSE／路徑／計數器…）由 template 組裝成
``Ctx`` 傳入，集合類欄位傳入嘅係同一批物件（list/dict），所以 template 全域
同 engine 共享同一份狀態。
"""
import asyncio
import hashlib
import html as html_mod
import json as json_mod
import os
import re
import sqlite3
import threading
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, quote as urlquote, urlencode, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup
from feedgen.feed import FeedGenerator

from feed_clean import (absolutize_url, atom_cdata_normalize, atomic_write_text, clean_article_html,
                        clean_text_line, clean_title, dedup_items, dedupe_by_link, dedupe_by_title_date,
                        filter_substance, img_identity, md_url_encode, norm_title_key, og_text, parse_date,
                        plaintext_html, plaintext_md_text, plaintext_text, unescape_text_deep,
                        _dedupe_alt_and_captions as _dedupe_alt)
from rss_imageopt import (favicon_url, normalize_original_url, optimize_image_quality,
                          wsrv_base_url, wsrv_base_url_raw)
from _concurrency import detect_cpu_cores, worker_count
from _httpclient import fetch_with_retry as _http_fetch, jina_headers


@dataclass
class Ctx:
    slug: str
    source: str
    site_name: str
    source_url: str
    license: str
    feed_url: str = ""
    license_note: str = ""
    public_fund_note: str = ""
    title_suffixes: tuple = ()
    no_images: bool = False
    fetch_fulltext: bool = False
    load_article_page: bool = True
    output_file: str = ""
    output_md: str = ""
    output_hd_file: str = ""
    output_md_hd: str = ""
    output100_file: str = ""
    output_md100: str = ""
    output100_hd_file: str = ""
    output_md100_hd: str = ""
    state_db: str = ""
    max_items: int = 100
    timeout: float = 30.0
    max_retries: int = 3
    retry_backoff: float = 2.0
    user_agents: tuple = ()
    log_fn: object = None
    stats_lock: object = field(default_factory=threading.Lock)
    image_records: list = field(default_factory=list)
    image_failures: list = field(default_factory=list)
    counters: dict = field(default_factory=dict)
    img_choose_cache: dict = field(default_factory=dict)
    stale_urls: list = field(default_factory=list)
    pending: dict = field(default_factory=lambda: {"n": 0})
    direct_fail_counts: dict = field(default_factory=dict)
    cache_status_fn: object = None
    client_factory: object = None

    @property
    def log(self):
        if self.log_fn is not None:
            return self.log_fn
        return lambda icon, message: print(f"{icon} {message}", flush=True)


async def _fetch(ctx, client, url, method="GET", retries=None, **kwargs):
    return await _http_fetch(
        client, url, method=method, retries=retries,
        max_retries=ctx.max_retries, user_agents=ctx.user_agents,
        retry_backoff=ctx.retry_backoff, log_fn=ctx.log,
        on_cache_status=ctx.cache_status_fn, **kwargs,
    )


_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SITEKIT_TEXT_RE = re.compile(r"^\[?googlesitekit[-a-z0-9_]*\]?$", re.IGNORECASE)


def strip_title_suffix(ctx, t):
    return clean_title(t, ctx.slug, ctx.title_suffixes, ctx.site_name, ctx.source)


def is_junk_text(t):
    return bool(_SITEKIT_TEXT_RE.match(t.strip()))


def _clean_tags(raw):
    # 標籤清理：去空白／控制字元、去重、限長限量（來源俾幾多都唔好成版塞入 feed）
    out = []
    for _t in raw or ():
        _t = _CTRL_CHARS_RE.sub("", str(_t)).strip()
        if _t and len(_t) <= 40 and _t not in out:
            out.append(_t)
        if len(out) >= 10:
            break
    return out


def make_item(ctx, title, link, published=None, author="", content_html="", summary="", source_updated=None, tags=()):
    author = _CTRL_CHARS_RE.sub("", author).strip()
    if author.startswith("http"):
        author = ""
    clean_t = re.sub(r"\*\*([^*]+)\*\*", r"\1", strip_title_suffix(ctx, unescape_text_deep(_CTRL_CHARS_RE.sub("", title.strip())))) or link
    content_html = clean_article_html(
        ctx.slug, _CTRL_CHARS_RE.sub("", content_html or ""), title=clean_t
    )
    return {
        "title": clean_t,
        "link": link,
        "published": published,
        "author": author,
        "content_html": content_html,
        "summary": unescape_text_deep(_CTRL_CHARS_RE.sub("", summary or "")),
        # 來源提供嘅文章更新時間（有先有）；用嚟做 Atom entry <updated> 嘅來源值
        "source_updated": source_updated,
        "tags": _clean_tags(tags),
    }


# 來源 feed／sitemap 連結常帶追蹤參數（BBC at_medium／at_campaign／at_*、utm_*、fbclid…），
# 會令同一文以不同參數值產出重複 entry／id，連結亦不乾淨。進入 item 前統一剔除，
# 只保留實際路徑／必要查詢參數，不改動連結本身指向。
_TRACKING_PARAM_PREFIXES = ("at_", "utm_", "fbclid", "gclid", "igshid", "mc_cid", "mc_eid")


def _strip_url_tracking_params(url):
    if not url:
        return url
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    if not parts.query:
        return url
    kept = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if k not in _TRACKING_PARAM_PREFIXES and not k.startswith(_TRACKING_PARAM_PREFIXES)]
    if len(kept) == len(parse_qsl(parts.query, keep_blank_values=True)):
        return url
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(kept), parts.fragment))


def parse_feed(ctx, raw_bytes):
    root = ET.fromstring(raw_bytes)
    items = []
    if root.tag.rstrip().endswith("RDF"):
        rss_ns = "{http://purl.org/rss/1.0/}"
        for entry in root.findall(rss_ns + "item"):
            title = (entry.findtext(rss_ns + "title", "") or "").strip()
            link = _strip_url_tracking_params((entry.findtext(rss_ns + "link", "") or "").strip())
            published = parse_date(entry.findtext("{http://purl.org/dc/elements/1.1/}date", "") or "")
            content = (entry.findtext("{http://purl.org/rss/1.0/modules/content/}encoded", "") or "").strip()
            summary = (entry.findtext(rss_ns + "description", "") or "").strip()
            _tags = [(x.text or "").strip() for x in entry.findall("{http://purl.org/dc/elements/1.1/}subject")]
            items.append(make_item(ctx, title, link, published, "", content, summary, tags=_tags))
        return items
    if root.tag.rstrip().endswith("feed"):
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        for entry in root.findall("atom:entry", ns):
            title = (entry.findtext("atom:title", "", ns) or "").strip()
            link = ""
            for lnk in entry.findall("atom:link", ns):
                if lnk.get("rel") in (None, "alternate"):
                    link = _strip_url_tracking_params(lnk.get("href", ""))
                    break
            content = entry.findtext("atom:content", "", ns) or ""
            summary = entry.findtext("atom:summary", "", ns) or ""
            published = parse_date(entry.findtext("atom:published", "", ns) or entry.findtext("atom:updated", "", ns))
            author_el = entry.find("atom:author/atom:name", ns)
            author = author_el.text.strip() if author_el is not None and author_el.text else ""
            _tags = [(c.get("term") or (c.text or "")).strip() for c in entry.findall("atom:category", ns)]
            items.append(make_item(ctx, title, link, published, author, content.strip(), summary.strip(), tags=_tags))
        return items
    channel = root.find("channel")
    if channel is None:
        raise ValueError("找不到 channel／entry，不是有效的 RSS/ATOM feed")
    for entry in channel.findall("item"):
        title = entry.findtext("title", "") or ""
        link = _strip_url_tracking_params((entry.findtext("link", "") or "").strip())
        if not link:
            guid = _strip_url_tracking_params((entry.findtext("guid", "") or "").strip())
            if guid.startswith("http"):
                link = guid
        published = parse_date(entry.findtext("pubDate", "") or entry.findtext("{http://purl.org/dc/elements/1.1/}date", ""))
        author = (entry.findtext("{http://purl.org/dc/elements/1.1/}creator", "") or entry.findtext("author", "") or "").strip()
        content = (entry.findtext("{http://purl.org/rss/1.0/modules/content/}encoded", "") or "").strip()
        summary = (entry.findtext("description", "") or "").strip()
        _tags = [(c.text or "").strip() for c in entry.findall("category")]
        items.append(make_item(ctx, title, link, published, author, content, summary, tags=_tags))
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
    # 相關新聞／延伸閱讀盒（來源 CMS 樣板，唔係文章內容）：
    # vietnamplus 嘅 article-relate 藏喺 article__body 入面，唔剔就會混入正文尾
    for tag in soup.select(
            "[class*='article-relate'], [class*='box-related-news'], [data-source='related-news']"):
        tag.decompose()
    for el in list(soup.find_all("img")):
        if _is_junk_image_url(_img_src(el)):
            el.decompose()
    for el in list(soup.find_all(string=True)):
        if re.match(r"^\w[\w ]{0,30}:\s*https?://\S+$", str(el).strip()):
            el.extract()
    return soup


# 專用正文容器 class：命中而且有實質長度就直接用，唔好再跨組 max
# （main/article 會包埋相關新聞卡，vietnamplus 實證 2026-12-16：舊邏輯揀到 main，
#  正文後面黐咗成堆相關文章標題＋摘要）；其餘源維持原本「候選取最長」行為
_SPECIFIC_CONTENT_SELECTORS = (
    "div[class*='article__body']", "div[class*='cms-body']",
    "div[class*='zce-content-body']", "div[class*='article-body']",
)
_LEGACY_CONTENT_SELECTORS = (
    "div[class*='post-content']", "div[class*='entry-content']",
    "div[class*='theme-post-content']", "article", "main",
)


def _pick_content_node(soup):
    for selector in _SPECIFIC_CONTENT_SELECTORS:
        try:
            matches = soup.select(selector)
        except Exception:
            continue
        if not matches:
            continue
        cand = max(matches, key=lambda el: len(el.get_text(" ", strip=True)))
        if len(cand.get_text(" ", strip=True)) >= 200:
            return cand
    candidates = []
    for selector in _LEGACY_CONTENT_SELECTORS:
        try:
            candidates.extend(soup.select(selector))
        except Exception:
            continue
    if not candidates:
        return soup.body or soup
    return max(candidates, key=lambda el: len(el.get_text(" ", strip=True)))


def _8world_summary_parts(texts):
    # 摘要段格式（用戶 2026-12-12 定版）：「摘要：」做前綴，摘要內容跟後，
    # AI 標籤放摘要段尾，之後 <hr/>（MD 渲做 ---）先到正文；英文 In Brief 唔要
    parts = ["<p>摘要：" + html_mod.escape(texts[0]) + "</p>"]
    parts += ["<p>" + html_mod.escape(t) + "</p>" for t in texts[1:]]
    parts.append("<p>本摘要由AI辅助生成，仅供参考</p>")
    parts.append("<hr/>")
    return "\n".join(parts)


def _8world_summary_html(ctx, soup):
    # 8world 頁面 AI 摘要 widget：中文 panel（native-language）先要，英文 In Brief 唔要；
    # 標籤用來源本身嗰句。冇 widget 就回 ""（唔加任何字）
    panel = soup.select_one("[id*='summary-panel-native-language']")
    if not panel:
        ctx.log("🔍", "8world 文章冇摘要 widget（該篇冇摘要或頁面變體唔同）")
        return ""
    lis = [li.get_text(" ", strip=True) for li in panel.find_all("li")]
    lis = [t for t in lis if t]
    if not lis:
        return ""
    # 抽完就剝走兩個 panel，唔好俾後面通用抽取重複抽（中文驚重複、英文唔要）
    for _sel in ("[id*='summary-panel-native-language']", "[id*='summary-panel-english']"):
        _el = soup.select_one(_sel)
        if _el:
            _el.decompose()
    return _8world_summary_parts(lis)


def _figure_caption_text(img):
    # <figure><figcaption> 圖說（來源提供，唔係 invent）：
    # Ghost 文章頁 figure 入面 figcaption 先係印出嚟見到嘅圖說（imgAlt 研究檔實證），
    # DW 嗰種 figcaption 仲包含圖片來源。我哋唔留 figure/figcaption/class 標籤落 feed
    # （GitHub 會剝），只將文字抽出做 alt 後備／圖說段，排版交俾 builder 嘅共通 HTML
    fig = img.find_parent("figure")
    if fig is None:
        return ""
    cap = fig.find("figcaption")
    if cap is None:
        return ""
    t = re.sub(r"[\[\]]", "", unescape_text_deep(cap.get_text(" ", strip=True)))
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) >= 8 and not is_junk_text(t) else ""


def _extract_content_html(ctx, soup):
    if ctx.no_images:
        for img_tag in soup.find_all("img"):
            img_tag.decompose()
    node = _pick_content_node(_clean_soup_for_content(soup))
    # 8world AI 摘要要喺通用抽取之前抽走（helper 會剝走兩個 panel，英文版唔入正文）
    summary_html = _8world_summary_html(ctx, soup) if ctx.slug == "8world" else ""
    paras = []
    seen_srcs = set()

    def _img_paras(el):
        src = _img_src(el)
        if not src or src.startswith("data:") or src in seen_srcs:
            return []
        if not src.startswith("http"):
            return []
        seen_srcs.add(src)
        # alt 行 unescape_text_deep：雙重編碼嘅實體（&#x...; 之類）還原做真中文
        alt_raw = re.sub(r"[\[\]]", "", unescape_text_deep((el.get("alt") or "").strip()))
        alt_raw = re.sub(r"\s+", " ", alt_raw).strip()
        caption_txt = _figure_caption_text(el)
        alt_txt = alt_raw or caption_txt
        alt_attr = (' alt="' + _escape_alt_attr(alt_txt) + '"') if alt_txt else ""
        out = ['<p><img src="' + html_mod.escape(src, quote=True) + '"' + alt_attr + ' /></p>']
        if caption_txt and alt_raw and caption_txt != alt_raw:
            # 有 alt 又有不同 figcaption：圖說段跟喺圖後面（下游 builder 見 alt 已喺段落外
            # 仲會出 alt 圖說，兩個都係來源文字，唔同內容唔算重複）
            out.append("<p>" + html_mod.escape(caption_txt) + "</p>")
        return out

    for el in node.find_all(["p", "img"]):
        if getattr(el, "name", "") == "img":
            paras.extend(_img_paras(el))
            continue
        text = unescape_text_deep(el.get_text(" ", strip=True))
        if len(text) >= 20 and not is_junk_text(text):
            paras.append("<p>" + html_mod.escape(text) + "</p>")

    def _total_text(chunks):
        return sum(len(re.sub(r"<[^>]+>", "", chunk)) for chunk in chunks)

    if _total_text(paras) < 400:
        paras = []
        seen_srcs = set()
        seen_texts = set()
        for el in node.find_all(True):
            name = getattr(el, "name", "")
            if name == "figcaption":
                continue  # 圖說已經喺 _img_paras 經 figure 處理，唔好喺 fallback 重複出段
            if name == "img":
                paras.extend(_img_paras(el))
                continue
            direct = "".join(el.find_all(string=True, recursive=False)).strip()
            direct = re.sub(r"\s+", " ", direct)
            direct = unescape_text_deep(direct)
            if len(direct) >= 20 and direct not in seen_texts and not is_junk_text(direct):
                seen_texts.add(direct)
                paras.append("<p>" + html_mod.escape(direct) + "</p>")
    result = "\n".join(paras)
    if summary_html:
        result = summary_html + ("\n" + result if result else "")
    return result


def _ldjson_values(obj, key):
    # JSON-LD 可以係 dict、list 或者 {"@graph": [...]}（8world 實例），遞迴揾指定 key 嘅值
    if isinstance(obj, dict):
        if obj.get(key):
            yield obj[key]
        for v in obj.values():
            yield from _ldjson_values(v, key)
    elif isinstance(obj, list):
        for v in obj:
            yield from _ldjson_values(v, key)


def extract_published(ctx, soup, url):
    # 結構化日期守衛：年份 <2000（TV BRICS 部分文章 datePublished=1970 epoch，站方未填日期
    # 嘅預設值，2026-12-13 實證）或未來 >2 日（同 validator 門檻對齊）唔當可信日期，
    # 跳過繼續搵其他來源，全部唔合格先跌落正文日期線／最後回 None 剔除
    _now = datetime.now(timezone.utc)
    def _ok(dt):
        return dt is not None and dt.year >= 2000 and dt <= _now + timedelta(days=2)
    parsed = parse_date(og_text(soup, "article:published_time"))
    if _ok(parsed):
        return parsed
    # JSON-LD datePublished 係文章本身嘅結構化資料，優先過第一個 <time>：
    # 文章頁側欄/相關文章都有 <time>，抽第一個會攞錯人個日期（8world 實測多個 <time> 混雜）
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json_mod.loads(script.string or "")
        except Exception:
            continue
        for _val in _ldjson_values(data, "datePublished"):
            parsed = parse_date(str(_val))
            if _ok(parsed):
                return parsed
    time_tag = soup.find("time")
    if time_tag:
        parsed = parse_date(time_tag.get("datetime") or time_tag.get_text(strip=True))
        if _ok(parsed):
            return parsed
    for script in soup.find_all("script"):
        text = script.string or ""
        if "datePublished" not in text:
            continue
        m = re.search(r'"datePublished"\s*:\s*"([^"]+)"', text)
        if m:
            parsed = parse_date(m.group(1))
            if _ok(parsed):
                return parsed
    # 站方自訂日期 meta（RTHK livetime=YYYYMMDDHHMM 等）
    for meta_name in ("livetime", "date", "publishdate", "pubdate", "published_at"):
        parsed = parse_date(og_text(soup, meta_name))
        if _ok(parsed):
            if meta_name == "livetime":
                # RTHK livetime 係香港時間（UTC+8）牆上時間，要標返 +08:00 先係正確時刻
                parsed = parsed.replace(tzinfo=timezone(timedelta(hours=8)))
            return parsed
    # class 含 date 嘅元素（VOV 嗰種「星期三, 18:56, 09/12/2026」）
    for el in soup.find_all(True, class_=re.compile(r"date", re.I)):
        txt = el.get_text(" ", strip=True)
        m = re.search(r"\d{1,2}/\d{1,2}/\d{4}(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?|\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?", txt)
        if m:
            parsed = parse_date(m.group(0))
            if _ok(parsed):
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
    # 明確標籤日期（FHBS/VOH 文章頁「發佈日期：2026/12/03」實證，2026-12-13）：
    # 標籤本身就係來源俾嘅發布日期，唔使估；「更新日期」唔認（嗰個係修改時間）
    _label_m = re.search(
        r"(?:發布日期|發佈日期|刊登日期|出版日期|上架日期)\s*[:：]?\s*"
        r"((?:19|20)\d\d[-/年]\d{1,2}[-/月]\d{1,2}日?(?:\s*\d{1,2}:\d{2}(?::\d{2})?)?)",
        soup.get_text(" ", strip=True))
    if _label_m:
        _label_dt = parse_date(_label_m.group(1))
        if _label_dt is not None and _label_dt.year >= datetime.now(timezone.utc).year - 1 \
                and _label_dt <= datetime.now(timezone.utc) + timedelta(days=2):
            return _label_dt
    # 撰稿日期線只認段落開頭（容許短前綴如城市名，APS 首段「2026年十二月9日 周三 17:33 阿尔及尔——」）；
    # 年份要接近當下——內文提到嘅歷史事件日期（「1960年12月11日」嗰種）唔係發布日期，唔好誤抽
    _CN_MONTHS = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "十一": 11, "十二": 12}
    _min_year = datetime.now(timezone.utc).year - 1
    for _p in soup.find_all("p")[:8]:
        _txt = re.sub(r"\s+", " ", _p.get_text(" ", strip=True)).strip()
        _txt = re.sub(r"(\d)\s+(年|月|日)", r"\1\2", _txt)
        _txt = re.sub(r"(年|月)\s+(\d)", r"\1\2", _txt)
        _m = re.match(r"^\s*[^\d]{0,16}?((?:19|20)\d\d)年(\d{1,2}|[一二三四五六七八九十]{1,3})月(\d{1,2})日", _txt)
        if not _m:
            # ISO 日期線（Hakka TV 經 Jina 正文「【記者 苗栗銅鑼】 2026-12-13 …」實證，2026-12-13）
            _m = re.match(r"^\s*[^\d]{0,16}?((?:19|20)\d\d)[-/](\d{1,2})[-/](\d{1,2})(?!\d)", _txt)
        if not _m or int(_m.group(1)) < _min_year:
            continue
        _mon = int(_m.group(2)) if _m.group(2).isdigit() else _CN_MONTHS.get(_m.group(2))
        if not _mon:
            continue
        _t_m = re.search(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", _txt[_m.end():])
        _hh, _mm, _ss = (int(_t_m.group(1)), int(_t_m.group(2)), int(_t_m.group(3) or 0)) if _t_m else (0, 0, 0)
        try:
            _cand_dt = datetime(int(_m.group(1)), _mon, int(_m.group(3)), _hh, _mm, _ss, tzinfo=timezone.utc)
        except ValueError:
            continue
        if _cand_dt > datetime.now(timezone.utc) + timedelta(days=2):
            # 未來日期唔係發布日期（北寧報內文「比賽預計於2026年12月18日舉行」實證）；
            # 跳過呢個候選繼續搵其他日期線，同 validator 未來 >2 日門檻對齊
            continue
        return _cand_dt
    h1_tag = None
    for _tn in ("h1", "h2", "h3"):
        for _t in soup.find_all(_tn):
            if len(_t.get_text(" ", strip=True)) >= 10:
                h1_tag = _t
                break
        if h1_tag is not None:
            break
    if h1_tag is None:
        h1_tag = soup.find("h1") or soup.find("h2") or soup.find("h3")
    if h1_tag and h1_tag.parent:
        scope_text = h1_tag.parent.get_text(" ", strip=True)
        if h1_tag.name != "h1":
            # h2/h3 回退（馬祖日報標題係 h3，日期喺標題旁 post-tools 列）：
            # 淨搜尋標題之後 250 字，費事成個內文容器入面嘅活動日期
            # （北寧報「比賽預計於2026年12月18日舉行」實證）俾人誤當發布日期
            _pos = scope_text.find(h1_tag.get_text(" ", strip=True)[:20])
            scope_text = scope_text[_pos:] if _pos >= 0 else scope_text
            scope_text = scope_text[:250]
        else:
            scope_text = scope_text[:800]
        scope_text = re.sub(r"(\d)\s+(年|月|日)", r"\1\2", scope_text)
        scope_text = re.sub(r"(年|月)\s+(\d)", r"\1\2", scope_text)
        for cand in re.findall(r"\d{4}年(?:\d{1,2}|[一二三四五六七八九十]{1,3})月\d{1,2}日(?:\s*\d{1,2}:\d{2})?|\d{1,2}/\d{1,2}/\d{4}(?:\s+\d{1,2}:\d{2})?|\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[ T]\d{1,2}:\d{2})?", scope_text):
            parsed = parse_date(cand)
            if parsed and parsed.year >= _min_year \
                    and parsed <= datetime.now(timezone.utc) + timedelta(days=2):
                return parsed
    url_date = re.search(r"/(2\d{3})/(\d{1,2})/", url)
    if url_date:
        try:
            return datetime(int(url_date.group(1)), int(url_date.group(2)), 1, tzinfo=timezone.utc)
        except ValueError:
            pass
    return None


def _clean_author(raw):
    t = re.sub(r"\s+", " ", _CTRL_CHARS_RE.sub("", str(raw or ""))).strip()
    t = re.sub(r"^(by|作者|記者|撰文)[:：\- ]+", "", t, flags=re.I).strip()
    t = t[:60].strip()
    return "" if (not t or len(t) < 2 or t.startswith("http")) else t


def extract_author(ctx, soup):
    # 作者：來源有俾先用（og/meta → JSON-LD Person → itemprop author），冇就回 "" 唔 invent；
    # JSON-LD author 係 Organization（BBC 嗰種）唔當個人作者
    _a = _clean_author(og_text(soup, "article:author") or og_text(soup, "author"))
    if _a:
        return _a
    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        try:
            data = json_mod.loads(script.string or "")
        except Exception:
            continue
        for val in _ldjson_values(data, "author"):
            for cand in (val if isinstance(val, list) else [val]):
                if isinstance(cand, dict):
                    _typ = str(cand.get("@type") or "")
                    if "person" in _typ.lower() or not _typ:
                        _nm = _clean_author(cand.get("name"))
                        if _nm:
                            return _nm
                elif isinstance(cand, str):
                    _nm = _clean_author(cand)
                    if _nm:
                        return _nm
    el = soup.find(attrs={"itemprop": re.compile(r"author", re.I)})
    if el is not None:
        _nm_el = el.find(attrs={"itemprop": re.compile(r"name", re.I)})
        _nm = _clean_author(_nm_el.get_text(" ", strip=True) if _nm_el is not None else el.get_text(" ", strip=True))
        if _nm:
            return _nm
    # 正文署名行（馬祖日報實證，2026-12-14）：「（圖／文：馮紹夫）【記者馮紹夫報導】…」
    # 呢類台灣地方報冇結構化作者資料，署名淨係正文電頭。淨搜尋頁面文字頭 2500 字
    # （避開文末其他媒體引述），2–4 個中文字名跟「報導／报道」先認
    _m_rep = re.search(r"記者\s*([一-鿿]{2,4})\s*(?:報導|报道)",
                       soup.get_text(" ", strip=True)[:2500])
    if _m_rep:
        _nm = _clean_author(_m_rep.group(1))
        if _nm and _nm not in ("現場", "本報"):
            return _nm
    return ""


def extract_tags(ctx, soup):
    # 文章頁有俾標籤嗰陣拎：meta keywords / article:tag + JSON-LD keywords；冇就回 []（唔 invent）
    raw = []
    for meta in soup.find_all("meta"):
        prop = (meta.get("property") or meta.get("name") or "").lower()
        if prop in ("keywords", "article:tag"):
            raw += re.split(r"[,，、;；]", meta.get("content") or "")
    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        try:
            data = json_mod.loads(script.string or "")
        except Exception:
            continue
        for val in _ldjson_values(data, "keywords"):
            if isinstance(val, list):
                raw += [str(x) for x in val]
            elif isinstance(val, str):
                raw += re.split(r"[,，、;；]", val)
    return _clean_tags(raw)


def extract_updated(ctx, soup, url):
    # 文章更新時間（來源有提供先用）：meta article:modified_time / og:updated_time、
    # JSON-LD dateModified、itemprop/class 標 modified 嘅 <time>；上面冇先逐個試，唔亂估
    for prop in ("article:modified_time", "og:updated_time"):
        parsed = parse_date(og_text(soup, prop))
        if parsed:
            return parsed
    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        m = re.search(r'"dateModified"\s*:\s*"([^"]+)"', script.get_text() or "")
        if m:
            parsed = parse_date(m.group(1))
            if parsed:
                return parsed
    for tag in soup.find_all("time"):
        cls = tag.get("class") or []
        if "modified" in (tag.get("itemprop") or "") or any("modified" in c for c in cls):
            parsed = parse_date(tag.get("datetime") or tag.get_text(strip=True))
            if parsed:
                return parsed
    return None


async def _fetch_fulltext_html(ctx, client, url):
    try:
        resp = await _fetch(ctx, client, url)
        resp.raise_for_status()
    except Exception as exc:
        ctx.log("⚠️", f"抓取全文失敗 {url}（{type(exc).__name__}: {exc}），改用 feed 內容")
        return ""
    soup = BeautifulSoup(resp.content, "lxml")
    full = _extract_content_html(ctx, soup)
    if len(full) < 400:
        return ""
    return full


def video_thumbnail_html(ctx, soup, page_url=""):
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
    og_video_thumb = og_text(soup, "og:video:image")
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


async def _fetch_article_page_direct(ctx, client, url):
    try:
        resp = await _fetch(ctx, client, url)
        resp.raise_for_status()
    except Exception as exc:
        ctx.log("⚠️", f"抓取文章頁失敗 {url}（{type(exc).__name__}: {exc}）")
        return None
    return _parse_article_soup(ctx, BeautifulSoup(resp.content, "lxml"), url)


def _looks_like_block_page(title, body):
    """來源封鎖／Cloudflare 挑戰頁偵測：呢啲頁面唔可以當文章收貨。
    2026-12-15 thecollectivehk 實證：文章頁回 Cloudflare「Just a moment...」＋
    「Enable JavaScript and cookies to continue」，舊邏輯出咗 4 篇假文章。"""
    t = (title or "").lower()
    b = (body or "").lower()
    if "just a moment" in t or "attention required" in t:
        return True
    if "enable javascript and cookies to continue" in b or "cf-challenge" in b:
        return True
    if "the request could not be satisfied" in b or "request blocked" in b:
        return True
    # Jina 將 403 頁轉做「## 403 ERROR」短 markdown；正常文章唔會咁短又成篇 403
    if "403 error" in b and len(re.sub(r"<[^>]+>", " ", b).strip()) < 800:
        return True
    # VOA 已刪除頁（Wayback 快照實證 14 篇入 feed）：標題係站方「冇內容」通知
    if (title or "").strip() in ("此页没有内容。", "此页没有内容", "此頁已不存在", "此页已不存在", "此頁沒有內容"):
        return True
    if "网页地址不存在" in b or "網頁地址不存在" in b:
        return True
    return False


def _parse_article_soup(ctx, soup, url):
    title = og_text(soup, "og:title")
    if not title:
        h1_tag = soup.find("h1")
        if h1_tag:
            title = h1_tag.get_text(" ", strip=True)
    if not title and soup.title is not None:
        title = strip_title_suffix(ctx, soup.title.get_text(strip=True))
    title = title or url
    description = og_text(soup, "og:description")
    author = extract_author(ctx, soup)
    published = extract_published(ctx, soup, url)
    vt_html = "" if ctx.no_images else video_thumbnail_html(ctx, soup, url)
    body = _extract_content_html(ctx, soup)
    if not ctx.no_images and "<img" not in body:
        # 文章有片、有片縮圖、正文冇圖 → 用片縮圖做文章圖（優先過 og:image）
        if vt_html:
            body = vt_html + body
        else:
            og_image = og_text(soup, "og:image")
            if og_image:
                body = '<p><img src="' + html_mod.escape(og_image, quote=True) + '" /></p>' + body
    summary = re.sub(r"\s+", " ", description or "").strip()
    if summary and len(summary) >= 20 and not is_junk_text(summary):
        summary_probe = re.sub(r"\s+", "", summary)[:40]
        if summary_probe and summary_probe not in re.sub(r"\s+", "", body):
            body = "<p>" + html_mod.escape(summary) + "</p>" + body
    # SPA 空殼頁（Hakka TV 實證，2026-12-13）：JS 應用直連只回網站外殼，
    # og:title == og:site_name（都係網站名）、內文只係 og:description 通用簡介＋logo。
    # 呢種頁面當真文章收貨會出「網站名標題＋logo」假文章兼無日期；
    # 清空 body 令 fetch_article_page 行 Jina 後備重抓（Jina 都死先由 process_item
    # 保留列表內容，唔會用空殼洗走）
    _site_name = og_text(soup, "og:site_name")
    if _site_name and title.strip() == _site_name.strip() and published is None \
            and len(re.sub(r"<[^>]+>", "", body)) < 400:
        body = ""
    if _looks_like_block_page(title, body):
        # 封鎖／挑戰頁：清空正文令 fetch_article_page 行 Jina／Wayback 後備，
        # 全部後備都死就由 process_item 保留列表內容（唔好出「Just a moment...」假文章）
        return make_item(ctx, title, url, published, author, "", "", None)
    return make_item(ctx, title, url, published, author, body, description, extract_updated(ctx, soup, url), tags=extract_tags(ctx, soup))


def _archive_enabled():
    return os.environ.get("ARCHIVE_FALLBACK", "1") != "0"


async def _fetch_archive_snapshot(ctx, client, url):
    # Wayback（archive.org）最接近快照：直連＋Jina 都死嗰陣嘅最後後備（列表頁同文章頁共用）；
    # 冇快照／拎唔到就回 None，唔好假裝成功
    if not _archive_enabled():
        return None
    try:
        resp = await _fetch(ctx, client, "https://archive.org/wayback/available?url=" + urlquote(url, safe=""), retries=2)
        resp.raise_for_status()
        closest = ((resp.json() or {}).get("archived_snapshots") or {}).get("closest") or {}
        snap_url = closest.get("url") or ""
        if not snap_url.startswith("http"):
            return None
        resp = await _fetch(ctx, client, snap_url, retries=2)
        resp.raise_for_status()
        ctx.log("🔁", f"經 Wayback 後備取得：{url}")
        return resp
    except Exception as exc:
        ctx.log("⚠️", f"Wayback 後備亦失敗 {url}（{type(exc).__name__}: {exc}）")
        return None


async def _archive_hrefs(ctx, client, page_url):
    resp = await _fetch_archive_snapshot(ctx, client, page_url)
    if resp is None:
        return []
    return [a["href"].strip() for a in BeautifulSoup(resp.content, "lxml").find_all("a", href=True)]


async def _fetch_archive_soup(ctx, client, url):
    resp = await _fetch_archive_snapshot(ctx, client, url)
    if resp is None:
        return None
    return BeautifulSoup(resp.content, "lxml")


async def _fetch_article_via_archive(ctx, client, url):
    soup = await _fetch_archive_soup(ctx, client, url)
    if soup is None:
        return None
    item = _parse_article_soup(ctx, soup, url)
    return item if item.get("content_html") else None


def _vovworld_jina_prune(md_text):
    """VOV5 經 Jina 拎到嘅係成頁（語言列、分類選單、最新推薦列表、頁腳）：
    主文由第一個 H1 標題開始，到第一個站尾 marker（最新推荐／热点新闻／分享按鈕列／
    Director 頁腳）之前為止（2026-12-15 實證；部份舊格式冇「最新推荐」標題，
    要用多個 marker 兜住）。"""
    lines = md_text.splitlines()
    start = next((i for i, l in enumerate(lines) if l.startswith("# ")), 0)
    stop_marks = ("最新推荐", "热点新闻", "熱點新聞", "最新推薦",
                  "查看全部", "Tag:", "关注 VOVworld", "Director:")
    end = next((i for i in range(start + 1, len(lines))
                if any(lines[i].lstrip().startswith(mk) or mk in lines[i] for mk in stop_marks)),
               len(lines))
    return "\n".join(lines[start:end])


def _jina_md_to_html(md_text):
    # Jina Reader markdown 轉簡易 HTML：段落／標題／圖片／連結／粗體；其餘當純文字。
    # 連結要處理空文字 []()、帶 title 嘅 (url "title") 同非 http 目標（javascript: 嗰啲淨返文字）；
    # 轉唔到會留低 raw markdown 喺正文（Belta/unnews 全量審計實例）
    blocks = []
    seen_blocks = set()
    for para in re.split(r"\n\s*\n", md_text):
        para = para.strip()
        if not para:
            continue
        esc = html_mod.escape(" ".join(para.splitlines()), quote=False)
        m_head = re.match(r"^(#{1,6})\s+(.*)$", esc)
        # hakkatv 實證：Jina 會將「分享 收藏 相關新聞 [標題](link) ![Image](url)」
        # 連續行冇空行合成一個 heading 段；「#### 分享 #### 收藏 …」經 join 變普通文字。
        # 剝走 UI 標籤（分享／收藏）之後，如果段內出現站尾 marker 即成個段落截斷。
        # 淨係 heading 形態段落先算站尾 marker：普通段落句內出現「相關新聞稿」唔可以截斷
        _stop_tail = False
        if m_head:
            for _mk in ("相關新聞", "相關新闻", "相關報導", "相关报道", "延伸閱讀", "延伸阅读",
                        "相關文章", "相关文章", "推薦閱讀", "推荐阅读", "往日新闻", "最新推荐"):
                if _mk in esc:
                    _stop_tail = True
                    break
        if _stop_tail:
            # marker 前如果有正文先保留（同一 heading 段夾住正文＋marker 嗰種）
            _before = esc
            for _mk in ("相關新聞", "相關新闻", "相關報導", "相关报道", "延伸閱讀", "延伸阅读",
                        "相關文章", "相关文章", "推薦閱讀", "推荐阅读", "往日新闻", "最新推荐"):
                _pos = _before.find(_mk)
                if _pos > 0:
                    _before = _before[:_pos]
            _before_txt = re.sub(r"#{1,6}\s*", "", _before).strip()
            _before_txt = re.sub(r"\s*(?:分享|收藏|相關新聞|相關新闻)\s*", "", _before_txt).strip()
            if _before_txt and not re.match(r"^#{1,6}\s*(?:分享|收藏)\s*$", esc[:20]):
                blocks.append(esc if not m_head else "<p>" + _before_txt + "</p>")
            break
        if m_head:
            _h = m_head.group(2).strip()
            if _h in ("分享", "收藏"):
                continue  # UI 標籤，跳過但唔截斷
            if _h in ("相關新聞", "相關報導", "延伸閱讀", "相關文章"):
                # 站尾相關新聞列表係頁面 chrome，連同後面嘅連結一齊截走（hakkatv 實證）
                break
            level = min(len(m_head.group(1)) + 1, 4)
            block = "<h%d>%s</h%d>" % (level, m_head.group(2), level)
            if block not in seen_blocks:
                seen_blocks.add(block)
                blocks.append(block)
            continue

        def _img_repl(mm):
            # Jina 拎懶加載圖片嗰陣會出 blob:http://localhost/... 假 URL（RRI 實證 1878 張），
            # data:/blob: 嗰啲入 feed 即爛圖，直接剔；protocol-relative 補 https:
            url = mm.group(2)
            if url.startswith("//"):
                url = "https:" + url
            if not url.startswith(("http://", "https://")):
                return ""
            alt = html_mod.unescape(mm.group(1)).strip()
            alt_attr = (' alt="' + _escape_alt_attr(alt) + '"') if alt else ""
            return '<img src="' + url + '"' + alt_attr + ">"

        def _link_repl(mm):
            text, url = mm.group(1), mm.group(2)
            if url.startswith(("http://", "https://")):
                return '<a href="' + url + '">' + text + "</a>" if text else ""
            return text

        # 先處理「連結包圖片」[![alt](img)](link)：唔先拆就會留低 raw markdown
        #（hakkatv 相關新聞列表實證，2026-12-15）
        def _linked_img_repl(mm):
            alt, img, link = mm.group(1), mm.group(2), mm.group(3)
            if not img.startswith(("http://", "https://")):
                return ""
            if not link.startswith(("http://", "https://")):
                return '<img src="' + img + '">'
            alt_attr = (' alt="' + _escape_alt_attr(alt.strip()) + '"') if alt.strip() else ""
            return '<a href="' + link + '"><img src="' + img + '"' + alt_attr + "></a>"

        esc = re.sub(
            r'\[!\[([^\]]*)\]\(([^)\s]+)(?:\s+"(?:\\.|[^"\\])*")?\)\]\(([^)\s]+)(?:\s+"(?:\\.|[^"\\])*")?\)',
            _linked_img_repl, esc)
        esc = re.sub(r'!\[([^\]]*)\]\(([^)\s]+)(?:\s+"(?:\\.|[^"\\])*")?\)', _img_repl, esc)
        esc = re.sub(r'\[([^\]]*)\]\(([^)\s]+)(?:\s+"(?:\\.|[^"\\])*")?\)', _link_repl, esc)
        esc = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", esc)
        if not re.sub(r"<[^>]+>", "", esc).strip() and "<img" not in esc:
            continue
        if re.fullmatch(r'<a href="[^"]+">[^<]{0,24}</a>', esc.strip()):
            continue  # 淨一個短連結嘅段落多數係網站導航殘留（Jina 全頁 markdown 實例）
        block = "<p>" + esc + "</p>"
        if block in seen_blocks:
            continue
        seen_blocks.add(block)
        blocks.append(block)
    return "\n".join(blocks)


def _8world_jina_summary(md_text):
    # Jina markdown 版 8world 摘要：widget 段（tabs 行 → 中文 bullet → 英文 headline+bullet → 標籤行）
    # 喺文首附近；抽中文 bullet 組做前綴，成個 widget 段剝走（英文版唔留）
    lines = md_text.splitlines()
    label_idx = next((i for i, l in enumerate(lines) if "本摘要由AI辅助生成，仅供参考" in l), None)
    if label_idx is None:
        return md_text, ""
    groups = []
    cur = []
    for ln in lines[:label_idx]:
        if re.match(r"\s*[*+-]\s+", ln):
            cur.append(re.sub(r"^\s*[*+-]\s+", "", ln).strip())
        elif cur:
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    zh = next((g for g in groups if any(re.search(r"[一-鿿]", t) for t in g)), [])
    if not zh:
        return md_text, ""
    start = next((i for i, l in enumerate(lines[:label_idx]) if "摘要" in l and "In Brief" in l), None)
    if start is None:
        return md_text, ""
    end = label_idx + 1
    if end < len(lines) and lines[end].strip() == "Read More":
        end += 1
    rest = lines[:start] + lines[end:]
    return "\n".join(rest), _8world_summary_parts(zh)


async def _fetch_article_via_jina(ctx, client, url):
    # 文章頁後備：來源封機房出口（Belta 503 實例）嗰陣經 Jina Reader 拎 markdown；
    # 標題／發布時間用 Jina 頭資訊（Title:/Published Time:），正文轉簡易 HTML 行返 pipeline
    if os.environ.get("JINA_FALLBACK", "1") == "0":
        return None
    try:
        resp = await _fetch(ctx, client, "https://r.jina.ai/" + url, retries=2, headers=jina_headers())
        resp.raise_for_status()
        text = resp.text or ""
    except Exception as exc:
        ctx.log("⚠️", f"Jina 文章後備失敗 {url}（{type(exc).__name__}: {exc}）")
        return None
    if "Markdown Content:" in text:
        head, body_md = text.split("Markdown Content:", 1)
    else:
        head, body_md = text, text
    body_md = re.sub(r"^((Title|URL Source|Final URL|Published Time):[^\n]*\n)+", "", body_md)
    m_auth = re.search(r"^Author:\s*(.+)$", head, re.M)
    author = _clean_author(m_auth.group(1)) if m_auth else ""
    if not author:
        # Jina 正文電頭署名（Hakka TV 實證，2026-12-14）：首行「【 曾宏智 高雄美濃 】 2026-12-13」
        # 淨認正文第一個非空行、短行（<40 字）嘅【姓名 地點】格式，避開正文引號誤判
        for _ln in body_md.splitlines():
            _ln = _ln.strip()
            if not _ln:
                continue
            _dm = re.match(r"^【\s*([^\s】]{2,5})\s+", _ln) if len(_ln) < 40 else None
            if _dm and _dm.group(1) not in ("現場", "記者", "本報", "編輯"):
                author = _clean_author(_dm.group(1))
            break
    m_title = re.search(r"^Title:\s*(.+)$", head, re.M)
    m_pub = re.search(r"^Published Time:\s*(.+)$", head, re.M)
    m_mod = re.search(r"^(?:Modified Time|Last Modified|Updated Time):\s*(.+)$", head, re.M)
    title = strip_title_suffix(ctx, m_title.group(1).strip()) if m_title else url
    published = parse_date(m_pub.group(1).strip()) if m_pub else None
    source_updated = parse_date(m_mod.group(1).strip()) if m_mod else None
    summary_html = ""
    if ctx.slug == "8world":
        body_md, summary_html = _8world_jina_summary(body_md)
    if ctx.slug == "vovworld":
        body_md = _vovworld_jina_prune(body_md)
    body = _jina_md_to_html(body_md)
    if summary_html:
        body = summary_html + ("\n" + body if body else "")
    if _looks_like_block_page(title, body):
        ctx.log("⚠️", f"Jina 取得封鎖／挑戰頁，當抓取失敗：{url}")
        return None
    if not body:
        return None
    if published is None:
        # Jina 頭資訊冇 Published Time（VOA 常態）嗰陣由正文日期線回推（extract_published 嘅日期線邏輯）
        published = extract_published(ctx, BeautifulSoup(body, "lxml"), url)
    ctx.log("🔁", f"文章頁經 Jina 後備取得：{url}")
    return make_item(ctx, title, url, published, author, body, "", source_updated)


_JINA_SUMMARY_LOCK = threading.Lock()


async def _8world_jina_summary_html(ctx, client, url):
    # CI 經 WARP 出口攞到嘅 8world 頁面冇 AI 摘要 widget（2026-12-12 log 實證）：
    # 專登經 Jina 拎 markdown 抽中文摘要補返；拎唔到就回 ""（唔加任何字）
    # Jina 匿名有速率限制（429 實證）：串行化＋間隔 0.4 秒，唔好幾條 worker 同時爆打
    if os.environ.get("JINA_FALLBACK", "1") == "0":
        return ""
    # 同步 Lock.acquire 喺 async loop 入面會凍結成個 worker（2026-12-12 CI 實證 9 分鐘零 log）：
    # 改非阻塞輪詢 acquire，fetch 再用 wait_for 硬上限 25 秒，唔俾單次 Jina 卡死成輪
    while not _JINA_SUMMARY_LOCK.acquire(blocking=False):
        await asyncio.sleep(0.25)
    try:
        await asyncio.sleep(0.4)
        resp = await asyncio.wait_for(
            _fetch(ctx, client, "https://r.jina.ai/" + url, retries=1, headers=jina_headers()), timeout=25)
        resp.raise_for_status()
        text = resp.text or ""
    except Exception as exc:
        ctx.log("⚠️", f"8world Jina 摘要後備失敗 {url}（{type(exc).__name__}: {exc}）")
        return ""
    finally:
        _JINA_SUMMARY_LOCK.release()
    body_md = text.split("Markdown Content:", 1)[1] if "Markdown Content:" in text else text
    _rest, summary_html = _8world_jina_summary(body_md)
    return summary_html


async def fetch_article_page(ctx, client, url):
    host = urlsplit(url).netloc
    if ctx.direct_fail_counts.get(host, 0) >= 3 and os.environ.get("JINA_FALLBACK", "1") != "0":
        # 同一主機直連連續失敗三次：唔好每篇再燒 3 次重試（CI 600 秒上限），直行 Jina；
        # Jina 都死（401 實證）嗰陣行 Wayback 快照，仲死先落直連試多次（唔好直接放棄成批）
        jina_item = await _fetch_article_via_jina(ctx, client, url)
        if jina_item is not None and jina_item.get("content_html"):
            return jina_item
        arch_item = await _fetch_article_via_archive(ctx, client, url)
        if arch_item is not None:
            return arch_item
    item = await _fetch_article_page_direct(ctx, client, url)
    if item is not None and item["content_html"]:
        if ctx.slug == "8world" and "本摘要由AI辅助生成，仅供参考" not in item["content_html"]:
            summary_html = await _8world_jina_summary_html(ctx, client, url)
            if summary_html:
                item["content_html"] = summary_html + "\n" + item["content_html"]
                ctx.log("🔁", f"8world 經 Jina 補摘要：{url}")
        ctx.direct_fail_counts[host] = 0
        return item
    ctx.direct_fail_counts[host] = ctx.direct_fail_counts.get(host, 0) + 1
    # JINA_FALLBACK=0 時跳過 Jina，直接用 Wayback 後備
    if os.environ.get("JINA_FALLBACK", "1") != "0":
        jina_item = await _fetch_article_via_jina(ctx, client, url)
        if jina_item is not None and jina_item.get("content_html"):
            return jina_item
    arch_item = await _fetch_article_via_archive(ctx, client, url)
    if arch_item is not None:
        return arch_item
    return item


async def process_item(ctx, client, item):
    if ctx.load_article_page and len(item["content_html"]) < 400:
        page = await fetch_article_page(ctx, client, item["link"])
        if page:
            keep_pub = item.get("published")
            keep_tags = item.get("tags") or []
            if page.get("content_html"):
                item.update(page)
            else:
                # 文章頁抓到但抽唔到內文：唔好用空內容洗走列表內容，淨攞頁面標題／日期／作者／更新時間
                if page.get("title") and page["title"] != item["link"]:
                    item["title"] = page["title"]
                for _k in ("author", "source_updated", "tags"):
                    if page.get(_k):
                        item[_k] = page[_k]
            if not item.get("tags") and keep_tags:
                item["tags"] = keep_tags  # 文章頁冇標籤嗰陣保留列表/feed 嗰份
            if item.get("published") is None and keep_pub is not None:
                item["published"] = keep_pub
        else:
            with ctx.stats_lock:
                ctx.image_failures.append({
                    "url": item["link"],
                    "article": item["title"][:60] if item["title"] != item["link"] else "(未取得標題)",
                    "category": "",
                    "reason": "文章頁抓取失敗（列表來源）",
                    "error": "",
                })
    if ctx.fetch_fulltext and len(item["content_html"]) < 400:
        full = await _fetch_fulltext_html(ctx, client, item["link"])
        if full:
            item["content_html"] = full
    if len(item["content_html"] or "") < 400 and ("<p" in (item.get("summary") or "") or "<img" in (item.get("summary") or "")):
        # 有啲 feed 冇 content:encoded，全文 HTML 放喺 description（summary）：
        # 提升做正文先行清理同圖片優化，唔好等到組 feed 後備路徑先原封塞入去
        promoted = clean_article_html(ctx.slug, item["summary"])
        if len(promoted) > len(item["content_html"] or ""):
            item["content_html"] = promoted
    orig_content = item["content_html"]
    await optimize_item_images(ctx, client, item)
    sd_content = item["content_html"]
    if ctx.no_images or "<img" not in (orig_content or ""):
        item["content_hd"] = sd_content
    else:
        # 高清版：由原圖重新以固定 w=1200、q=75 處理；單張失敗就用返省流版張圖
        item["content_html"] = orig_content
        await optimize_item_images(ctx, client, item, width=1200, fixed_q=75, record_stats=False)
        item["content_hd"] = _merge_hd_fallback(item["content_html"], sd_content)
        item["content_html"] = sd_content


def _soup_html(soup):
    # BeautifulSoup/lxml 序列化片段會包 <html><body>，Atom content 要 HTML fragment：
    # 抽返 body 入面內容（2026-12-15 生成 feeds 多個源 100/100 篇 wrapper 實證——
    # 清理層剔走 wrapper 之後圖片最佳化再包返）
    body_tag = soup.body
    if body_tag is not None:
        return "".join(str(node) for node in body_tag.contents)
    return str(soup)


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
        if hd_src != sd_src and not any(m in hd_src for m in ("wsrv.nl", "weserv", "i0.wp.com", "duckduckgo.com/iu")) and any(m in sd_src for m in ("wsrv.nl", "weserv", "i0.wp.com", "duckduckgo.com/iu")):
            hd_img["src"] = sd_src
    return _soup_html(hd_soup)


def _drop_empty_paras(soup):
    # 圖片被剔走（重複／已下線／no_images 模式）後留低嘅空 <p> 包裹一併清走
    for p in soup.find_all("p"):
        if not p.get_text(strip=True) and not p.find("img"):
            p.decompose()


async def optimize_item_images(ctx, client, item, width=800, fixed_q=None, record_stats=True):
    body = item["content_html"]
    if not body:
        return
    if ctx.no_images:
        soup = BeautifulSoup(body, "lxml")
        for img_tag in soup.find_all("img"):
            img_tag.decompose()
        _drop_empty_paras(soup)
        item["content_html"] = _soup_html(soup)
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
            cache_key = (img_identity(src), width, fixed_q)
            cached = ctx.img_choose_cache.get(cache_key)
            if cached is not None:
                chosen, dead = cached
            else:
                ctx.log("🖼️", f"嘗試處理圖片（{'高清' if fixed_q else '省流'}）：{original}（文章：{item['title'][:40]}）")
                chosen = await optimize_image_quality(
                    client,
                    wsrv_base_url(original, width),
                    article=item["title"][:60],
                    records=ctx.image_records if record_stats else None,
                    failures=None,
                    lock=ctx.stats_lock,
                    width=width,
                    fixed_q=fixed_q,
                    original_url=original,
                )
                if chosen is None:
                    chosen = await optimize_image_quality(
                        client,
                        wsrv_base_url_raw(original, width),
                        article=item["title"][:60],
                        records=ctx.image_records if record_stats else None,
                        failures=ctx.image_failures if record_stats else None,
                        lock=ctx.stats_lock,
                        width=width,
                        fixed_q=fixed_q,
                        original_url=original,
                    )
                    if chosen is None:
                        # 代理候選全部失敗：直接 HEAD 原圖，只有明確 404（原圖已下線）
                        # 先剔除張圖；403／連唔到／405 保留原圖（可能只係對機房 IP 唔友善）。
                        # 爆發式請求可能觸發來源限流回非 404，加 UA 同一次重試避開誤判。
                        _uas = ctx.user_agents or ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",)
                        for attempt in range(2):
                            try:
                                resp = await client.head(
                                    original, timeout=15, follow_redirects=True,
                                    headers={"User-Agent": _uas[attempt % len(_uas)]},
                                )
                                if resp.status_code == 404:
                                    dead = True
                                break
                            except Exception as _exc:
                                if attempt == 0:
                                    ctx.log("🔁", f"原圖 HEAD 重試（{type(_exc).__name__}）：{original}（{'高清' if fixed_q else '省流'}）")
                                    await asyncio.sleep(2)
                ctx.img_choose_cache[cache_key] = (chosen, dead)
        with ctx.stats_lock:
            if dead:
                img.decompose()
                ctx.log("❌", f"圖片失敗已剔除（原圖404）：{original}（{'高清' if fixed_q else '省流'}）")
                if record_stats:
                    ctx.counters["dead_dropped"] = ctx.counters.get("dead_dropped", 0) + 1
            elif chosen:
                img["src"] = chosen
                img["loading"] = "lazy"
                ctx.log("✅", f"圖片成功：{original} → {chosen}（{'高清' if fixed_q else '省流'}）")
                if record_stats:
                    ctx.counters["changed"] = ctx.counters.get("changed", 0) + 1
            else:
                ctx.log("⚠️", f"圖片所有候選失敗，保留原圖：{original}（{'高清' if fixed_q else '省流'}）")
            if not dead:
                for attr in ("srcset", "sizes"):
                    if img.attrs and attr in img.attrs:
                        del img.attrs[attr]
            if record_stats:
                ctx.counters["total"] = ctx.counters.get("total", 0) + 1

    for img in soup.find_all("img"):
        src = (img.get("src") or img.get("data-src") or "").strip()
        if src.startswith("//"):
            src = "https:" + src
        if src.startswith("data:") or not src.startswith("http"):
            continue
        identity = img_identity(src)
        if identity in seen_image_ids:
            img.decompose()
            continue
        seen_image_ids.add(identity)
        tasks.append(process_img(img, src))
    if tasks:
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for r in results:
            if isinstance(r, Exception):
                ctx.log("⚠️", f"圖片處理異常（{type(r).__name__}: {r}）")
        _drop_empty_paras(soup)
        item["content_html"] = _soup_html(soup)


ITEM_CONCURRENCY = max(4, detect_cpu_cores())


async def _worker_main(ctx, worker_index, chunk):
    async with ctx.client_factory(f"_t{worker_index}") as client:
        semaphore = asyncio.Semaphore(int(os.environ.get("RSS_ITEM_CONCURRENCY", "") or ITEM_CONCURRENCY))

        async def _process_one(item):
            async with semaphore:
                try:
                    await process_item(ctx, client, item)
                except Exception as exc:
                    with ctx.stats_lock:
                        ctx.image_failures.append({
                            "url": item["link"],
                            "article": item["title"][:60] or "(未知標題)",
                            "category": "",
                            "reason": "文章處理失敗（全文／圖片階段）",
                            "error": f"{type(exc).__name__}: {exc}",
                        })
                    ctx.log("⚠️", f"文章處理失敗 {item['link']}（{type(exc).__name__}: {exc}）")
                with ctx.stats_lock:
                    ctx.pending["n"] -= 1
                    pending = ctx.pending["n"]
                ctx.log("⏳", f"剩 {pending} 篇待抓（{ctx.source}）｜{item['title'][:40] or item['link']}")

        await asyncio.gather(*[_process_one(item) for item in chunk])


def _thread_worker(ctx, worker_index, chunk):
    asyncio.run(_worker_main(ctx, worker_index, chunk))


def print_image_stats(ctx, records, failures):
    if records:
        total_original = sum(r["original_size"] for r in records)
        total_final = sum(r["final_size"] for r in records)
        saved = total_original - total_final
        if total_original:
            ctx.log("📊", f"圖片 {len(records)} 張：原始 {total_original / 1048576:.2f} MB → 最終 {total_final / 1048576:.2f} MB，總共慳咗 {saved / 1048576:.2f} MB（{saved / total_original * 100:.1f}%）")
        q_counts = {}
        for r in records:
            q_counts[r["final_q"]] = q_counts.get(r["final_q"], 0) + 1
        for q in sorted(q_counts, reverse=True):
            n = q_counts[q]
            ctx.log("📊", f"q={q:<3}: {n} 張（{n / len(records) * 100:.2f}%）")
        not_default = [r for r in records if r["final_q"] != 75]
        if not_default:
            ctx.log("ℹ️", f"非預設品質（非 q=75）圖片：共 {len(not_default)} 張")
            for i, r in enumerate(not_default[:20], 1):
                ctx.log("  ", f"#{i} {r['article'][:40]} ─ q={r['final_q']} ─ {r['final_size'] / 1024:.1f} KB ─ {r.get('original') or '(未知)'} → {r['url']}")
    if failures:
        ctx.log("⚠️", f"圖片失敗：共 {len(failures)} 張")
        for i, f in enumerate(failures[:20], 1):
            ctx.log("⚠️", f"#{i} {f['article'][:40]} ─ {f['reason']} ─ {f['error'] or ''} ─ {f.get('original') or '(未知)'} → {f['url']}")


def _escape_alt_attr(s):
    # alt 屬性 escape：撇號保持原文（html.escape 會將 ' 轉 &#x27;，raw 檔難讀又似 Ghost 實體編碼）
    return html_mod.escape(s, quote=True).replace("&#x27;", "'")


_ATOM_TEXT_ELEM_RE = re.compile(r"<(content|summary|title|id|name|subtitle)(\b[^>]*)?>(.*?)</\1>", re.S)


def _atom_cdata(xml_text):
    # 共用 feed_clean.atom_cdata_normalize（clean_feeds 遷移用同一份，避免兩套邏輯）
    return atom_cdata_normalize(xml_text)


_BLOCK_EXPAND_RE = re.compile(r"(</?(?:p|div|hr|ul|ol|li|blockquote|h[1-6]|table|thead|tbody|tr|td|th|figure|figcaption|section|article|pre)\b[^>]*>)", re.I)


def _expand_html_blocks(html_text):
    # Atom/XML 側格式化展開：block 標籤逐行＋按深度縮排，inline 內容（文字/圖/連結/em）原封跟行
    if not html_text:
        return html_text
    lines = []
    depth = 0
    for tok in _BLOCK_EXPAND_RE.split(html_text):
        if not tok:
            continue
        if _BLOCK_EXPAND_RE.fullmatch(tok):
            _m = re.match(r"</?([a-zA-Z][a-zA-Z0-9]*)", tok)
            _name = _m.group(1).lower() if _m else ""
            if tok.startswith("</"):
                depth = max(0, depth - 1)
                lines.append("  " * depth + tok)
            elif tok.rstrip().endswith("/>") or _name == "hr":
                lines.append("  " * depth + tok)
            else:
                lines.append("  " * depth + tok)
                depth += 1
        elif lines:
            lines[-1] += tok
        else:
            lines.append(tok)
    return "\n".join(l.rstrip() for l in lines)


def _xml_img_captions(body, title=""):
    # Atom content 入面嘅圖有 alt 嗰陣加可見圖說行（同 MD build_markdown 同一跨平台 HTML 寫法）；
    # 淨喺 build_feed 序列化嗰刻做，content_html 本身唔變（MD 唔會出兩次圖說、entry hash 唔變）
    if not body or "<img" not in body:
        return body
    soup = BeautifulSoup(body, "lxml")
    seen_alts = set()
    title_key = norm_title_key(title)
    existing_texts = {" ".join(p.get_text(" ", strip=True).split()) for p in soup.find_all("p")}
    for img in list(soup.find_all("img")):
        src = (img.get("src") or "").strip()
        if not (src.startswith("http") or src.startswith("//")):
            continue
        # 全部 http 圖都置中顯示（跨 GitHub/GitLab/Codeberg/Forgejo/Bitbucket 通用 HTML）；
        # 冇 alt 嗰啲淨置中，唔加圖說、唔 invent（I2，2026-12-14）
        node = img
        if node.parent is not None and node.parent.name == "a":
            node = node.parent
        if node.parent is not None and node.parent.name == "p":
            node.parent["align"] = "center"
            host = node.parent
        else:
            div = soup.new_tag("div")
            div["align"] = "center"
            node.wrap(div)
            host = div
        alt = " ".join((img.get("alt") or "").split())
        # 圖說等於文章標題：重複標題唔顯示，連 alt 一齊剔走
        if title_key and norm_title_key(alt) == title_key:
            img.attrs.pop("alt", None)
            continue
        if alt and '"' in alt and "'" in alt:
            # 同時含單雙引號嘅屬性值冇辦法完全唔轉義，改為純圖說（rthken 實證）；
            # feed_clean 已經喺清理階段做過，呢度係防禦式補漏
            img.attrs.pop("alt", None)
        if not alt:
            # 空 alt 是無意義佔位符（如 src 只有圖片沒有描述），直接移除 alt 屬性；
            # 圖本身保留，只不保留空 alt 避免顯示「空 alt」或破圖佔位文字。
            img.attrs.pop("alt", None)
            continue
        if alt in existing_texts:
            # alt 同正文已有段落逐字相同：圖說只出一次／唔出
            # （alt 屬性保留供破圖／無障礙用，因為冇可見圖說對應）
            continue
        if alt in seen_alts:
            # 同一文內重複 alt：移除 alt 屬性（圖本身保留），避免 alt 文字印兩次
            img.attrs.pop("alt", None)
            continue
        seen_alts.add(alt)
        # 會加可見 <em> 圖說：移除 img 上嘅重複 alt，避免 alt 文字印兩次（圖片 alt 屬性
        # 同可見圖說 <em> 內容逐字相同）；冇印 <em> 嗰啲則保留 alt 屬性供破圖／無障礙用。
        img.attrs.pop("alt", None)
        cap = soup.new_tag("p")
        cap["align"] = "center"
        em = soup.new_tag("em")
        em.string = alt
        cap.append(em)
        host.insert_after(cap)
    return _soup_html(soup)


def _drop_vibes_items(ctx, items):
    # 8world 只做 www.8world.com：vibes.8world.com 內容唔入我哋 feeds（雙重保險：
    # list 模式 exclude_keywords 已有 'vibes'，呢度再按 host 硬剔，來源改版都穿唔過）
    if ctx.slug != "8world":
        return items
    kept = [it for it in items if urlsplit(it.get("link") or "").netloc != "vibes.8world.com"]
    if len(kept) != len(items):
        ctx.log("🧹", f"剔除 {len(items) - len(kept)} 篇 vibes.8world.com 文章（8world 只收 www）")
    return kept


def latest_pub(items):
    stamps = [it["published"] for it in items if it["published"] and it["published"].tzinfo is not None]
    return max(stamps) if stamps else datetime.now(timezone.utc)


def build_feed(ctx, items, hd=False):
    # Atom feed：<icon> 用 DDG ip3 CDN，feed <updated> 用最新文章時間（deterministic，唔用產生當下時間）
    fg = FeedGenerator()
    fg.id(ctx.source_url)
    fg.title(ctx.source)
    fg.link(href=ctx.source_url)
    fg.description(ctx.source + " 自動轉載 ─ 授權：" + ctx.license)
    fg.language("zh-Hant")
    fg.generator("rss_sources pipeline")
    feed_updated = latest_pub(items)
    fg.updated(feed_updated)
    fg.author({"name": ctx.source})
    _icon = favicon_url(ctx.source_url)
    if _icon:
        fg.icon(_icon)
    for it in items:
        fe = fg.add_entry()
        fe.id(it["link"])
        fe.title(it["title"])
        fe.link(href=it["link"])
        for _tag in it.get("tags") or ():
            fe.category({"term": _tag})
        if it["published"] and it["published"].tzinfo is not None:
            fe.published(it["published"])
        fe.updated(it.get("_updated_dt") or it["published"] or feed_updated)
        if it["author"]:
            fe.author({"name": it["author"]})
        body = it.get("content_hd") if hd and it.get("content_hd") is not None else it["content_html"]
        # summary 只喺正文實質空（文字 <20 字）嗰陣先頂上：以前 HTML <100 字就換首行 summary，
        # 會截斷 Cofacts 嗰種多行短文（2026-12-14 實證：35 字原文變返 8 字首行）
        if len(re.sub(r"<[^>]+>", " ", body or "").strip()) < 20 and "<img" not in (body or "") and it["summary"]:
            body = "<p>" + it["summary"] + "</p>"
        if not body:
            body = "<p>請到原文閱讀全文。</p>"
        # 用戶定版（2026-12-14）：唔再 append 頁尾署名段落入文章；來源廣告（AD_DIVIDER 段）
        # 係正文一部分保留喺文末，授權資料只留喺 feed 級 description 同 README 索引
        # plaintext 化：內容入面嘅 &quot; &#x27; &amp;（尤其圖片 URL query）還原做原文，
        # 只留 HTML 合法性必需嘅轉義（用戶 2026-12-16 要求）
        fe.content(_expand_html_blocks(plaintext_html(_xml_img_captions(body, it["title"]))), type="html")
        if it["summary"]:
            fe.summary(_dedupe_alt(it["summary"]))
    return fg


def build_markdown(ctx, items, hd=False):
    lines = []
    for idx, it in enumerate(items):
        if idx:
            lines.append("")
            lines.append("---")
        meta = []
        if it["published"] and it["published"].tzinfo is not None:
            _pub = it["published"]
            if (_pub.hour, _pub.minute, _pub.second) != (0, 0, 0):
                meta.append(_pub.strftime("%Y-%m-%d %H:%M"))
            else:
                meta.append(_pub.strftime("%Y-%m-%d"))
        _src_upd = it.get("source_updated")
        if _src_upd is not None and it["published"] is not None and _src_upd > it["published"]:
            # 來源提供嘅文章更新時間（有日期同時間就兩個用）顯示喺 MD meta 行
            if (_src_upd.hour, _src_upd.minute, _src_upd.second) != (0, 0, 0):
                meta.append("更新：" + _src_upd.strftime("%Y-%m-%d %H:%M"))
            else:
                meta.append("更新：" + _src_upd.strftime("%Y-%m-%d"))
        if it["author"]:
            meta.append(plaintext_md_text(it["author"]))
        lines.append("### " + plaintext_md_text(it["title"]))
        if meta:
            lines.append("")
            lines.append("*" + "｜".join(meta) + "*")
        body = it.get("content_hd") if hd and it.get("content_hd") is not None else it["content_html"]
        # 同 build_feed 一致：summary 淨喺正文文字 <20 字嗰陣先頂上，費事截斷多行短文
        if len(re.sub(r"<[^>]+>", " ", body or "").strip()) < 20 and "<img" not in (body or "") and it["summary"]:
            body = "<p>" + it["summary"] + "</p>"
        if body:
            soup = BeautifulSoup(body, "lxml")
            _seen_caption_alts = set()
            _title_key = norm_title_key(it["title"])
            _body_para_texts = {" ".join(el.get_text(" ", strip=True).split()) for el in soup.find_all("p")}
            _special_container_names = ("p", "h1", "h2", "h3", "h4", "h5", "h6", "pre")

            def _emit_img(el):
                img_src = (el.get("src") or el.get("data-src") or "").strip()
                if img_src.startswith("//"):
                    img_src = "https:" + img_src
                if not img_src.startswith("http"):
                    return
                alt_txt = " ".join(re.sub(r"[\[\]]", "", (el.get("alt") or "").strip()).split())
                # 圖說等於文章標題：重複標題唔顯示，連 alt 一齊剔走
                if alt_txt and _title_key and norm_title_key(alt_txt) == _title_key:
                    alt_txt = ""
                lines.append("")
                if alt_txt:
                    _will_emit_caption = alt_txt not in _seen_caption_alts and alt_txt not in _body_para_texts
                    if _will_emit_caption:
                        # 可見 <em> 圖說會顯示 alt 內容，img 上不再重複 alt（避免 alt 文字
                        # 印兩次：圖片 alt 屬性 + 可見圖說 <em> 內容逐字相同）；只保留可見圖說。
                        _seen_caption_alts.add(alt_txt)
                        _img_html = ('<div align="center"><img src="' + md_url_encode(img_src)
                                     + '"></div>')
                        _img_html += '<p align="center"><em>' + html_mod.escape(alt_txt) + "</em></p>"
                    else:
                        # 不印可見圖說（內容已在正文出現或重複）：保留 alt 屬性供破圖／無障礙用
                        if '"' in alt_txt and "'" in alt_txt:
                            # 屬性值冇合法裸引號寫法，焗住 &quot;：改為純圖說，唔出 alt
                            _img_html = ('<div align="center"><img src="' + md_url_encode(img_src)
                                         + '"></div>')
                        else:
                            _img_html = ('<div align="center"><img src="' + md_url_encode(img_src)
                                         + '" alt="' + _escape_alt_attr(alt_txt) + '"></div>')
                    lines.append(plaintext_html(_img_html))
                else:
                    # 冇 alt 就唔好加字：用同一跨平台 HTML 置中出圖（唔加 alt 屬性、
                    # 唔加圖說），唔好 invent「圖片」呢類假替代文字（I2，2026-12-14）
                    lines.append(plaintext_html('<div align="center"><img src="' + md_url_encode(img_src) + '"></div>'))

            def _emit_text(text):
                text = clean_text_line(text)
                if not text or is_junk_text(text):
                    return
                if _title_key and norm_title_key(text) == _title_key:
                    return
                if text.startswith("#"):
                    text = "\\" + text  # 正文行開頭 # 要跳脫，唔好變假標題（TITV 相關行實例）
                lines.append("")
                lines.append(text)

            emitted = 0
            for el in soup.find_all(["p", "img", "hr", "h1", "h2", "h3", "h4", "h5", "h6", "pre"]):
                name = getattr(el, "name", "")
                if name == "img":
                    # 段落內圖片由段落一次過按 doc order 輸出，唔好重複處理
                    if el.find_parent(list(_special_container_names)) is not None:
                        continue
                    emitted += 1
                    _emit_img(el)
                    continue
                if name == "hr":
                    emitted += 1
                    lines.append("")
                    lines.append("---")
                    continue
                if name in ("h1", "h2", "h3", "h4", "h5", "h6", "pre"):
                    emitted += 1
                    text = clean_text_line(el.get_text(" ", strip=True))
                    if not text or (_title_key and norm_title_key(text) == _title_key):
                        continue
                    raw = re.sub(r"\s*\n\s*", " ", str(el)).strip()
                    lines.append("")
                    lines.append(plaintext_html(raw))
                    continue
                # <p>：有圖嘅混合段落按 XML token 次序輸出 img → caption → 其餘文字
                emitted += 1
                imgs = el.find_all("img")
                if imgs:
                    for im in imgs:
                        _emit_img(im)
                    for em in el.find_all("em"):
                        cap = clean_text_line(em.get_text(" ", strip=True))
                        if not cap or is_junk_text(cap):
                            continue
                        if _title_key and norm_title_key(cap) == _title_key:
                            continue
                        if cap in _seen_caption_alts:
                            continue
                        _seen_caption_alts.add(cap)
                        lines.append("")
                        lines.append(plaintext_html(
                            '<p align="center"><em>' + html_mod.escape(cap, quote=False) + "</em></p>"))
                    rest_soup = BeautifulSoup(str(el), "lxml")
                    for kill in rest_soup.find_all(["img", "em"]):
                        kill.decompose()
                    _emit_text(rest_soup.get_text(" ", strip=True))
                else:
                    _emit_text(el.get_text(" ", strip=True))
            if not emitted:
                # 正文冇 <p>/<img>/<hr>（例如只有 <br/> 分行嘅裸文字）→ 直接出文字行，唔好丟失
                bare = clean_text_line(soup.get_text(" "))
                if bare and not is_junk_text(bare):
                    lines.append("")
                    lines.append(bare)
        if it.get("tags"):
            # 標籤放文章尾（頁尾行之前），唔再喺頂部 meta
            lines.append("")
            lines.append("標籤：" + "、".join(plaintext_md_text(t) for t in it["tags"]))
        # 用戶定版（2026-12-14）：MD 唔再 append 頁尾署名行；廣告段保留喺正文末，標籤行係最後一行
        lines.append("")
    return "\n".join(lines)


STATE_SCHEMA = "CREATE TABLE IF NOT EXISTS processed (url TEXT PRIMARY KEY, title TEXT, first_seen TEXT)"


def state_load_seen(ctx):
    try:
        os.makedirs(os.path.dirname(ctx.state_db), exist_ok=True)
        conn = sqlite3.connect(ctx.state_db)
        try:
            conn.execute(STATE_SCHEMA)
            rows = conn.execute("SELECT url FROM processed").fetchall()
        finally:
            conn.close()
        return {row[0] for row in rows}
    except Exception:
        return set()


def state_mark_processed(ctx, pairs):
    if not pairs:
        return
    try:
        os.makedirs(os.path.dirname(ctx.state_db), exist_ok=True)
        conn = sqlite3.connect(ctx.state_db)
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
        ctx.log("⚠️", f"狀態 DB 寫入失敗（照樣繼續）：{type(exc).__name__}: {exc}")


def _fetch_all_items(ctx, fetch_items_fn):
    async def _run():
        async with ctx.client_factory() as client:
            return await fetch_items_fn(client)

    return asyncio.run(_run())


def _spawn_and_join(ctx, chunks):
    threads = [
        threading.Thread(target=_thread_worker, args=(ctx, index, chunk), name=f"rss-worker-{index}")
        for index, chunk in enumerate(chunks)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


def _entry_hash(item):
    h = hashlib.sha256()
    h.update((item.get("title") or "").encode("utf-8"))
    h.update(b"\n")
    h.update((item.get("content_html") or "").encode("utf-8"))
    _su = item.get("source_updated")
    h.update(b"\n")
    h.update((_su.astimezone(timezone.utc).isoformat() if _su is not None else "").encode("utf-8"))
    return h.hexdigest()


def _load_entry_meta(ctx):
    try:
        os.makedirs(os.path.dirname(ctx.state_db), exist_ok=True)
        conn = sqlite3.connect(ctx.state_db)
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS entry_meta (url TEXT PRIMARY KEY, hash TEXT, updated TEXT)")
            rows = conn.execute("SELECT url, hash, updated FROM entry_meta").fetchall()
            return {u: (h, ts) for u, h, ts in rows}
        finally:
            conn.close()
    except Exception:
        return {}


def _save_entry_meta(ctx, updates):
    if not updates:
        return
    try:
        conn = sqlite3.connect(ctx.state_db)
        try:
            with conn:
                conn.execute("CREATE TABLE IF NOT EXISTS entry_meta (url TEXT PRIMARY KEY, hash TEXT, updated TEXT)")
                conn.executemany(
                    "INSERT OR REPLACE INTO entry_meta (url, hash, updated) VALUES (?, ?, ?)",
                    [(u, h, ts) for u, (h, ts) in updates.items()],
                )
        finally:
            conn.close()
    except Exception as exc:
        ctx.log("⚠️", f"entry_meta 寫入失敗（照樣繼續）：{type(exc).__name__}: {exc}")


def compute_entry_updates(ctx, items, now=None):
    # Atom entry <updated>：內容冇變用返記低嘅時刻（deterministic），變咗就用今次發現變更嘅時刻；
    # 來源有提供文章更新時間（source_updated >= published）嗰陣以來源值做基準，
    # 內容有變而來源值唔更新就照舊 bump 做發現時刻
    meta = _load_entry_meta(ctx)
    now = now or datetime.now(timezone.utc)
    updates = {}
    for it in items:
        h = _entry_hash(it)
        prev = meta.get(it["link"])
        _su = it.get("source_updated")
        if _su is not None and it["published"] is not None and _su < it["published"]:
            _su = None
        if prev and prev[0] == h:
            try:
                upd = datetime.fromisoformat(prev[1])
            except Exception:
                upd = it["published"]
            if _su is not None and (upd is None or _su > upd):
                upd = _su
        elif prev:
            upd = max(now, _su) if _su is not None else now
        else:
            upd = _su if _su is not None else it["published"]
        # updated 唔准早過 published：published 提取升級（由得日期變帶時間）嗰陣
        # hash 冇變會用返舊記低時刻，出現 updated < published（8world 全量審計實例）
        if upd is not None and it["published"] is not None and upd < it["published"]:
            upd = it["published"]
        if upd is not None:
            it["_updated_dt"] = upd
            updates[it["link"]] = (h, upd.astimezone(timezone.utc).isoformat())
    return updates


def run(ctx, fetch_items_fn):
    started = datetime.now()
    ctx.log("🚀", f"{ctx.source} 轉載器啟動（最多 {ctx.max_items} 篇，逾時 {ctx.timeout:.0f} 秒）")
    items = _fetch_all_items(ctx, fetch_items_fn)
    deduped = dedupe_by_link(items)
    if len(deduped) != len(items):
        ctx.log("🧹", f"剔除 {len(items) - len(deduped)} 篇重複連結文章（同一 URL 只保留第一篇）")
    items = _drop_vibes_items(ctx, deduped)
    if not items:
        ctx.log("❌", "完全抓唔到任何文章，不寫出檔案")
        return 2
    seen_urls = state_load_seen(ctx)
    if len(items) > ctx.max_items and seen_urls:
        unseen = [it for it in items if it["link"] not in seen_urls]
        known = [it for it in items if it["link"] in seen_urls]
        ctx.log("🗂️", f"狀態 DB：{len(unseen)} 篇未處理過優先，{len(known)} 篇已見過補位")
        items = (unseen + known)[:ctx.max_items]
    else:
        items = items[:ctx.max_items]
    ctx.log("✅", f"共取得 {len(items)} 篇文章")
    ctx.pending["n"] = len(items)
    workers = worker_count(len(items))
    if workers > 1:
        ctx.log("🧵", f"自由執行緒模式：{workers} 條 worker threads，每條獨立 event loop＋httpx client")
    else:
        ctx.log("🧵", "單一 event loop 模式（GIL build 或文章量少）")
    _spawn_and_join(ctx, [items[i::workers] for i in range(workers)])
    kept = filter_substance(items, ctx.slug)
    if len(kept) != len(items):
        ctx.log("🧹", f"剔除 {len(items) - len(kept)} 篇冇實質內容嘅空殼文章（抓取失敗／提取唔到內文）")
    items = kept
    if not items:
        ctx.log("❌", "全部文章都係空殼，不寫出檔案（保留上輪 feed）")
        return 2
    ctx.log("🖼️", f"圖片優化完成：共 {ctx.counters.get('total', 0)} 張，{ctx.counters.get('changed', 0)} 張經 CDN 壓縮至 ≤100 KB（q=75 起步，每輪 -5 至 q=1）")
    if ctx.counters.get("dead_dropped"):
        ctx.log("🧹", f"剔除 {ctx.counters['dead_dropped']} 張原圖已下線（HEAD 404）嘅圖片")
    items = dedup_items(ctx.slug, items)
    # 清洗後二次 substance 檢查：dedup_items 再行 clean_article_html 可能將正文清到得返
    # 短句（Cofacts 多行原文清走後淨第一行實證，2026-12-14），嗰啲空殼要喺出 feed 前剔走
    _kept2 = filter_substance(items, ctx.slug)
    if len(_kept2) != len(items):
        ctx.log("🧹", f"清洗後再剔除 {len(items) - len(_kept2)} 篇變空殼嘅文章")
        items = _kept2
        if not items:
            ctx.log("❌", "清洗後全部文章都係空殼，不寫出檔案（保留上輪 feed）")
            return 2
    _dated = [it for it in items if it["published"] is not None and it["published"].tzinfo is not None]
    if len(_dated) != len(items):
        # 冇可信日期嘅文章直接剔走（唔 mark processed，下輪重試）：出一篇無 published 嘅 entry
        # 會俾 validator 成批 revert 成個源，剔一兩篇好過成批唔更新（VOA 實例）
        ctx.log("⚠️", f"剔除 {len(items) - len(_dated)} 篇冇可信發布日期嘅文章（來源頁缺日期資料，下輪重試）")
        items = _dated
        if not items:
            ctx.log("❌", "全部文章都冇可信發布日期，不寫出檔案（保留上輪 feed）")
            return 2
    _before_td = len(items)
    items = dedupe_by_title_date(items)
    if len(items) != _before_td:
        ctx.log("🧹", f"剔除 {_before_td - len(items)} 篇同標題同日期重複文章（唔同路徑／重刊）")
    if ctx.slug == "8world":
        ctx.log("🔍", f"8world build 前含摘要標籤：{sum(1 for it in items if '本摘要由AI辅助生成，仅供参考' in (it.get('content_html') or ''))} 篇")
    entry_updates = compute_entry_updates(ctx, items)
    # 雙版本寫檔：主版（＜slug＞.xml/.md，頭 50 篇）＋ _100 版（全 100 篇），訂閱 URL 唔變
    def _write_set(sub_items, xml_path, md_path, hd=False):
        fg = build_feed(ctx, list(reversed(sub_items)), hd=hd)
        atomic_write_text(xml_path, _atom_cdata(fg.atom_str(pretty=True).decode("utf-8")))
        atomic_write_text(md_path, build_markdown(ctx, sub_items, hd=hd))
        ctx.log("💾", f"已寫入 {xml_path}（{os.path.getsize(xml_path)} bytes）")
        ctx.log("💾", f"已寫入 {md_path}（{os.path.getsize(md_path)} bytes）")

    primary_items = items[:50]
    _write_set(primary_items, ctx.output_file, ctx.output_md)
    _write_set(primary_items, ctx.output_hd_file, ctx.output_md_hd, hd=True)
    if ctx.output100_file:
        _write_set(items, ctx.output100_file, ctx.output_md100)
        if ctx.output100_hd_file:
            _write_set(items, ctx.output100_hd_file, ctx.output_md100_hd, hd=True)
    elapsed = (datetime.now() - started).total_seconds()
    print_image_stats(ctx, ctx.image_records, ctx.image_failures)
    failed_links = {f.get("url") for f in ctx.image_failures}
    done_items = [it for it in items if it["link"] not in failed_links]
    state_mark_processed(ctx, [(it["link"], it["title"]) for it in done_items])
    _save_entry_meta(ctx, entry_updates)
    ctx.log("🗂️", f"狀態 DB 已更新：{len(done_items)} 篇標記為已處理（失敗嘅留返下輪重試）")
    ctx.log("♻️", f"HTTP 快取：條件式 revalidate {ctx.counters.get('http_revalidated', 0)} 次（304 用返快取 body），直接命中 {ctx.counters.get('http_from_cache', 0)} 次")
    if ctx.counters.get("stale_served"):
        ctx.log("🧯", f"Stale 兜底：{ctx.counters.get('stale_served', 0)} 次因 origin 掛咗／被拒／錯誤而用返過期快取：")
        for su in ctx.stale_urls[:10]:
            ctx.log("🧯", "   " + su)
    ctx.log("🏁", f"完成：{len(items)} 篇文章，共用 {elapsed:.1f} 秒")
    return 0


# ---- mode fetch_items（第三階段由 template 抽出，參數化經 ctx + 明確參數傳入） ----

COFACTS_URL = "https://api.cofacts.tw/graphql"


async def fetch_feed(ctx, client):
    resp = await _fetch(ctx, client, ctx.feed_url)
    resp.raise_for_status()
    items = parse_feed(ctx, resp.content)
    ctx.log("📡", f"feed 內有 {len(items)} 篇文章")
    items = [it for it in items if it["link"]]
    return items


async def _wp_term_names(ctx, client, kind, ids):
    # WP API categories/tags 字段係 ID 陣列；經對應 endpoint 批量解析返名（解析失敗就略過，唔好拖垮成輪）
    ids = sorted({i for i in ids if isinstance(i, int)})
    if not ids:
        return {}
    base = (ctx.feed_url or "").split("/posts")[0].rstrip("/")
    if not base:
        return {}
    try:
        resp = await _fetch(ctx, client, base + "/" + kind + "?include=" + ",".join(str(i) for i in ids) + "&per_page=100")
        resp.raise_for_status()
        terms = resp.json()
    except Exception as exc:
        ctx.log("⚠️", f"WP {kind} 名稱解析失敗（{type(exc).__name__}: {exc}），tags 略過")
        return {}
    if not isinstance(terms, list):
        return {}
    return {t.get("id"): (t.get("name") or "").strip() for t in terms
            if isinstance(t, dict) and t.get("id") is not None and (t.get("name") or "").strip()}


async def fetch_wpjson(ctx, client):
    resp = await _fetch(ctx, client, ctx.feed_url)
    resp.raise_for_status()
    data = resp.json()
    posts = data if isinstance(data, list) else (data.get("posts") or [])
    _cat_ids, _tag_ids = set(), set()
    for _node in posts:
        if isinstance(_node, dict):
            _cat_ids.update(i for i in (_node.get("categories") or []) if isinstance(i, int))
            _tag_ids.update(i for i in (_node.get("tags") or []) if isinstance(i, int))
    _cat_names = await _wp_term_names(ctx, client, "categories", _cat_ids)
    _tag_names = await _wp_term_names(ctx, client, "tags", _tag_ids)
    items = []
    seen = set()
    for node in posts:
        if not isinstance(node, dict):
            continue
        link = (node.get("link") or "").strip()
        if not link or link in seen:
            continue
        seen.add(link)
        published = parse_date(node.get("date_gmt") or node.get("date") or "")
        _tags = []
        for _key, _idmap in (("tags", _tag_names), ("categories", _cat_names)):
            for _x in node.get(_key) or []:
                if isinstance(_x, dict):
                    _nm = (_x.get("name") or "").strip()
                    if _nm:
                        _tags.append(_nm)
                elif isinstance(_x, str) and _x.strip():
                    _tags.append(_x)
                elif isinstance(_x, int) and _idmap.get(_x):
                    _tags.append(_idmap[_x])
        items.append(make_item(ctx, "", link, published, tags=_tags))
    ctx.log("📡", f"WP JSON API 共取得 {len(items)} 篇文章連結")
    return items[:ctx.max_items]


async def fetch_cofacts(ctx, client, graphql_query):
    resp = await _fetch(ctx, client,
        COFACTS_URL,
        method="POST",
        json={"query": graphql_query},
    )
    resp.raise_for_status()
    data = resp.json()
    edges = (data.get("data", {}).get("ListArticles", {}) or {}).get("edges", []) or []
    ctx.log("📡", f"GraphQL 回傳 {len(edges)} 篇紀錄")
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
        paragraphs = "\n".join(
            "<p>" + html_mod.escape(line.strip()) + "</p>"
            for line in text.splitlines()
            if line.strip()
        )
        published = parse_date(node.get("createdAt") or "")
        items.append(make_item(ctx, title, link, published, "Cofacts 真的假的（社群查核資料）", paragraphs, first_line[:200]))
    return items


def _parse_tdm_date(raw):
    try:
        return datetime.strptime((raw or "").strip(), "%m/%d/%Y %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return parse_date(raw)


async def fetch_tdm(ctx, client, tdm_api, tdm_base_params, tdm_page_size):
    items = []
    seen_links = set()
    page = 1
    while page <= 8 and len(items) < ctx.max_items:
        params = dict(tdm_base_params)
        params["Page"] = str(page)
        params["PageSize"] = str(tdm_page_size)
        resp = await _fetch(ctx, client, tdm_api, params=params)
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
                items.append(make_item(ctx, 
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
    ctx.log("📡", f"TDM API 共取得 {len(items)} 篇文章（{page - 1} 頁）")
    return items[:ctx.max_items]


def _extract_sitemap_entries(text):
    pairs = []
    for match in re.finditer(r"<loc>\s*([^<]+?)\s*</loc>\s*(?:<lastmod>\s*([^<]+?)\s*</lastmod>)?", text):
        # XML 嘅 &amp; 等實體要還原先至啱用（RTI sitemap loc 帶 &amp;pid=，2026-12-13 實證）
        pairs.append((html_mod.unescape(match.group(1).strip()), html_mod.unescape((match.group(2) or "").strip())))
    return pairs


def _is_post_url(url, link_pattern, exclude_keywords):
    if link_pattern and not re.search(link_pattern, url):
        return False
    return not any(keyword in url for keyword in exclude_keywords)


async def _load_sitemap(ctx, client, url):
    try:
        resp = await _fetch(ctx, client, url)
        resp.raise_for_status()
        return _extract_sitemap_entries(resp.content.decode("utf-8", "replace"))
    except Exception as direct_exc:
        # 來源封機房出口（403 實例）嗰陣經 Jina 拎返 sitemap 文字再抽 <loc>；
        # .xml.gz 嗰種二進位 sitemap Jina 會回爛碼，抽唔到就照舊 raise 原本錯誤
        if os.environ.get("JINA_FALLBACK", "1") == "0":
            raise
        try:
            resp = await _fetch(ctx, client, "https://r.jina.ai/" + url, retries=2, headers=jina_headers())
            resp.raise_for_status()
            entries = _extract_sitemap_entries(resp.text or "")
        except Exception:
            raise direct_exc
        if not entries:
            raise direct_exc
        ctx.log("🔁", f"sitemap 經 Jina 後備取得：{url}")
        return entries


async def fetch_sitemap(ctx, client, sitemap_urls, sitemap_child_pattern, link_pattern, exclude_keywords, max_sitemap_files, sort_posts, reverse_sitemap, list_urls=()):
    max_sitemap_files = int(os.environ.get("max_sitemap_files", str(max_sitemap_files)))
    posts = {}
    files_used = 0
    for seed in sitemap_urls:
        if files_used >= max_sitemap_files or len(posts) >= ctx.max_items:
            break
        try:
            entries = await _load_sitemap(ctx, client, seed)
        except Exception as exc:
            ctx.log("⚠️", f"sitemap 抓取失敗 {seed}（{type(exc).__name__}: {exc}）")
            continue
        files_used += 1
        children = []
        if sitemap_child_pattern:
            children = [loc for loc, _ in entries if re.search(sitemap_child_pattern, loc)]
        if reverse_sitemap:
            children = list(reversed(children))
        if children:
            ctx.log("📡", f"sitemap index 內有 {len(children)} 個子 sitemap")
            for child in children:
                if files_used >= max_sitemap_files or len(posts) >= ctx.max_items:
                    break
                try:
                    child_entries = await _load_sitemap(ctx, client, child)
                except Exception as exc:
                    ctx.log("⚠️", f"子 sitemap 抓取失敗 {child}（{type(exc).__name__}: {exc}）")
                    continue
                files_used += 1
                if reverse_sitemap:
                    child_entries = list(reversed(child_entries))
                for loc, lastmod in child_entries:
                    if _is_post_url(loc, link_pattern, exclude_keywords):
                        posts[loc] = lastmod
        else:
            for loc, lastmod in entries:
                if _is_post_url(loc, link_pattern, exclude_keywords):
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
        _lastmod8 = re.sub(r"\D", "", lastmod)[:8]
        _pid = re.search(r"[?&](?:pid|id|hid)=(\d+)", url)
        # RTI sitemap lastmod 全係靜態舊日期（2025-09-20），pid 遞增即係時間序，
        # 喺 lastmod之後黐 pid 做次排序，先排到最新文章（2026-12-13 probe 實證）
        return _lastmod8 + (_pid.group(1).zfill(8) if _pid else "")

    if sort_posts:
        ranked = sorted(posts.items(), key=_date_key, reverse=True)
    else:
        ranked = list(posts.items())
    links = [url for url, _ in ranked]
    ctx.log("📡", f"sitemap 共搵到 {len(links)} 篇文章（用咗 {files_used} 個 sitemap 檔）")
    fallback_pub = {}
    if not links and ctx.feed_url:
        ctx.log("⚠️", f"sitemap 抓唔到任何文章，改用 RSS 後備：{ctx.feed_url}")
        try:
            resp = await _fetch(ctx, client, ctx.feed_url)
            resp.raise_for_status()
            for match in re.finditer(r"<item\b[^>]*>(.*?)</item>", resp.content.decode("utf-8", "replace"), re.S | re.I):
                block = match.group(1)
                m = re.search(r"<link>\s*([^<]+?)\s*</link>", block, re.I)
                if not m:
                    m = re.search(r"<guid[^>]*>\s*([^<]+?)\s*</guid>", block, re.I)
                if not m:
                    continue
                url = m.group(1).strip().replace("<![CDATA[", "").replace("]]>", "").strip()
                if _is_post_url(url, link_pattern, exclude_keywords) and url not in links:
                    links.append(url)
                    pm = re.search(r"<pubDate>\s*([^<]+?)\s*</pubDate>", block, re.I)
                    fallback_pub[url] = pm.group(1).strip() if pm else ""
            ctx.log("ℹ️", f"RSS 後備搵到 {len(links)} 篇文章")
        except Exception as exc:
            ctx.log("⚠️", f"RSS 後備都失敗（{type(exc).__name__}: {exc}）")
    by_url = dict(ranked)
    by_url.update(fallback_pub)
    if list_urls:
        # 分類列表頁補充：sitemap 冇收錄／截斷咗嘅分類文章（例如 pts/rthk 分類頁）喺呢度補返，
        # 排喺 sitemap 結果之後，唔搶 sitemap 篇數上限
        have = set(links)
        added = 0
        for page_url in list_urls:
            try:
                resp = await _fetch(ctx, client, page_url)
                resp.raise_for_status()
            except Exception as exc:
                ctx.log("⚠️", f"分類列表頁抓取失敗 {page_url}（{type(exc).__name__}: {exc}）")
                continue
            for _link in _collect_list_links(BeautifulSoup(resp.content, "lxml"), page_url, link_pattern, exclude_keywords):
                if _link not in have:
                    have.add(_link)
                    links.append(_link)
                    by_url.setdefault(_link, "")
                    added += 1
        if added:
            ctx.log("📄", f"分類列表頁補充 {added} 篇（sitemap 冇收錄）")
    return [make_item(ctx, "", url, parse_date(by_url.get(url, ""))) for url in links[:ctx.max_items]]


def _collect_list_links(soup, page_url, link_pattern, exclude_keywords):
    anchors = soup.select("article a[href], main a[href]")
    if len(anchors) < 3:
        anchors = soup.find_all("a", href=True)
    links = []
    for anchor in anchors:
        href = absolutize_url(anchor["href"].strip(), page_url).split("#")[0]
        if not href.startswith("http"):
            continue
        if not re.search(link_pattern, href):
            continue
        if any(keyword in href for keyword in exclude_keywords):
            continue
        if href not in links:
            links.append(href)
    return links


async def fetch_hybrid(ctx, client, list_urls, link_pattern, exclude_keywords):
    items = []
    seen = set()
    try:
        resp = await _fetch(ctx, client, ctx.feed_url)
        resp.raise_for_status()
        feed_items = [it for it in parse_feed(ctx, resp.content) if it["link"]]
        for it in feed_items:
            if it["link"] not in seen:
                seen.add(it["link"])
                items.append(it)
        ctx.log("📡", f"feed 內有 {len(feed_items)} 篇文章")
    except Exception as exc:
        ctx.log("⚠️", f"feed 抓取失敗（{type(exc).__name__}: {exc}），改用列表頁連結")
    for page_url in list_urls:
        try:
            resp = await _fetch(ctx, client, page_url)
            resp.raise_for_status()
        except Exception as exc:
            ctx.log("⚠️", f"列表頁抓取失敗 {page_url}（{type(exc).__name__}: {exc}）")
            continue
        links = _collect_list_links(BeautifulSoup(resp.content, "lxml"), page_url, link_pattern, exclude_keywords)
        if not links and os.environ.get("JINA_FALLBACK", "1") != "0":
            _jh = await _jina_links(ctx, client, page_url)
            if _jh:
                ctx.log("🔁", f"列表頁直連零命中，經 Jina 後備取得連結：{page_url}")
                links = _filter_hrefs(_jh, page_url, link_pattern, exclude_keywords, seen)
                fresh = list(links)  # _filter_hrefs 已記入 seen，下面 loop 再加都係重複加（無害），重點係 append 文章
            else:
                fresh = []
        else:
            fresh = [link for link in links if link not in seen]
        if not links and _archive_enabled():
            _asoup = await _fetch_archive_soup(ctx, client, page_url)
            if _asoup is not None:
                links = _collect_list_links(_asoup, page_url, link_pattern, exclude_keywords)
                fresh = [link for link in links if link not in seen]
                if fresh:
                    ctx.log("🔁", f"列表頁經 Wayback 後備取得連結：{page_url}")
        for link in fresh:
            seen.add(link)
            items.append(make_item(ctx, "", link, None))
        ctx.log("📄", f"{page_url} → {len(links)} 條連結（新 {len(fresh)}）")
    return items[:ctx.max_items]


async def fetch_watchout(ctx, client, news_url):
    resp = await _fetch(ctx, client, news_url)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.content, "lxml")
    links = []
    seen = set()
    for anchor in soup.find_all("a", href=True):
        match = re.match(r"^/news/(\d+)$", anchor["href"])
        if match and match.group(1) not in seen:
            seen.add(match.group(1))
            links.append("https://watchout.tw/news/" + match.group(1))
    ctx.log("📡", f"列表頁搵到 {len(links)} 篇文章連結")
    links = links[:ctx.max_items]
    semaphore = asyncio.Semaphore(4)

    async def detail(url):
        async with semaphore:
            try:
                resp = await _fetch(ctx, client, url)
                resp.raise_for_status()
            except Exception as exc:
                ctx.log("⚠️", f"抓取文章失敗 {url}（{type(exc).__name__}: {exc}）")
                return None
            soup = BeautifulSoup(resp.content, "lxml")
            title = og_text(soup, "og:title") or url
            description = og_text(soup, "og:description")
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
                            alt_txt = re.sub(r"\s+", " ", re.sub(r"[\[\]]", "", unescape_text_deep((el.get("alt") or "").strip()))).strip()
                            alt_attr = (' alt="' + _escape_alt_attr(alt_txt) + '"') if alt_txt else ""
                            paras.append('<p><img src="' + html_mod.escape(src, quote=True) + '"' + alt_attr + ' /></p>')
                        continue
                    text = unescape_text_deep(el.get_text(" ", strip=True))
                    if len(text) >= 20:
                        paras.append("<p>" + html_mod.escape(text) + "</p>")
            body = "\n".join(paras)
            if "<img" not in body:
                vt_html = video_thumbnail_html(ctx, soup, url)
                if vt_html:
                    body = vt_html + body
                else:
                    og_image = og_text(soup, "og:image")
                    if og_image:
                        body = '<p><img src="' + html_mod.escape(og_image, quote=True) + '" /></p>' + body
            published = extract_published(ctx, soup, url)
            return make_item(ctx, title, url, published, extract_author(ctx, soup) or "沃草 Watchout", body, description, extract_updated(ctx, soup, url), tags=extract_tags(ctx, soup))

    results = await asyncio.gather(*[detail(url) for url in links], return_exceptions=True)
    for r in results:
        if isinstance(r, Exception):
            ctx.log("⚠️", f"watchout 文章處理異常（{type(r).__name__}: {r}）")
    return [item for item in results if isinstance(item, dict)]


async def _jina_links(ctx, client, page_url):
    # 列表頁後備：來源封機房出口（Belta 503 實例）嗰陣，經 Jina Reader 拎 markdown 再抽連結；
    # 淨係全部直連失敗嗰陣先行，JINA_FALLBACK=0 可停用
    if os.environ.get("JINA_FALLBACK", "1") == "0":
        return []
    try:
        resp = await _fetch(ctx, client, "https://r.jina.ai/" + page_url, retries=2, headers=jina_headers())
        resp.raise_for_status()
        text = resp.text or ""
    except Exception as exc:
        ctx.log("⚠️", f"Jina 後備亦失敗 {page_url}（{type(exc).__name__}: {exc}）")
        return []
    hrefs = [m.group(1) for m in re.finditer(r"\]\((https?://[^)\s]+)\)", text)]
    hrefs += [m.group(0).rstrip(".,;:!?") for m in re.finditer(r"https?://[^\s()<>\x22']+", text)]
    return hrefs


def _filter_hrefs(hrefs, page_url, link_pattern, exclude_keywords, seen):
    out = []
    for raw_href in hrefs:
        href = absolutize_url(raw_href, page_url).split("#")[0]
        if not href.startswith("http"):
            continue
        if not re.search(link_pattern, href):
            continue
        if any(keyword in href for keyword in exclude_keywords):
            continue
        if href not in seen:
            seen.add(href)
            out.append(href)
    return out


async def fetch_list(ctx, client, list_urls, link_pattern, exclude_keywords):
    items = []
    seen = set()
    for page_url in list_urls:
        hrefs = None
        _via_jina = False
        host = urlsplit(page_url).netloc
        if ctx.direct_fail_counts.get(host, 0) >= 1 and os.environ.get("JINA_FALLBACK", "1") != "0":
            # 同一主機直連已經失敗過：唔好每條列表 URL 都等晒逾時重試，先行 Jina（RRI 實例：
            # 6 條列表 URL 逐個逾時食晒成個 600 秒 budget，文章處理都未開始就被殺）
            hrefs = await _jina_links(ctx, client, page_url)
            if hrefs:
                _via_jina = True
                ctx.log("🔁", f"列表頁經 Jina 後備取得連結：{page_url}")
        if not hrefs:
            try:
                resp = await _fetch(ctx, client, page_url)
                resp.raise_for_status()
                hrefs = [anchor["href"].strip() for anchor in BeautifulSoup(resp.content, "lxml").find_all("a", href=True)]
                ctx.direct_fail_counts[host] = 0
            except Exception as exc:
                ctx.log("⚠️", f"列表頁抓取失敗 {page_url}（{type(exc).__name__}: {exc}）")
                ctx.direct_fail_counts[host] = ctx.direct_fail_counts.get(host, 0) + 1
                # JINA_FALLBACK=0 時跳過 Jina，直接讓 Wayback 後備（第 2283 行）處理
                if os.environ.get("JINA_FALLBACK", "1") != "0":
                    hrefs = await _jina_links(ctx, client, page_url)
                    if hrefs:
                        _via_jina = True
                        ctx.log("🔁", f"列表頁經 Jina 後備取得連結：{page_url}")
        _got_hrefs = bool(hrefs)
        _jina_empty = False
        links = _filter_hrefs(hrefs or [], page_url, link_pattern, exclude_keywords, seen)
        if not links and not _via_jina and os.environ.get("JINA_FALLBACK", "1") != "0":
            # 直連回 200 但零命中（Cloudflare 挑戰頁實例：AKP 全站俾挑戰頁，連 anchor 都冇）：
            # 唔好當成功，行 Jina 後備重抽
            _jh = await _jina_links(ctx, client, page_url)
            if _jh:
                _got_hrefs = True
                ctx.log("🔁", f"列表頁直連零命中，經 Jina 後備取得連結：{page_url}")
                links = _filter_hrefs(_jh, page_url, link_pattern, exclude_keywords, seen)
            else:
                _jina_empty = True
        if not links and _archive_enabled() and (not _got_hrefs or _jina_empty):
            # Jina 都死（401 實證：CI 出口匿名配額）嗰陣行 Wayback 快照列表頁
            _ah = await _archive_hrefs(ctx, client, page_url)
            if _ah:
                ctx.log("🔁", f"列表頁經 Wayback 後備取得連結：{page_url}")
                links = _filter_hrefs(_ah, page_url, link_pattern, exclude_keywords, seen)
        items.extend(make_item(ctx, "", link, None) for link in links)
        ctx.log("📄", f"{page_url} → {len(links)} 條連結（累計 {len(seen)}）")
    return items[:ctx.max_items]


