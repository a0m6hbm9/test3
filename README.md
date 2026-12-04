# 可轉載中文媒體 RSS 管線

13 個獨立 Python 腳本（＋2 個公帑公共媒體源），從网页（sitemap／混合模式／GraphQL／列表頁）抓取可全文轉載嘅中文媒體文章，生成 RSS 2.0（`feeds/<slug>.xml`）＋ Markdown 匯總（`feeds/<slug>.md`），每個 feed 上限 100 篇、完整全文、圖片全部經 wsrv.nl CDN 化（w=800、webp、q=75 起步每輪 -5 至 q=1，確保每張 ≤100 KB）。

## Feeds 訂閱連結（每輪自動更新）

每 6 小時 Actions worker 會將最新 feed XML 同 Markdown 檔案 commit 上嚟呢個 repo。下面每個源都有 **raw**（直接入 RSS reader 訂閱用）連結；要去 GitHub 網頁睇（blob），就入 [feeds 目錄](https://github.com/a0m6hbm9/test3/blob/main/feeds/) 揀檔案。

| 源 | Feed XML (raw) | Markdown (raw) |
|---|---|---|
| 法庭線 | [XML](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/thewitness.xml) | [MD](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/thewitness.md) |
| 集誌社 | [XML](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/thecollectivehk.xml) | [MD](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/thecollectivehk.md) |
| 事實查核實驗室 | [XML](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/factchecklab.xml) | [MD](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/factchecklab.md) |
| Annie Lab | [XML](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/annielab.xml) | [MD](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/annielab.md) |
| 大城誌 | [XML](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/hkcitycreation.xml) | [MD](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/hkcitycreation.md) |
| 莽莽 | [XML](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/mangmang.xml) | [MD](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/mangmang.md) |
| MyGoPen | [XML](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/mygopen.xml) | [MD](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/mygopen.md) |
| 台灣事實查核中心 | [XML](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/tfc.xml) | [MD](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/tfc.md) |
| Global Voices 中文 | [XML](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/globalvoices.xml) | [MD](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/globalvoices.md) |
| 報導者 | [XML](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/twreporter.xml) | [MD](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/twreporter.md) |
| Cofacts 真的假的 | [XML](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/cofacts.xml) | [MD](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/cofacts.md) |
| 沃草 | [XML](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/watchout.xml) | [MD](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/watchout.md) |
| 香港獨立媒體網 | [XML](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/inmediahk.xml) | [MD](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/inmediahk.md) |
| 美國之音中文網（公帑） | [XML](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/voachinese.xml) | [MD](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/voachinese.md) |
| 聯合國新聞 UN News 中文（公帑） | [XML](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/unnews.xml) | [MD](https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/unnews.md) |

直接用 raw XML 網址入 RSS reader 就得，例如：

```
https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/thewitness.xml
```

## 來源同授權

| 腳本 | 媒體 | 地區 | 授權 | 抓取模式 |
|---|---|---|---|---|
| `thecollectivehk.py` | 集誌社 | 香港 | CC BY | sitemap |
| `thewitness.py` | 法庭線 | 香港 | CC BY | hybrid |
| `factchecklab.py` | 事實查核實驗室 | 香港 | CC BY-ND | sitemap |
| `inmediahk.py` | 香港獨立媒體網 | 香港 | 未見公開授權（轉載前請向該台查詢） | feed |
| `annielab.py` | Annie Lab | 香港／亞洲 | CC BY-ND 4.0 | sitemap |
| `twreporter.py` | 報導者 | 台灣 | CC BY-NC-ND 3.0 TW | hybrid |
| `mangmang.py` | 莽莽 | 離散華人 | CC BY-NC-ND 2.0 | sitemap |
| `mygopen.py` | MyGoPen 麥擱騙 | 台灣 | 公益無償授權 | sitemap |
| `tfc.py` | 台灣事實查核中心 | 台灣 | 非營利轉載 | sitemap |
| `watchout.py` | 沃草 | 台灣 | CC BY-NC-SA 4.0 | list scrape |
| `cofacts.py` | Cofacts 真的假的 | 台灣 | CC BY-SA 4.0（g0v 慣例） | GraphQL |
| `hkcitycreation.py` | 大城誌 | 香港 | CC BY-NC | sitemap |
| `globalvoices.py` | Global Voices 中文 | 國際 | CC BY 3.0 | sitemap |
| `voachinese.py` | 美國之音中文網 | 美國（公帑） | Public domain（僅限 VOA 原創） | list scrape |
| `unnews.py` | 聯合國新聞 UN News 中文 | 聯合國（公帑） | 轉載豁免（須註明引自聯合國網站） | list scrape |

**注意**：多數 CC 媒體嘅攝影相、影片同通訊社素材唔受開放授權涵蓋，轉載時預設只轉文字，並保留每篇文末嘅出處＋授權署名尾註（腳本已自動加）。

**公帑公共媒體**（`voachinese.py`、`unnews.py`）：呢兩個源由公眾資助（美國國會 USAGM／聯合國成員國），內容取自公眾，因此公眾應該能夠使用；呢類源嘅 MD 同 feed 尾註會自動加一條公帑資助聲明行：this platform/media/website is using from the public, therefore the public should & must able to use it。VOA 原創內容屬 public domain（第三方通訊社素材除外）；UN News 文字新聞轉載須註明引自「聯合國網站」。

## 運行

```bash
pip install -r code/requirements.txt
python code/<slug>.py          # 逐個跑
```

每個腳本完全異步（httpx HTTP/2 ＋ asyncio，每條 worker thread 獨立 event loop），喺 free-threaded build（python3.14t，PEP 703/779）會自動開多條 worker。

## HTTP 快取（平價 revalidation）

- [hishel](https://github.com/karpetrosyan/hishel)（RFC 9111 模式）＋ `AsyncSqliteStorage` 內嵌 SQLite 快取（`code/output/<slug>.httpcache*.sqlite3`，每條 worker thread 一個 DB，免鎖競爭）
- 所有回應一律改寫成 `Cache-Control: max-age=0, must-revalidate`（保留 `no-store`）→ 強制每次重用前向 origin 做條件式 revalidate（`If-None-Match`／`If-Modified-Since`），server 回 304 就直接用返快取 body——即係 `always_revalidate` 嘅語義，平＋快＋輕
- `CacheOptions(allow_stale=True, shared=False)`：allow_stale 已開啟；RFC 規定 must-revalidate 回應不得用 stale，所以呢個選項喺呢個組合下係保底性質
- `response.extensions["caching"]` 統計 revalidated／from_cache 次數，執行完會印出

## GitHub Actions worker（`.github/workflows/refresh.yml`）

- cron 每 6 小時觸發＋手動 `workflow_dispatch`
- `concurrency: rss-refresh` 保證全 repo 同一時間只有一個 worker 活著（新一輪會取消舊一輪）
- `timeout-minutes: 350`（明設，低過 GitHub-hosted runner 360 分鐘上限）
- 每輪跑晒 13 個腳本 → 自動 commit＋push `feeds/`（最新 feed XML＋MD 檔案全部上 repo）＋ `code/output/`（hishel SQLite HTTP 快取 DB 一併上 repo，下一個 worker clone 就有暖快取，慳頻寬兼提速）→ 剩返時間瞓 30 分鐘再跑下一輪，直至 330 分鐘 deadline
- 跑腳本之前會安裝 [Cloudflare WARP](https://developers.cloudflare.com/warp-client/) 並用 `warp-cli` 接上 **MASQUE（QUIC/HTTP3）full-tunnel**，避免 GitHub runner IP reputation 太差被目標網站封鎖；protocol 強制 MASQUE，唔會 fallback 去 WireGuard/Auto，連唔上會喺 step status 顯示 failure（job 繼續直連跑）
- Python 優先用 free-threaded `3.14t`

## 已知可接受情況（唔係 bug）

- 法庭線首頁間歇 403（hybrid 模式照樣出 10 篇）
- 報導者 34 篇、莽莽 82 篇、沃草 2 篇（sitemap／列表本身存量）
- Cofacts 同 inmediahk 無圖
- Annie Lab 部分原圖 gif 404
- Cofacts 用 GraphQL POST，RFC 9111 規定 POST 唔 cacheable，所以無 revalidation 統計
