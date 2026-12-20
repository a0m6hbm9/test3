#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""_httpclient ─ 共用 HTTP 客戶端（hishel 快取＋stale-on-error）＋重試抓取＋Jina header。

全部生成腳本（code/<slug>.py）經 template 嘅薄包裝 `_build_client`／`fetch_with_retry`
呼叫呢度，唔好喺單個腳本複製呢套邏輯。
- hishel（RFC 9111）只存 GET／HEAD；POST（如 Cofacts GraphQL）唔入快取靠重試，刻意設計。
- 強制 revalidate（max-age=0, must-revalidate）＋來源故障 stale-on-error 兜底。
- 快取 DB 超過 `HTTP_CACHE_MAX_BYTES`（預設 128 MB）自動輪換重建。
- 每個 eTLD+1（registrable domain／SLD）最多 1 條 active/concurrent TCP 連線，
  優先 HTTP/2 multiplexing（見 research/httpx2_2026-12-19.txt）。
"""
import asyncio
import hashlib
import os
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import timezone
from email.utils import parsedate_to_datetime

import httpx

try:  # 優先 httpx2（2026 年活躍版本），後備 encode/httpx
    import httpx2 as _httpx_mod
except ModuleNotFoundError:  # pragma: no cover - httpx2 未裝時降級 httpx
    _httpx_mod = httpx

# hishel for httpx2（用戶要求切換到 httpx2：from hishel.httpx2 import ...）
try:
    import hishel
    from hishel.httpx2 import AsyncCacheClient, AsyncCacheTransport

    HESHEL_AVAILABLE = True
except Exception:  # pragma: no cover - hishel 未裝嗰陣降級直連
    HESHEL_AVAILABLE = False

# 離線 PSL：唔會喺 runtime 聯網下載 suffix list
_EXTRACTOR = None
try:
    import tldextract

    _EXTRACTOR = tldextract.TLDExtract(
        suffix_list_urls=(),
        include_psl_private_domains=True,
    )
except Exception:  # pragma: no cover - tldextract 未裝時 fallback 到原 host
    _EXTRACTOR = None


def _default_log(icon, message):
    print(f"{icon} {message}", flush=True)


class AlwaysRevalidateTransport(_httpx_mod.AsyncBaseTransport):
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


class StaleOnFailTransport(_httpx_mod.AsyncBaseTransport):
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
            resp = _httpx_mod.Response(status_code=entry.response.status_code, headers=headers, content=body)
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
        except _httpx_mod.HTTPError:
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


def extract_domain_key(request) -> str:
    """提取 eTLD+1 (registrable domain／SLD)，IP / localhost 直接用原 host。"""
    host = (request.url.host or "").lower().rstrip(".")
    if _EXTRACTOR is not None:
        ext = _EXTRACTOR(host)
        if ext.top_domain_under_public_suffix:
            return ext.top_domain_under_public_suffix
    return host


def extract_origin_key(request) -> tuple:
    """對齊 httpcore/httpcore2 內部嘅 Origin 比較邊界：(scheme, host, port)。"""
    scheme = (request.url.scheme or "https").lower()
    host = (request.url.host or "").lower().rstrip(".")
    port = request.url.port or (443 if scheme == "https" else 80)
    return (scheme, host, port)


@dataclass
class _DomainEntry:
    transport: object
    in_flight: int = 0
    evicted: bool = False
    active_origin: object = None
    active_origin_count: int = 0
    origin_cond: object = field(default_factory=asyncio.Condition)


class PerDomainSingleConnTransport(_httpx_mod.AsyncBaseTransport):
    """
    對每個 eTLD+1 (registrable domain／SLD) 強制最多 1 條 active/concurrent TCP 連線，
    優先協商 HTTP/2 multiplexing 多個 streams，並可選用 sticky_origin 減少跨 subdomain 踢線。
    參見 research/httpx2_2026-12-19.txt。
    """

    def __init__(
        self,
        *,
        max_domains: int = 512,
        keepalive_expiry: float | None = 30.0,
        http1: bool = True,
        http2: bool = True,
        sticky_origin: bool = True,
        retries: int = 0,
        verify=True,
    ) -> None:
        self._max_domains = max_domains
        self._keepalive_expiry = keepalive_expiry
        self._http1 = http1
        self._http2 = http2
        self._sticky_origin = sticky_origin
        self._retries = retries
        self._verify = verify

        self._pools: OrderedDict[str, _DomainEntry] = OrderedDict()
        self._lock = asyncio.Lock()

    async def _acquire(self, domain_key: str, origin: tuple) -> _DomainEntry:
        to_close: list = []
        async with self._lock:
            entry = self._pools.get(domain_key)
            if entry is None:
                transport = _httpx_mod.AsyncHTTPTransport(
                    limits=_httpx_mod.Limits(
                        max_connections=1,
                        max_keepalive_connections=1,
                        keepalive_expiry=self._keepalive_expiry,
                    ),
                    http1=self._http1,
                    http2=self._http2,
                    retries=self._retries,
                    verify=self._verify,
                )
                entry = _DomainEntry(transport=transport)
                self._pools[domain_key] = entry
            else:
                self._pools.move_to_end(domain_key)

            entry.in_flight += 1

            while len(self._pools) > self._max_domains:
                _, old_entry = self._pools.popitem(last=False)
                old_entry.evicted = True
                if old_entry.in_flight == 0:
                    to_close.append(old_entry.transport)

        for t in to_close:
            await t.aclose()

        if self._sticky_origin:
            try:
                async with entry.origin_cond:
                    while (
                        entry.active_origin is not None
                        and entry.active_origin != origin
                        and entry.active_origin_count > 0
                    ):
                        await entry.origin_cond.wait()
                    entry.active_origin = origin
                    entry.active_origin_count += 1
            except BaseException:
                await self._release_pool_only(entry)
                raise

        return entry

    async def _release_pool_only(self, entry: _DomainEntry) -> None:
        should_close = False
        async with self._lock:
            entry.in_flight -= 1
            if entry.evicted and entry.in_flight == 0:
                should_close = True
        if should_close:
            await entry.transport.aclose()

    async def _release(self, entry: _DomainEntry, origin: tuple) -> None:
        if self._sticky_origin:
            async with entry.origin_cond:
                entry.active_origin_count -= 1
                if entry.active_origin_count == 0:
                    entry.origin_cond.notify_all()
        await self._release_pool_only(entry)

    async def handle_async_request(self, request):
        domain_key = extract_domain_key(request)
        origin = extract_origin_key(request)
        entry = await self._acquire(domain_key, origin)
        try:
            response = await entry.transport.handle_async_request(request)
        except BaseException:
            await self._release(entry, origin)
            raise

        orig_stream = response.stream
        release = self._release

        class _ReleasingStream(_httpx_mod.AsyncByteStream):
            def __init__(self) -> None:
                self._released = False

            async def __aiter__(self):
                async for chunk in orig_stream:
                    yield chunk

            async def aclose(self) -> None:
                try:
                    await orig_stream.aclose()
                finally:
                    if not self._released:
                        self._released = True
                        await release(entry, origin)

        return _httpx_mod.Response(
            status_code=response.status_code,
            headers=response.headers,
            stream=_ReleasingStream(),
            extensions=response.extensions,
        )

    async def aclose(self) -> None:
        async with self._lock:
            transports = [e.transport for e in self._pools.values()]
            self._pools.clear()
        for t in transports:
            await t.aclose()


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
    """起一個 hishel 快取 client（失敗降級直連並出一次警告）。cache_db_base 係唔連 `.sqlite3` 後綴嘅基底路徑。
    底層 transport 用 PerDomainSingleConnTransport：每個 eTLD+1 最多 1 條 active TCP 連線，
    優先 HTTP/2 multiplexing。
    """
    log_fn = log_fn or _default_log
    if not HESHEL_AVAILABLE:
        _warn_cache_off("hishel 未安裝，今輪無 HTTP 快取（裝返 requirements.txt 即恢復）", log_fn)
        return _httpx_mod.AsyncClient(
            transport=PerDomainSingleConnTransport(http1=True, http2=http2),
            follow_redirects=True, timeout=timeout,
        )
    db_path = cache_db_base + db_suffix + ".sqlite3"
    try:
        rotate_cache_if_oversized(db_path, log_fn)
        storage = hishel.AsyncSqliteStorage(database_path=db_path, default_ttl=86400)
        cache_transport = AsyncCacheTransport(
            next_transport=AlwaysRevalidateTransport(
                PerDomainSingleConnTransport(http1=True, http2=http2)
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
        return _httpx_mod.AsyncClient(
            transport=PerDomainSingleConnTransport(http1=True, http2=http2),
            follow_redirects=True, timeout=timeout,
        )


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
                raise _httpx_mod.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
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
