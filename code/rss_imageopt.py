#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rss_imageopt ─ 圖片 wsrv 化 + 品質優化共用模組

函數直接重用自 rthk.py（RTHK 新聞 RSS 轉載器）入面已實測驗證嘅邏輯：
  - wsrv_base_url()      ：將原始圖片 URL 包成 wsrv.nl CDN base URL（無 q 參數）
  - modify_image_url()   ：喺 wsrv URL query 入面設定 q 值（照抄 rthk.py）
  - candidate_wsrv_bases()：三級候選鏈 — wsrv 直連 →
                             wsrv + external-content.duckduckgo.com/iu/?u= 組合 →
                             wsrv + i3.wp.com 組合（wp.com 只收無參數圖片，query 自動剝走）
  - optimize_image_quality()：q=75 起步、每輪 -5 直至 q=1，
                             用 HEAD Content-Length / x-upstream-response-length
                             確保最終圖片 ≤ MAX_IMAGE_BYTES（100 KB），
                             回傳實際採用（帶真實 q 值）嘅 URL，
                             並記錄 original_size / final_size / final_q / 失敗原因；
                             當前候選 failed / timed out / refused / denied 時自動改試下一個候選
"""
import asyncio
import re
import urllib.parse
from datetime import datetime

MAX_IMAGE_BYTES = 100 * 1024  # 目標：所有圖片細過 100 KB（同 rthk.py 一致）

WSRV_HOST = "wsrv.nl"


def _log(icon, message):
    print(f"{icon} {datetime.now().strftime('%m-%d %H:%M:%S')} │ {message}", flush=True)


def short_url(url, length=60):
    return url[-length:] if len(url) > length else url


def is_wsrv_url(url):
    return WSRV_HOST in url


_TRANSFORM_QUERY_KEYS = {
    "width", "w", "height", "h", "fit", "crop", "cropmode", "resize", "resizemode",
    "thumbnail", "thumb", "quality", "q", "format", "fm", "output", "dpr", "sharpen",
    "sharpening", "blur", "gravity", "auto", "x-oss-process", "imageview", "imageview2",
}
_TRANSFORM_SEG_RE = re.compile(r"^(?:s--[^/]+--)$")
_TRANSFORM_TOKEN_RE = re.compile(r"^[a-z]{1,3}_[\w.+-]+$", re.IGNORECASE)
_TRANSFORM_PREFIXES = {"c", "g", "h", "w", "f", "q", "fl", "dpr", "a", "b", "e", "r", "t", "x", "y", "z", "o", "co", "ar"}


def strip_image_transforms(url):
    for _ in range(3):
        parts = urllib.parse.urlsplit(url)
        host = parts.netloc.lower()
        if host == WSRV_HOST or host == "images.weserv.nl" or "duckduckgo.com" in host:
            query = urllib.parse.parse_qs(parts.query)
            target = query.get("url") or query.get("u")
            if target:
                url = urllib.parse.unquote(target[0])
                continue
        break
    parts = urllib.parse.urlsplit(url)
    kept = []
    for seg in parts.path.split("/"):
        if not seg:
            continue
        if _TRANSFORM_SEG_RE.match(seg):
            continue
        tokens = seg.split(",")
        if len(tokens) >= 2 and all(_TRANSFORM_TOKEN_RE.match(t) and t.split("_", 1)[0].lower() in _TRANSFORM_PREFIXES for t in tokens):
            continue
        kept.append(seg)
    path = "/" + "/".join(kept) if kept else "/"
    pairs = [pair for pair in parts.query.split("&") if pair]
    kept_pairs = []
    for pair in pairs:
        key = urllib.parse.unquote(pair.split("=", 1)[0]).lower()
        if key not in _TRANSFORM_QUERY_KEYS:
            kept_pairs.append(pair)
    clean_query = "&".join(kept_pairs)
    return urllib.parse.urlunsplit((parts.scheme or "https", parts.netloc, path, clean_query, ""))


def wsrv_base_url(original_url):
    # 同 rthk.py process_article 入面嘅做法一致：q 參數留返俾 modify_image_url 處理
    return "https://wsrv.nl/?n=-1&we&w=800&output=webp&trim=1&url=" + urllib.parse.quote(strip_image_transforms(original_url), safe="")


def wsrv_base_url_raw(original_url):
    return "https://wsrv.nl/?n=-1&we&w=800&output=webp&trim=1&url=" + urllib.parse.quote(original_url, safe="")


_WP_PROXY_RE = re.compile(r"^https?://i\d\.wp\.com/([^/?#]+)(/[^?#]*)")


def normalize_original_url(url):
    # wsrv.nl 政策封鎖 iN.wp.com 代理網域，先還原做原始網域 URL
    match = _WP_PROXY_RE.match(url)
    if match:
        return "https://" + match.group(1) + match.group(2)
    return url


DDG_IMAGE_PREFIX = "https://external-content.duckduckgo.com/iu/?u="
WP_PROXY_HOST = "i3.wp.com"


def candidate_wsrv_bases(wsrv_base):
    # 三級候選鏈：直連 → DDG 圖片代理組合 → i3.wp.com 組合（wp.com 只收無參數圖片）
    bases = [wsrv_base]
    match = re.search(r"[?&]url=([^&]+)", wsrv_base)
    if not match:
        return bases
    original = urllib.parse.unquote(match.group(1))
    ddg_url = DDG_IMAGE_PREFIX + urllib.parse.quote(original, safe="")
    bases.append(wsrv_base_url(ddg_url))
    parsed = urllib.parse.urlsplit(original)
    if parsed.netloc and parsed.path:
        wp_url = "https://" + WP_PROXY_HOST + "/" + parsed.netloc + parsed.path
        bases.append(wsrv_base_url(wp_url))
    return bases


def base_label(wsrv_base):
    if "external-content.duckduckgo.com" in wsrv_base:
        return "wsrv+DDG"
    if WP_PROXY_HOST in wsrv_base:
        return "wsrv+" + WP_PROXY_HOST
    return "wsrv"


def modify_image_url(imageUrl, new_quality):
    # 修改圖片 URL 中嘅質量參數（照抄 rthk.py）
    parsed_url = urllib.parse.urlparse(imageUrl)
    query_params = urllib.parse.parse_qs(parsed_url.query)
    query_params["q"] = [str(new_quality)]
    new_query = urllib.parse.urlencode(query_params, doseq=True)
    new_url = urllib.parse.urlunparse(parsed_url._replace(query=new_query))
    new_url = new_url.replace("n=-1&w=800", "n=-1&we&w=800")  # 修正特定參數
    return new_url


async def _optimize_with_base(client, wsrv_base, article="", category="", failures=None, attempts=3, lock=None):
    # 單一候選 base 嘅 q 優化循環：成功回傳 (chosen_url, chosen_q, original_size, final_size)，
    # 候選層級失敗（網路錯誤／HTTP 拒絕）回傳 None 交由呼叫者改試下一個候選
    q = 75
    chosen_imgUrl = modify_image_url(wsrv_base, 1)  # 保底：最低品質
    chosen_q = 1
    original_size = 0
    final_size = 0

    def _append(target, entry):
        if target is None:
            return
        if lock is not None:
            with lock:
                target.append(entry)
        else:
            target.append(entry)

    while True:
        url_with_q = modify_image_url(wsrv_base, q)
        response = None
        last_err = None
        for attempt in range(1, attempts + 1):
            try:
                response = await client.head(url_with_q, timeout=15, follow_redirects=True)
                break
            except Exception as exc:
                last_err = exc
                await asyncio.sleep(attempt)

        if response is None:
            _log("⚠️", f"圖片大小查詢失敗（{base_label(wsrv_base)}）─ {type(last_err).__name__}: {last_err} ─ {short_url(wsrv_base)}")
            _append(failures, {
                    "url": wsrv_base,
                    "article": article or "(未知標題)",
                    "category": category or "",
                    "reason": f"HEAD 大小查詢重試多次後仍失敗（{base_label(wsrv_base)}）",
                    "error": f"{type(last_err).__name__}: {last_err}",
                })
            return None

        if 400 <= response.status_code < 600:
            if q > 1:
                q = 1
                continue
            _log("⚠️", f"無法獲取圖片 (HTTP {response.status_code}，{base_label(wsrv_base)}) ─ {short_url(wsrv_base)}")
            _append(failures, {
                    "url": wsrv_base,
                    "article": article or "(未知標題)",
                    "category": category or "",
                    "reason": f"HTTP {response.status_code}：伺服器拒絕回應（{base_label(wsrv_base)}）",
                    "error": f"HTTP {response.status_code}",
                })
            return None

        content_length = int(response.headers.get("content-length", 0))
        upstream = int(response.headers.get("x-upstream-response-length", 0))

        if not original_size:
            original_size = upstream or content_length

        if content_length and content_length <= MAX_IMAGE_BYTES:
            chosen_imgUrl = url_with_q
            chosen_q = q
            final_size = content_length
            break

        if q <= 1:
            if upstream and upstream <= MAX_IMAGE_BYTES:
                _log("ℹ️", f"圖片代理無縮細，改用原圖 {upstream / 1024:.1f} KB ─ {url_with_q}")
                chosen_q = 1
                final_size = upstream
            else:
                _log("⚠️", f"圖片已降至最低品質仍為 {content_length / 1024:.1f} KB > 100 KB，使用 q=1 保底 ─ {url_with_q}")
                _append(failures, {
                        "url": wsrv_base,
                        "article": article or "(未知標題)",
                        "category": category or "",
                        "reason": f"無法壓縮至 100 KB 以下（q=1 仍為 {content_length / 1024:.1f} KB，代理上游 {upstream / 1024:.1f} KB）",
                        "error": None,
                    })
                chosen_q = 1
                final_size = content_length
            break

        q = max(1, q - 5)

    return chosen_imgUrl, chosen_q, original_size, final_size


async def optimize_image_quality(client, wsrv_base, article="", category="", records=None, failures=None, attempts=3, lock=None):
    # 優化圖片品質：由 q=75 開始，每輪 -5 直至 q=1，確保最終圖片細過 MAX_IMAGE_BYTES（100 KB）
    # 三級候選鏈：wsrv 直連失敗（failed / timed out / refused / denied）→ wsrv+DDG 組合 →
    # wsrv+i3.wp.com 組合（wp.com 只收無參數圖片，candidate_wsrv_bases 已自動剝走 query）
    bases = candidate_wsrv_bases(wsrv_base)
    chosen_imgUrl = None
    chosen_q = 1
    original_size = 0
    final_size = 0

    def _append(target, entry):
        if target is None:
            return
        if lock is not None:
            with lock:
                target.append(entry)
        else:
            target.append(entry)

    for idx, base in enumerate(bases):
        last = idx == len(bases) - 1
        result = await _optimize_with_base(
            client,
            base,
            article=article,
            category=category,
            failures=failures if last else None,
            attempts=attempts,
            lock=lock,
        )
        if result is not None:
            chosen_imgUrl, chosen_q, original_size, final_size = result
            break
        if not last:
            _log("ℹ️", f"圖片候選 {idx + 1}/{len(bases)}（{base_label(base)}）失敗，改試下一個候選（{base_label(bases[idx + 1])}）")

    if chosen_imgUrl is None:
        return None

    if original_size:
        _append(records, {
            "url": chosen_imgUrl,
            "article": article or "(未知標題)",
            "category": category or "",
            "original_size": original_size,
            "final_size": final_size,
            "final_q": chosen_q,
        })

    return chosen_imgUrl
