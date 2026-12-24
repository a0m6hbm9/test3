# AGENTS.md

> 語言規則：請永遠用粵語（香港繁體，zh-yue-hk-hant）回覆。由而家開始，請用粵語（香港繁體）講嘢。
> Language rule: Please always speak in lang zh-yue-hk-hant. Please speak in lang zh-yue-hk-hant from now on.
> 文件語言規則：`AGENTS.md` 永遠用粵語（香港繁體，zh-yue-hk-hant）；公開版 `README.md` 永遠雙語並存——繁體中文（台灣，zh-hant-tw）加美式英文（us-en），兩邊內容要對應，唔好改做單一語言；`feeds/README.md` 索引標籤都係咁雙語。

中文媒體 RSS 管線：61 個每源一個嘅 `code/<slug>.py` 抓取腳本，每個寫出
`feeds/<slug>.xml`（RSS 2.0）＋ `feeds/<slug>.md`，上限 100 篇
（`MAX_ITEMS`，每個 `CONFIGS` 入面預設都係 100）。

## 指令

```bash
pip install -r code/requirements.txt
python3 code/<slug>.py                  # 單一源；環境變數：MAX_ITEMS、TIMEOUT、
                                        # MAX_RETRIES、RSS_WORKERS、LOG_FILE
MAX_ITEMS=3 python3 code/<slug>.py      # 平價驗證跑法
python3 code/_gen.py                    # 重新生成全部 61 個源腳本
python3 code/build_index.py             # 重新生成 feeds/README.md 索引
python3 code/clean_feeds.py [slug ...]  # 就地改寫已有 feeds（唔帶參數 = 全部）
python3 -m unittest discover -s code/tests -v  # 回歸測試（喺 code/tests/）
```

每個腳本嘅結束代碼：`0` 成功、`2` 咩都抓唔到（唔寫任何檔）、`130` SIGINT/SIGTERM。

## 編輯模式——陷阱位

- `code/<slug>.py` 源腳本係**生成出嚟嘅，永遠唔好手改**。
  真相來源係 `code/_gen.py`：共用 `TEMPLATE`（全部抓取、快取、組 feed/MD 邏輯）
  ＋每個源嘅 `CONFIGS` 字典＋每種模式嘅 `fetch_items` 區塊
  （`list`、`sitemap`、`feed`、`hybrid`、`feedpage`、`graphql`、`watchout`、
  `tdm`、`wpjson`）。改 `_gen.py`，然之後行 `python3 code/_gen.py`。
  改 template 應該掂到全部 61 個腳本——用 `git diff --stat -- code/` 檢查；
  只掂到一部份即係出錯。
- 共用模組**唔係**生成出嚟嘅，直接改就得，每個腳本運行時都會 import：
  `code/feed_clean.py`（清理規則）、`code/rss_imageopt.py`（wsrv.nl 圖片代理／質素階梯）、
  `code/_concurrency.py`（thread 數偵測）。
- 加一個源 = 喺 `_gen.py` 加一個 `CONFIGS` 入目 → `python3 code/_gen.py`
  → 喺 `.github/workflows/refresh.yml` 嘅 `SCRIPTS=` 加返個 slug
  （要同 `CONFIGS` slugs 一對一）→ 行一次佢 → `python3 code/build_index.py`。
- `CONFIGS` 入面嘅 `license`／`license_note`／`public_fund_note` 會流去
  每篇文章嘅署名尾註同 `feeds/README.md`。改呢啲字眼係法律／內容層面嘅改動，
  唔係純粹執字眼。

## 產出檔——唔好手改

- `feeds/<slug>.xml`、`feeds/<slug>.md`：重新生成嘅產出。應該修返抓取／清理
  程式碼再重跑，唔好直接改呢啲檔。
- `feeds/README.md`：由 `build_index.py` 按 `_gen.CONFIGS` ＋每個 XML 嘅
  最新 `pubDate` 生成。
- `code/output/<slug>.state.sqlite3`：刻意入埋 repo；記錄已處理文章，
  當產出超過 `MAX_ITEMS` 時未處理過嘅優先出
  （圖片失敗嘅文章唔標記已處理，會留返下輪重試）。
- `code/output/*.httpcache*.sqlite3` 同 `*.log`：已 gitignore，淨係本機用，
  可以隨時再生。HTTP 快取係 hishel 強制 revalidation
  （`max-age=0, must-revalidate`），加埋 stale-on-error 後備
  （403/429/5xx 時用返過期快取）——「成功」跑完都可能係食緊舊快取，要睇 log。
- 產出係確定性嘅（`lastBuildDate` 由文章推出、然之後剝走）：冇變化嘅重跑
  應該喺 `feeds/` 度零 diff。用呢個 diff 做 regression 檢查。
- 唔好由 `feeds/` 目錄推斷源清單：入面有過時孤兒檔
  （例如 `eightworld.*`，冇 `CONFIGS` 入目），亦可能落後過 `CONFIGS`
  （例如 `voa*` 而家缺席）。以 `CONFIGS` 為準。

## 內容規則

- 清理規則淨係得一份放喺 `feed_clean.py`：樣板垃圾直接剔走，
  廣告保留但搬去文章末尾（署名尾註之前），跨文章重複出現嘅站方圖片／文字
  按每個源嘅門檻剔走（`CROSSDUP_*`、`TEXT_CROSSDUP_*`）。唔好喺單個腳本入面
  複製呢套邏輯。
- XML 要保持可讀，唔好做實體轉義：`content:encoded` 係 CDATA，
  標題／描述就由 `unescape_feed_xml` 還原。唔好將佢「修」到用 `&lt;` 轉義。
- Template 嘅 `main()` 會按連結去重（留第一篇），寫檔之前剔走冇實質內容嘅
  空殼文章（冇正文、冇圖、連摘要都冇夠 20 字）；全部剔晒就 exit 2 保留舊 feed。
  文章頁抓取失敗絕對唔可以出「標題得 URL、正文空」嘅文章。
- 來源畸形 URL 會確定性修復：雙 scheme 黐連
  （host 後面黐多一個 scheme）同 scheme/port 對調，
  分別喺 `feed_clean.repair_malformed_url` 同 `rss_imageopt.normalize_original_url`
  處理（兩份要保持同步）。來源 HTML 俾 byte 截斷出嚟嘅 U+FFFD 會喺
  `unescape_text_deep` 剝走。只得 `<description>` 有全文 HTML 嘅 feed-mode 源，
  會喺 `process_item` 提升做正文，先行清理同圖片優化。例外：簽名 Cloudinary URL
  （media.rnztools.nz）要保留簽名 transform 段——剝走佢來源會回 404
  （簽名覆蓋成段 transform 字串），所以嗰度 wsrv fallback 去原簽名 URL 係刻意嘅。
