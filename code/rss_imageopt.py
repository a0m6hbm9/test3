#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rss_imageopt ─ 圖片 wsrv 化 + 品質優化共用模組

函數直接重用自 rthk.py（RTHK 新聞 RSS 轉載器）入面已實測驗證嘅邏輯：
  - wsrv_base_url()      ：將原始圖片 URL 包成 wsrv.nl CDN base URL（無 q 參數）
  - modify_image_url()   ：喺 wsrv URL query 入面設定 q 值（照抄 rthk.py）
  - candidate_wsrv_bases()：wsrv 候選鏈 — wsrv 直連 → wsrv + i3.wp.com 組合
                             （wp.com 只收無參數圖片，query 自動剝走）；
                             DDG 直連（≤100 KB 先揀）同 Photon 直連喺
                             optimize_image_quality 尾段（weserv 政策封 DDG 域名，唔可以經 weserv）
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

from feed_clean import repair_malformed_url  # 共用一份，唔好再喺呢度複製

MAX_IMAGE_BYTES = 100 * 1024  # 目標：所有圖片細過 100 KB（同 rthk.py 一致）

WSRV_HOST = "wsrv.nl"


def _log(icon, message):
    print(f"{icon} {datetime.now().strftime('%m-%d %H:%M:%S')} │ {message}", flush=True)


def _url_hostname(url):
    try:
        return (urllib.parse.urlsplit(url).hostname or "").lower()
    except (TypeError, ValueError):
        return ""


def _hostname_matches(host, domain):
    host = (host or "").lower()
    domain = (domain or "").lower()
    return bool(host) and (host == domain or host.endswith("." + domain))


def is_wsrv_url(url):
    return _url_hostname(url) == WSRV_HOST


_TRANSFORM_QUERY_KEYS = {
    # 通用 resize／crop／壓縮參數（imgix、Fastly IO、KeyCDN、Bunny、Sirv、Cloudimage、ImageKit 等）
    "w", "h", "mw", "mh", "tw", "th",
    "width", "maxwidth", "maxw", "max-w", "height", "maxheight", "maxh", "max-h",
    "minwidth", "minw", "minheight", "minh",
    "fit", "fitmax", "fitname", "fitcrop",
    "crop", "cropmode", "croppad", "cropposition", "cropx", "cropy", "cropw", "croph", "cropfocus",
    "xpos", "ypos",
    "resize", "resizemode", "resizewidth", "resizeheight", "thumbnail", "thumb",
    "quality", "q", "qlt", "compression", "compress", "lossy",
    "format", "fm", "f", "output", "fmt",
    "dpr", "retina", "tr", "rect", "ar", "ratio",
    "sharpen", "sharpening", "sharp", "usm", "usmrad", "nr", "blur",
    "gravity", "auto", "flip", "fliph", "flipv", "orient", "orientation", "rot", "rotation",
    "bri", "brightness", "con", "contrast", "exp", "exposure", "sat", "saturation", "vib", "vibrance",
    "high", "gam", "gamma", "hue", "tint", "duotone", "mask", "pad", "padding", "bg", "background",
    "border", "faces", "facepad", "faceindex", "facesize",
    "circle", "rounded", "radius",
    "mark", "markw", "markh", "markx", "marky", "markpad", "markscale", "markalign", "markalpha", "markbg",
    "txt", "txtclr", "txtalign", "txtsize", "txtfont", "txtfit", "txtx", "txty", "txtwidth", "txtpad",
    "txtline", "txtlinecolor", "txtshad", "trim", "trimcolor",
    # Akamai Image Manager（im*）
    "impolicy", "imwidth", "imheight", "imcrop", "imscale", "imrotate", "imflip", "imdensity",
    "imformat", "imquality", "imcompression", "imcolor", "imcurve", "improcess", "imtransform",
    # Adobe Scene7／Dynamic Media
    "wid", "hei", "resmode", "cropn", "align", "carve", "scl", "rgn",
    # WordPress Photon／Jetpack
    "zoom", "strip", "webp",
    # 阿里雲 OSS／騰訊雲 CI／七牛
    "x-oss-process", "imageview", "imageview2", "imagemogr2", "watermark", "ci-process",
    # Cloudimage
    "func", "org_if_sml", "img_filter",
    "shortcut",
}
_TRANSFORM_SEG_RE = re.compile(r"^(?:s--[^/]+--)$")
_CLOUDINARY_VERSION_RE = re.compile(r"^v\d+$", re.IGNORECASE)
_THUMBOR_SEG_RE = re.compile(r"^(?:unsafe|smart|fit-in|filters:.+)$", re.IGNORECASE)
_SIZE_SEG_RE = re.compile(r"^\d{1,5}x\d{1,5}$", re.IGNORECASE)
def _is_blogger_segment(value):
    """Validate Blogger image-size segments without ambiguous regular-expression backtracking."""
    if len(value) >= 2 and value[0] == "s" and value[1:].isascii() and value[1:].isdigit():
        return True
    if len(value) < 2 or value[0] not in ("w", "h"):
        return False
    pos = 1
    while pos < len(value) and value[pos].isascii() and value[pos].isdigit():
        pos += 1
    if pos == 1:
        return False
    if pos == len(value):
        return True
    if value[pos] != "-":
        return False
    return all(ch == "-" or (ch.isascii() and ch.isalnum()) for ch in value[pos:])
