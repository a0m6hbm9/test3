#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""_httpclient ─ 共用 HTTP 客戶端（hishel 快取＋stale-on-error）＋重試抓取＋Jina header。

全部生成腳本（code/<slug>.py）經 template 嘅薄包裝 `_build_client`／`fetch_with_retry`
呼叫呢度，唔好喺單個腳本複製呢套邏輯。
- hishel（RFC 9111）只存 GET／HEAD；POST（如 Cofacts GraphQL）唔入快取靠重試，刻意設計。
- 強制 revalidate（max-age=0, must-revalidate）＋來源故障 stale-on-error 兜底。
- 快取 DB 超過 `HTTP_CACHE_MAX_BYTES`（預設 128 MB）自動輪換重建。
"""
import asyncio
import hashlib
import os
from datetime import timezone
from email.utils import parsedate_to_datetime

import httpx

try:
    import hishel
    from hishel.httpx import AsyncCacheClient, AsyncCacheTransport

    HESHEL_AVAILABLE = True
except Exception:  # pragma: no cover - hishel 未裝嗰陣降級直連
    HESHEL_AVAILABLE = False


def _default_log(icon, message):
    print(f"{icon} {message}", flush=True)


class AlwaysRevalidateTransport(httpx.AsyncBaseTransport):
    def __init__(self, next_transport):
        self.next_transport = next_transport

    async def handle_async_request(self, request):
        response = await self.next_transport.handle_async_request(request)
        cache_control = response.headers.get("Cache-Control", "")
        if "no-store" not in cache_control:
            response.headers["Cache-Control"] = "max-age=0, must-revalidate"
        return response


STALE_FALLBACK_STATUS = (403, 429, 500, 502, 503, 504)


def _http_date_ts(headers):
    # HTTP Date 字串字典序 ≠ 時序（星期名開頭，字符串大細都錯），要解析做 timestamp 先比
    try:
        dt = parsedate_to_datetime(str(headers.get("date", "") or ""))
    except Exception:
        return 0.0
    if dt is None:
        return 0.0
    try:
        return dt.timestamp() if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc).timestamp()
    except Exception:
        return 0.0


def _newest_entry(entries):
    entries = list(entries or ())
    if not entries:
        return None
    return max(entries, key=lambda e: _http_date_ts(e.response.headers))


class StaleOnFailTransport(httpx.AsyncBaseTransport):
    """Serve the newest cached entry when the origin is down, refused, or erroring."""

    def __init__(self, next_transport, storage, on_stale=None):
        self.next_transport = next_transport
        self.storage = storage
        self.on_stale = on_stale

    async def _serve_stale(self, request):
        try:
            key = hashlib.sha256(("RFC " + str(request.url)).encode()).hexdigest()
            entries = [e for e in await self.storage.get_entries(key) if e.request.method == request.method]
            if not entries:
                return None
            entry = _newest_entry(entries)
            chunks = []
            async for chunk in entry.response.stream:
                chunks.append(chunk)
            body = b"".join(chunks)
            headers = [(k.encode(), v.encode()) for k in entry.response.headers for v in entry.response.headers.get_list(k) or []]
            resp = httpx.Response(status_code=entry.response.status_code, headers=headers, content=body)
            resp.extensions["served_stale"] = True
            return resp
        except Exception:
            return None

    def _note_stale(self, request):
        if self.on_stale is not None:
            self.on_stale(request)

    async def handle_async_request(self, request):
        try:
            response = await self.next_transport.handle_async_request(request)
        except httpx.HTTPError:
            stale = await self._serve_stale(request)
            if stale is not None:
                self._note_stale(request)
                return stale
            raise
        if response.status_code in STALE_FALLBACK_STATUS:
            stale = await self._serve_stale(request)
            if stale is not None:
                await response.aclose()
                self._note_stale(request)
                return stale
        return response


_CACHE_WARNED = {"done": False}


def _warn_cache_off(message, log_fn):
    # 每個 process 只出聲一次，唔會俾每條 worker thread 洗版
    if not _CACHE_WARNED["done"]:
        _CACHE_WARNED["done"] = True
        log_fn("⚠️", message)


def rotate_cache_if_oversized(db_path, log_fn):
    """hishel 過期條目唔自動清，DB 會無限大；超過上限就成個輪換重建（內容靠 revalidate 保鮮，刪快取唔影響正確性）。"""
    try:
        limit = int(os.environ.get("HTTP_CACHE_MAX_BYTES", str(128 * 1024 * 1024)))
    except ValueError:
        limit = 128 * 1024 * 1024
    try:
        if limit > 0 and os.path.exists(db_path) and os.path.getsize(db_path) > limit:
            for suffix in ("", "-wal", "-shm"):
                try:
                    os.remove(db_path + suffix)
                except OSError:
                    pass
            log_fn("🧹", f"httpcache 超過 {limit // (1024 * 1024)} MB 已輪換重建：{os.path.basename(db_path)}")
    except Exception:
        pass


def build_client(cache_db_base, db_suffix, timeout, http2, log_fn=None, on_stale=None):
    """起一個 hishel 快取 client（失敗降級直連並出一次警告）。cache_db_base 係唔連 `.sqlite3` 後綴嘅基底路徑。"""
    log_fn = log_fn or _default_log
    if not HESHEL_AVAILABLE:
        _warn_cache_off("hishel 未安裝，今輪無 HTTP 快取（裝返 requirements.txt 即恢復）", log_fn)
        return httpx.AsyncClient(http2=http2, follow_redirects=True, timeout=timeout)
    db_path = cache_db_base + db_suffix + ".sqlite3"
    try:
        rotate_cache_if_oversized(db_path, log_fn)
        storage = hishel.AsyncSqliteStorage(database_path=db_path, default_ttl=86400)
        cache_transport = AsyncCacheTransport(
            next_transport=AlwaysRevalidateTransport(
                httpx.AsyncHTTPTransport(
                    http2=http2,
                    limits=httpx.Limits(max_connections=100, max_keepalive_connections=50),
                )
            ),
            storage=storage,
            rfc=hishel.CacheOptions(allow_stale=True, shared=False),
        )
        return AsyncCacheClient(
            transport=StaleOnFailTransport(cache_transport, storage, on_stale=on_stale),
            timeout=timeout, follow_redirects=True,
        )
    except Exception as exc:
        _warn_cache_off(f"hishel 初始化失敗，今輪無 HTTP 快取：{type(exc).__name__}: {exc}", log_fn)
        return httpx.AsyncClient(http2=http2, follow_redirects=True, timeout=timeout)


_DEFAULT_USER_AGENTS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
)


async def fetch_with_retry(client, url, method="GET", retries=None, max_retries=3,
                           user_agents=(), retry_backoff=2.0, log_fn=None,
                           on_cache_status=None, **kwargs):
    """帶 UA 輪換＋退避重試嘅抓取；403/429/5xx 視為失敗重試；快取狀態經 on_cache_status 回報。"""
    log_fn = log_fn or _default_log
    uas = tuple(user_agents) or _DEFAULT_USER_AGENTS
    last_err = None
    total_attempts = retries if retries is not None else max_retries
    _extra_headers = kwargs.pop("headers", None)
    for attempt in range(1, total_attempts + 1):
        headers = {
            "User-Agent": uas[(attempt - 1) % len(uas)],
            "Accept-Language": "zh-Hant,zh-HK;q=0.9,zh-TW;q=0.8,en;q=0.7",
        }
        if _extra_headers:
            headers.update(_extra_headers)
        try:
            if method == "GET":
                resp = await client.get(url, headers=headers, **kwargs)
            else:
                resp = await client.post(url, headers=headers, **kwargs)
            if resp.status_code in (403, 429, 500, 502, 503, 504, 520, 521, 522, 523, 525):
                raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
            try:
                status = resp.extensions.get("caching")
                if status and on_cache_status is not None:
                    if isinstance(status, dict):
                        revalidated = bool(status.get("revalidated"))
                        from_cache = bool(status.get("from_cache"))
                    else:
                        revalidated = bool(getattr(status, "revalidated", False))
                        from_cache = bool(getattr(status, "from_cache", False))
                    on_cache_status(revalidated, from_cache)
            except Exception:
                pass
            return resp
        except Exception as exc:
            last_err = exc
            if attempt < total_attempts:
                wait = retry_backoff * attempt
                log_fn("🔁", f"第 {attempt}/{total_attempts} 次重試 {url}（{type(exc).__name__}: {exc}），{wait:.0f} 秒後再試")
                await asyncio.sleep(wait)
            else:
                log_fn("🔁", f"第 {attempt}/{total_attempts} 次嘗試失敗，放棄 {url}（{type(exc).__name__}: {exc}）")
    raise last_err


def jina_headers():
    # Jina Reader 匿名由部分機房出口會撞 401；有 key 嗰陣帶 Authorization（環境變數 JINA_API_KEY）
    key = os.environ.get("JINA_API_KEY", "")
    return {"Authorization": "Bearer " + key} if key else None