- 圖片經 `rss_imageopt.py`：wsrv.nl `w=800,webp`、唔裁剪、等比例縮放，
  質素由 75 每次 −5 降到 1，確保 ≤100 KB；保留 `trim=1`（剔純黑／純白邊框）；
  拎唔到時依次 fallback：wsrv 直連 → wsrv+duckduckgo（wsrv 包
  `https://duckduckgo.com/iu/?u=`）→ i0.wp.com 直連（Photon，`quality` 參數
  行同一品質階梯）→ DuckDuckGo 圖片代理直連（`https://duckduckgo.com/iu/?u=`
  直接包原圖 URL）；舊 `wsrv+i3.wp.com` 候選維持移除（wsrv.nl 回 HTTP 400
  `Domain or TLD blocked by policy`）。有啲 feed 係刻意純文字
  （`CONFIGS` 入面嘅 `no_images`：RFA、NHK）——「修正」篇數偏少或者冇圖之前，
  先睇 README 嘅注意事項一節。
- 雙版本 feeds：現行 `feeds/<slug>.xml/.md` 係「省流」版
  （wsrv w=800、q 75→1 階梯確保 ≤100 KB，唔變）；每輪同時生成「高清」版
  `feeds/<slug>_hd.xml/.md`（固定 w=1200、q=75，唔行階梯、唔卡 100 KB，
  用返同一三級後備鏈；HD 單張失敗就 fallback 返省流版張圖，
  `_merge_hd_fallback`）。HD 會多一輪 HEAD，留意 runtime。
- 片縮圖：如果文章有片、有縮圖／poster、正文提取出嚟冇任何圖，
  就用片縮圖做文章圖，優先過 `og:image`
  （`_video_thumbnail_html` 順序：YouTube iframe → `<video poster>` →
  `og:video:image` → JSON-LD `thumbnailUrl`）。正文已經有圖就乜都唔好加喺前面。
- `code/scan_blocked_urls.py`（braveblock）：只用以下指定清單，並停用 braveblock
  內置預設清單（`include_easylist=False, include_easyprivacy=False`——個 binding
  預設兩樣都係 True）：EasyPrivacy、AdGuard/uBO URL Tracking Protection
  （`adguard-spyware-url`）、AdGuard Tracking Protection（adtidy 3）、
  AdGuard URL Tracking（adtidy 17）、uBlock Privacy（`privacy.txt`）、
  AdGuard Mail Tracking Protection（adtidy 25）、Legitimate URL Shortener
  （adtidy 251）。留意 spyware-url／URL-tracking 兩條主要係 `$removeparam` 規則，
  braveblock 匹配唔會當佢哋做 block。工具要用 Python 3.11
  （braveblock 冇 ≥3.12 嘅 wheel；用 uv 裝，RAM 細嘅機唔好用 cargo build）；
  `--apply` 只剔被 block 嘅圖片，永遠唔郁文章原文連結。而家 feeds 全部掃乾淨（0 blocked）。

## 行同 CI 注意事項

- 結果視乎出口 IP：403/429/503 通常係來源封緊 runner／沙盒 IP，唔係程式 bug。
  CI（`.github/workflows/refresh.yml`）經 Cloudflare WARP MASQUE 出去，
  驗證唔到 `warp=on` 會硬失敗；本機跑冇嗰條隧道。
- CI：單 worker 接力（`concurrency: rss-refresh`，唔 cancel），
  每批 8 個腳本平行行，每個腳本 `timeout 600`，成輪行完先一次過 commit＋push
  `feeds/`＋`code/output/`。單個腳本非零退出只出 warning，唔可以殺成輪。
  Push 觸發只限 `code/**`（排除 `code/output/**`）或者 workflow 本身——
  單改 `feeds/` 唔會觸發。嗰三行重複嘅 5 分鐘 cron 係刻意冗餘。
- 優先用 free-threaded Python `3.14t`（CI fallback 去 `3.13t`）；普通 build 都行得
  （單 worker loop）。Template 入面壓制 lxml GIL `RuntimeWarning` 係刻意嘅——
  唔好強行開 `PYTHON_GIL`。
- 信可執行來源多過散文：`README.md` 同 `.devin/wiki.json` 會落後過 workflow
  嘅腳本數量、批次大小、排程同 commit 規格。同 `_gen.py`、`refresh.yml`、
  `requirements.txt` 有衝突時，以配置為準。
- 本機沙盒 RAM 有限（11 GB 共用機）：本機一次只行一個腳本／測試，
  唔好用 8 workers 平行跑 browser 審計。CI runner RAM 多啲，
  所以嗰度 batch-8 冇問題。

## AGENTS.md 存放規則（2026-12-10 用戶改主意：上傳 GitHub）

- 本檔按用戶 2026-12-10 最新指示**上傳 GitHub 並入 repo 追蹤**（`.gitignore` 已移除
  本檔嘅排除行）。下面 2026-12-10 早段「永遠唔 commit」嘅規則同歷史重寫記錄係
  當時嘅處置同驗證結果，事實保留；由今次 commit 起，本檔重新入 repo，舊歷史
  入面被剔走嘅版本唔會復活。公開文件繼續係 `README.md`（雙語，維持唔變），
  本檔係俾代理睇嘅操作守則，兩邊分工唔變。
- 2026-12-10 已做歷史重寫：用 `git filter-branch --index-filter` 由**全部**
  歷史（`main`＋12 條 `origin/vibe/*`）剔走 `AGENTS.md`，`--prune-empty`
  剪走淨係改過本檔嘅 commit，之後用 `--force-with-lease` 推返上去（`main`
  新 HEAD `cfe986a`）。驗證：`git log --all -- AGENTS.md agents.md` = 0 行、
  `git rev-list --objects --all` 冇 agents.md、每條分支樹都冇本檔。
  本機舊歷史 bundle 已刪。
- 注意：force-push 只換分支指向，GitHub 伺服器上舊 commit 物件可能暫存做
  dangling 直至 GC；要一百 percent purge 可能要開 GitHub Support 工單（2026-12-10 再測舊 SHA 仍回 200，未 purge），
  git 層面做唔到嗰步。
- 今輪 push 用嘅 fine-grained PAT 用完即棄，建議即刻 rotate／revoke（同之前
  一樣，唔好寫入任何檔案）。

## hishel 快取覆蓋（實測結論，唔好再寫「全部請求」）

- 文章／圖片嘅 GET 同 HEAD 全部經 hishel：強制 `max-age=0, must-revalidate`，
  304 就用快取 body；來源 403/429/5xx 或連唔到就用 stale-on-error 兜底。
  圖片最適化嘅 HEAD 檢查同樣入快取，唔會繞過。
- POST 例外：Cofacts GraphQL 係 POST，RFC 9111 唔存 POST 回應，實測
  `from_cache=False`、`stored=False`——靠 `fetch_with_retry`，刻意設計。
- hishel 初始化失敗：log 出警告一次（`_CACHE_WARNED`）先降級直連，唔准靜默。
- 快取 DB 超過 `HTTP_CACHE_MAX_BYTES`（預設 128 MB）會自動輪換重建
  （`_rotate_cache_if_oversized`，喺 `_gen.py` template）。
- CI 經 `actions/cache` 跨輪保存 `code/output/*.httpcache*.sqlite3`
  （key 綁 `_gen.py`／`requirements.txt`／`rss_imageopt.py`／`feed_clean.py`
  hash＋run_id），唔使每輪冷啟動；快取唔入 git。

## 其他生產加固（2026-12-10）