_WP_SIZE_FILE_RE = re.compile(r"^(.+?)-\d{2,5}x\d{2,5}(\.(?:jpe?g|png|webp|gif|avif))$", re.IGNORECASE)
_WP_SCALED_FILE_RE = re.compile(r"^(.+?)-scaled(\.(?:jpe?g|png|webp|gif|avif))$", re.IGNORECASE)
_SPATIE_FILE_RE = re.compile(r"^(.+?)-[a-z][a-z0-9_]*(\.(?:jpe?g|png|webp|gif|avif))$", re.IGNORECASE)
_BBC_ACE_RE = re.compile(r"/ace/[^/]+/\d+/")
_BBC_IC_RE = re.compile(r"/images/ic/\d+xn/")
_WAGTAIL_OPS_FILE_RE = re.compile(r"\.(?:fill|width|height|scale|max|min)[\w.-]*\.(\w+)$", re.IGNORECASE)
_RTHK_SIZE_MID_RE = re.compile(r"_(?:L|M|S)_(?=\d{10,}\.)")
_RTHK_SIZE_END_RE = re.compile(r"_(?:L|M|S)(\.[a-z0-9]+)$", re.IGNORECASE)
_TRANSFORM_TOKEN_RE = re.compile(r"^[a-z]{1,3}_[\w.:+-]+$", re.IGNORECASE)
_TRANSFORM_PREFIXES = {"c", "g", "h", "w", "f", "q", "fl", "dpr", "a", "b", "e", "r", "t", "x", "y", "z", "o", "co", "ar", "bo", "cs", "d", "if", "l", "p", "pg", "u", "vs"}


