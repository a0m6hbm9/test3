#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rss_imageopt ─ 圖片 wsrv 化 + 品質優化共用模組

函數直接重用自 rthk.py（RTHK 新聞 RSS 轉載器）入面已實測驗證嘅邏輯：
  - wsrv_base_url()      ：將原始圖片 URL 包成 wsrv.nl CDN base URL（無 q 參數）
  - modify_image_url()   ：喺 wsrv URL query 入面設定 q 值（照抄 rthk.py）
  - optimize_image_quality()：q=75 起步、每輪 -5 直至 q=1，
                             用 HEAD Content-Length / x-upstream-response-length
                             確保最終圖片 ≤ MAX_IMAGE_BYTES（100 KB），
                             回傳實際採用（帶真實 q 值）嘅 URL，
                             並記錄 original_size / final_size / final_q / 失敗原因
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


def wsrv_base_url(original_url):
    # 同 rthk.py process_article 入面嘅做法一致：q 參數留返俾 modify_image_url 處理
    return "https://wsrv.nl/?n=-1&we&w=800&output=webp&trim=1&url=" + urllib.parse.quote(original_url, safe="")


_WP_PROXY_RE = re.compile(r"^https?://i\d\.wp\.com/([^/?#]+)(/[^?#]*)")


def normalize_original_url(url):
    # wsrv.nl 政策封鎖 iN.wp.com 代理網域，先還原做原始網域 URL
    match = _WP_PROXY_RE.match(url)
    if match:
        return "https://" + match.group(1) + match.group(2)
    return url


def modify_image_url(imageUrl, new_quality):
    # 修改圖片 URL 中嘅質量參數（照抄 rthk.py）
    parsed_url = urllib.parse.urlparse(imageUrl)
    query_params = urllib.parse.parse_qs(parsed_url.query)
    query_params["q"] = [str(new_quality)]
    new_query = urllib.parse.urlencode(query_params, doseq=True)
    new_url = urllib.parse.urlunparse(parsed_url._replace(query=new_query))
    new_url = new_url.replace("n=-1&w=800", "n=-1&we&w=800")  # 修正特定參數
    return new_url


async def optimize_image_quality(client, wsrv_base, article="", category="", records=None, failures=None, attempts=3, lock=None):
    # 優化圖片品質：由 q=75 開始，每輪 -5 直至 q=1，確保最終圖片細過 MAX_IMAGE_BYTES（100 KB）
    # 邏輯同 rthk.py optimize_image_quality 一致，改為接收呼叫者嘅 httpx client；lock 用於自由執行緒模式下保護共享 records／failures 列表
    q = 75
    chosen_imgUrl = modify_image_url(wsrv_base, 1)  # 保底：最低品質
    chosen_q = 1
    original_size = 0
    final_size = 0
    tag = short_url(wsrv_base, 50)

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
            _log("⚠️", f"圖片大小查詢失敗，用 q=1 保底 ─ {tag} ─ {type(last_err).__name__}: {last_err}")
            _append(failures, {
                    "url": wsrv_base,
                    "article": article or "(未知標題)",
                    "category": category or "",
                    "reason": "HEAD 大小查詢重試多次後仍失敗",
                    "error": f"{type(last_err).__name__}: {last_err}",
                })
            return None

        if 400 <= response.status_code < 600:
            if q > 1:
                q = 1
                continue
            _log("⚠️", f"無法獲取圖片 (HTTP {response.status_code})，使用 q=1 保底 ─ {tag}")
            _append(failures, {
                    "url": wsrv_base,
                    "article": article or "(未知標題)",
                    "category": category or "",
                    "reason": f"HTTP {response.status_code}：伺服器拒絕回應",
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
                _log("ℹ️", f"圖片代理無縮細，改用原圖 {upstream / 1024:.1f} KB ─ {tag}")
                chosen_q = 1
                final_size = upstream
            else:
                _log("⚠️", f"圖片已降至最低品質仍為 {content_length / 1024:.1f} KB > 100 KB，使用 q=1 保底 ─ {tag}")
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