- 所有寫檔經 `feed_clean.atomic_write_text`（pid tmp＋fsync＋`os.replace`＋
  失敗清 tmp）；俾 `timeout 600` 殺死都唔會寫壞原檔。`feeds/*.tmp*` 已 gitignore。
- 冇可信日期嘅文章：`main()` 會印警告數量，唔再靜默出冇 `pubDate` 嘅 item。
- CI commit 前閘門：`python code/validate_feeds.py --revert-bad`——全部 XML
  要合法、每篇有可解析 `pubDate`、省流／高清四檔配對齊全、冇 U+FFFD；
  壞檔 revert 返 `origin/main` 版，唔入 commit。
- `code/requirements.txt` 已加版本上限，唔好放返純 `>=`。
- 回歸測試：`python3 -m unittest discover -s code/tests -v`
  （`code/tests/test_production.py`，8 個測試：atomic write、日期解析、cache 輪換、feed 驗證）。
- 2026-12-10 遠端樹驗證數字：122 XML／6958 篇／6958 pubDate／61 對 `_hd`／
  xml_audit 0 issues；`git ls-files` 同全部歷史都冇 `AGENTS.md`。

## 日期正確性 + 重複圖片審計（2026-12-10 追加）

- NHK 日期 bug 根因：NHK JSON-LD 係 `2026-12-10T10:27:40 JST+0900` 格式，
  `_parse_date` 認唔到，跌落正文日期線 fallback 撞中內文「1996年12月7日被列為世界遺產」。
  已修：`_parse_date` 剝「縮寫+offset」再試 fromisoformat，淨縮寫只認 JST/KST/UTC/GMT；
  `_extract_published` 將 URL 緊湊日期（YYYYMMDD）優先過正文日期線。
- `validate_feeds.py` 新增日期合理性閘門：年份 <2000 或未來 >2 天即 FAIL
  （deutschland 2012 等舊 evergreen 頁係真日期，唔好誤殺，門檻用 2000）。
- 全量日期審計結論：6966 篇 0 無法解析、0 未來日期、MD 日期 vs XML pubDate
  0 缺失／0 超過 1 日偏差（1 日差係時區邊界，正常）。
- 重複圖片審計結論：exact／identity／同 path 唔同 host 三層都係 0 篇；
  blogger `clipboard.jpeg` 係唔同上傳檔名撞名（md5 唔同），唔好用 basename 去重。
  `clean_article_html` 嘅 identity 去重已有回歸測試（`code/tests/test_production.py`，15 測試）。

## 廣告政策（2026-12-10 用戶確認：顯示真廣告 → 2026-12-22 用戶定版：廣告一律剔除）

- **2026-12-22 用戶定版**：廣告／推廣唔屬於文章內容，一律剔除。`classify` 只回
  `junk`／`keep`；`AD_TEXT`／`AD_IMG` 規則而家回 `junk`，`AD_DIVIDER_RE` 只剩
  舊 feed 兼容（`clean_feeds` 清走分隔線同之後區塊）；`build_feed` 唔再生成廣告分隔線。
  `code/tests/test_production.py` 有 `AdRemovedTests` 鎖實新行為。
- 舊政策（2026-12-10 至 2026-12-21，歷史）：真廣告分類做 `ad`、保留並搬文末加
  `AD_DIVIDER`；該政策已取消，唔好還原。
- `junk`（logo、debug、cookie consent、追蹤圖等唔屬於文章內容嘅樣板）照剔。
  跨文章去重而家冇 ad 豁免（廣告已按 junk 規則先剔走）。
- `code/scan_blocked_urls.py`（braveblock）掃**全部 URL**（XML＋MD，圖片＋非圖片）：
  圖片只盤點報告、**永遠唔剔**（顯示真廣告）；`--apply` 只過濾非圖片 URL
  （正文連結解包保留文字、裸網址變主機名），原文連結永遠唔郁。
  2026-12-10 全量掃描：圖片 0 blocked、非圖片 16 條（DW Chartbeat／AT Internet
  追蹤披露網址）已過濾歸零，之後掃描結果維持 0／0。
- 程式化廣告（AdSense 等 JS 載入）在靜態 RSS 抽取入面冇法 snapshot，
  feed 顯示到嘅係來源頁 HTML 入面靜態存在嘅真廣告（house ads、贊助呼籲、APP 宣傳等），
  呢個係現有抽取結果，唔好為咗「顯示廣告」去行 JS 渲染成個廣告網絡。
- 現況數字（2026-12-10，8abbe13 樹）：592 篇文章文末有廣告區塊，XML 同 MD 都係 592 個分隔線；
  分佈喺 cna／twreporter／8world／thecollectivehk／sbschinese／dwchinese／kbschinese 7 個源。

## CDN 化 + alt 政策（2026-12-10 追加）

- 圖片 CDN 化（wsrv）喺 CI 對約 38 個源係 0%：weserv 某些 PoP 拉唔到 CNA／DW／BBC 等
  來源 CDN（CI log：wsrv 全線 403，沙盒直連 wsrv 就 200，似 PoP 出口俾來源封）。
  已加第四級後備：Photon（i3.wp.com）直連，`w`＋`quality` 行同一階梯
  （`rss_imageopt.photon_direct_base`／`optimize_image_quality` 尾段），
  HD fallback 嘅 CDN 標記同步認 i3.wp.com。下輪 CI 睇 log 嘅
  「圖片優化完成：共 N 張，M 張經 wsrv」同 label `i3.wp.com-direct` 驗證覆蓋率。
- 冇 alt 嘅圖**唔好加字**：MD 生成唔再 fallback「圖片」二字（空 alt `![](url)`）；
  XML 側本來就只喺有 alt 先寫 alt 屬性，唔郁。`clean_feeds` 遷移會將舊 MD 嘅
  `![圖片](...)` 轉做空 alt。注意：clean_feeds 全量遷移後要跑 parity 審計——
  cofacts 曾經出現 MD 行級 substance 判斷剔走 4 篇但 XML 冇剔嘅不對稱，
  已還原 cofacts MD；再全量遷移前先抽樣睇 diff。

## Jina 後備（2026-12-10 追加，Belta 503 解法）

- 來源封機房／CI 出口（Belta `chn.belta.by` 連續多輪 HTTP 503）嗰陣，LIST 模式同
  文章頁都有 Jina Reader 後備（`https://r.jina.ai/<url>`，經 hishel 快取）：
  列表抽 markdown 連結、文章用 `Title:`／`Published Time:` 頭資訊＋markdown 轉簡易 HTML。
  淨係直連失敗先行，`JINA_FALLBACK=0` 可停用；Jina 呼叫只試一次（`retries=1`），
  同一主機直連連敗 3 次後跳過直連直行 Jina，防 CI 600 秒逾時。
- 後備生成嘅內容同直連走同一清理／圖片 CDN 化管線，日期用 Jina Published Time
  （同之前 Belta 一次性遷移用嘅值一致，唔會 flip-flop）。
- CI 出口匿名打 Jina 撞過 401（2026-12-10 實測）；有 Jina API key 嗰陣 set
  環境變數 `JINA_API_KEY` 就會帶 Authorization header，冇 key 行為不變。