def _unwrap_proxies(url):
    # 解開包裝：wsrv／DDG 代理、Next.js、Netlify、Cloudflare Images、Arc dims4、Substack、montsame share-image
    for _ in range(4):
        parts = urllib.parse.urlsplit(url)
        host = _url_hostname(url)
        path = parts.path or "/"
        query = urllib.parse.parse_qs(parts.query)
        target = None
        if host in (WSRV_HOST, "images.weserv.nl") or host == "external-content.duckduckgo.com" or _hostname_matches(host, "duckduckgo.com"):
            for key in ("url", "u"):
                if key in query:
                    target = urllib.parse.unquote(query[key][0])
                    if target.startswith("ssl:"):
                        target = "https://" + target[4:]
                    elif target.startswith("//"):
                        target = "https:" + target
        elif re.match(r"^i\d+\.wp\.com$", host):
            # WordPress Photon：iN.wp.com/<原 host>/<path>（query 參數全部係 transform）
            rest = path.lstrip("/")
            if rest:
                target = "https://" + rest
        elif path.startswith("/_next/image") or path.startswith("/_vercel/image") or path.startswith("/.netlify/images"):
            if "url" in query:
                target = urllib.parse.unquote(query["url"][0])
        elif "/image/fetch/" in path:
            # Cloudinary fetch／Substack 等：transform 段之後係遠端 URL（原始或全編碼）
            tail = path.split("/image/fetch/", 1)[1]
            segs = [s for s in tail.split("/") if s]
            k = 0
            while k < len(segs):
                dec = urllib.parse.unquote(segs[k])
                if dec.lower().startswith(("http://", "https://")) or segs[k].lower() in ("http:", "https:"):
                    break
                seg_tokens = segs[k].split(",")
                if all(re.match(r"^[a-z]{1,3}_[\w.:+-]+$", t) for t in seg_tokens) or re.match(r"^v\d+$", segs[k]):
                    k += 1
                    continue
                break
            if k < len(segs):
                if segs[k].lower() in ("http:", "https:"):
                    dec = segs[k] + "//" + "/".join(segs[k + 1:])
                else:
                    dec = urllib.parse.unquote("/".join(segs[k:]))
                if dec.lower().startswith(("http://", "https://")):
                    target = dec
        elif host == "cdn.statically.io" and path.startswith("/img/"):
            # Statically img：/img/<domain>/<w=..,h=.. 段>/<原 path>
            segs = [s for s in path.split("/") if s]
            if len(segs) >= 3:
                k = 2
                while k < len(segs) and "=" in segs[k] and segs[k].split("=", 1)[0].lower() in _TRANSFORM_QUERY_KEYS:
                    k += 1
                target = "https://" + segs[1] + "/" + "/".join(segs[k:])
        elif "/cdn-cgi/image/" in path:
            tail = path.split("/cdn-cgi/image/", 1)[1]
            segs = tail.split("/")
            k = 0
            while k < len(segs) and re.match(r"^[a-z0-9-]+=", segs[k]) and not segs[k].lower().startswith("http"):
                k += 1
            rest = "/".join(segs[k:]).lstrip("/")
            if rest:
                dec = urllib.parse.unquote(rest)
                if dec.lower().startswith(("http://", "https://")):
                    target = dec
                else:
                    return urllib.parse.urlunsplit((parts.scheme or "https", parts.netloc, "/" + rest, "", ""))
        elif "/unsafe/" in path or "/smart/" in path or _hostname_matches(host, "cloudimg.io") or (re.search(r"/\d{1,5}x\d{1,5}/", path) and "://" in path):
            low_path = path.lower()
            for scheme in ("https://", "http://"):
                idx = low_path.rfind(scheme)
                if idx != -1:
                    target = urllib.parse.unquote(path[idx:])
                    break
            if target is None:
                segs = [s for s in path.split("/") if s]
                if segs:
                    dec = urllib.parse.unquote(segs[-1])
                    if dec.lower().startswith(("http://", "https://")):
                        target = dec
        elif "dims4" in path and "url" in query:
            target = urllib.parse.unquote(query["url"][0])
        elif _hostname_matches(host, "substackcdn.com") and path.startswith("/image/fetch/"):
            segs = [s for s in path.split("/") if s]
            if segs:
                dec = urllib.parse.unquote(segs[-1])
                if dec.lower().startswith(("http://", "https://")):
                    target = dec
        elif host == "montsame.mn" and path.rstrip("/").endswith("share-image") and "src" in query:
            target = urllib.parse.unquote(query["src"][0])
        if target and target.startswith("/"):
            target = urllib.parse.urlunsplit(((parts.scheme or "https"), parts.netloc, target, "", ""))
        if not target:
            return url
        url = target
    return url


