#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_index — 由 _gen.CONFIGS ＋ feeds/<slug>.xml 生成 feeds/README.md 來源索引

每個源一段：官方網站、授權條款、轉載條件、公帑資助聲明、最新文章時間（由 XML
pubDate 取最大值，feed 未生成則標「未知」）、XML／MD 訂閱連結。
用法：python3 build_index.py
"""
import io
import os
import xml.etree.ElementTree as ET
from datetime import timezone
from email.utils import parsedate_to_datetime

import _gen

FEEDS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "feeds")


def latest_pub(slug):
    path = os.path.join(FEEDS_DIR, slug + ".xml")
    if not os.path.exists(path):
        return None
    try:
        root = ET.parse(path).getroot()
    except Exception:
        return None
    best = None
    for node in root.iter("pubDate"):
        try:
            dt = parsedate_to_datetime((node.text or "").strip())
        except Exception:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if best is None or dt > best:
            best = dt
    return best


def main():
    lines = [
        "# 公共媒體轉載 Feeds 索引",
        "",
        "每個源嘅來源資訊（官方網站、授權條款、轉載條件、公帑資助聲明、最新文章時間）集中喺呢度；",
        "各 feed 嘅 Markdown 檔（`<slug>.md`）淨係收文章內容。RSS 訂閱用 `<slug>.xml`。",
        "",
    ]
    for cfg in _gen.CONFIGS:
        slug = cfg["slug"]
        lines.append("## " + cfg["source"])
        lines.append("")
        lines.append("- 官方網站：" + cfg["source_url"])
        lines.append("- 授權條款：" + cfg["license"])
        if cfg.get("license_note"):
            lines.append("- 轉載條件：" + cfg["license_note"])
        if cfg.get("public_fund_note"):
            lines.append("- 公帑資助聲明：" + cfg["public_fund_note"])
        dt = latest_pub(slug)
        lines.append("- 最新文章時間：" + (dt.strftime("%Y-%m-%d %H:%M UTC") if dt else "未知（尚未生成）"))
        if os.path.exists(os.path.join(FEEDS_DIR, slug + ".xml")):
            lines.append("- 訂閱：[XML](" + slug + ".xml)｜[MD](" + slug + ".md)")
        lines.append("")
    out = os.path.join(FEEDS_DIR, "README.md")
    io.open(out, "w", encoding="utf-8").write("\n".join(lines).rstrip() + "\n")
    print("written:", out)


if __name__ == "__main__":
    main()