- `markitdown` 評估結論（2026-12-12）：**唔引入**。管線核心係 HTML
  （Atom `content type="html"`、消毒層、圖片 CDN 優化逐張 log 全部行 HTML），
  markitdown 係檔案（PDF/Office/HTML）轉 MD，會繞過圖片 src 改寫控制同空 alt 政策，
  仲要加 pdfminer/mammoth 等重量級依賴；現有 `_jina_md_to_html`（MD→HTML）同
  `build_markdown`（HTML→MD）已經雙向覆蓋同有測試。

## 圖片處理 log（2026-12-11 追加）

- 每張圖嘅處理過程要 print 出嚟（stdout＋LOG_FILE）：開始試（🖼️ 原圖 URL＋文章標題）、
  每次重試／降質（🔁 原圖 → CDN 候選 URL）、失敗（⚠️ 原圖＋CDN 候選 URL）、
  成功（✅ 原圖 → 揀中嘅 CDN URL）、剔除（❌ 原圖 404）、保留原圖（⚠️ 所有候選失敗）。
  省流／高清兩輪都印，靠「（省流）／（高清）」後綴分開。候選失敗探測（🔍）要帶 URL。

## 共用模組抽取（2026-12-11 第一階段）

- 已抽去獨立模組、所有生成腳本運行時 import：`_httpclient`（hishel 工廠＋
  stale-on-error＋cache 輪換＋`fetch_with_retry`＋`jina_headers`）、
  `feed_clean.parse_date`（別名 `_parse_date`）、`feed_clean.og_text`、
  `feed_clean.absolutize_url`、`feed_clean.img_identity`（template 舊
  `_image_identity` 已刪，統一用呢個）；`rss_imageopt` 嘅 `repair_malformed_url`
  重複複製已刪，改 import `feed_clean` 嗰份（得一份，唔使兩邊同步）。
- 第二階段已完成（2026-12-12）：`main`／`process_item`／
  `optimize_item_images`（含 `process_img`）／`build_feed`／`build_markdown`／
  state 讀寫／文章頁抓取鏈全部抽去 `code/_engine.py`，per-script 常數同狀態
  由 template 組裝成 `Ctx` 傳入（集合欄位同 template 全域係同一批物件）。
  Template 而家淨係：常數、CTX 組裝、status 計數膠水、薄包裝（同名函數
  轉呼叫 `_engine`）。九個 mode 嘅 `fetch_items` 實作亦已全數抽去 `_engine.py`
  做參數化函數（`fetch_feed`／`fetch_wpjson`／`fetch_cofacts`／`fetch_tdm`／
  `fetch_sitemap`／`fetch_hybrid`／`fetch_watchout`／`fetch_list`，feedpage 共用
  feed 嗰個），生成腳本嘅 mode 區塊淨係常數＋一行 delegate。改共用邏輯：
  改 `_engine.py`／`feed_clean.py`／`rss_imageopt.py`／`_httpclient.py`，
  唔使 regen 61 個腳本（運行時 import）；改 template 薄包裝／delegate 先要
  行 `_gen.py` regen。

## Atom 化＋消毒＋favicon＋8world 摘要（2026-12-12）

- Feed 格式由 RSS 2.0 轉 Atom（檔名維持 `<slug>.xml`，訂閱 URL 唔變）：
  `build_feed` 用 `atom_str`，feed `<updated>` = 最新文章時間（`latest_pub`，
  deterministic），entry `<updated>` 經 state DB 嘅 `entry_meta` hash 偵測：
  內容冇變就用返記低時刻，變咗先 bump 做發現變更嗰刻。唔好用產生當下時間
  做 feed updated（會破壞 deterministic 零 diff）。
- Atom `<content type="html">` 由 feedgen 做 XML 轉義，唔好再行
  `unescape_feed_xml` 後處理嗰套（嗰套係 RSS 時期嘅可讀性處理）。
- 消毒：`feed_clean._sanitize_body`（ammonia 等價嘅 Python 版）喺
  `clean_article_html` 入口剝走 script/iframe/object/form/style/svg 等標籤、
  `<ins>` 廣告標籤、on* 事件屬性、style 屬性，`javascript:` 連結中和。
  工具（validate/clean_feeds/scan/build_index）全部雙格式兼容 Atom＋RSS 過渡。
- 廣告政策收窄：只顯示來源網站自家 house／self-promotion 廣告（分類 `ad` 搬文末保留）；
  Google 等程式化廣告網絡內容唔入 feed（抽取跳過廣告位＋消毒層剝走）。
- Favicon：Atom `<icon>` 用 `rss_imageopt.favicon_url`（DDG ip3 CDN：
  `https://external-content.duckduckgo.com/ip3/{FQDN}.ico`），`feeds/README.md`
  每個來源標題前亦有同一 favicon。MD 文章檔唔加 favicon（唔係 feed metadata）。
- 8world AI 摘要：`_engine._extract_content_html` 喺 slug=8world 嗰陣先由
  `summary-panel-native-language` 抽中文摘要（英文 In Brief 唔要），
  格式（2026-12-12 用戶定版）：「摘要：」做前綴＋摘要內容＋
  「本摘要由AI辅助生成，仅供参考」放摘要段尾＋`<hr/>`（MD 顯示做 `---`）先係正文。
  冇 widget 就唔加任何嘢。直連同 Jina 兩條路共用 `_8world_summary_parts`。
- 文章更新時間：`_engine.extract_updated` 由來源抽（meta `article:modified_time`／
  `og:updated_time`、JSON-LD `dateModified`、`modified` time 元素），
  存 `item["source_updated"]`；`compute_entry_updates` 以來源值做 Atom `updated`
  基準，內容變先 bump 做發現時刻，永遠保障 `updated >= published`。
  `extract_published` 嘅 JSON-LD `datePublished` 已提升到 `<time>` 之前
  （`@graph` 遞迴揾，`_ldjson_values`）。
- 全量審計修復（2026-12-12）：`clean_article_html` 剔同一文章入面逐字重複嘅段落
  （≥30 字，留第一次）；MD 文章標題由 `##` 改用 `###`（`clean_feeds` 同步認舊 `##`
  並遷移做 `###`，`feeds/README.md` 來源標題維持 `##`）；`_jina_md_to_html` 處理空文字／帶 title／非 http 連結、
  剔單連結短段（導航殘留）同重複塊；`validate_feeds` 新增 `updated < published`
  即 FAIL 閘門。正文有圖就唔加縮圖嗰條（video thumbnail／og:image 淨係
  `"<img" not in body` 先入）維持不變，有回歸測試鎖實。

## 全量審計修復（2026-12-13）

- `_engine.strip_title_suffix` 傳咗字面 `"ctx.slug"`（第二階段抽取引用錯誤），
  `feed_clean._TITLE_RULES` 逐源標題規則全部失效（`nhkenglish`／`trtchinese` 前綴殘留實證）；
  已改 `ctx.slug`。改共用邏輯時注意呢類「引號包咗變數名」嘅假傳參。
- `feed_clean._sanitize_body` 加固：paired 標籤迭代剝到定點；未閉合 script/style
  吞到段尾；孤兒危險標籤（svg/iframe/object…）清走；href/src 經 entity 解碼＋
  剝空白控制字元後先檢測 scheme，未加引號／`&#106;avascript:`／tab 撈亂版全部中和。