def strip_image_transforms(url):
    url = _unwrap_proxies(url)
    parts = urllib.parse.urlsplit(url)
    host = _url_hostname(url)
    path = parts.path or "/"

    if host == "ichef.bbci.co.uk" or _hostname_matches(host, "bbci.co.uk"):
        # BBC ichef 必須保留 recipe 段：改用等比例 ws recipe＋最高解像度，唔改就 404
        path = _BBC_ACE_RE.sub("/ace/ws/1920/", path)
        path = _BBC_IC_RE.sub("/images/ic/1920xn/", path)

    raw_segs = [s for s in path.split("/") if s]
    cloudinary_style = "image/upload" in path
    is_blogger = _hostname_matches(host, "googleusercontent.com") or _hostname_matches(host, "blogspot.com") or _hostname_matches(host, "ggpht.com")
    is_ucare = _hostname_matches(host, "ucarecdn.com")
    is_cna = host == "imgcdn.cna.com.tw"
    is_kabar = host == "cn.kabar.kg"
    is_rthk = _hostname_matches(host, "newsstatic.rthk.hk")
    spatie = "/conversions/" in path
    drupal = "/sites/" in path

    kept = []
    i = 0
    n = len(raw_segs)
    while i < n:
        seg = raw_segs[i]
        low = seg.lower()

        if is_ucare and seg == "-":
            break
        if drupal and low == "styles" and i + 1 < n:
            i += 2
            if i < n and raw_segs[i].lower() in ("public", "private", "s3", "files"):
                i += 1
            continue
        if low == "resized" and i + 1 < n and raw_segs[i + 1].isdigit():
            i += 2
            continue
        if spatie and low == "conversions":
            i += 1
            continue
        if _TRANSFORM_SEG_RE.match(seg):
            i += 1
            continue
        if cloudinary_style and _CLOUDINARY_VERSION_RE.match(seg):
            i += 1
            continue
        if _THUMBOR_SEG_RE.match(low):
            i += 1
            continue
        if _SIZE_SEG_RE.match(low):
            i += 1
            continue
        if is_blogger:
            if _is_blogger_segment(low):
                i += 1
                continue
            if "=" in seg:
                seg = seg.split("=", 1)[0]
        if is_cna and seg.isdigit() and len(seg) <= 4:
            i += 1
            continue
        if _hostname_matches(host, "storyblok.com") and low == "m" and i + 1 < n:
            nxt_low = raw_segs[i + 1].lower()
            if nxt_low in ("fit-in", "") or _SIZE_SEG_RE.match(nxt_low) or nxt_low.startswith("filters:"):
                i += 1
                continue
        if is_kabar:
            new_seg = _WAGTAIL_OPS_FILE_RE.sub(r".original.\1", seg)
            if new_seg != seg:
                seg = new_seg
        if is_rthk:
            # RTHK 圖片尺寸標記 _L_／_M_／_S_：剝走攞原圖（實測剝走後檔案大幾倍）
            seg = _RTHK_SIZE_END_RE.sub(r"\1", _RTHK_SIZE_MID_RE.sub("_", seg))
        if low.startswith("tr:"):
            # ImageKit 轉換段 tr:w-800,h-600
            i += 1
            continue
        tokens = seg.split(",")
        if all(_TRANSFORM_TOKEN_RE.match(t) and t.split("_", 1)[0].lower() in _TRANSFORM_PREFIXES for t in tokens) and (len(tokens) >= 2 or cloudinary_style):
            i += 1
            continue
        kept.append(seg)
        i += 1

    if kept:
        if "wp-content/uploads" in path:
            m = _WP_SIZE_FILE_RE.match(kept[-1]) or _WP_SCALED_FILE_RE.match(kept[-1])
            if m:
                kept[-1] = m.group(1) + m.group(2)
        if spatie:
            m = _SPATIE_FILE_RE.match(kept[-1])
            if m:
                kept[-1] = m.group(1) + m.group(2)

    path = "/" + "/".join(kept) if kept else "/"
    pairs = [pair for pair in parts.query.split("&") if pair]
    kept_pairs = []
    for pair in pairs:
        key = urllib.parse.unquote(pair.split("=", 1)[0]).lower()
        if key not in _TRANSFORM_QUERY_KEYS:
            kept_pairs.append(pair)
    clean_query = "&".join(kept_pairs)
    return urllib.parse.urlunsplit((parts.scheme or "https", parts.netloc, path, clean_query, ""))


