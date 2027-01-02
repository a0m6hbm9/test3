#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""清理已生成嘅 feeds/<slug>.md 同 feeds/<slug>.xml：剔除唔屬於文章嘅樣板／系統雜訊，
廣告／推廣／站方宣傳一律剔走（2026-12-22 用戶定版）。
規則同 code/feed_clean.py 一套，同抓取腳本日後嘅輸出保持一致。

用法：python code/clean_feeds.py [slug ...]     # 唔帶參數就清晒全部
"""
import glob
import html as html_mod
import os
import re
import sys
import xml.etree.ElementTree as ET
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from feed_clean import (  # noqa: E402
    AD_DIVIDER_RE,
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
    _TAIL_DATE_RE,
    _STRONG_TAIL_SLUGS,
    _TAIL_TRIM_SLUGS,
    _RELATED_SENT_END_RE,
    _TAIL_CONTENT_LINE_RE,
    _crossdup_threshold,
    _is_strong_related_headline,
    _is_tail_headline,
    _is_twreporter_card_img,
    is_related_marker,
    clean_article_html,
    cleaned_content_has_substance,
    classify,
    clean_text_line,
    clean_title,
    crossdup_srcs,
    crossdup_texts,
    img_identity,
    tail_duplicate_texts,
    tail_duplicate_texts_lines,
    md_url_encode,
    render_markdown_body,
    norm_title_key,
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
        if n >= threshold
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
        if n >= threshold
        and text != "本摘要由AI辅助生成，仅供参考"  # 8world AI 摘要標籤係刻意顯示，唔當樣板剔
    )


_MD_RELATED_HEADING_RE = re.compile(
    r"^(?:相關|相关|延伸|推薦|推荐)(?:閱讀|阅读|報道|报道|報導|报导|新聞|新闻|文章|內容|内容|連結|链接|推薦|推荐)\s*[:：]")
_MD_ABC_EN_TOPIC_RE = re.compile(r"^[A-Za-z][A-Za-z0-9 &,'’/-]{2,80}$")
_MD_NHANDAN_DATE_RE = re.compile(
    r"^(?:19|20)\d{2}年\d{1,2}月\d{1,2}日\s*星期[一二三四五六日天]\s*\d{1,2}:\d{2}$")


def _md_is_title_line(line):
    return _title_text(line) is not None


def _md_img_srcs(line):
    srcs = re.findall(r'<img\b[^>]*\bsrc="([^"]+)"', line, re.I)
    if not srcs:
        m = re.search(r"!\[[^\]]*\]\((.+?)\)", line)
        if m:
            srcs = [m.group(1)]
    return [html_mod.unescape(s.strip()) for s in srcs]


def _md_image_only_part(line):
    """拆 MD 一行圖片結構：回 (img_part, em_text_or_None, valid_bool)。

    允許 `<div ...><img ...></div>` 或 `<div ...><img ...></div><p ...><em>標題</em></p>`；
    任何額外文字都唔算純圖卡／內文圖行。
    """
    s = line.strip()
    em_text = None
    mm = re.search(r"<p\b[^>]*>\s*<em\b[^>]*>(.*?)</em>\s*</p>\s*$", s, re.S | re.I)
    if mm:
        em_text = " ".join(re.sub(r"<[^>]+>", "", html_mod.unescape(mm.group(1))).split())
        s = s[: mm.start()].strip()
    if not s:
        return None, em_text, False
    srcs = _md_img_srcs(s)
    if not srcs:
        return None, em_text, False
    bare = re.sub(r"<img\b[^>]*>", "", s, flags=re.I)
    bare = re.sub(r"</?(?:div|p)\b[^>]*>", "", bare, flags=re.I).strip()
    if bare:
        return None, em_text, False
    return srcs, em_text, True


def _md_is_em_only_line(line):
    m = re.fullmatch(r"\s*<p\b[^>]*>\s*<em\b[^>]*>(.*?)</em>\s*</p>\s*", line, re.S | re.I)
    if not m:
        return None
    return " ".join(re.sub(r"<[^>]+>", "", html_mod.unescape(m.group(1))).split())


def _md_substance_stats(lines):
    texts = []
    has_img = False
    for i, line in enumerate(lines):
        s = line.strip()
        if not s or s == "---":
            continue
        if i == 0 and _title_text(s) is not None:
            continue
        if s.startswith("![") or "<img" in s:
            has_img = True
        if META_LINE_RE.match(s) or re.match(r"^標籤\s*[:：]", s):
            continue
        if s.startswith("<"):
            t = " ".join(html_mod.unescape(re.sub(r"<[^>]+>", " ", s)).split())
            if t:
                texts.append(t)
        elif not s.startswith("!["):
            texts.append(clean_text_line(s))
    return has_img, len(" ".join(texts))


def _md_block_indices(lines):
    return [i for i, ln in enumerate(lines) if ln.strip()]


def _trim_md_twreporter_cards(lines):
    idxs = _md_block_indices(lines)
    if len(idxs) < 3:
        return lines
    infos = []
    for i in idxs:
        srcs, em, ok = _md_image_only_part(lines[i])
        if ok and any(_is_twreporter_card_img(src) for src in srcs):
            infos.append(("img", em))
        elif ok:
            infos.append(("otherimg", em))
        else:
            em_only = _md_is_em_only_line(lines[i])
            if em_only is not None:
                infos.append(("em", em_only))
            else:
                infos.append(("text", lines[i]))
    k = len(idxs) - 1
    # 尾端純卡圖（冇標題／有短標題但冇摘要，junk 文字已被移除）先跳過（同 XML 一致）
    while k >= 1:
        if infos[k][0] == "img" and (not infos[k][1] or len(infos[k][1]) <= 60):
            k -= 1
        else:
            break
    cards = []
    while k >= 1:
        if infos[k][0] != "text":
            break
        text = clean_text_line(lines[idxs[k]])
        if len(text) < 15:
            break
        j = k - 1
        if infos[j][0] == "em":
            if len(infos[j][1]) > 60:
                break
            j -= 1
            if j < 0:
                break
        if infos[j][0] != "img":
            break
        if infos[j][1] is not None and len(infos[j][1]) > 60:
            break
        cards.append(j)
        k = j - 1
    if len(cards) >= 2:
        head = lines[: idxs[cards[-1]]]
        while head and not head[-1].strip():
            head.pop()
        has_img, ntext = _md_substance_stats(head)
        if ntext >= 20 or has_img:
            return head
    return lines


def _trim_md_unescozh_cards(lines):
    idxs = _md_block_indices(lines)
    if len(idxs) < 2:
        return lines
    i = len(idxs) - 1
    allowed = 0
    earliest = None
    img_count = 0
    while i >= 0:
        line = lines[idxs[i]]
        em_only = _md_is_em_only_line(line)
        if em_only is not None:
            if len(em_only) <= 120:
                allowed += 1
                earliest = idxs[i]
                i -= 1
                continue
            break
        srcs, em, ok = _md_image_only_part(line)
        if ok and srcs:
            if all("small_fixed" in unquote(src) for src in srcs):
                allowed += 1
                earliest = idxs[i]
                img_count += 1
                i -= 1
                continue
            break
        break
    if allowed >= 2 and img_count >= 1:
        head = lines[:earliest]
        while head and not head[-1].strip():
            head.pop()
        has_img, ntext = _md_substance_stats(head)
        if ntext >= 20 or has_img:
            return head
    return lines


def _trim_md_rtinews_tail(lines):
    cut = None
    for i, line in enumerate(lines):
        if "<img" not in line and not line.strip().startswith("!["):
            continue
        dec = unquote(html_mod.unescape(line))
        if "/listimg/" in dec and "/small/" in dec:
            cut = i
            break
    if cut is not None:
        head = lines[:cut]
        while head and not head[-1].strip():
            head.pop()
        has_img, ntext = _md_substance_stats(head)
        if ntext >= 20 or has_img:
            lines = head
    # 文末短相關標題列（無句號）亦剪走
    end = len(lines)
    while end > 0:
        s = lines[end - 1].strip()
        if not s:
            end -= 1
            continue
        if s == "---":
            end -= 1
            continue
        if s.startswith("<") or s.startswith("![") or s.startswith(">"):
            break
        t = clean_text_line(s)
        if _is_tail_headline(t) and len(t) <= 60:
            end -= 1
            continue
        break
    if end < len(lines):
        head = lines[:end]
        while head and not head[-1].strip():
            head.pop()
        has_img, ntext = _md_substance_stats(head)
        if ntext >= 20 or has_img:
            lines = head
    return lines


def _md_has_substantive_after(lines, idx, slug, end):
    for j in range(idx + 1, end):
        s = lines[j].strip()
        if not s or s == "---":
            continue
        if s.startswith(("<", "![", "> ")) or _title_text(s) is not None:
            continue
        if META_LINE_RE.match(s) or re.match(r"^標籤\s*[:：]", s):
            continue
        t = clean_text_line(s)
        if not t or classify(slug, "text", t) == "junk":
            continue
        if len(t) >= 20 and _RELATED_SENT_END_RE.search(t):
            return True
    return False


def _collapse_md_blanks(lines):
    out = []
    prev_blank = False
    for line in lines:
        blank = not line.strip()
        if blank and prev_blank:
            continue
        out.append(line)
        prev_blank = blank
    while out and not out[-1].strip():
        out.pop()
    return out


def _trim_md_vietnam_cards(lines, all_titles=frozenset()):
    """越南畫報 MD 文末連續「圖＋em 標題」相關卡群（≥2 張，含短標題如「越南河粉」）整群剪走。"""
    title_keys = {norm_title_key(t) for t in all_titles if norm_title_key(t)}
    card_idxs = []
    k = len(lines) - 1
    while k >= 0:
        s = lines[k].strip()
        if not s:
            k -= 1
            continue
        srcs, em, ok = _md_image_only_part(s)
        if ok and srcs and em:
            card_idxs.append(k)
            k -= 1
            continue
        break
    if len(card_idxs) < 2:
        return lines
    # 至少一張標題似相關新聞標題或同其他文章標題吻合，避免誤剪普通圖說
    def _looks(i):
        _s, em, _ok = _md_image_only_part(lines[i])
        if not em:
            return False
        return _is_tail_headline(em) or norm_title_key(em) in title_keys
    if not any(_looks(i) for i in card_idxs):
        return lines
    head = lines[: min(card_idxs)]
    while head and not head[-1].strip():
        head.pop()
    has_img, ntext = _md_substance_stats(head)
    if ntext >= 20 or has_img:
        return head
    return lines


def _trim_md_slug_specific(lines, slug, own_title="", all_titles=frozenset()):
    """MD 逐源尾部修正：同 feed_clean XML 側對齊。"""
    if slug == "rcichinese":
        for i, line in enumerate(lines):
            if "adaptation en chinois par" in line.lower():
                lines = lines[:i]
                break
    if slug == "bacninhnews":
        for i, line in enumerate(lines):
            if "（完）" in line:
                lines = lines[: i + 1]
                break
    if slug == "vietnampictorial":
        lines = _trim_md_vietnam_cards(lines, all_titles)
        for i in range(len(lines) - 1, -1, -1):
            line = lines[i]
            if "（完）" in line or "(完)" in line:
                lines = lines[: i + 1]
                break
        else:
            keys = {norm_title_key(t) for t in all_titles if norm_title_key(t)}
            own_key = norm_title_key(own_title)
            if own_key:
                keys.discard(own_key)
            if keys:
                start = 1 if lines and _title_text(lines[0]) is not None else 0
                for i in range(start, len(lines)):
                    s_line = lines[i].strip()
                    if not s_line or s_line.startswith(("<", "![", "標籤", ">")):
                        continue
                    if norm_title_key(clean_text_line(s_line)) not in keys:
                        continue
                    substantive = 0
                    for l2 in lines[i + 1:]:
                        t2 = l2.strip()
                        if not t2 or t2 == "---" or t2.startswith(("<", "![", "標籤", ">")):
                            continue
                        t2c = clean_text_line(t2)
                        if len(t2c) >= 15 and _RELATED_SENT_END_RE.search(t2c):
                            substantive += 1
                            if substantive > 1:
                                break
                    if substantive <= 1:
                        lines = lines[:i]
                        while lines and not lines[-1].strip():
                            lines.pop()
                        break
    if slug == "twreporter":
        lines = _trim_md_twreporter_cards(lines)
    if slug == "unescozh":
        lines = _trim_md_unescozh_cards(lines)
    if slug == "rtinews":
        lines = _trim_md_rtinews_tail(lines)
    if slug == "rthken":
        lines = [re.sub(r"[ \t]*_{3,}[ \t]*$", "", ln) for ln in lines]
    if slug == "nhandan":
        # 文末相關卡：摘要句（有句號）← 相關標題 ← 日期行 ← 縮圖
        idxs = [i for i, ln in enumerate(lines) if ln.strip()]
        if len(idxs) >= 3:
            last, prev, prev2 = idxs[-1], idxs[-2], idxs[-3]
            _last_t = clean_text_line(lines[last])
            _ti_t = clean_text_line(lines[prev])
            _dt_t = clean_text_line(lines[prev2])
            if (len(_last_t) >= 20 and _last_t.rstrip().endswith(("。", "！", "？"))
                    and _is_tail_headline(_ti_t) and _MD_NHANDAN_DATE_RE.match(_dt_t)):
                cut = prev2
                if len(idxs) >= 4:
                    p3 = idxs[-4]
                    p3s = lines[p3].strip()
                    if p3s.startswith('<div align="center"><img') or p3s.startswith("!["):
                        cut = p3
                lines = lines[:cut]
    # 相關新聞／延伸閱讀類 marker（同 feed_clean _trim_related_tail 一致）：
    # 有實質正文之後就只剔 marker 行；冇正文而且位置 ≥15% 就由 marker 剪尾。
    marker_idxs = []
    for i, line in enumerate(lines):
        s = line.strip()
        if not s or s == "---":
            continue
        if s.startswith(("<", "![", "> ", "#")) or META_LINE_RE.match(s):
            continue
        if _title_text(s) is not None:
            continue
        t = clean_text_line(s)
        if t and is_related_marker(t, slug):
            marker_idxs.append(i)
    if marker_idxs:
        cut = len(lines)
        removals = set()
        for i in reversed(marker_idxs):
            if i >= cut:
                continue
            if _md_has_substantive_after(lines, i, slug, cut):
                removals.add(i)
            elif i >= len(lines) * 0.15:
                cut = i
        if cut < len(lines) or removals:
            kept = [ln for i, ln in enumerate(lines[:cut]) if i not in removals]
            lines = _collapse_md_blanks(kept)
    # 荷蘭／英文 topic tag 尾列（ABC 中文）
    if slug == "abcchinese":
        for i in range(len(lines) - 1, -1, -1):
            _s = lines[i].strip()
            if not _s:
                continue
            if "<" in _s or _s.startswith("!"):
                break
            if _MD_ABC_EN_TOPIC_RE.match(clean_text_line(_s)):
                lines = lines[:i]
                continue
            break
    return lines


def _trim_md_tail(lines, own_title, all_titles, slug=""):
    """MD 版文末非文章區塊清理：相關標題群／圖卡群／日期列（同 XML 版同一判斷）。"""
    lines = _trim_md_slug_specific(list(lines), slug, own_title, all_titles)
    title_keys = {norm_title_key(t) for t in all_titles if norm_title_key(t)}
    own_key = norm_title_key(own_title)
    if own_key:
        title_keys.add(own_key)
    start = 1 if lines and _title_text(lines[0]) is not None else 0
    cut = len(lines)
    matched = False
    matched_cut = None
    strong_cut = None
    strong_h = 0
    text_h = 0
    img_h = 0
    dates = 0
    for i in range(len(lines) - 1, start - 1, -1):
        s = lines[i].strip()
        if not s:
            continue
        if s == "---":
            cut = i
            continue
        if "<img" in s:
            alt = ""
            _am = re.search(r'alt="([^"]*)"', s, re.I)
            if _am:
                alt = " ".join(html_mod.unescape(_am.group(1)).split())
            _em = re.search(r"<em>(.*?)</em>", s, re.S)
            cap_em = " ".join(re.sub(r"<[^>]+>", " ", _em.group(1)).split()) if _em else ""
            cap = alt or cap_em
            key = norm_title_key(cap)
            if key and key in title_keys:
                matched = True
                matched_cut = i
                img_h += 1
                cut = i
                if slug in _TAIL_TRIM_SLUGS or slug in _STRONG_TAIL_SLUGS:
                    continue
                break
            if cap_em:
                # 一行「圖＋<em> 圖說」等同 XML 嘅「圖 block」＋「em caption block」兩塊：
                # em 圖說 ≤120 字一律算尾候選；已有標題群時先加 text_h／img_h
                if len(cap_em) > 120:
                    break
                if _is_tail_headline(cap_em) or text_h or img_h:
                    text_h += 1
                cut = i
                if text_h:
                    img_h += 1
                continue
            if cap and _is_tail_headline(cap):
                img_h += 1
                cut = i
                continue
            if not cap:
                cut = i
                if text_h:
                    img_h += 1
                continue
            cut = i
            continue
        text = clean_text_line(s)
        if not text:
            cut = i
            continue
        if _TAIL_CONTENT_LINE_RE.match(text):
            break
        key = norm_title_key(text)
        if slug in _STRONG_TAIL_SLUGS and _is_strong_related_headline(text):
            strong_h += 1
            strong_cut = i
            cut = i
            continue
        if key and key in title_keys:
            matched = True
            matched_cut = i
            cut = i
            if slug in _TAIL_TRIM_SLUGS or slug in _STRONG_TAIL_SLUGS:
                continue
            # 非剪尾群 slug（實證 hkcitycreation）：跨文章相關標題就係剪尾起點，
            # 唔好再向上掃前面正文圖片（有 <em> 圖說）而吞圖
            break
        if _TAIL_DATE_RE.match(text):
            dates += 1
            cut = i
            continue
        if _is_tail_headline(text):
            text_h += 1
            cut = i
            continue
        if (text_h or img_h or dates) and 8 <= len(text) <= 70 and "。" not in text:
            text_h += 1
            cut = i
            continue
        break
    if cut >= len(lines):
        return lines
    if slug in _STRONG_TAIL_SLUGS and strong_h >= 1:
        cut_at = strong_cut
    elif slug in _TAIL_TRIM_SLUGS and (
            text_h >= 3 or (text_h >= 2 and img_h >= 1)
            or (text_h >= 1 and img_h >= 1)
            or img_h >= 3 or (text_h >= 1 and dates >= 1)
            or (slug == "montsame" and text_h >= 1)):
        cut_at = cut
    elif matched and matched_cut is not None:
        cut_at = cut if (text_h or img_h or strong_h or dates) else matched_cut
    else:
        return lines
    head = lines[:cut_at]
    while head and not head[-1].strip():
        head.pop()
    body_text = " ".join(clean_text_line(x) for x in head[start:])
    if len(body_text) < 20 and not any("<img" in x for x in head[start:]):
        return lines
    return head


def _clean_article_lines(slug, lines, drop_srcs, drop_texts=frozenset(), all_titles=frozenset(),
                         drop_tail_texts=frozenset()):
    own_title = _title_text(lines[0]) if lines and _title_text(lines[0]) is not None else ""
    attr_idx = None
    for i, line in enumerate(lines):
        if ATTR_LINE_RE.match(line):
            attr_idx = i
            break
    body_end = attr_idx if attr_idx is not None else len(lines)
    body = lines[:body_end]
    tail = lines[body_end:]
    out = []
    _pending_tags = None
    _ad_tail = False
    _text_seen = 0
    seen_img_ids = set()
    seen_alts = set()        # 同一篇文章唔重複 alt 文字（2026-12-16 用戶要求）
    seen_caption_texts = set()
    for _line_idx, line in enumerate(body):
        if not line.strip():
            out.append(line)
            continue
        if AD_DIVIDER_RE.search(line):
            # 只有純廣告說明行（可帶 ⚠️／粗體／引用符號）先當文末廣告分界；
            # 癡埋正文嘅全頁噪聲行（Jina，matsunews 2026-12-24 實證）只剔該行，唔可以截走後面正文
            _st = line.strip().lstrip("*> ").strip()
            _is_pure = len(_st) <= 180 and bool(
                _st.startswith(("⚠️", "廣告說明"))
                or re.match(r"^\*+⚠️?\s*廣告說明", _st))
            if _is_pure:
                _ad_tail = True
            continue
        if _ad_tail:
            # 舊 feed 分隔線之後全部係廣告／推廣；只保留文末標籤 metadata
            _st = line.strip()
            if _st.startswith("標籤："):
                _pending_tags = _st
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
                if _alt == "圖片" or (_alt and classify(slug, "text", _alt) == "junk"):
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
                    # 若原行已帶 <p align="center"><em> 圖說且非重複 alt（冪等重跑首次），保留之
                    # （junk 圖說如檔名 P1082963 同 XML 側一樣剔走）
                    if not _dup_alt and '<p align="center"><em>' in _orig_line:
                        _cap_idx = _orig_line.index('<p align="center"><em>')
                        _cap_part = _orig_line[_cap_idx:]
                        _capm = re.search(r"<em>([^<]*)</em>", _cap_part)
                        _capt = " ".join(_capm.group(1).split()) if _capm else ""
                        if _capt and classify(slug, "text", _capt) == "junk":
                            line = '<div align="center"><img src="' + _enc + '"></div>'
                        elif _capt and _capt.casefold() in seen_caption_texts:
                            line = '<div align="center"><img src="' + _enc + '"></div>'
                        else:
                            line = ('<div align="center"><img src="' + _enc + '"></div>'
                                    + _cap_part)
                            if _capt:
                                seen_caption_texts.add(_capt.casefold())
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
            else:
                m = IMG_LINE_RE.match(line)
                if m:
                    _alt = "" if m.group(1) == "圖片" else " ".join(m.group(1).split())
                    if _alt and classify(slug, "text", _alt) == "junk":
                        _alt = ""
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
            if _kept_alt_key:
                seen_alts.add(_kept_alt_key)
            out.append(line)
        else:
            stripped = line.strip()
            if stripped == "---":
                # 文章內獨立分隔線（對應 XML <hr/>，例如 8world AI 摘要與正文之間）保留；
                # 文章與文章之間嘅分隔線喺 _clean_markdown 解析時已剝走、輸出時統一補返。
                out.append("---")
                continue
            if re.match(r"^標籤\s*[:：]", stripped):
                # 我們生成嘅 MD 標籤 metadata 必須保留（global junk 有 ^標籤 規則，要先行捕獲）
                _pending_tags = stripped
                continue
            if slug == "rthkch":
                stripped = re.sub(r"\s*編輯[:：]\s*\S{1,12}\s*$", "", stripped).rstrip()
                line = stripped
            if slug == "sbscantonese":
                _nh = re.sub(r"\s+(?:#[^\s#]+(?:\s+|$))+$", "", stripped).rstrip()
                if _nh != stripped:
                    line = _nh
                    stripped = _nh
            _tt = _title_text(stripped)
            if _tt is not None:
                out.append("### " + _clean_t(slug, _tt))
                continue
            if not stripped:
                continue
            if stripped.startswith(_CAPTION_PREFIX):
                _capm = re.search(r"<em>([^<]*)</em>", stripped)
                _capt = " ".join(_capm.group(1).split()) if _capm else ""
                _capkey = _capt.casefold()
                if _capt and classify(slug, "text", _capt) == "junk":
                    continue  # junk 圖說（檔名等）同 XML 側一致剔走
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
            if slug == "sbscantonese":
                fixed = re.sub(r"\s+(?:#[^\s#]+(?:\s+|$))+$", "", fixed).rstrip()
            if not fixed:
                continue
            text = fixed
            verdict = classify(slug, "text", text)
            if verdict == "junk" or (drop_texts and text in drop_texts):
                continue
            if (drop_tail_texts and " ".join(text.split()) in drop_tail_texts
                    and _line_idx >= len(body) * 0.9):
                continue
            # 正文開頭同標題逐字相同＝標題重複（Jina 全頁轉換源常見）
            _text_seen += 1
            if _text_seen <= 2 and own_title and norm_title_key(text) == norm_title_key(own_title):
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
    if _ad_tail:
        while result and result[-1].strip() in ("", "---"):
            result.pop()
    result = _trim_md_tail(result, own_title, all_titles, slug)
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
    # lines[0] 係標題（### 新制／## 舊制）；跳過 meta 行（*...*）、標籤 metadata、空行，原文出處尾註起唔計
    texts = []
    has_img = False
    for line in lines[1:]:
        s = line.strip()
        if not s or s == "---":
            continue
        if ATTR_LINE_RE.match(s):
            break
        if META_LINE_RE.match(s) or re.match(r"^標籤\s*[:：]", s):
            continue
        if s.startswith("![") or "<img" in s:
            has_img = True
            continue
        if "<" in s:
            s = re.sub(r"<[^>]+>", " ", s)
            s = " ".join(html_mod.unescape(s).split())
        if s:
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

    def _drop_trailing_sep(ls):
        while ls and not ls[-1].strip():
            ls.pop()
        if ls and ls[-1].strip() == "---":
            ls.pop()
            while ls and not ls[-1].strip():
                ls.pop()
        return ls

    articles = []
    cur = None
    for line in lines[i:]:
        if _title_text(line) is not None:
            if cur is not None:
                cur["lines"] = _drop_trailing_sep(cur["lines"])
                articles.append(cur)
            cur = {"head": [], "lines": [line]}
        elif cur is None:
            header.append(line)
        else:
            cur["lines"].append(line)
    if cur is not None:
        cur["lines"] = _drop_trailing_sep(cur["lines"])
        articles.append(cur)
    articles = _drop_bad_articles(articles)
    all_titles = [_title_text(a["lines"][0]) for a in articles if a["lines"]]
    drop_srcs = _crossdup_drop(slug, articles) if slug in CROSSDUP_SLUGS else frozenset()
    drop_texts = _crossdup_texts(slug, articles) if slug in TEXT_CROSSDUP_SLUGS else frozenset()
    drop_tail_texts = tail_duplicate_texts_lines(slug, [a["lines"] for a in articles])
    out = list(header)
    _cleaned_dropped = 0
    _kept_articles = []
    for art in articles:
        _cleaned_lines = _clean_article_lines(
            slug, [_fix_meta(l) for l in art["lines"]], drop_srcs, drop_texts,
            all_titles=all_titles, drop_tail_texts=drop_tail_texts,
        )
        # 清理後空殼（樣板／廣告剔走後冇內容）同步剔走，同 XML 側一致
        if not _article_has_substance(_cleaned_lines):
            _cleaned_dropped += 1
            continue
        _kept_articles.append(_cleaned_lines)
    for _idx, _cleaned_lines in enumerate(_kept_articles):
        if _idx:
            # 文章分隔線（同 build_markdown 一致：tags 之後兩個空行、---、即刻下一標題）
            out.extend(["", "---"])
        out.extend(_cleaned_lines)
    if _cleaned_dropped:
        print(f"  dropped {_cleaned_dropped} empty articles after clean")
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


def _block_raw_content(block):
    for pat in (r"<content:encoded>(.*?)</content:encoded>",
                r"<content\b[^>]*>(.*?)</content\s*>"):
        m = re.search(pat, block, re.S | re.I)
        if m:
            text = m.group(1).strip()
            cdata = re.match(r"^<!\[CDATA\[(.*)\]\]>$", text, re.S)
            if cdata:
                text = cdata.group(1).replace("]]]]><![CDATA[>", "]]>")
            else:
                text = html_mod.unescape(text)
            return text
    return ""


def _block_plain_title(block):
    m = re.search(r"<title>(.*?)</title>", block, re.S | re.I)
    if not m:
        return ""
    raw = m.group(1).strip()
    cdata = re.match(r"^<!\[CDATA\[(.*)\]\]>$", raw, re.S)
    if cdata:
        raw = cdata.group(1).replace("]]]]><![CDATA[>", "]]>")
    else:
        raw = html_mod.unescape(raw)
    return unescape_text_deep(raw).strip()


def _drop_bad_cleaned_items(raw, slug):
    """清理後再篩：剔走清理後已無實質內容（空殼）嘅 item／entry。"""
    seen = set()
    out = []
    pos = 0
    dropped = 0
    for m in ITEM_BLOCK_RE.finditer(raw):
        block = m.group(0)
        link_m = ITEM_LINK_RE.search(block) or ATOM_LINK_RE.search(block)
        link = html_mod.unescape(link_m.group(1).strip()) if link_m else ""
        content = _block_raw_content(block)
        title = _block_plain_title(block)
        ok = cleaned_content_has_substance(slug, content, title)
        if link and link in seen:
            ok = False
        if ok:
            if link:
                seen.add(link)
            out.append(raw[pos:m.start()])
            out.append(block)
            pos = m.end()
        else:
            dropped += 1
            out.append(raw[pos:m.start()])
            pos = m.end()
    out.append(raw[pos:])
    if dropped:
        print(f"  dropped {dropped} empty/duplicate XML items after clean")
    return "".join(out)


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
    item_titles = []
    for _im in ITEM_BLOCK_RE.finditer(raw):
        _tm = re.search(r"<title>(.*?)</title>", _im.group(0), re.S)
        _t = _tm.group(1) if _tm else ""
        _cd = re.match(r"^\s*<!\[CDATA\[(.*)\]\]>\s*$", _t, re.S)
        if _cd:
            _t = _cd.group(1).replace("]]]]><![CDATA[>", "]]>")
        else:
            _t = html_mod.unescape(_t)
        item_titles.append(unescape_text_deep(_t).strip())
    all_titles = frozenset(item_titles)
    raw = (CONTENT_RE if "<content:encoded>" in raw else ATOM_CONTENT_RE).sub(_grab, raw)
    # 舊 Photon 直連（i3.wp.com，已停用）還原做原圖 URL
    items_html = [strip_legacy_photon_in_html(h) for h in items_html]
    pseudo_items = [{"content_html": h} for h in items_html]
    drop_srcs = crossdup_srcs(slug, pseudo_items)
    drop_texts = crossdup_texts(slug, pseudo_items)
    drop_tail_texts = tail_duplicate_texts(slug, items_html)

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
                title=item_titles[idx] if idx < len(item_titles) else "",
                all_titles=all_titles, drop_tail_texts=drop_tail_texts,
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
            plain = unescape_text_deep(html_mod.unescape(inner))
            if " ".join(plain.split()) in drop_tail_texts:
                return ""
            return m.group(0)
        text = cdata.group(1).replace("]]]]><![CDATA[>", "]]>")
        if re.search(r"<(p|img|br|div|html|body)\b", text, re.I):
            cleaned = html_mod.escape(
                clean_article_html(
                    slug, text, drop_srcs=drop_srcs, drop_texts=drop_texts,
                    extra_visible_texts=_all_visible, all_titles=all_titles,
                    drop_tail_texts=drop_tail_texts,
                ),
                quote=False,
            )
        else:
            plain = unescape_text_deep(html_mod.unescape(text))
            if " ".join(plain.split()) in drop_tail_texts:
                return ""
            cleaned = html_mod.escape(plain, quote=False)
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
    raw = _drop_bad_cleaned_items(raw, slug)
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
    # Atom/RSS <id>url</id>（BBC id 入面亦帶 at_* 參數，可能包裝喺 CDATA 裡）；
    # 保持原本 plain／CDATA 寫法，無追蹤參數就原樣唔郁（避免無謂 diff）
    def _id_repl(m):
        inner = m.group(1)
        cd = re.match(r"^\s*<!\[CDATA\[(.*)\]\]>\s*$", inner, re.S)
        if cd:
            stripped = _strip_link_tracking_params(cd.group(1))
            if stripped == cd.group(1):
                return m.group(0)
            return "<id><![CDATA[" + stripped + "]]></id>"
        stripped = _strip_link_tracking_params(inner)
        if stripped == inner:
            return m.group(0)
        return "<id>" + stripped + "</id>"
    raw = re.sub(r"<id>(.*?)</id>", _id_repl, raw, flags=re.S)
    return raw


def _base_slug_of(stem):
    # <slug>_50／<slug>_100（＋_hd）檔名推返來源 slug（_50 改名後舊推導失效，2026-12-16 belta 實證）
    s = stem[:-3] if stem.endswith("_hd") else stem
    for suf in ("_50", "_100"):
        if s.endswith(suf):
            s = s[: -len(suf)]
            break
    return s


def _xml_local(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _xml_feed_entries(xml_path):
    """讀 cleaned XML/Atom feed，回傳 [(title, content_html), ...]。"""
    try:
        root = ET.parse(xml_path).getroot()
    except Exception:
        return []
    entries = []
    for el in root.iter():
        if _xml_local(el.tag) not in ("entry", "item"):
            continue
        title = ""
        content = ""
        for ch in el:
            ln = _xml_local(ch.tag)
            if ln == "title" and not title:
                title = (ch.text or "").strip()
            elif ln in ("content", "encoded") and not content:
                content = ch.text or ""
            elif ln == "description" and not content:
                content = ch.text or ""
        entries.append((title, content))
    return entries


def _md_parse_for_sync(text):
    lines = text.splitlines()
    header = []
    articles = []
    cur = None
    for line in lines:
        if _title_text(line) is not None:
            if cur is not None:
                articles.append(cur)
            cur = [line]
        elif cur is None:
            header.append(line)
        else:
            cur.append(line)
    if cur is not None:
        articles.append(cur)
    return header, articles


def _strip_art_tail(art_lines):
    ls = list(art_lines)
    while ls and not ls[-1].strip():
        ls.pop()
    if ls and ls[-1].strip() == "---":
        ls.pop()
        while ls and not ls[-1].strip():
            ls.pop()
    return ls


def _sync_md_bodies_from_xml(slug, md_path, xml_path):
    """以 cleaned XML 內文為準同步 MD 內文：raw heading/pre、div img＋p em 圖說、
    圖片次序同 XML 完全一致；保留 MD 標題、meta 行同標籤行。"""
    entries = _xml_feed_entries(xml_path)
    if not entries:
        return False
    with open(md_path, encoding="utf-8") as handle:
        text = handle.read()
    header, old_articles = _md_parse_for_sync(text)
    by_title = {}
    for art in old_articles:
        art = _strip_art_tail(art)
        if not art:
            continue
        t = _title_text(art[0])
        if t is None:
            continue
        by_title.setdefault(norm_title_key(t), []).append(art)
    new_articles = []
    for xml_title, content in entries:
        key = norm_title_key(xml_title)
        old = by_title.get(key, [])
        art = old.pop(0) if old else None
        if art is not None:
            title_line = art[0]
            meta_line = ""
            tag_line = ""
            for ln in art[1:]:
                st = ln.strip()
                if not meta_line and META_LINE_RE.match(st):
                    meta_line = ln
                if st.startswith("標籤：") or st.startswith("標籤:"):
                    tag_line = st
        else:
            title_line = "### " + plaintext_md_text(_clean_t(slug, xml_title))
            meta_line = ""
            tag_line = ""
        body_lines = render_markdown_body(content, xml_title, slug)
        art_lines = [title_line]
        if meta_line:
            art_lines += ["", meta_line]
        if body_lines:
            art_lines += [""] + body_lines
        if tag_line:
            art_lines += ["", tag_line]
        new_articles.append(art_lines)
    out = list(header)
    for idx, art_lines in enumerate(new_articles):
        if idx:
            out.extend(["", "---"])
        out.extend(art_lines)
    new_text = "\n".join(out).rstrip() + "\n"
    if new_text != text:
        atomic_write_text(md_path, new_text)
    return True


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
        if os.path.exists(xml_path):
            _sync_md_bodies_from_xml(base_slug, md_path, xml_path)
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