- `process_item` 文章頁抽唔到內文嗰陣唔再用空內容洗走列表內容（淨攞標題／日期）；
  `optimize_item_images` HEAD 後備 UA 空集合保護；counters 讀寫改防禦式 `.get`
  （bare `Ctx` 唔再 KeyError 變「圖片處理異常」）。
- `rss_imageopt.modify_image_url` 用 `parse_qsl(keep_blank_values=True)` 保返 wsrv
  `we`（唔放大）旗；舊碼靠 `replace("n=-1&w=800")` 補，只補到省流版、HD `w=1200`
  版本旗遺失（會放大細圖）。兩處探測重試唔再喺最後一次失敗後 sleep；
  `_httpclient.fetch_with_retry` 同步（＋stale 揀最新條目改解析 HTTP Date，
  唔好用字串字典序——星期名開頭嗰種比法係錯）。
- `build_index.latest_pub` 加 ISO8601 fallback：Atom 日期 RFC2822 parser 解唔到，
  曾令 `feeds/README.md` 61 個源全部「未知（尚未生成）」。
- `validate_feeds` 新閘門：Atom 缺 `<icon>`、缺 entry `<id>`、重複連結／id、
  MD `###` 標題數 ≠ Atom 篇數，全部 FAIL（現行 122 檔全過）。
- Template `_item` 補返 `source_updated` 參數（同 `_engine.make_item` 簽名同步）＋ regen
  （61 檔只改嗰兩行）；清走 4 個未用 import（`_engine` time／unescape_feed_xml／
  strip_image_transforms、`feed_clean` timedelta）。
- `asyncio.gather` 三處（圖片處理／worker／watchout）全部有 semaphore 限流，保留；
  `fetch_watchout` 補返 exception log（之前靜默丟棄）。回歸測試 81 個（新增 19 個）。

## 50 篇上限＋分類頁＋CDATA＋MD 圖說（2026-12-13 追加）

- 每個 feed（省流／高清兩個版本）上限由 100 篇收窄做 **50 篇**：61 個 `CONFIGS`
  嘅 `default_items` 全部改 50（template `MAX_ITEMS` 預設跟住變），`_engine.Ctx`
  預設同步；`validate_feeds` 新增 >50 篇即 FAIL 閘門（轉型期舊檔由 revert-bad
  處理，CI 嗰步係 warning-only，唔會殺成輪）。
- 8world 只收 `www.8world.com`：`_engine._drop_vibes_items` 按 host 硬剔
  `vibes.8world.com`（list 模式本來已有 `vibes` exclude keyword，雙重保險）；
  分類頁補齊 `realtime`、`singapore`、`southeast-asia`。
- 分類頁覆蓋：ptsnews（category 4／1／7）、rthkch（latest-news／local／greater-china）
  係 sitemap 模式，加咗 `list_urls`；`fetch_sitemap` 新增 `list_urls` 補充參數
  （sitemap 排前面，分類頁補充未收錄嘅，經 `_collect_list_links`），template
  `SITEMAP_LIST_URLS` delegate 同步。其他 sitemap 源 `list_urls` 預設空、行為不變。
- Atom `content`／`summary`／`title` 轉 CDATA：`_engine._atom_cdata` 喺 `run()`
  寫檔前還原一次 feedgen 轉義再包 CDATA（payload 內 `]]>` 拆段），raw XML 直接
  讀到中文＋HTML，解析結果不變；`clean_feeds` 本來已識處理 CDATA 段。
- MD 圖片 alt 顯示（跨 GitHub／GitLab／Codeberg／Forgejo）：有 alt 嘅圖改出
  HTML `<div align="center"><img src alt></div>`＋可見圖說
  `<p align="center"><em>alt</em></p>`；冇 alt 維持 `![](url)` 空 alt（唔 invent）。
  只用 div／p／img／em＋align，唔用 figure／figcaption／class／id／style（GitHub
  會剝嗰啲，Ghost `kg-*` class 嗰套搬唔過嚟；最差情況平台剝走 align，圖同圖說照顯示）。
  `clean_feeds` 同步識 HTML 圖行＋圖說行（去重／junk／ad 分類同 MD 語法行一致），
  遷移舊 `![alt](url)` 嗰陣同步轉 HTML＋圖說行（冪等，再跑唔會疊圖說）。
- 回歸測試 91 個（新增 10 個）。

## abcchinese 後備＋sitemap Jina 後備＋61 源分類審計（2026-12-13 再追加）

- `abcchinese` 由 sitemap 模式改 list 模式（`https://www.abc.net.au/news/chinese`）：
  佢嘅 `sitemap-index.xml.gz` 喺 CI 出口俾 ABC 回 403（2026-12-13 CI log 實證），
  保留咗 100 篇舊檔過唔到 50 篇閘門；list 模式有 `fetch_list` 嘅 Jina 後備＋
  文章頁 Jina 後備，分類頁本身就係 ABC 中文版聚合頁。
- `_engine._load_sitemap` 加 Jina 後備：直連失敗（403/429/5xx）嗰陣經
  `r.jina.ai` 拎返 sitemap 文字抽 `<loc>`（`.xml.gz` 二進位抽唔到就照舊 raise）；
  `thecollectivehk` 本機煙霧跑實證直連 403 → Jina 救返。`JINA_FALLBACK=0` 可停用。
- 61 源分類覆蓋全表審計（`/tmp/opencode/category_audit.txt`，唔入 repo）：
  28 個聚合模式源（sitemap 15、feed 7、feedpage 2、graphql/wpjson/tdm/watchout 各 1）
  嘅單一聚合端點本身包含全部分類文章；33 個 list/hybrid 源全部有 ≥1 條
  分類或聚合列表頁（單 URL 嗰批如 cna `aall`、belta `all_news`、dw/yna 首頁
  列表本身就係全分類聚合），冇空缺列表頁。

## Jina blob 圖＋原生廣告 widget 段落（2026-12-13 追加三）

- `_engine._jina_md_to_html` 圖片要驗 scheme：Jina 拎懶加載圖會出
  `blob:http://localhost/...` 假 URL（RRI 全量審計實證 1878 張，入 feed 即爛圖兼
  同文重複），而家 `blob:`／`data:` 直接剔，`//` 補 `https:`。
- `feed_clean.clean_article_html` 新增 `_is_ad_widget_block`：段落連結全部指向
  廣告網絡（taboola/outbrain/mgid/revcontent/content.ad）或單連結＋CTA 結尾
  （Learn More/Shop Now）嘅原生廣告 widget 段落直接剔走（Zaobao 實證混入
  Taboola/Blissy 段落）；唔搬文末（嗰啲係程式化廣告，唔係來源 house ad）。

## XML 圖說（2026-12-13 追加四）