def wsrv_base_url(original_url, width=800):
    # 同 rthk.py process_article 入面嘅做法一致：q 參數留返俾 modify_image_url 處理
    return "https://wsrv.nl/?n=-1&we&w=" + str(width) + "&output=webp&trim=1&url=" + urllib.parse.quote(strip_image_transforms(original_url), safe="")


def wsrv_base_url_raw(original_url, width=800):
    return "https://wsrv.nl/?n=-1&we&w=" + str(width) + "&output=webp&trim=1&url=" + urllib.parse.quote(original_url, safe="")


_WP_PROXY_RE = re.compile(r"^https?://i\d\.wp\.com/([^/?#]+)(/[^?#]*)")


def normalize_original_url(url):
    # wsrv.nl 政策封鎖 iN.wp.com 代理網域，先還原做原始網域 URL
    match = _WP_PROXY_RE.match(url)
    if match:
        return "https://" + match.group(1) + match.group(2)
    return repair_malformed_url(url)


DDG_IMAGE_PREFIX = "https://external-content.duckduckgo.com/iu/?u="
WP_PROXY_HOST = "i3.wp.com"


def candidate_wsrv_bases(wsrv_base, width=800):
    # weserv 候選鏈：直連 → i3.wp.com 組合（wp.com 只收無參數圖片）
    # 注意：舊第二級「wsrv+DDG」經實測行唔通——weserv 對 duckduckgo.com 域名一律回
    # 400 "Domain or TLD blocked by policy"（任何經 weserv 嘅 DDG URL 都被拒），
    # DDG 改為喺 optimize_image_quality 尾段做直連候選（唔經 weserv），順序不變。
    bases = [wsrv_base]
    match = re.search(r"[?&]url=([^&]+)", wsrv_base)
    if not match:
        return bases
    original = urllib.parse.unquote(match.group(1))
    parsed = urllib.parse.urlsplit(original)
    if parsed.netloc and parsed.path:
        wp_url = "https://" + WP_PROXY_HOST + "/" + parsed.netloc + parsed.path
        bases.append(wsrv_base_url_raw(wp_url, width))
    return bases


def favicon_url(source_url):
    """來源網站 favicon（DuckDuckGo ip3 CDN）"""
    host = urllib.parse.urlsplit(source_url or "").netloc
    return ("https://external-content.duckduckgo.com/ip3/" + host + ".ico") if host else ""


def photon_direct_base(original_url, width=800):
    """Photon（i3.wp.com）直連 base：繞過 weserv 前端。

    CI 經 Cloudflare WARP 出口打 wsrv.nl 嗰陣，weserv 某些 PoP 拉唔到亞洲來源 CDN
    （CNA／DW／BBC 等主機全軍覆沒，2026-12-10 CI log 實證），三級 wsrv 組合全滅；
    Photon 喺 Automattic 伺服器拉圖，唔經 weserv，實測可拉到上述主機。
    """
    parsed = urllib.parse.urlsplit(original_url or "")
    if not parsed.netloc or not parsed.path:
        return None
    ssl = "&ssl=1" if parsed.scheme == "https" else ""
    return "https://" + WP_PROXY_HOST + "/" + parsed.netloc + parsed.path + "?w=" + str(width) + ssl


def base_label(wsrv_base):
    try:
        if _url_hostname(wsrv_base) == WP_PROXY_HOST:
            return "i3.wp.com-direct"
    except Exception:
        pass
    # DDG／wp.com 候選 URL 係經 quote() 包入 wsrv 嘅 url 參數，要 unquote 先匹配到
    decoded = urllib.parse.unquote(wsrv_base)
    decoded_host = _url_hostname(decoded)
    query_host = ""
    try:
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(decoded).query)
        for key in ("url", "u"):
            if key in query:
                query_host = _url_hostname(urllib.parse.unquote(query[key][0]))
                if query_host:
                    break
    except (TypeError, ValueError):
        pass
    if decoded_host == "external-content.duckduckgo.com" or query_host == "external-content.duckduckgo.com":
        return "wsrv+DDG"
    if _hostname_matches(decoded_host, "wp.com") or _hostname_matches(query_host, "wp.com"):
        return "wsrv+" + WP_PROXY_HOST
    return "wsrv"


