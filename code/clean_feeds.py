#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""清理已生成嘅 feeds/<slug>.md 同 feeds/<slug>.xml：剔除唔屬於文章嘅樣板／系統雜訊，
廣告（如贊助呼籲、APP 下載、宣傳橫額）保留但一律搬到每篇文章末尾（出處署名尾註之前）。
規則同 code/feed_clean.py 一套，同抓取腳本日後嘅輸出保持一致。

用法：python code/clean_feeds.py [slug ...]     # 唔帶參數就清晒全部
"""
import glob
import html as html_mod
import os
import re
import sys
import xml.etree.ElementTree as ET
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from feed_clean import (  # noqa: E402
    atom_cdata_normalize,
    atomic_write_text,
    plaintext_html,
    plaintext_md_text,
    CROSSDUP_MIN_COUNT,
    CROSSDUP_MIN_RATIO,
    CROSSDUP_SLUGS,
    TEXT_CROSSDUP_MIN_COUNT,
    TEXT_CROSSDUP_MIN_LEN,
    TEXT_CROSSDUP_MIN_RATIO,
    TEXT_CROSSDUP_SLUGS,
    TEXT_CROSSDUP_THRESHOLDS,
    _crossdup_threshold,
    clean_article_html,
    classify,
    clean_text_line,
    clean_title,
    crossdup_srcs,
    crossdup_texts,
    img_identity,
    md_url_encode,
    real_src,
    repair_malformed_url,
    strip_legacy_photon,
    strip_legacy_photon_in_html,
    unescape_feed_xml,
    unescape_text_deep,
)

try:
    import _gen as _gen_mod

    _TITLE_CFG = {
        c["slug"]: (tuple(c.get("title_suffixes", ())), c.get("site", ""), c.get("source", ""))
        for c in _gen_mod.CONFIGS
    }
except Exception:
    _TITLE_CFG = {}


def _clean_t(slug, text):
    suffixes, site, source = _TITLE_CFG.get(slug, ((), "", ""))
    return clean_title(text, slug, suffixes, site, source)


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEEDS_DIR = os.path.join(ROOT, "feeds")

META_LINE_RE = re.compile(r"^\*([^*]+)\*$")
IMG_LINE_RE = re.compile(r"^!\[([^\]]*)\]\((.+)\)$")
_HTML_IMG_RE = re.compile(r'<img\s+src="([^"]+)"(?:\s+alt="([^"]*)")?')
_CAPTION_PREFIX = '<p align="center"><em>'
ATTR_LINE_RE = re.compile(r"^> 原文出處：")
CONTENT_RE = re.compile(r"(<content:encoded>)(.*?)(</content:encoded>)", re.S)
ATOM_CONTENT_RE = re.compile(r"(<content type=\"html\">)(.*?)(</content>)", re.S)
ITEM_BLOCK_RE = re.compile(r"<(item|entry)\b[^>]*>.*?</\1>", re.S)
ITEM_LINK_RE = re.compile(r"<link>([^<]+)</link>")
ATOM_LINK_RE = re.compile(r"<link\s+href=\"([^\"]+)\"")
IMAGE_LINE_PREFIX = "!["
# 文章標題級別：2026-12-12 起用 ###（之前係 ##）；遷移工具同時認兩種，輸出統一 ###
def _title_text(line):
    if line.startswith("### "):
        return line[4:]
    if line.startswith("## "):
        return line[3:]
    return None


def _fix_meta(line):
    m = META_LINE_RE.match(line)
    if not m:
        return line
    parts = m.group(1).split("｜")
    if len(parts) > 1 and any(p.strip().startswith("http") for p in parts[1:]):
        return "*" + parts[0] + "*"
    return line


def _crossdup_drop(slug, articles):
    total = len(articles)
    if not total:
        return frozenset()
    counts = {}
    for art in articles:
        for line in art["lines"]:
            if line.startswith(IMAGE_LINE_PREFIX):
                m = IMG_LINE_RE.match(line)
                if m:
                    src = real_src(m.group(2))
                    if src:
                        counts[src] = counts.get(src, 0) + 1
            elif "<img" in line:
                # HTML 圖行（新格式）都計跨文重複，唔好淨計 markdown 圖行
                _hm = _HTML_IMG_RE.search(line)
                if _hm:
                    src = real_src(_hm.group(1).strip())
                    if src:
                        counts[src] = counts.get(src, 0) + 1
    threshold = _crossdup_threshold(slug, total, CROSSDUP_MIN_COUNT, CROSSDUP_MIN_RATIO)
    return frozenset(
        src for src, n in counts.items()
        if n >= threshold and classify(slug, "img", src) != "ad"
    )


def _crossdup_texts(slug, articles):
    total = len(articles)
    if not total:
        return frozenset()
    counts = {}
    for art in articles:
        seen = set()
        for line in art["lines"]:
            if line.startswith(IMAGE_LINE_PREFIX) or _title_text(line) is not None:
                continue
            text = re.sub(r"\s+", " ", line.strip())
            if len(text) >= TEXT_CROSSDUP_MIN_LEN and text not in seen:
                seen.add(text)
                counts[text] = counts.get(text, 0) + 1
    threshold = _crossdup_threshold(
        slug, total, TEXT_CROSSDUP_MIN_COUNT, TEXT_CROSSDUP_MIN_RATIO,
        TEXT_CROSSDUP_THRESHOLDS,
    )
    return frozenset(
        text for text, n in counts.items()
        if n >= threshold and classify(slug, "text", text) != "ad"
    )


def _clean_article_lines(slug, lines, drop_srcs, drop_texts=frozenset()):
    attr_idx = None
    for i, line in enumerate(lines):
        if ATTR_LINE_RE.match(line):
            attr_idx = i
            break
    body_end = attr_idx if attr_idx is not None else len(lines)
    body = lines[:body_end]
    tail = lines[body_end:]
    out = []
    ads = []
    _pending_tags = None
    seen_img_ids = set()
    seen_alts = set()        # 同一篇文章唔重複 alt 文字（2026-12-16 用戶要求）
    seen_caption_texts = set()
    for line in body:
        if not line.strip():
            out.append(line)
            continue
        if line.startswith(IMAGE_LINE_PREFIX) or "<img" in line:
            _caption = None
            _kept_alt_key = ""
            _hm = _HTML_IMG_RE.search(line)
            if _hm:
                # HTML 圖片行（build_markdown 新格式：有 alt 先出 div/img＋圖說同行；舊分行圖說另外原樣保留）
                _orig_line = line
                _src_raw = strip_legacy_photon(_hm.group(1).strip())
                _alt = " ".join(html_mod.unescape(_hm.group(2) or "").split())
                if _alt == "圖片":
                    _alt = ""
                _dup_alt = False
                if _alt and _alt.casefold() in seen_alts:
                    _alt = ""  # 同文重複 alt：淨第一次保留，其後剔 alt＋圖說
                    _dup_alt = True
                elif _alt:
                    _kept_alt_key = _alt.casefold()
                _enc = md_url_encode(repair_malformed_url(_src_raw))
                if _alt:
                    # 可見 <em> 圖說會顯示 alt 內容，img 上不再重複 alt（避免 alt 文字印兩次：
                    # 圖片 alt 屬性 + 可見圖說 <em> 內容逐字相同）。只保留可見圖說。
                    line = ('<div align="center"><img src="' + _enc + '"></div>'
                            + '<p align="center"><em>' + html_mod.escape(_alt) + "</em></p>")
                else:
                    # 無 alt 或重複 alt：不輸出可見圖說（首次已顯示過，或本身無 alt）
                    # 若原行已帶 <p align="center"><em> 圖說且非重複 alt（冪等重跑首次），保留之。
                    if not _dup_alt and '<p align="center"><em>' in _orig_line:
                        line = ('<div align="center"><img src="' + _enc + '"></div>'
                                + _orig_line[_orig_line.index('<p align="center"><em>'):])
                    else:
                        line = '<div align="center"><img src="' + _enc + '"></div>'
                src = real_src(_src_raw)
                ident = img_identity(_src_raw)
                if ident in seen_img_ids:
                    continue
                seen_img_ids.add(ident)
                verdict = classify(slug, "img", _src_raw) if src else "keep"
                if src and (verdict == "junk" or src in drop_srcs):
                    continue
                if verdict == "ad":
                    if line not in ads:
                        ads.append(line)
                    continue
            else:
                m = IMG_LINE_RE.match(line)
                if m:
                    _alt = "" if m.group(1) == "圖片" else " ".join(m.group(1).split())
                    if _alt and _alt.casefold() in seen_alts:
                        _alt = ""
                    elif _alt:
                        _kept_alt_key = _alt.casefold()
                    _md_src = strip_legacy_photon(m.group(2).strip())
                    _enc = md_url_encode(repair_malformed_url(_md_src))
                    if _alt:
                        # 舊 ![alt](url) 遷移做 HTML＋可見圖說（一行），同 build_markdown 新格式一致。
                        # 可見 <em> 圖說會顯示 alt 內容，img 上不再重複 alt。
                        line = ('<div align="center"><img src="' + _enc + '"></div>'
                                + '<p align="center"><em>' + html_mod.escape(_alt) + "</em></p>")
                    else:
                        # 舊 ![](url) 無 alt 遷移做置中 HTML div（同 build_markdown 新格式一致）
                        line = '<div align="center"><img src="' + _enc + '"></div>'
                    src = real_src(_md_src)
                    ident = img_identity(_md_src)
                    if ident in seen_img_ids:
                        continue
                    seen_img_ids.add(ident)
                    verdict = classify(slug, "img", _md_src) if src else "keep"
                    if src and (verdict == "junk" or src in drop_srcs):
                        continue
                    if verdict == "ad":
                        if line not in ads:
                            ads.append(line)
                        continue
            if _kept_alt_key:
                seen_alts.add(_kept_alt_key)
            out.append(line)
        else:
            stripped = line.strip()
            _tt = _title_text(stripped)
            if _tt is not None:
                out.append("### " + _clean_t(slug, _tt))
                continue
            if stripped.startswith(_CAPTION_PREFIX):
                _capm = re.search(r"<em>([^<]*)</em>", stripped)
                _capkey = " ".join(_capm.group(1).split()).casefold() if _capm else ""
                if _capkey and _capkey in seen_caption_texts:
                    continue  # 同一圖說喺同文重複出現，只留首次
                if _capkey:
                    seen_caption_texts.add(_capkey)
                out.append(line)  # 圖片圖說行（HTML）原樣保留，唔好俾 clean_text_line 剝走標籤變裸文字
                continue
            if META_LINE_RE.match(stripped):
                fixed = unescape_text_deep(stripped)
                _mm = META_LINE_RE.match(fixed)
                _parts = _mm.group(1).split("｜") if _mm else []
                _tag_parts = [p.strip() for p in _parts if p.strip().startswith("標籤：")]
                if _tag_parts:
                    # 標籤由頂部 meta 搬去文末（頁尾行之前），同生成器新格式一致
                    _pending_tags = _tag_parts[0]
                    _rest = [p for p in _parts if not p.strip().startswith("標籤：")]
                    if _rest:
                        out.append("*" + "｜".join(_rest) + "*")
                else:
                    out.append(fixed if fixed != stripped else line)
                continue
            fixed = clean_text_line(line)
            if not fixed:
                continue
            text = fixed
            verdict = classify(slug, "text", text)
            if verdict == "junk" or (drop_texts and text in drop_texts):
                continue
            if verdict == "ad":
                if text not in ads:
                    ads.append(text)
                continue
            out.append(fixed)
    cleaned = []
    prev_blank = False
    for line in out:
        blank = not line.strip()
        if blank and prev_blank:
            continue
        cleaned.append(line)
        prev_blank = blank
    while cleaned and not cleaned[-1].strip():
        cleaned.pop()
    result = cleaned
    if ads:
        result = result + [""]
        for ad in ads:
            result = result + [ad, ""]
    result = result + [""]
    if _pending_tags:
        result = result + [_pending_tags, ""]
    def _encode_attr_url(line):
        # URL 含未編碼括號嗰陣，[^)] 會截斷；用「)｜」做終止符先啱
        m = re.match(r"^(> 原文出處：\[.*?\]\()(.+?)(\)｜.*)$", line)
        if m:
            return m.group(1) + md_url_encode(m.group(2).strip()) + m.group(3)
        return re.sub(r"\]\(([^)]*)\)", lambda mm: "](" + md_url_encode(mm.group(1).strip()) + ")", line, count=1)

    # 用戶定版（2026-12-14）：頁尾署名行唔再保留，遷移時直接剔走（新生成器唔再 append）；
    # 廣告段喺正文 body 入面（AD_DIVIDER 之前）唔受影響，照保留
    tail = [l for l in tail if not ATTR_LINE_RE.match(l)]
    # plaintext 化（用戶 2026-12-16 要求）：MD 行內嘅 &quot; &#x27; &amp; 同 URL query 還原原文；
    # HTML 圖行保留屬性轉義，純文字行連 < 都還原（cofacts「&lt;6000」實證）
    _MD_IMG_LINE_RE = re.compile(
        r'^<div align="center"><img\b[^>]*\balt="([^"]*)"[^>]*>(?:</div>)?(.*)$', re.I)

    def _md_plain(line):
        m = _MD_IMG_LINE_RE.match(line)
        if m:
            alt_text = " ".join(html_mod.unescape(m.group(1)).split())
            rest = m.group(2)
            em = re.search(r"<em>(.*?)</em>", rest, re.S)
            em_text = " ".join(re.sub(r"<[^>]+>", "", em.group(1)).split()) if em else ""
            key, em_key = html_mod.unescape(alt_text).casefold(), em_text.casefold()
            # 只有「同時含單雙引號」先焗住要處理（屬性冇合法裸引號寫法）；
            # 純粹 alt 同圖說相同就維持生成器格式（XML／MD 兩邊一致）
            if key and '"' in alt_text and "'" in alt_text:
                am = re.search(r'\s+alt="[^"]*"', line)
                if am:
                    line = line[: am.start()] + line[am.end():]
                if key != em_key:
                    line += ('<p align="center"><em>'
                             + html_mod.escape(alt_text, quote=False) + "</em></p>")
            return plaintext_html(line)
        if re.match(r"^\s*<(?:div|p|img|br|hr|table|a|em|strong)\b", line, re.I) or "<img" in line.lower():
            return plaintext_html(line)
        return plaintext_md_text(line)

    return [_md_plain(l) for l in result + tail]


def _article_link(lines):
    for line in lines:
        if ATTR_LINE_RE.match(line):
            # 注意：標題本身可以有括號（如「SBS新聞 (2026 年 12 月 9 日)」），
            # 要抽 markdown 連結嘅 ](...)，唔可以抽第一組括號；URL 本身都可能有未編碼括號，
            # 用「)｜」做終止符（授權尾註分隔）先唔會截斷
            m = re.search(r"\]\((.+?)\)｜", line) or re.search(r"\]\(([^)]+)\)", line)
            return m.group(1).strip() if m else ""
    return ""


def _article_has_substance(lines):
    # 同 template _has_substance 對齊：正文文字合共 >=20 字、或有圖片。
    # lines[0] 係標題（### 新制／## 舊制）；跳過 meta 行（*...*）、空行、--- 分隔，原文出處尾註起唔計
    texts = []
    has_img = False
    for line in lines[1:]:
        s = line.strip()
        if not s or s == "---":
            continue
        if ATTR_LINE_RE.match(s):
            break
        if META_LINE_RE.match(s):
            continue
        if s.startswith("![") or "<img" in s:
            has_img = True
            continue
        texts.append(s)
    return has_img or len(" ".join(texts)) >= 20


def _drop_bad_articles(articles):
    """剔走空殼文章（標題得 URL、正文空）同重複連結文章，只保留第一篇。"""
    seen = set()
    kept = []
    dropped = 0
    for art in articles:
        link = _article_link(art["lines"])
        if not _article_has_substance(art["lines"]) or (link and link in seen):
            dropped += 1
            continue
        if link:
            seen.add(link)
        kept.append(art)
    if dropped:
        print(f"  dropped {dropped} empty/duplicate articles")
    return kept


def _drop_bad_items(raw):
    """XML 版：剔走 <item> 空殼（內文得「請到原文閱讀全文」佔位）同重複連結。"""
    seen = set()
    out = []
    pos = 0
    dropped = 0
    for m in ITEM_BLOCK_RE.finditer(raw):
        block = m.group(0)
        lm = ITEM_LINK_RE.search(block) or ATOM_LINK_RE.search(block)
        link = html_mod.unescape(lm.group(1).strip()) if lm else ""
        cm = CONTENT_RE.search(block)
        if cm is None:
            cm = ATOM_CONTENT_RE.search(block)
            content = html_mod.unescape(cm.group(2)) if cm else ""
        else:
            content = cm.group(2)
        if not content:
            # 有啲源嘅 feedgen 冇寫 content:encoded（得 description），用 description 判 substance
            dm = re.search(r"<description>(.*?)</description>", block, re.S)
            content = dm.group(1) if dm else ""
        stripped = content.strip()
        if stripped.startswith("<![CDATA["):
            content = stripped[len("<![CDATA["):]
            if content.endswith("]]>"):
                content = content[:-3]
            content = content.replace("]]]]><![CDATA[>", "]]>")
        before_footer = content.split("<hr")[0]
        text = re.sub(r"<[^>]+>", " ", before_footer).strip()
        substance = len(text) >= 20 or "<img" in before_footer
        if text == "請到原文閱讀全文。":
            substance = False
        if not substance and cm is None:
            # 冇 content:encoded 嗰陣先用 description 判 substance（belta/appchinese/tdm 嗰類）；
            # 有 content:encoded 得佔位符就唔好用 description 救援（會同 MD 判斷不一致）
            dm = re.search(r"<description>(.*?)</description>", block, re.S)
            if dm:
                d = dm.group(1).strip()
                if d.startswith("<![CDATA["):
                    d = d[len("<![CDATA["):]
                    if d.endswith("]]>"):
                        d = d[:-3]
                    d = d.replace("]]]]><![CDATA[>", "]]>")
                dtext = re.sub(r"<[^>]+>", " ", d.split("<hr")[0]).strip()
                if dtext != "請到原文閱讀全文。" and len(dtext) >= 20:
                    substance = True
        out.append(raw[pos:m.start()])
        pos = m.end()
        if not substance or (link and link in seen):
            dropped += 1
            continue
        if link:
            seen.add(link)
        out.append(block)
    out.append(raw[pos:])
    if dropped:
        print(f"  dropped {dropped} empty/duplicate XML items")
    return "".join(out)


def _clean_markdown(slug, path):
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    lines = text.splitlines()
    header = []
    i = 0
    while i < len(lines) and _title_text(lines[i]) is None:
        header.append(lines[i])
        i += 1
    articles = []
    cur = None
    for line in lines[i:]:
        if _title_text(line) is not None:
            if cur is not None:
                articles.append(cur)
            cur = {"head": [], "lines": [line]}
        elif cur is None:
            header.append(line)
        else:
            cur["lines"].append(line)
    if cur is not None:
        articles.append(cur)
    articles = _drop_bad_articles(articles)
    drop_srcs = _crossdup_drop(slug, articles) if slug in CROSSDUP_SLUGS else frozenset()
    drop_texts = _crossdup_texts(slug, articles) if slug in TEXT_CROSSDUP_SLUGS else frozenset()
    out = list(header)
    for art in articles:
        out.extend(_clean_article_lines(
            slug, [_fix_meta(l) for l in art["lines"]], drop_srcs, drop_texts
        ))
    new_text = "\n".join(out).rstrip() + "\n"
    changed = new_text != text
    if changed:
        atomic_write_text(path, new_text)
    return changed


def _clean_item_titles(raw, slug):
    def repl_title(tm):
        inner = tm.group(2)
        cdata = re.match(r"^\s*<!\[CDATA\[(.*)\]\]>\s*$", inner, re.S)
        if cdata:
            text = cdata.group(1).replace("]]]]><![CDATA[>", "]]>")
            return tm.group(1) + "<![CDATA[" + _clean_t(slug, text) + "]]>" + tm.group(3)
        text = html_mod.unescape(inner)
        return tm.group(1) + html_mod.escape(_clean_t(slug, text), quote=False) + tm.group(3)

    def repl_block(m):
        return re.sub(r"(<title>)(.*?)(</title>)", repl_title, m.group(0), count=1, flags=re.S)

    return ITEM_BLOCK_RE.sub(repl_block, raw)


def _visible_texts_of(html_text):
    """從 HTML 片段提取可見純文本／<em> 圖說（不含 <img 段落），供跨區塊 alt 去重用。"""
    texts = set()
    for _m in re.finditer(r"<p\b[^>]*>(.*?)</p\s*>", html_text, re.S | re.I):
        _inner = _m.group(1)
        if re.search(r"<img\b", _inner, re.I):
            continue
        _ttext = re.sub(r"</?em\b[^>]*>", "", _inner, flags=re.I)
        _ttext = re.sub(r"\s+", " ", _ttext).strip()
        if _ttext:
            texts.add(" ".join(html_mod.unescape(_ttext or "").split()).casefold())
    return texts


def _clean_rss(slug, path):
    with open(path, encoding="utf-8") as handle:
        raw = handle.read()
    items_html = []
    items_cdata = []

    def _grab(m):
        text = m.group(2)
        was_cdata = False
        while True:
            cdata = re.match(r"^\s*<!\[CDATA\[(.*)\]\]>\s*$", text, re.S)
            if not cdata:
                break
            text = cdata.group(1).replace("]]]]><![CDATA[>", "]]>")
            was_cdata = True
        if not was_cdata:
            text = html_mod.unescape(text)
        items_html.append(text)
        items_cdata.append(was_cdata)
        return m.group(1) + "\0CLEAN%d\0" % (len(items_html) - 1) + m.group(3)

    raw = _clean_item_titles(_drop_bad_items(raw), slug)
    raw = (CONTENT_RE if "<content:encoded>" in raw else ATOM_CONTENT_RE).sub(_grab, raw)
    # 舊 Photon 直連（i3.wp.com，已停用）還原做原圖 URL
    items_html = [strip_legacy_photon_in_html(h) for h in items_html]
    pseudo_items = [{"content_html": h} for h in items_html]
    drop_srcs = crossdup_srcs(slug, pseudo_items)
    drop_texts = crossdup_texts(slug, pseudo_items)

    # 跨區塊可見文本：收集 content + description + summary 裡的純文本／圖說，
    # 供跨區塊 alt 去重（inmediahk 等源：<content> 有 <p><em>圖說</em></p>，
    # <summary> 有 <img alt=同樣文字>，需跨區塊剔 alt）
    _all_visible = set()
    for _h in items_html:
        _all_visible |= _visible_texts_of(_h)
    # description / summary 區塊（未被 _grab 提取，仍在 raw 裡）亦需納入跨區塊可見文本
    for _m in re.finditer(r"(?:<description>|<summary>)(.*?)</(?:description|summary)>", raw, re.S | re.I):
        _inner = _m.group(1)
        _was_cdata = re.match(r"^\s*<!\[CDATA\[(.*)\]\]>\s*$", _inner, re.S)
        if _was_cdata:
            _inner = _was_cdata.group(1).replace("]]]]><![CDATA[>", "]]>")
        else:
            _inner = html_mod.unescape(_inner)
        _all_visible |= _visible_texts_of(_inner)

    def _put(m):
        idx = int(m.group(1))
        cleaned = plaintext_html(
            clean_article_html(
                slug, items_html[idx], drop_srcs=drop_srcs, drop_texts=drop_texts,
                extra_visible_texts=_all_visible,
            )
        )
        if items_cdata[idx]:
            # Atom CDATA 內容寫返 CDATA（唔好 escape 做 &lt;，同生成器 _atom_cdata 一致；
            # 2026-12-14 全量遷移實測揪出：escaped 輸出會令 raw XML 變爛＋&amp; 雙重編碼）
            return "<![CDATA[" + cleaned.replace("]]>", "]]]]><![CDATA[>") + "]]>"
        return html_mod.escape(cleaned, quote=False)

    raw = re.sub(r"\0CLEAN(\d+)\0", _put, raw)

    def _clean_desc(m):
        inner = m.group(2)
        cdata = re.match(r"^\s*<!\[CDATA\[(.*)\]\]>\s*$", inner, re.S)
        if not cdata:
            return m.group(0)
        text = cdata.group(1).replace("]]]]><![CDATA[>", "]]>")
        if re.search(r"<(p|img|br|div|html|body)\b", text, re.I):
            cleaned = html_mod.escape(
                clean_article_html(
                    slug, text, drop_srcs=drop_srcs, drop_texts=drop_texts,
                    extra_visible_texts=_all_visible,
                ),
                quote=False,
            )
        else:
            cleaned = html_mod.escape(unescape_text_deep(html_mod.unescape(text)), quote=False)
        return m.group(1) + cleaned + m.group(3)

    raw = re.sub(r"(<description>)(.*?)(</description>)", _clean_desc, raw, flags=re.S)
    # <summary> 亦需同樣清理（inmediahk 等源將圖片＋alt 放喺 summary 入面，避免 alt 與圖說重複顯示）
    raw = re.sub(r"(<summary>)(.*?)(</summary>)", _clean_desc, raw, flags=re.S)
    if "<content:encoded>" in raw:
        raw = unescape_feed_xml(raw)
    raw = atom_cdata_normalize(raw)
    raw = raw.replace("\ufffd", "")
    # 剝除 <link>／<link href=...> 入面的追蹤參數（BBC at_* 等），避免重複 entry／id
    raw = _strip_links_tracking_params(raw)
    ET.fromstring(raw)
    atomic_write_text(path, raw)
    return True


# 來源 feed／sitemap 連結常帶追蹤參數（BBC at_medium／at_campaign／at_*、utm_*、fbclid…），
# 會令同一文以不同參數值產出重複 entry／id，連結亦不乾淨。清理現有 feeds 時亦剔除，
# 與 _engine.py _strip_url_tracking_params 保持一致。
_LINK_TRACKING_PARAM_PREFIXES = ("at_", "utm_", "fbclid", "gclid", "igshid", "mc_cid", "mc_eid")


def _strip_link_tracking_params(url):
    if not url:
        return url
    # XML/HTML 入面嘅 &amp; / %26 / amp%3B（amp;）要先還原做純 &，
    # 否則 urlsplit／parse_qsl 會誤判成單個參數名（如 amp;at_campaign）
    url_decoded = html_mod.unescape(url)
    url_decoded = url_decoded.replace("%26", "&").replace("%3B", "&")
    try:
        parts = urlsplit(url_decoded)
    except ValueError:
        return url
    if not parts.query:
        return url
    all_qs = parse_qsl(parts.query, keep_blank_values=True)
    kept = [(k, v) for k, v in all_qs
            if k not in _LINK_TRACKING_PARAM_PREFIXES and not k.startswith(_LINK_TRACKING_PARAM_PREFIXES)]
    if len(kept) == len(all_qs):
        return url
    new_query = urlencode(kept)
    new_url = urlunsplit((parts.scheme, parts.netloc, parts.path, new_query, parts.fragment))
    # XML 入面要重新轉成 &amp;
    return html_mod.escape(new_url, quote=False)


def _strip_links_tracking_params(raw):
    # RSS <link>url</link>
    raw = re.sub(r"<link>([^<]+)</link>",
                 lambda m: "<link>" + _strip_link_tracking_params(m.group(1)) + "</link>", raw)
    # Atom <link href="url" .../>
    raw = re.sub(r'<link\s+href="([^"]+)"',
                 lambda m: '<link href="' + _strip_link_tracking_params(m.group(1)) + '"', raw)
    # Atom/RSS <id>url</id>（BBC id 入面亦帶 at_* 參數，可能包裝喺 CDATA 裡）
    raw = re.sub(r"<id>(?:<!\[CDATA\[)?([^\]]*?)(?:\]\]>)?</id>",
                 lambda m: "<id><![CDATA[" + _strip_link_tracking_params(m.group(1)) + "]]></id>", raw)
    return raw


def _base_slug_of(stem):
    # <slug>_50／<slug>_100（＋_hd）檔名推返來源 slug（_50 改名後舊推導失效，2026-12-16 belta 實證）
    s = stem[:-3] if stem.endswith("_hd") else stem
    for suf in ("_50", "_100"):
        if s.endswith(suf):
            s = s[: -len(suf)]
            break
    return s


def main():
    slugs = set(sys.argv[1:])
    md_files = sorted(glob.glob(os.path.join(FEEDS_DIR, "*.md")))
    if slugs:
        md_files = [p for p in md_files
                    if _base_slug_of(os.path.splitext(os.path.basename(p))[0]) in slugs]
    md_files = [p for p in md_files if os.path.basename(p) != "README.md"]
    for md_path in md_files:
        slug = os.path.splitext(os.path.basename(md_path))[0]
        base_slug = _base_slug_of(slug)
        xml_path = os.path.join(FEEDS_DIR, slug + ".xml")
        _orig_xml = _orig_md = None
        if os.path.exists(xml_path):
            with open(xml_path, encoding="utf-8") as handle:
                _orig_xml = handle.read()
            with open(md_path, encoding="utf-8") as handle:
                _orig_md = handle.read()
            _clean_rss(base_slug, xml_path)
            print("cleaned xml:", slug)
        _clean_markdown(base_slug, md_path)
        print("cleaned md:", slug)
        if _orig_xml is not None:
            # MD／XML 篇數閘門（cofacts 不對稱事故同類，2026-12-14 遷移實測揪出）：
            # 兩邊 drop 標準唔同令篇數分歧嗰陣，還原兩邊原檔唔寫入，費事出 parity 爛檔
            with open(xml_path, encoding="utf-8") as handle:
                _new_xml = handle.read()
            with open(md_path, encoding="utf-8") as handle:
                _new_md = handle.read()
            _n_xml = len(ITEM_BLOCK_RE.findall(_new_xml))
            _n_md = sum(1 for _ln in _new_md.splitlines() if _title_text(_ln) is not None)
            if _n_xml != _n_md:
                atomic_write_text(xml_path, _orig_xml)
                atomic_write_text(md_path, _orig_md)
                print(f"  ⚠️ {slug} MD/XML 篇數不對齊（XML {_n_xml} / MD {_n_md}），已還原原檔，跳過遷移")


if __name__ == "__main__":
    main()