- Atom `content` 入面有 alt 嘅圖都加可見圖說：`_engine._xml_img_captions` 喺
  `build_feed` 序列化嗰刻做（唔郁 `content_html`，entry hash 同 MD 都唔受影響、
  MD 唔會出兩次圖說），寫法同 MD 一致（跨 GitHub/GitLab/Codeberg/Forgejo/Bitbucket
  HTML：`<p align="center"><img alt></p>` 後跟 `<p align="center"><em>alt</em></p>`；
  裸圖包 `<div align="center">`）。冇 alt／非 http(s) 圖唔加，唔 invent；
  同文重複 alt（圖 alt=標題嗰種）圖說只出一次，XML 同 MD 兩邊同步去重；
  alt 同正文已有段落逐字相同（圖 alt=標題而正文首段又係標題）嗰陣圖說唔出。

## 導航連結列殘留（2026-12-13 追加五）

- `feed_clean.clean_article_html` 新增 `_is_nav_link_block`：成段淨係兩個以上
  連結＋分隔符（頂多加短標籤如 `Edition:`）嘅段落係頁眉導航殘留（8world 實證：
  `8world/vibes/SO YOUNG` 連結列混入正文），直接剔走；帶正文文字嘅段落保留。
  文章層面嘅 vibes 過濾係 `_engine._drop_vibes_items` 按 host 剔成篇文章，兩層分開。
- 8world 文末相關新聞標題群剔除（`clean_article_html`，淨 8world）：正文後接
  連續 ≥3 行「短（≤45 字）＋無句號收尾」段落（純標題文字段或純圖段且 alt 即標題），
  成群剔走；得一兩行、完整句子段、alt 係完整句子嘅結尾相唔郁。

## 雙版本 50/100＋XML 展開／MD 一行＋tags＋頁尾（2026-12-13 追加六）

- 雙版本：生成上限改返 100 篇行晒成個管線，寫檔分兩套——主版
  `<slug>.xml/.md`（＋`_hd`）只寫頭 50 篇（訂閱 URL 唔變），`_100` 版
  （`<slug>_100.xml/.md`、`_100_hd`）寫全 100 篇；`run()` 嘅 `_write_set`
  統一處理；`validate_feeds` 上限按版本分（主版 50、`_100` 版 100）；
  `build_index` 訂閱行加 `_100` 連結。`clean_feeds` 遷移範圍維持主版路徑，
  `_100` 版由 CI 每輪重新生成。
- XML 側格式化：`_engine._expand_html_blocks` 喺 `build_feed` 序列化展開
  block 標籤（逐行＋深度縮排，inline 內容唔拆）；MD 側收縮：圖片 HTML
  `<div><img></div>`＋圖說 `<p><em>` 同行一行，`clean_feeds` 同步識組合行
  （保留一行、冪等），舊 `![alt](url)` 遷移都係一行版。
- Tags：來源有俾先用——feed `<category>`／Atom `<category term>`／RDF
  `dc:subject`、文章頁 meta keywords／`article:tag`＋JSON-LD `keywords`
  （`extract_tags`，只喺本來要抓文章頁嗰陣順手抽，唔為 tags 額外抓頁）、
  WP API categories/tags ID 經 endpoint 批量解析名（`_wp_term_names`，
  titv 嘅 `_fields` 已加拎 categories/tags）。輸出：Atom `<category term>`、
  MD meta 行 `標籤：ａ、ｂ`；冇標籤就唔加（唔 invent）。
- 頁尾：`attribution_footer` 去晒 emoji（📄⚖️🏛️），文字改為出處＋授權＋
  公帑聲明＋「自動轉載程式整理…以原文為準…版權歸來源及權利人所有」；
  MD 頁尾行同步加強；`feed_clean` 頁尾分界標記新舊兩種寫法都認。
- 片縮圖維持：正文冇圖先用（YouTube iframe→poster→og:video:image→
  JSON-LD thumbnailUrl→og:image），置頂放正文最前，有測試鎖「有圖唔用」。回歸測試 117 個。

## 列表零命中 Jina 後備＋Jina 文章日期回推（2026-12-13 追加七）

- `fetch_list`／`fetch_hybrid` 嘅列表頁直連回 200 但零命中（Cloudflare 挑戰頁，
  連 anchor 都冇嗰種）嗰陣行 Jina 後備重抽連結——AKP 全站俾挑戰頁實證
  （本機＋CI 都係，直連唔會 raise exception，舊邏輯永遠唔觸發後備）。
- `_fetch_article_via_jina` 冇 Published Time 嗰陣用 `extract_published` 喺正文
  日期線回推發布日期（VOA 經 Jina 文章常態冇日期，之前會出冇 published 嘅文章，
  俾 validator 成批 revert 連 `_100` 檔一齊刪走）。

## Wayback 第三層後備＋Jina 重試（2026-12-13 追加八）

- 直連＋Jina 都死嗰陣（CI 出口匿名打 Jina 撞 401 實證，AKP/VOA 兩源連續靠舊檔）：
  `fetch_list`／`fetch_hybrid` 列表頁行 Wayback（archive.org）最接近快照抽連結，
  `fetch_article_page` 行 Wayback 文章快照（解析同直連共用 `_parse_article_soup`）；
  `ARCHIVE_FALLBACK=0` 可停用。列表零命中後備觸發條件收緊：淨係任何來源都零 href
  先行 Wayback（Jina 只回重複連結嗰陣唔行，費事嘥時間）。
- Jina 呼叫重試由 1 次加到 2 次（列表連結／文章／sitemap 三處；8world 摘要嗰次
  有 25 秒硬上限維持 1 次）。長遠最穩係喺 CI repo secret 加 `JINA_API_KEY`
  （程式碼已支援，`_httpclient.jina_headers`），唔使同匿名配額搏鬥。

## 無日期文章直接剔走（2026-12-13 追加九）

- `run()` 喺組 feed 前剔走冇可信發布日期（`published` 為 None 或 naive）嘅文章，
  唔 mark processed 留返下輪重試；全部都冇日期就 exit 2 保留舊 feed。
  之前係出無 `published` 嘅 entry 再俾 validator 成批 revert（連 `_100` 檔一齊刪），
  剔一兩篇好過成個源唔更新（VOA 經 Jina 數字 URL 短訊實例）。

## 作者抽取＋標籤尾置＋`_50` 命名（2026-12-13 追加十）

- 作者（`_engine.extract_author`）：og/meta author → JSON-LD Person 作者
  （Organization 跳過）→ itemprop author；Jina 標頭 `Author:` 都讀。
  直連同 Watchout 文章頁共用；冇資料就留空，唔 invent（RTHK 頁面冇結構化作者）。
- MD 標籤移到文章尾（頁尾行之前），唔再喺頂部 meta；`clean_feeds` 遷移舊檔
  嗰陣會將 meta 入面嘅 `標籤：` 段抽出搬去尾。
- 主版檔名改 `_50`：`<slug>_50.xml/.md`（＋`_hd`）= 50 篇版，`<slug>_100*` = 100 篇版，
  244 個主版檔已 `git mv` 改名；template 輸出路徑、`build_index` 訂閱連結、
  `latest_pub`（先揾 `_50` 檔）同步。舊 `<slug>.xml` 訂閱 URL 會轉址到 `_50`
  （新檔名），注意通知訂閱者更新連結。

## 新媒體擴充 22 源＋分類補齊（2026-12-13 追加十一，任務檔 `TASKS.md`）

