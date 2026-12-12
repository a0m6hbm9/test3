#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 braveblock（adblock-rust binding）掃描 feeds 入面**全部 URL**（XML＋MD）。

規則來源（明確指定，停用 braveblock 內置預設清單 include_easylist/include_easyprivacy）：
- EasyPrivacy
- AdGuard/uBO – URL Tracking Protection（adguard-spyware-url，uAssets privacy-removeparam）
- AdGuard Tracking Protection filter（adtidy ID 3）
- AdGuard URL Tracking filter（adtidy ID 17）
- uBlock filters – Privacy（uAssets privacy.txt）
- AdGuard Mail Tracking Protection filter（adtidy ID 25）
- Legitimate URL Shortener（adtidy ID 251）
下載快取喺 /tmp/braveblock-scan-cache 或 $SCAN_RULES_CACHE。預設淨報告：
  python3 code/scan_blocked_urls.py [slug ...]
加 --apply 先真係過濾，範圍同例外（用戶政策，2026-12-10）：
- **圖片 URL 豁免**：只盤點報告，永遠唔剔——來源網站嘅真廣告要顯示（多謝來源媒體）；
- 非圖片 URL（正文超連結、裸網址、iframe/embed/source 等 src）被 block 就過濾：
  XML 解包 <a> 保留內文、MD 連結變純文字、裸網址變主機名；
- 文章原文連結（XML <link>、MD「原文出處」行）永遠唔郁，attribution 連結唔入過濾。
braveblock 冇 Python 3.12+ wheel，請用 Python 3.11 環境行：
  uv python install 3.11 && uv venv --python 3.11 .venv311 && uv pip install braveblock