def modify_image_url(imageUrl, new_quality, q_param="q"):
    # 修改圖片 URL 中嘅質量參數（照抄 rthk.py）；Photon 直連用 quality 參數名
    # 用 parse_qsl(keep_blank_values=True) 保返無值參數（如 wsrv 嘅 we「唔放大」旗，
    # parse_qs 預設會丟走，舊碼靠 replace("n=-1&w=800") 補返、漏咗 w=1200 高清版）
    parsed_url = urllib.parse.urlparse(imageUrl)
    pairs = urllib.parse.parse_qsl(parsed_url.query, keep_blank_values=True)
    done = False
    rebuilt = []
    for k, v in pairs:
        if k == q_param:
            if not done:
                rebuilt.append((k, str(new_quality)))
                done = True
        else:
            rebuilt.append((k, v))
    if not done:
        rebuilt.append((q_param, str(new_quality)))
    new_query = urllib.parse.urlencode(rebuilt, doseq=True)
    new_query = re.sub(r"(^|&)we=(&|$)", r"\1we\2", new_query)  # we= 還原做裸旗 we
    return urllib.parse.urlunparse(parsed_url._replace(query=new_query))


def _safe_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


_ERR_PROBED = set()


async def _probe_error_body(client, url, label):
    # 失敗嗰陣 GET 一次候選 URL 睇錯誤 body（weserv JSON 錯誤理由／Cloudflare 挑戰頁），
    # 每個 (label, host) 每 process 只探一次，留證據分清係邊一腿斷
    key = (label, urllib.parse.urlparse(url).netloc)
    if key in _ERR_PROBED:
        return
    _ERR_PROBED.add(key)
    try:
        resp = await client.get(url, timeout=15, follow_redirects=True)
        body = (getattr(resp, "text", "") or "")[:300].replace("\n", " ")
        _log("🔍", f"候選探測（{label}）GET {url} HTTP {resp.status_code} body: {body}")
    except Exception as exc:
        _log("🔍", f"候選探測（{label}）GET 失敗 {type(exc).__name__}: {exc}")