- 對照 `research/media_2026_12_23.txt`（表格一 63＋表格二 6）：新增 21 源
  （`ptstaigi hakkatv ctsnews rtinews fhbs voh kinmennews matsunews mediaselangor
  vietnampictorial bacninhnews quangninhnews thainguyennews kazinform sputnikzh
  rtchina rfichinese rcichinese tvbrics unescozh undpzh`；irnazh 試過但 CI 零產出已剔），CONFIGS 61 → 82，
  每個 probe 直連／Jina／Wayback 三層＋煙霧驗證有可信日期先入；排除 8 個
  （ZBSchools 單一題材、Shinmin／VNA 係 SPA＋同現有源重複、AZERTAC／Pars Today／
  UNA-OIC／WAM／SPA 技術上抽唔到文章流，證據喺 `TASKS.md`）。
- `ctsnews`／`tvbrics` 沙盒出口俾 WAF／DDoS-Guard 擋，CI 首輪驗證：
  ctsnews 出 23 篇、tvbrics 出 2 篇（量低但有效，保留）；`irnazh` CI 同沙盒一樣
  零產出（直連空殼＋Jina 422＋Wayback 429，唯一後備鏈斷晒），已剔除，
  CONFIGS 最終 82 源。
- 現有源分類補齊 21 個（VOA 中／粵、YNA、DW、UN News 議題頁、UzA、MONTSAME、
  APP、SGGP、Nhan Dan、VietnamPlus、HakkaNews、Zaobao、Bernama、TVS、Kabar、
  APS、World Bank、VOV、SBS 生活、RedAnts、TRT 文化欄）：全部用站內導航實證 URL。
- RTI 陷阱：`sitemap.xml` 係 2025-09-20 靜態舊檔（225 篇 6 位 pid 舊文）唔更新，
  改用 `newslist?cid=1..6`（7 位 pid 新文，日期正確）。
- 順手通用修正（有測試，135 → 142）：sitemap `<loc>` 實體解碼（`_extract_sitemap_entries`
  用 `html.unescape`）；`feed_clean.parse_date` 認數字中文日期「2026年12月13日」
  （以前只認中文月份）；scope 日期 regex 補數字月份；`extract_published` 加
  「發布日期」標籤日期、結構化日期守衛（<2000 epoch／未來 >2 日跳過，TV BRICS
  datePublished=1970 實證）、日期線未來守衛、h2/h3 標題 scope（250 字窗）；
  SPA 空殼保護：og:title == og:site_name 又無日期又短正文 → 清空 body 行 Jina
  （Hakka TV 實證）；`absolutize_url` 守衛畸形 IPv6 href（bernama 經 Jina 實證，
  以前會殺成個腳本）。

## 來源樣板殘留清理（2026-12-16 追加十二）

- 全量「同 feed 跨文章重複段落」審計揪到嘅來源樣板，已逐個加精準規則（全部有回歸測試）：
  `belta` 首頁列表前綴（h1/h2 前 ≥5 條 `belta.by` 連結就切）、`rcichinese` Jina 黐喺
  署名行後嘅其他文章段落（有「adaptation en chinois par」就切；冇就用 TEXT_CROSSDUP
  10 篇／35%）、`hakkanews`／`rnzchinese` 文末相關卡 rail（連續 ≥2 張圖＋圖說先剔）、
  `rnzchinese` 翻譯回饋 callout＋`© RNZ, original at`＋`Link:` 行、`rfacantonese`
  「關於亞洲事實查核實驗室」盒、`ptstaigi` mangled DOCTYPE 殘留段（全域 junk）。
- `_pick_content_node`：專用正文 class（`article__body`／`cms-body`／`zce-content-body`／
  `article-body`）優先過舊「候選取最長」；vietnamplus 之前 max 揀到 `main`，正文尾黐晒
  相關文章標題＋摘要。`_clean_soup_for_content` 亦會剔 `article-relate`／
  `box-related-news`／`data-source=related-news` 盒。
- 注意：crossdup 門檻按每輪抓取篇數計（ratio），煙霧跑 `MAX_ITEMS=4` 唔會觸發
  rcichinese 嘅 10 篇門檻，要 100 篇或 clean_feeds 遷移先見到效果。
- 第二階段（同日）：`shihang` 純 URL 導航行、VOA 中英文「敏感內容」遮罩佔位字同分享列、`vovworld` 留言表、`undpzh` 文末英文新聞稿全文（TEXT_CROSSDUP 3 篇／50%）、`sbschinese` AD_TEXT pattern typo（「請登上的 SBS」永遠唔中）都已修；純 URL 段落係全域 junk（`^(?:https?://\S+\s*)+$`）。審計仍有 twreporter／sbschinese／dwchinese 廣告同 BBC 翻譯聲明、RRI 版權聲明、RNZ 共用插圖——全部係政策保留，唔好當 bug 再修。

## plaintext／CDATA 邊界（2026-12-16 追加十三）

- `_amp_is_ambiguous` 只認「完整實體名＋分號」同 legacy（可無分號）實體；
  `?x=1&lang=zh-hant`、`&shortvideo=1` 呢類 query 參數保持裸 `&`（以前用全表前綴
  誤判，tdm 實證）。`&amp;copy;` 咁樣真係會構成 character reference 嘅先保留 `&amp;`。
- HTML 屬性值同時有 `"` 同 `'` 冇合法裸引號寫法：呢類 alt 文字搬做可見 `<em>` 圖說、
  剔走 alt（rthken／sbschinese／rcichinese／unnews 實證）；alt 同現有 `<em>` 圖說
  逐字相同都剔 alt。`clean_article_html` 出口、`_xml_img_captions`、`build_markdown`
  三處一致。
- MD 純文字（標題／作者／標籤／正文行）用 `feed_clean.plaintext_md_text()`：
  唔 escape `<`（cofacts「<6000 #」實證），只保留似實體嘅 `&`；HTML 圖行照用
  `plaintext_html`（屬性要引號轉義）。`clean_feeds` MD 遷移同步。
- 全量遷移後 XML CDATA 內實體 0、MD 實體 0；XML 屬性值（`<link href>`／
  `<category term>`）嘅 `&amp;` 係 XML 規格必需，唔好當 bug。

## 移除 Photon（i3.wp.com）＋DDG 域名改 duckduckgo.com（2026-12-21）

- 用戶實證：`wsrv.nl/?...&url=https%3A%2F%2Fi3.wp.com%2F...` 回 HTTP 400
  `{"status":"error","code":400,"message":"Domain or TLD blocked by policy"}`；
  `wsrv+i3.wp.com` 同 Photon（`i3.wp.com`）直連已全面移除，唔再接受。
  `rss_imageopt.py` 只保留 wsrv 直連 → DDG 直連兩級；`photon_direct_base`、
  `WP_PROXY_HOST`、`base_label` 嘅 `i3.wp.com-direct`、`optimize_image_quality`
  尾段 Photon 區塊同 `PhotonFallbackTests` 全部刪走；`docs`／`_gen.py` 說明文字
  同步改，82 個生成腳本已 regen（只改 docstring）。
