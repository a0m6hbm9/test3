#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_index — 由 _gen.CONFIGS ＋ feeds/<slug>.xml 生成 feeds/README.md 來源索引

每個源一段：官方網站、授權條款、轉載條件、公帑資助聲明、最新文章時間（由 XML
pubDate 取最大值，feed 未生成則標「未知」）、XML／MD 訂閱連結。
同時生成 feeds/opml.xml：全部 Atom feeds 的 OPML 1.0 訂閱清單（_50.xml 為主訂閱連結）。
用法：python3 build_index.py
"""
import os
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from xml.sax.saxutils import quoteattr, escape

import _gen
from feed_clean import atomic_write_text
from rss_imageopt import favicon_url

FEEDS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "feeds")


def latest_pub(slug):
    path = os.path.join(FEEDS_DIR, slug + "_50.xml")
    if not os.path.exists(path):
        path = os.path.join(FEEDS_DIR, slug + ".xml")
    if not os.path.exists(path):
        return None
    try:
        root = ET.parse(path).getroot()
    except Exception:
        return None
    best = None
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1] not in ("pubDate", "published"):
            continue
        raw = (node.text or "").strip()
        try:
            dt = parsedate_to_datetime(raw)
        except Exception:
            # Atom 嘅 ISO8601 日期 RFC2822 parser 解唔到，要 fallback fromisoformat（2026-12-13 審計揪出：全 61 源變「未知」）
            try:
                dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except Exception:
                continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if best is None or dt > best:
            best = dt
    return best


def main():
    lines = [
        "# 公共媒體轉載 Feeds 索引 · Public-media repost feeds index",
        "",
        "每個來源的資訊（官方網站、授權條款、轉載條件、公帑資助聲明、最新文章時間）集中在此；",
        "各 feed 的 Markdown 檔（`<slug>.md`）只收文章內容，Atom 訂閱使用 `<slug>.xml`。",
        "",
        "Per-source details (official site, license, reuse terms, public-funding statement, latest article time) are collected here; each Markdown digest (`<slug>.md`) contains articles only — subscribe via `<slug>.xml`.",
        "",
    ]
    for cfg in _gen.CONFIGS:
        slug = cfg["slug"]
        _icon = favicon_url(cfg["source_url"])
        lines.append("## " + (('<img src="' + _icon + '" width="20" height="20"> ') if _icon else "") + cfg["source"])
        lines.append("")
        lines.append("- 官方網站 Official site：" + cfg["source_url"])
        lines.append("- 授權條款 License：" + cfg["license"])
        if cfg.get("license_note"):
            lines.append("- 轉載條件 Reuse terms：" + cfg["license_note"])
        if cfg.get("public_fund_note"):
            lines.append("- 公帑資助聲明 Public-funding statement：" + cfg["public_fund_note"])
        dt = latest_pub(slug)
        lines.append("- 最新文章時間 Latest article：" + (dt.strftime("%Y-%m-%d %H:%M UTC") if dt else "未知（尚未生成）unknown (not generated yet)"))
        if os.path.exists(os.path.join(FEEDS_DIR, slug + "_50.xml")):
            sub = "- 訂閱 Subscribe：[XML 50篇](" + slug + "_50.xml)｜[MD 50篇](" + slug + "_50.md)"
            if os.path.exists(os.path.join(FEEDS_DIR, slug + "_50_hd.xml")):
                sub += "｜[XML 50篇高清 HD](" + slug + "_50_hd.xml)｜[MD 50篇高清 HD](" + slug + "_50_hd.md)"
            if os.path.exists(os.path.join(FEEDS_DIR, slug + "_100.xml")):
                sub += "｜[XML 100篇](" + slug + "_100.xml)｜[MD 100篇](" + slug + "_100.md)"
            if os.path.exists(os.path.join(FEEDS_DIR, slug + "_100_hd.xml")):
                sub += "｜[XML 100篇高清 HD](" + slug + "_100_hd.xml)｜[MD 100篇高清 HD](" + slug + "_100_hd.md)"
            lines.append(sub)
        lines.append("")
    out = os.path.join(FEEDS_DIR, "README.md")
    atomic_write_text(out, "\n".join(lines).rstrip() + "\n")
    print("written:", out)

    # === 生成 OPML 1.0：全部 Atom feeds 訂閱清單（_50.xml 作主連結）===
    opml_lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<opml version="1.0">',
        '  <head>',
        '    <title>' + escape(_gen.CONFIGS[0]["source"] + " 等 " + str(len(_gen.CONFIGS)) + " 個來源 Atom Feed") + "</title>",
        '    <dateCreated>' + datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT") + "</dateCreated>",
        '    <dateModified>' + datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT") + "</dateModified>",
        '    <ownerName>rss_sources pipeline</ownerName>',
        '  </head>',
        '  <body>',
    ]
    for cfg in _gen.CONFIGS:
        slug = cfg["slug"]
        xml_path = os.path.join(FEEDS_DIR, slug + "_50.xml")
        if not os.path.exists(xml_path):
            continue
        feed_url = "/" + slug + "_50.xml"
        opml_lines.append(
            '    <outline text=' + quoteattr(cfg["source"]) +
            ' title=' + quoteattr(cfg["source"]) +
            ' type="rss" xmlUrl=' + quoteattr(feed_url) + ' />'
        )
    opml_lines.append('  </body>')
    opml_lines.append('</opml>')
    opml_out = os.path.join(FEEDS_DIR, "opml.xml")
    atomic_write_text(opml_out, "\n".join(opml_lines).rstrip() + "\n")
    print("written:", opml_out)


if __name__ == "__main__":
    main()