async def _optimize_with_base(client, wsrv_base, article="", category="", failures=None, attempts=3, lock=None, fixed_q=None, q_param="q", original_url=""):
    # 單一候選 base 嘅 q 優化循環：成功回傳 (chosen_url, chosen_q, original_size, final_size)，
    # 候選層級失敗（網路錯誤／HTTP 拒絕）回傳 None 交由呼叫者改試下一個候選
    q = 75
    chosen_imgUrl = modify_image_url(wsrv_base, 1, q_param)  # 保底：最低品質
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

    if fixed_q is not None:
        # 高清版：固定 q（唔行階梯、唔卡 100 KB），淨係驗證可攞到
        url_fixed = modify_image_url(wsrv_base, fixed_q, q_param)
        response = None
        last_err = None
        for attempt in range(1, attempts + 1):
            try:
                response = await client.head(url_fixed, timeout=15, follow_redirects=True)
                break
            except Exception as exc:
                last_err = exc
                if attempt < attempts:
                    _log("🔁", f"圖片重試（{base_label(wsrv_base)}，第 {attempt}/{attempts} 次失敗 {type(exc).__name__}）：{original_url or wsrv_base} → {url_fixed}")
                    await asyncio.sleep(attempt)
        if response is None or 400 <= response.status_code < 600:
            await _probe_error_body(client, url_fixed, base_label(wsrv_base))
            _log("⚠️", f"固定質素圖片失敗（{base_label(wsrv_base)}）：{original_url or '(未知)'} → {url_fixed}")
            _append(failures, {
                    "url": url_fixed,
                    "original": original_url,
                    "article": article or "(未知標題)",
                    "category": category or "",
                    "reason": f"固定質素 HEAD 失敗（{base_label(wsrv_base)}）",
                    "error": f"{type(last_err).__name__}: {last_err}" if response is None else f"HTTP {response.status_code}",
                })
            return None
        cl = _safe_int(response.headers.get("content-length", 0))
        up = _safe_int(response.headers.get("x-upstream-response-length", 0))
        return (url_fixed, fixed_q, up or cl, cl)

    while True:
        url_with_q = modify_image_url(wsrv_base, q, q_param)
        response = None
        last_err = None
        for attempt in range(1, attempts + 1):
            try:
                response = await client.head(url_with_q, timeout=15, follow_redirects=True)
                break
            except Exception as exc:
                last_err = exc
                if attempt < attempts:
                    _log("🔁", f"圖片重試（{base_label(wsrv_base)}，第 {attempt}/{attempts} 次失敗 {type(exc).__name__}）：{original_url or wsrv_base} → {url_with_q}")
                    await asyncio.sleep(attempt)

        if response is None:
            _log("⚠️", f"圖片大小查詢失敗（{base_label(wsrv_base)}）─ {type(last_err).__name__}: {last_err} ─ 原圖：{original_url or '(未知)'} CDN：{url_with_q}")
            _append(failures, {
                    "url": url_with_q,
                    "original": original_url,
                    "article": article or "(未知標題)",
                    "category": category or "",
                    "reason": f"HEAD 大小查詢重試多次後仍失敗（{base_label(wsrv_base)}）",
                    "error": f"{type(last_err).__name__}: {last_err}",
                })
            return None

        if 400 <= response.status_code < 600:
            if q > 1:
                _log("🔁", f"圖片重試降質至 q=1（{base_label(wsrv_base)}，HTTP {response.status_code}）：{original_url or wsrv_base} → {modify_image_url(wsrv_base, 1, q_param)}")
                q = 1
                continue
            await _probe_error_body(client, url_with_q, base_label(wsrv_base))
            _log("⚠️", f"無法獲取圖片 (HTTP {response.status_code}，{base_label(wsrv_base)}) ─ 原圖：{original_url or '(未知)'} CDN：{url_with_q}")
            _append(failures, {
                    "url": url_with_q,
                    "original": original_url,
                    "article": article or "(未知標題)",
                    "category": category or "",
                    "reason": f"HTTP {response.status_code}：伺服器拒絕回應（{base_label(wsrv_base)}）",
                    "error": f"HTTP {response.status_code}",
                })
            return None

        content_length = _safe_int(response.headers.get("content-length", 0))
        upstream = _safe_int(response.headers.get("x-upstream-response-length", 0))

        if not original_size:
            original_size = upstream or content_length

        if content_length and content_length <= MAX_IMAGE_BYTES:
            chosen_imgUrl = url_with_q
            chosen_q = q
            final_size = content_length
            break

        if q <= 1:
            if upstream and upstream <= MAX_IMAGE_BYTES:
                _log("ℹ️", f"圖片代理無縮細，改用原圖 {upstream / 1024:.1f} KB ─ {original_url or '(未知)'} → {url_with_q}")
                chosen_q = 1
                final_size = upstream
            else:
                _log("⚠️", f"圖片已降至最低品質仍為 {content_length / 1024:.1f} KB > 100 KB，使用 q=1 保底 ─ {original_url or '(未知)'} → {url_with_q}")
                _append(failures, {
                        "url": url_with_q,
                        "original": original_url,
                        "article": article or "(未知標題)",
                        "category": category or "",
                        "reason": f"無法壓縮至 100 KB 以下（q=1 仍為 {content_length / 1024:.1f} KB，代理上游 {upstream / 1024:.1f} KB）",
                        "error": None,
                    })
                chosen_q = 1
                final_size = content_length
            break

        q = max(1, q - 5)
        _log("🔁", f"圖片重試降質（{base_label(wsrv_base)}，q={q}，{content_length / 1024:.0f} KB > 100 KB）：{original_url or wsrv_base} → {modify_image_url(wsrv_base, q, q_param)}")

    return chosen_imgUrl, chosen_q, original_size, final_size


