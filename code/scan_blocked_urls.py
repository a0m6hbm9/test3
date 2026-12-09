#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 braveblock（adblock-rust binding）掃描 feeds 入面嘅廣告／追蹤圖片 URL。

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
加 --apply 先真係剔走被 block 嘅圖片（MD 刪圖片行；XML 刪 <img> 標籤同空 <p>），
文章原文連結一律唔郁。braveblock 冇 Python 3.12+ wheel，請用 Python 3.11 環境行：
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

warnings_mod.filterwarnings("ignore", message="The global interpreter lock.*")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from feed_clean import real_src  # noqa: E402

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
MD_IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
ATTR_LINK_RE = re.compile(r"^> 原文出處：\[[^\]]*\]\(([^)]+)\)")
IMG_TAG_RE = re.compile(r"<img\b[^>]*/?>", re.I)
EMPTY_P_RE = re.compile(r"<p\b[^>]*>\s*</p\s*>", re.I)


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


def is_blocked(engine, url, source_url):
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
            if engine.check_network_urls(url=cand, source_url=source_url or cand, request_type="image"):
                return True
        except Exception:
            continue
    return False


def scan_md(engine, slug, text):
    blocked = []
    source = ""
    for line in text.splitlines():
        m = ATTR_LINK_RE.match(line)
        if m:
            source = m.group(1)
            continue
        im = MD_IMG_RE.match(line.strip())
        if im and is_blocked(engine, im.group(2), source):
            blocked.append(im.group(2))
    return blocked


def apply_md(engine, slug, path):
    text = open(path, encoding="utf-8").read()
    out = []
    source = ""
    removed = 0
    for line in text.splitlines():
        m = ATTR_LINK_RE.match(line)
        if m:
            source = m.group(1)
        im = MD_IMG_RE.match(line.strip())
        if im and is_blocked(engine, im.group(2), source):
            removed += 1
            continue
        out.append(line)
    if removed:
        new = "\n".join(out).rstrip() + "\n"
        if new != text:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(new)
    return removed


def scan_xml(engine, slug, text):
    blocked = []
    for m in ITEM_BLOCK_RE.finditer(text):
        block = m.group(0)
        lm = re.search(r"<link>([^<]+)</link>", block)
        source = html_mod.unescape(lm.group(1)) if lm else ""
        for sm in re.finditer(r"src=[\"']([^\"']+)[\"']", block, re.I):
            src = html_mod.unescape(sm.group(1))
            if is_blocked(engine, src, source):
                blocked.append(src)
    return blocked


def apply_xml(engine, slug, path):
    text = open(path, encoding="utf-8").read()
    removed = [0]

    def repl_block(m):
        block = m.group(0)
        lm = re.search(r"<link>([^<]+)</link>", block)
        source = html_mod.unescape(lm.group(1)) if lm else ""

        def repl_img(im):
            sm = re.search(r"src=[\"']([^\"']+)[\"']", im.group(0), re.I)
            if sm and is_blocked(engine, html_mod.unescape(sm.group(1)), source):
                removed[0] += 1
                return ""
            return im.group(0)

        block = IMG_TAG_RE.sub(repl_img, block)
        block = EMPTY_P_RE.sub("", block)
        return block

    new = ITEM_BLOCK_RE.sub(repl_block, text)
    if removed[0]:
        ET.fromstring(new)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(new)
    return removed[0]


ITEM_BLOCK_RE = re.compile(r"<item>.*?</item>", re.S)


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
    total = 0
    for md_path in md_files:
        slug = os.path.splitext(os.path.basename(md_path))[0]
        xml_path = os.path.join(FEEDS_DIR, slug + ".xml")
        if apply:
            n_md = apply_md(engine, slug, md_path)
            n_xml = apply_xml(engine, slug, xml_path) if os.path.exists(xml_path) else 0
            if n_md or n_xml:
                print(f"{slug}: removed md={n_md} xml={n_xml}", flush=True)
            total += n_md + n_xml
        else:
            blocked = scan_md(engine, slug, open(md_path, encoding="utf-8").read())
            if os.path.exists(xml_path):
                blocked += scan_xml(engine, slug, open(xml_path, encoding="utf-8").read())
            if blocked:
                total += len(blocked)
                print(f"{slug}: blocked={len(blocked)} e.g. {blocked[0][:110]}", flush=True)
    print(f"TOTAL blocked/removed: {total}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