"""
import glob
import html as html_mod
import os
import re
import sys
import urllib.request
import warnings as warnings_mod
import xml.etree.ElementTree as ET
from urllib.parse import urlparse

warnings_mod.filterwarnings("ignore", message="The global interpreter lock.*")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from feed_clean import atomic_write_text, real_src  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEEDS_DIR = os.path.join(ROOT, "feeds")
CACHE_DIR = os.environ.get("SCAN_RULES_CACHE", "/tmp/braveblock-scan-cache")
RULE_URLS = [
    ("easyprivacy.txt", "https://easylist.to/easylist/easyprivacy.txt"),
    ("adguard-spyware-url.txt", "https://ublockorigin.github.io/uAssets/filters/privacy-removeparam.txt"),
    ("adguard-tracking-protection.txt", "https://filters.adtidy.org/extension/ublock/filters/3.txt"),
    ("adguard-url-tracking.txt", "https://filters.adtidy.org/extension/ublock/filters/17.txt"),
    ("ublock-privacy.txt", "https://raw.githubusercontent.com/uBlockOrigin/uAssets/master/filters/privacy.txt"),
    ("adguard-mail-tracking.txt", "https://filters.adtidy.org/extension/ublock/filters/25.txt"),
    ("legitimate-url-shortener.txt", "https://filters.adtidy.org/extension/ublock/filters/251.txt"),
]
MD_IMG_RE = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)")
MD_LINK_RE = re.compile(r"(?<!!)\[([^\]]*)\]\(([^)]+)\)")
ATTR_LINK_RE = re.compile(r"^> 原文出處：\[[^\]]*\]\(([^)]+)\)")
BARE_URL_RE = re.compile(r"https?://[^\s()<>\"']+")
IMG_TAG_RE = re.compile(r"<img\b[^>]*/?>", re.I)
EMPTY_P_RE = re.compile(r"<p\b[^>]*>\s*</p\s*>", re.I)
ITEM_BLOCK_RE = re.compile(r"<(item|entry)\b[^>]*>.*?</\1>", re.S)
A_TAG_RE = re.compile(r"(<a\b[^>]*>)(.*?)(</a\s*>)", re.I | re.S)
AREA_TAG_RE = re.compile(r"<area\b[^>]*>", re.I)
IFRAME_RE = re.compile(r"<iframe\b[^>]*>.*?</iframe\s*>", re.I | re.S)
EMBED_TAG_RE = re.compile(r"<(embed|source|track|video|audio)\b[^>]*>", re.I)
HREF_RE = re.compile(r"\bhref=[\"']([^\"']+)[\"']", re.I)
SRC_RE = re.compile(r"\bsrc=[\"']([^\"']+)[\"']", re.I)


def load_rules(extra_files=()):
    os.makedirs(CACHE_DIR, exist_ok=True)
    rules = []
    for name, url in RULE_URLS:
        path = os.path.join(CACHE_DIR, name)
        if not os.path.exists(path):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                data = urllib.request.urlopen(req, timeout=60).read()
                with open(path, "wb") as fh:
                    fh.write(data)
            except Exception as exc:
                print(f"warning: 下載 {name} 失敗（{exc}），跳過", flush=True)
                continue
        with open(path, encoding="utf-8", errors="replace") as fh:
            rules.extend(fh.read().splitlines())
    for path in extra_files:
        with open(path, encoding="utf-8", errors="replace") as fh:
            rules.extend(fh.read().splitlines())
    return rules


def is_blocked(engine, url, source_url, request_type="image"):
    if not url or url.startswith("data:"):
        return False
    candidates = {url}
    try:
        origin = real_src(url)
        if origin:
            candidates.add(origin)
    except Exception:
        pass
    for cand in candidates:
        try:
            if engine.check_network_urls(url=cand, source_url=source_url or cand, request_type=request_type):
                return True
        except Exception:
            continue
    return False


def _bare_clean(url):
    return url.rstrip(".,;:!?")


def _bare_urls_in(text):
    """產生 (start, end, url)；標點尾巴剔走。"""
    for m in BARE_URL_RE.finditer(text):
        url = _bare_clean(m.group(0))
        if url:
            yield m.start(), m.start() + len(url), url


def scan_md(engine, slug, text):
    """回傳 {'images': [...], 'links': [...]}：圖片只盤點，非圖片連結另列。原文連結唔計。"""
    images, links = [], []
    source = ""
    for line in text.splitlines():
        am = ATTR_LINK_RE.match(line)
        if am:
            source = am.group(1)
            continue
        stripped = line.strip()
        im = MD_IMG_RE.match(stripped)
        if im:
            if is_blocked(engine, im.group(2), source, "image"):
                images.append(im.group(2))
            continue
        link_spans = []
        for lm in MD_LINK_RE.finditer(line):
            url = lm.group(2).strip()
            link_spans.append(lm.span(2))
            if url and url != source and is_blocked(engine, url, source, "hyperlink"):
                links.append(url)
        for s, e, url in _bare_urls_in(line):
            if any(a <= s < b for a, b in link_spans):
                continue
            if url != source and is_blocked(engine, url, source, "hyperlink"):
                links.append(url)
    return {"images": images, "links": links}


def _apply_md_line(engine, line, source, counter):
    def repl_link(lm):
        url = lm.group(2).strip()
        if url and url != source and is_blocked(engine, url, source, "hyperlink"):
            counter[0] += 1
            return lm.group(1)
        return lm.group(0)

    line = MD_LINK_RE.sub(repl_link, line)

    def repl_bare(m):
        url = _bare_clean(m.group(0))
        if url and url != source and is_blocked(engine, url, source, "hyperlink"):
            counter[0] += 1
            return urlparse(url).netloc or url
        return m.group(0)

    return BARE_URL_RE.sub(repl_bare, line)


def apply_md(engine, slug, path):
    """過濾被 block 嘅非圖片連結；圖片行原封不動（豁免）；原文出處行唔郁。"""
    text = open(path, encoding="utf-8").read()
    out = []
    source = ""
    counter = [0]
    for line in text.splitlines():
        am = ATTR_LINK_RE.match(line)
        if am:
            source = am.group(1)
            out.append(line)
            continue
        if MD_IMG_RE.match(line.strip()):
            out.append(line)
            continue
        out.append(_apply_md_line(engine, line, source, counter))
    if counter[0]:
        new = "\n".join(out).rstrip() + "\n"
        if new != text:
            atomic_write_text(path, new)
    return counter[0]


def _item_source(block):
    lm = re.search(r"<link>([^<]+)</link>", block) or re.search(r"<link\s+href=\"([^\"]+)\"", block)
    return html_mod.unescape(lm.group(1)) if lm else ""


def scan_xml(engine, slug, text):
    """回傳 {'images': [...], 'links': [...]}（XML）：圖片 <img src> 盤點，非圖片 href/src 連結另列。"""
    images, links = [], []
    for m in ITEM_BLOCK_RE.finditer(text):
        block = m.group(0)
        source = _item_source(block)
        for im in IMG_TAG_RE.finditer(block):
            sm = SRC_RE.search(im.group(0))
            if sm:
                src = html_mod.unescape(sm.group(1))
                if is_blocked(engine, src, source, "image"):
                    images.append(src)
        for tm in re.finditer(r"<(a|area)\b[^>]*>", block, re.I):
            hm = HREF_RE.search(tm.group(0))
            if hm:
                url = html_mod.unescape(hm.group(1))
                if url and url != source and is_blocked(engine, url, source, "hyperlink"):
                    links.append(url)
        for tm in re.finditer(r"<(iframe|embed|video|audio|source|track)\b[^>]*>", block, re.I):
            sm = SRC_RE.search(tm.group(0))
            if sm:
                url = html_mod.unescape(sm.group(1))
                if url and url != source and is_blocked(engine, url, source, "subresource"):
                    links.append(url)
        for part in re.split(r"(?<=>)", block):
            if part.startswith("<"):
                continue
            for _s, _e, url in _bare_urls_in(part):
                url = html_mod.unescape(url)
                if url != source and is_blocked(engine, url, source, "hyperlink"):
                    links.append(url)
    return {"images": images, "links": links}


def apply_xml(engine, slug, path):
    """過濾被 block 嘅非圖片連結（解包 <a>、刪 iframe/embed 等）；圖片唔郁；原文連結唔郁。"""
    text = open(path, encoding="utf-8").read()
    filtered = [0]

    def repl_block(m):
        block = m.group(0)
        source = _item_source(block)

        def repl_a(am):
            hm = HREF_RE.search(am.group(1))
            if hm:
                url = html_mod.unescape(hm.group(1))
                if url and url != source and is_blocked(engine, url, source, "hyperlink"):
                    filtered[0] += 1
                    return am.group(2)
            return am.group(0)

        block = A_TAG_RE.sub(repl_a, block)

        def repl_area(am):
            hm = HREF_RE.search(am.group(0))
            if hm:
                url = html_mod.unescape(hm.group(1))
                if url and url != source and is_blocked(engine, url, source, "hyperlink"):
                    filtered[0] += 1
                    return ""
            return am.group(0)

        block = AREA_TAG_RE.sub(repl_area, block)

        def repl_iframe(am):
            sm = SRC_RE.search(am.group(0))
            if sm:
                url = html_mod.unescape(sm.group(1))
                if url and url != source and is_blocked(engine, url, source, "subresource"):
                    filtered[0] += 1
                    return ""
            return am.group(0)

        block = IFRAME_RE.sub(repl_iframe, block)

        def repl_embed(am):
            sm = SRC_RE.search(am.group(0))
            if sm:
                url = html_mod.unescape(sm.group(1))
                if url and url != source and is_blocked(engine, url, source, "subresource"):
                    filtered[0] += 1
                    return ""
            return am.group(0)

        block = EMBED_TAG_RE.sub(repl_embed, block)

        def repl_bare(m):
            url = _bare_clean(m.group(0))
            u = html_mod.unescape(url)
            if u and u != source and is_blocked(engine, u, source, "hyperlink"):
                filtered[0] += 1
                return urlparse(u).netloc or url
            return m.group(0)

        parts = re.split(r"(<[^>]+>)", block)
        for i, part in enumerate(parts):
            if part and not part.startswith("<"):
                parts[i] = BARE_URL_RE.sub(repl_bare, part)
        block = "".join(parts)
        block = EMPTY_P_RE.sub("", block)
        return block

    new = ITEM_BLOCK_RE.sub(repl_block, text)
    if filtered[0]:
        ET.fromstring(new)
        atomic_write_text(path, new)
    return filtered[0]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    apply = "--apply" in sys.argv
    extra_rules = [a for a in sys.argv[1:] if a.startswith("--rules=")]
    extra = [a.split("=", 1)[1] for a in extra_rules]
    try:
        import braveblock
    except ImportError:
        print("error: 找不到 braveblock，請用 Python 3.11 環境：uv venv --python 3.11 && uv pip install braveblock", flush=True)
        return 2
    rules = load_rules(extra)
    print(f"rules: {len(rules)} lines, apply={apply}", flush=True)
    try:
        # 停用 braveblock 內置預設清單（include_easylist/include_easyprivacy 預設 True），
        # 只用上面明確指定嘅 7 條 list（EasyPrivacy 用我哋下載嗰份，唔用內置版）
        engine = braveblock.Adblocker(rules=rules, include_easylist=False, include_easyprivacy=False)
    except TypeError:
        print("warning: braveblock 版本唔支援停用預設清單參數，fallback 淨用 rules", flush=True)
        engine = braveblock.Adblocker(rules=rules)
    slugs = set(args)
    md_files = sorted(glob.glob(os.path.join(FEEDS_DIR, "*.md")))
    if slugs:
        md_files = [p for p in md_files if os.path.splitext(os.path.basename(p))[0] in slugs]
    md_files = [p for p in md_files if os.path.basename(p) != "README.md"]
    total_images = 0
    total_links = 0
    for md_path in md_files:
        slug = os.path.splitext(os.path.basename(md_path))[0]
        xml_path = os.path.join(FEEDS_DIR, slug + ".xml")
        if apply:
            n_md = apply_md(engine, slug, md_path)
            n_xml = apply_xml(engine, slug, xml_path) if os.path.exists(xml_path) else 0
            if n_md or n_xml:
                print(f"{slug}: filtered links md={n_md} xml={n_xml} (images exempt)", flush=True)
            total_links += n_md + n_xml
        else:
            found = scan_md(engine, slug, open(md_path, encoding="utf-8").read())
            if os.path.exists(xml_path):
                fx = scan_xml(engine, slug, open(xml_path, encoding="utf-8").read())
                found["images"] += fx["images"]
                found["links"] += fx["links"]
            if found["images"] or found["links"]:
                total_images += len(found["images"])
                total_links += len(found["links"])
                example_urls = found["links"] or found["images"]
                print(f"{slug}: images_blocked(report-only)={len(found['images'])} links_blocked={len(found['links'])} e.g. {example_urls[0][:110]}", flush=True)
    print(f"TOTAL images_blocked(report-only): {total_images} | links_blocked/filtered: {total_links}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