async def optimize_image_quality(client, wsrv_base, article="", category="", records=None, failures=None, attempts=3, lock=None, width=800, fixed_q=None, original_url=""):
    # 優化圖片品質：由 q=75 開始，每輪 -5 直至 q=1，確保最終圖片細過 MAX_IMAGE_BYTES（100 KB）
    # 候選鏈：wsrv 直連失敗（failed / timed out / refused / denied）→ DDG 直連（≤100 KB 先揀）→
    # wsrv+i3.wp.com 組合（wp.com 只收無參數圖片，candidate_wsrv_bases 已自動剝走 query）→
    # i3.wp.com（Photon）直連（繞過 weserv 前端，quality 參數行同一階梯）
    bases = candidate_wsrv_bases(wsrv_base, width)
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

    _photon_match = re.search(r"[?&]url=([^&]+)", wsrv_base)
    photon_base = photon_direct_base(urllib.parse.unquote(_photon_match.group(1)), width) if _photon_match else None

    for idx, base in enumerate(bases):
        last = idx == len(bases) - 1
        result = await _optimize_with_base(
            client,
            base,
            article=article,
            category=category,
            failures=failures if (last and not photon_base) else None,
            attempts=attempts,
            lock=lock,
            fixed_q=fixed_q,
            original_url=original_url,
        )
        if result is not None:
            chosen_imgUrl, chosen_q, original_size, final_size = result
            break
        if not last:
            _log("ℹ️", f"圖片候選 {idx + 1}/{len(bases)}（{base_label(base)}）失敗，改試下一個候選（{base_label(bases[idx + 1])}）：{original_url or base} → {bases[idx + 1]}")

    if chosen_imgUrl is None and fixed_q is None:
        # 第二級（weserv 政策封 DDG 域名，改直連）：DDG 圖片代理回原圖尺寸，淨係 ≤100 KB 先揀
        _ddg_match = re.search(r"[?&]url=([^&]+)", wsrv_base)
        if _ddg_match:
            _ddg_url = DDG_IMAGE_PREFIX + _ddg_match.group(1) + "&f=1&nofb=1"
            try:
                _resp = await client.head(_ddg_url, timeout=15, follow_redirects=True)
                _cl = _safe_int(_resp.headers.get("content-length", 0))
                if _resp.status_code < 400 and _cl and _cl <= MAX_IMAGE_BYTES:
                    chosen_imgUrl, chosen_q, final_size = _ddg_url, 75, _cl
                    original_size = _cl
                    _log("ℹ️", f"圖片候選 DDG 直連成功（{_cl / 1024:.0f} KB）：{original_url or _ddg_url} → {_ddg_url}")
                else:
                    _log("🔁", f"圖片候選 DDG 直連未採用（HTTP {_resp.status_code}，{_cl} bytes）：{original_url or _ddg_url} → {_ddg_url}")
            except Exception as _exc:
                _log("🔁", f"圖片候選 DDG 直連失敗（{type(_exc).__name__}）：{original_url or _ddg_url} → {_ddg_url}")

    if chosen_imgUrl is None and photon_base:
        # 第四級：Photon 直連，繞過 weserv 前端（CI WARP 出口打 weserv 嘅 PoP 拉唔到某些來源主機時用）
        _log("ℹ️", f"圖片候選 {len(bases)}/{len(bases)}（{base_label(bases[-1])}）失敗，改試下一個候選（{base_label(photon_base)}）：{original_url or photon_base} → {photon_base}")
        result = await _optimize_with_base(
            client,
            photon_base,
            article=article,
            category=category,
            failures=failures,
            attempts=attempts,
            lock=lock,
            fixed_q=fixed_q,
            q_param="quality",
            original_url=original_url,
        )
        if result is not None:
            chosen_imgUrl, chosen_q, original_size, final_size = result

    if chosen_imgUrl is None:
        return None

    if original_size:
        _append(records, {
            "url": chosen_imgUrl,
            "original": original_url,
            "article": article or "(未知標題)",
            "category": category or "",
            "original_size": original_size,
            "final_size": final_size,
            "final_q": chosen_q,
        })

    return chosen_imgUrl