- DDG 圖片代理前綴改做 `https://duckduckgo.com/iu/?u=`（唔再用
  `external-content.duckduckgo.com/iu/`）；favicon 用嘅 `ip3` CDN 唔受影響。
- `feed_clean.strip_legacy_photon`／`strip_legacy_photon_in_html`：舊 feed 入面
  殘留嘅 `https://i3.wp.com/<host>/<path>` 還原做 `https://<host>/<path>`（丟走
  Photon query、保留簽名 path），`real_src` 同 `clean_feeds.py` MD/XML 遷移共用；
  rnzchinese `_hd.md` 兩條舊 URL 已遷移，現時 feeds/ 0 個 `i3.wp.com`。
- `_engine.py` HD fallback 嘅 CDN 標記只認 `wsrv.nl`／`weserv`（唔再認 i3.wp.com）。
- 回歸測試 236 個（新增 `LegacyPhotonMigrationTests` 4 個）；`validate_feeds`
  328 XML／18032 篇 ALL OK；本地跑 82 個腳本 77 成功、5 個源級 exit 2
  （belta／ctsnews／rnzchinese／rtinews／tvbrics，保留舊檔）；mygopen 煙霧跑
  exit 0、7 張圖全成功、log 0 次 i3.wp.com／wsrv 400。

## 圖片候選鏈改四級：wsrv → wsrv+duckduckgo → i0.wp.com → DDG 直連（2026-12-21 追加）

- 用戶定版圖片 CDN 嘗試鏈：`wsrv` → 失敗／拒絕／denied → `wsrv+duckduckgo`
  （wsrv 包 `https://duckduckgo.com/iu/?u=`）→ `i0.wp.com`（Photon 直連，
  `quality` 參數行同一品質階梯）→ `https://duckduckgo.com/iu/?u=` 直連。
  `i3.wp.com` 維持禁用（wsrv.nl 政策 400）；`candidate_wsrv_bases` 而家回
  `[wsrv, wsrv+DDG, i0.wp.com]` 三個 base，DDG 直連喺 `optimize_image_quality`
  最後一級（省流 ≤100 KB 先揀；高清 fixed_q 唔卡 100 KB）。
- `base_label`：`wsrv`／`wsrv+DDG`（睇 wsrv `url=` 參數解碼後係咪
  `duckduckgo.com/iu/?u=` 開頭）／`i0.wp.com-direct`；DDG 直連階段獨立 log
  「DDG 直連」。
- `_engine.py` HD fallback CDN 標記同步認 `i0.wp.com`、`duckduckgo.com/iu`，
  唔好淨係認 wsrv/weserv（否則 HD 走 i0／DDG 成功都會俾人換返省流版）。
- `_gen.py` 文件字串同 README（雙語）／AGENTS 同步更新，82 個生成腳本已 regen
  （只改 docstring）。測試 239 個 OK（新增候選鏈順序、wsrv+DDG 第二、
  i0.wp.com 第三、DDG 直連第四測試）。

## 全量清理非文章區塊（2026-12-24 追加）

- 用戶要求全量清除 82 個源（`_50`／`_50_hd`／`_100`／`_100_hd` 同 MD）唔屬於文章內容／
  上下文嘅區塊：相關新聞、站方樣板、頁尾、導航、推廣、殘留 placeholder、廣告；
  XML／MD 兩邊一致。全部規則喺共用 `feed_clean.py`（XML／生成）同 `clean_feeds.py`
  （MD 遷移）兩邊同步實作。
- 通用規則：`_trim_related_tail` 認 exact markers（相關報道／相關報導／相关阅读／
  延伸閱讀／`★`／`☆` 前綴／heading prefix），容許同一 `<p>` marker 後黐標題文字；
  有非 junk substantive 正文（≥20 字＋句末標點）就只剔 marker 段，否則位置
  ≥15% 就由 marker 剪尾。跨文章標題比對高精確度規則全域生效；形態式標題群／圖卡群
  剪尾只限 `_TAIL_TRIM_SLUGS`；`_STRONG_TAIL_SLUGS = {"mygopen", "hakkanews"}`。
- 逐源精準規則：`twreporter` 文末 `-w400`／`-mobile` 圖卡群（≥2 張連 `<em>` 標題／
  摘要整群剪，尾端 orphan 卡圖跳過）；`unescozh` `small_fixed`＋`<em>` 雜誌 rail、
  文末組織樣板段／`更多信息：`／rights declaration／WhatsApp 段剪走（聯絡資料保留）；
  `rtinews` `listimg/.../small` 卡群同尾相關標題剪走（`listimg/.../LIST` 正文主圖保留）；
  `rcichinese` 有 `adaptation en chinois par` 由署名行起切，冇署名就用
  `tail_duplicate_texts`（跨文重複 ≥30 字、有篇 ≥0.9 尾／有篇 <0.85 中段、排除
  `照片：` credit）只喺尾部 occurrence 剔，summary 同步清；
  `hkcitycreation` `相關報道：` 行有正文後續只剔 marker、冇正文位置 ≥15% 剪尾；
  `rthken` `_{3,}` 底線殘留清理；`vietnampictorial` `（完）` 保留句子剪之後卡群，
  冇 `（完）` 用跨文標題／尾端連續 `IMG+<em>` 卡群剪（`_trim_vietnampictorial_related`
  同 MD `_trim_md_vietnam_cards`）；`nhandan` 文末摘要←標題←日期←縮圖卡剪走；
  `abcchinese` 文末英文 topic 尾列剪走。
- `clean_feeds._trim_md_tail`：非 `_TAIL_TRIM_SLUGS`／非 strong slug 遇到跨文相關標題
  就即刻由該標題剪，唔好再向上掃前面正文圖（`<em>` 圖說）而吞圖（hkcitycreation
  entry 79 實證：5 張正文圖要保留）。
- `clean_feeds._clean_article_lines` 廣告說明偵測修正：只有純廣告說明行（可帶 ⚠️／
  粗體／引用符號，≤180 字）先觸發 `_ad_tail` 截尾；Jina 全頁噪聲將廣告說明黐入正文
  長行（matsunews 50／100 實證）只剔該行，唔可以截走後面正文（原本 5 篇變空殼被 drop）。
- 必須保留（唔好誤刪）：8world AI 摘要標籤、bbcsimp／bbcchinese 翻譯聲明、redants
  列點正文、cna 編輯署名、圖說／案件編號、sggp 餐廳地址、`tfc` `原文：`、`rri` 作者
  日期署名、`nhkenglish` 作者署名、照片來源 credit、`kazinform` `Фото:`、`uza`
  `每周摘要`、`hakkanews` 參考資料連結、`abcchinese` 英文圖說、unescozh 聯絡資料。
- 空殼策略：乾淨後 substance drop（XML／MD 一致）；`has_substance` 唔用同標題相同
  summary 救援；MD `標籤：` metadata 必須保留。
- 2026-12-24 驗證：測試 248 個 OK（新增 `FullCleanup20261224Tests` 8 個）；
  全量 `clean_feeds.py` 656 檔跑完 0 警告；`validate_feeds.py` 328 XML／17866 篇
  ALL OK；`audit_clean.py` 重複尾 block 只剩 5 個源 13 行正常正文（無樣板殘留）。
