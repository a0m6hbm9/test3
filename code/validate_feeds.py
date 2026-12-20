#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""驗證 feeds/ 全部 XML（生產閘門）：結構合法、每篇有可解析 pubDate、省流／高清配對齊全。

用法：
  python3 code/validate_feeds.py                 # 淨驗證，有問題 exit 1
  python3 code/validate_feeds.py --revert-bad    # 有問題嘅源 revert 返 origin/main 版，再複驗

淨用 stdlib，冇網絡。CI 喺 commit 前行 --revert-bad，壞 feed 唔會入主線；
revert 唔到（origin 版本身都壞）就照出警告，交人手跟。
"""
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEEDS_DIR = os.path.join(ROOT, "feeds")


def _base_slug(name):
    return name[:-3] if name.endswith("_hd") else name


def validate(feeds_dir):
    """回傳 (bad_bases, stats)。bad_bases 係出問題嘅源 slug（剝咗 _hd）set。"""
    bad = set()
    stats = {"xml": 0, "items": 0, "pubdates": 0}
    names = sorted(f for f in os.listdir(feeds_dir) if f.endswith(".xml") and f != "opml.xml")
    present = {f[:-4] for f in names}
    for fname in names:
        stem = fname[:-4]
        base = _base_slug(stem)
        path = os.path.join(feeds_dir, fname)
        stats["xml"] += 1
        # 省流 ↔ 高清配對：兩邊 xml/md 四個檔要齊
        for needed in (base, base + "_hd"):
            if needed not in present or not os.path.exists(os.path.join(feeds_dir, needed + ".md")):
                bad.add(base)
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            root = ET.fromstring(text)
        except Exception as exc:
            print(f"FAIL {stem}: XML 解析失敗（{type(exc).__name__}: {exc}）")
            bad.add(base)
            continue
        if "\ufffd" in text:
            print(f"FAIL {stem}: 有 U+FFFD 亂碼字元")
            bad.add(base)
        # Atom（現行）同 RSS（過渡期舊檔）雙格式
        entries = []
        is_atom = root.tag.rsplit("}", 1)[-1] == "feed"
        if is_atom:
            if not root.findtext("{http://www.w3.org/2005/Atom}icon"):
                print(f"FAIL {stem}: Atom feed 缺 <icon> favicon")
                bad.add(base)
            for entry in root:
                if entry.tag.rsplit("}", 1)[-1] != "entry":
                    continue
                entry_link = ""
                for child in entry:
                    if child.tag.rsplit("}", 1)[-1] == "link" and child.get("rel") in (None, "alternate"):
                        entry_link = child.get("href") or ""
                        break
                entries.append((
                    (entry.findtext("{http://www.w3.org/2005/Atom}title") or "").strip(),
                    entry_link.strip(),
                    (entry.findtext("{http://www.w3.org/2005/Atom}published") or "").strip(),
                    (entry.findtext("{http://www.w3.org/2005/Atom}updated") or "").strip(),
                    (entry.findtext("{http://www.w3.org/2005/Atom}id") or "").strip(),
                ))
        else:
            for item in root.iter("item"):
                entries.append((
                    (item.findtext("title") or "").strip(),
                    (item.findtext("link") or "").strip(),
                    (item.findtext("pubDate") or "").strip(),
                    "",
                    "",
                ))
        # 重複連結／id：去重壞咗嗰陣 Atom 訂閱者會見到雙份文章，CI 閘門要即刻攔截
        for _label, _vals in (("連結", [e[1] for e in entries if e[1]]),
                              ("id", [e[4] for e in entries if e[4]])):
            _dups = [v for v, c in Counter(_vals).items() if c > 1]
            if _dups:
                print(f"FAIL {stem}: 有重複{_label} {_dups[:2]}")
                bad.add(base)
        # MD 對等：Markdown 文章標題（###）數目要同 Atom 篇數一致（cofacts 曾經出現 XML/MD 不對稱）
        if is_atom:
            md_path = os.path.join(feeds_dir, stem + ".md")
            if os.path.exists(md_path):
                with open(md_path, encoding="utf-8", errors="replace") as fh:
                    _md_heads = len(re.findall(r"^### ", fh.read(), re.M))
                if _md_heads != len(entries):
                    print(f"FAIL {stem}: MD 標題數 {_md_heads} ≠ Atom 篇數 {len(entries)}")
                    bad.add(base)
        n_items = 0
        for title, link, pub, upd, entry_id in entries:
            n_items += 1
            stats["items"] += 1
            if not title or not link:
                print(f"FAIL {stem}: 有文章缺標題或連結")
                bad.add(base)
            if is_atom and not entry_id:
                print(f"FAIL {stem}: 有文章缺 Atom <id>（{link or title[:30]}）")
                bad.add(base)
            if not pub:
                print(f"FAIL {stem}: 有文章缺 pubDate（{link or title[:30]}）")
                bad.add(base)
            else:
                try:
                    try:
                        dt = parsedate_to_datetime(pub)
                    except Exception:
                        dt = datetime.fromisoformat(pub.replace("Z", "+00:00"))
                except Exception:
                    print(f"FAIL {stem}: pubDate 無法解析：{pub!r}")
                    bad.add(base)
                    continue
                stats["pubdates"] += 1
                # 日期合理性：<2000 年多數係正文歷史日期誤抽（NHK 1996 年事件實例），未來日期同理
                dt_utc = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
                if dt_utc.year < 2000:
                    print(f"FAIL {stem}: pubDate 年份不合理（可能誤抽內文歷史日期）：{pub!r}（{link or title[:30]}）")
                    bad.add(base)
                elif dt_utc > datetime.now(timezone.utc) + timedelta(days=2):
                    print(f"FAIL {stem}: pubDate 係未來日期：{pub!r}（{link or title[:30]}）")
                    bad.add(base)
                if upd:
                    try:
                        try:
                            dt_upd = parsedate_to_datetime(upd)
                        except Exception:
                            dt_upd = datetime.fromisoformat(upd.replace("Z", "+00:00"))
                        upd_utc = dt_upd.replace(tzinfo=timezone.utc) if dt_upd.tzinfo is None else dt_upd.astimezone(timezone.utc)
                        if upd_utc < dt_utc:
                            print(f"FAIL {stem}: updated 早過 published（upd={upd!r} pub={pub!r}）（{link or title[:30]}）")
                            bad.add(base)
                    except Exception:
                        print(f"FAIL {stem}: updated 無法解析：{upd!r}")
                        bad.add(base)
        if n_items == 0:
            print(f"FAIL {stem}: 冇任何 item")
            bad.add(base)
        _cap = 100 if "_100" in stem else 50
        if n_items > _cap:
            # 雙版本上限：主版（省流／高清）50 篇、_100 版 100 篇（用戶 2026-12-13 定版）
            print(f"FAIL {stem}: 超過 {_cap} 篇上限（{n_items} 篇）")
            bad.add(base)
    return bad, stats


def revert_bad(feeds_dir, bad_bases):
    root = os.path.dirname(os.path.abspath(feeds_dir)) if os.path.basename(os.path.abspath(feeds_dir)) == "feeds" else os.getcwd()
    for base in sorted(bad_bases):
        rels = [os.path.join("feeds", base + ext) for ext in (".xml", ".md", "_hd.xml", "_hd.md")]
        proc = subprocess.run(
            ["git", "-C", root, "checkout", "origin/main", "--"] + rels,
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            # origin/main 冇呢個源（新源第一次出壞檔）：刪走本地壞檔
            for rel in rels:
                try:
                    os.remove(os.path.join(root, rel))
                except OSError:
                    pass
            print(f"↩️ {base}: origin/main 無此源，已刪本地壞檔")
        else:
            print(f"↩️ {base}: 已 revert 返 origin/main 版")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    feeds_dir = FEEDS_DIR
    revert = "--revert-bad" in argv
    for i, arg in enumerate(argv):
        if arg == "--feeds-dir" and i + 1 < len(argv):
            feeds_dir = argv[i + 1]
    bad, stats = validate(feeds_dir)
    print(f"xml files: {stats['xml']} | items: {stats['items']} | pubDates: {stats['pubdates']}")
    if bad and revert:
        revert_bad(feeds_dir, bad)
        bad, stats = validate(feeds_dir)
        print(f"revert 後複驗：xml files: {stats['xml']} | items: {stats['items']} | pubDates: {stats['pubdates']}")
    if bad:
        print(f"FAIL slugs: {sorted(bad)}")
        return 1
    print("validate_feeds: ALL OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
