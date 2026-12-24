# 可轉載中文媒體 Atom 管線 · Reproducible Chinese Media Atom Pipeline

61 個 Python 腳本，抓取 13 個獨立／公民媒體與 48 個公帑資助公共媒體來源（繁體、簡體、粵語與英文版本）的可全文轉載中文文章，產生 Atom（`feeds/<slug>.xml`）與 Markdown 彙總（`feeds/<slug>.md`），每個 feed 上限 100 篇、含完整全文。圖片經 wsrv.nl 等比例壓縮（不裁剪，w=800、webp，每張 ≤100 KB），位置依原文排版。各來源資訊集中於 [`feeds/README.md`](feeds/README.md) 索引。

61 Python scripts that fetch fully-reproducible Chinese articles from 13 independent/citizen media outlets and 48 publicly funded public-media sources (Traditional, Simplified, Cantonese, and English editions), producing Atom (`feeds/<slug>.xml`) plus Markdown digests (`feeds/<slug>.md`), at most 100 full-text items per feed. Images are proxied through wsrv.nl with proportional scaling only (no cropping, w=800, WebP, ≤100 KB each), placed as in the original pages. Per-source details are collected in the [`feeds/README.md`](feeds/README.md) index.

## Feeds 訂閱連結 · Feed subscriptions (auto-updated)

Actions worker（每 5 分鐘觸發、單一 worker 接力）會將最新 feed XML 與 Markdown 檔案提交到本 repo。下方每個來源的 XML／MD 連結都是 **blob**（可在 GitHub 網頁直接瀏覽）；若要訂閱到 Atom／RSS 閱讀器，請使用下方範例的 **raw** 網址格式。

The Actions worker (every 5 minutes, one worker at a time) commits the latest feed XML and Markdown files to this repo. The XML/MD links below are **blob** links (viewable on GitHub); to subscribe in an Atom/RSS reader, use the **raw** URL format shown below.

| 源 | Feed XML (raw) | Markdown (raw) |
|---|---|---|
| 法庭線 | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/thewitness.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/thewitness.md) |
| 集誌社 | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/thecollectivehk.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/thecollectivehk.md) |
| 事實查核實驗室 | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/factchecklab.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/factchecklab.md) |
| Annie Lab | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/annielab.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/annielab.md) |
| 大城誌 | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/hkcitycreation.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/hkcitycreation.md) |
| 莽莽 | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/mangmang.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/mangmang.md) |
| MyGoPen | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/mygopen.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/mygopen.md) |
| 台灣事實查核中心 | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/tfc.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/tfc.md) |
| Global Voices 中文 | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/globalvoices.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/globalvoices.md) |
| 報導者 | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/twreporter.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/twreporter.md) |
| Cofacts 真的假的 | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/cofacts.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/cofacts.md) |
| 沃草 | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/watchout.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/watchout.md) |
| 香港獨立媒體網 | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/inmediahk.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/inmediahk.md) |
| 美國之音中文網（公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/voachinese.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/voachinese.md) |
| 自由亞洲電台普通話 RFA Mandarin（公帑，純文字） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/rfamandarin.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/rfamandarin.md) |
| 自由亞洲電台粵語 RFA Cantonese（公帑，純文字） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/rfacantonese.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/rfacantonese.md) |
| 聯合國新聞 UN News 中文（公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/unnews.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/unnews.md) |
| 香港電台 RTHK 中文新聞（公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/rthkch.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/rthkch.md) |
| RTHK English News（公帑・i18n 英文版） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/rthken.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/rthken.md) |
| 公視新聞網 PTS News（公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/ptsnews.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/ptsnews.md) |
| NHK WORLD-JAPAN 中文新聞（公帑，純文字） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/nhkworldzh.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/nhkworldzh.md) |
| NHK World Radio Japan News 英文（公帑，純文字） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/nhkenglish.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/nhkenglish.md) |
| ABC 中文（澳洲廣播公司，公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/abcchinese.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/abcchinese.md) |
| ABC News 英文（澳洲公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/abcenglish.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/abcenglish.md) |
| 中央社 CNA（台灣公帑捐助） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/cna.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/cna.md) |
| SBS 中文（澳洲公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/sbschinese.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/sbschinese.md) |
| SBS Cantonese（澳洲公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/sbscantonese.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/sbscantonese.md) |
| 德國之聲中文網（德國公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/dwchinese.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/dwchinese.md) |
| 德國之聲英文 DW English（德國公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/dwenglish.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/dwenglish.md) |
| KBS World 中文（韓國公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/kbschinese.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/kbschinese.md) |
| 8world 新傳媒中文（新加坡政府全資） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/8world.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/8world.md) |
| BBC News 中文・繁體（英國公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/bbcchinese.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/bbcchinese.md) |
| BBC News 中文・簡體（英國公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/bbcsimp.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/bbcsimp.md) |
| BBC News 英文（英國公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/bbcenglish.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/bbcenglish.md) |
| 美國之音粵語網（美國公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/voacantonese.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/voacantonese.md) |
| 澳廣視 TDM 新聞（澳門公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/tdm.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/tdm.md) |
| 韓聯社中文網（韓國公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/yna.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/yna.md) |
| 原視新聞網 TITV（台灣公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/titv.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/titv.md) |
| 客新聞 HakkaNews（台灣公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/hakkanews.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/hakkanews.md) |
| 聯合早報（新加坡公帑資助信託） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/zaobao.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/zaobao.md) |
| 紅螞蟻 RedAnts（新加坡公帑資助信託） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/redants.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/redants.md) |
| 馬新社中文 BERNAMA（馬來西亞公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/bernama.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/bernama.md) |
| 砂拉越 TVS 華語（砂拉越州政府） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/tvsarawak.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/tvsarawak.md) |
| VietnamPlus 中文（越通社） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/vietnamplus.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/vietnamplus.md) |
| 越南人民報網中文（越共中央機關報） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/nhandan.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/nhandan.md) |
| 華文西貢解放日報（胡志明市市委機關報） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/sggp.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/sggp.md) |
| 越南之聲 VOV5 中文（越南公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/vovworld.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/vovworld.md) |
| 柬埔寨新聞社 AKP 中文（柬埔寨新聞部） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/akp.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/akp.md) |
| 巴基斯坦聯合通訊社中文 APP（巴基斯坦公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/appchinese.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/appchinese.md) |
| RNZ 中文（紐西蘭公共廣播） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/rnzchinese.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/rnzchinese.md) |
| 蒙通社 MONTSAME 中文（蒙古國家通訊社） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/montsame.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/montsame.md) |
| 卡巴爾 Kabar 中文（吉爾吉斯國家通訊社） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/kabar.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/kabar.md) |
| 烏通社 UzA 中文（烏茲別克國家通訊社） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/uza.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/uza.md) |
| 亞美尼亞通訊社 ARMENPRESS 中文 | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/armenpress.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/armenpress.md) |
| 白通社 BelTA 中文（白俄羅斯國家通訊社） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/belta.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/belta.md) |
| TRT 中文（土耳其國家公共廣播） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/trtchinese.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/trtchinese.md) |
| 阿爾及利亞新聞社 APS 中文（阿爾及利亞公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/apsdz.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/apsdz.md) |
| 世界銀行中文（跨國政府組織） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/shihang.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/shihang.md) |
| 羅馬尼亞國際廣播 RRI 中文（羅馬尼亞國會公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/rri.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/rri.md) |
| 瑞士資訊 swissinfo.ch 中文（SRG SSR 公帑） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/swissinfo.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/swissinfo.md) |
| deutschland.de 中文版（德國聯邦外交部資助） | [XML](https://github.com/a0m6hbm9/test3/blob/main/feeds/deutschland.xml) | [MD](https://github.com/a0m6hbm9/test3/blob/main/feeds/deutschland.md) |

在 Atom／RSS 閱讀器中直接使用 raw XML 網址即可，例如：

Use the raw XML URL directly in your Atom/RSS reader, for example:

```
https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/thewitness.xml
```

高清版（固定 `w=1200`、`q=75`，檔案較大）：將 slug 加上 `_hd`，例如 `https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/thewitness_hd.xml`（Markdown 版同理改 `.md`）。上方表格連結為省流版（預設）。

HD version (fixed `w=1200`, `q=75`; larger files): append `_hd` to the slug, e.g. `https://raw.githubusercontent.com/a0m6hbm9/test3/main/feeds/thewitness_hd.xml` (same for `.md`). Table links above are the 省流 (data-saver) default.

## 來源與授權 · Sources and licenses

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
| `rfamandarin.py` | 自由亞洲電台普通話 RFA Mandarin | 美國（公帑，USAGM） | 歡迎重用原創文字（嚴禁圖片／音訊／影片，本 feed 純文字） | list scrape |
| `rfacantonese.py` | 自由亞洲電台粵語 RFA Cantonese | 美國（公帑，USAGM） | 歡迎重用原創文字（嚴禁圖片／音訊／影片，本 feed 純文字） | feed |
| `unnews.py` | 聯合國新聞 UN News 中文 | 聯合國（公帑） | 轉載豁免（須註明引自聯合國網站） | list scrape |
| `rthkch.py` | 香港電台 RTHK 中文新聞 | 香港（政府全資部門） | 版權屬 RTHK（MD 附公帑聲明） | sitemap |
| `rthken.py` | RTHK English News（i18n） | 香港（政府全資部門） | 版權屬 RTHK（MD 附公帑聲明） | sitemap |
| `ptsnews.py` | 公視新聞網 PTS News | 台灣（公帑，《公共電視法》） | 版權保留（須註明出處） | sitemap |
| `nhkworldzh.py` | NHK WORLD-JAPAN 中文新聞 | 日本（收視費） | 版權屬 NHK（本 feed 純文字） | sitemap |
| `nhkenglish.py` | NHK World Radio Japan News（English） | 日本（收視費） | 版權屬 NHK（本 feed 純文字） | feed |
| `abcchinese.py` | ABC 中文 | 澳洲（聯邦政府撥款） | 版權保留（須註明出處） | sitemap |
| `abcenglish.py` | ABC News English | 澳洲（聯邦政府撥款） | 版權保留（須註明出處） | feed |
| `cna.py` | 中央社 CNA | 台灣（政府捐助財團法人） | 版權保留（須註明出處） | list scrape |
| `sbschinese.py` | SBS 中文 | 澳洲（聯邦政府依法資助） | 版權保留（須註明出處） | list scrape |
| `sbscantonese.py` | SBS Cantonese | 澳洲（聯邦政府依法資助） | 版權保留（須註明出處） | feed |
| `dwchinese.py` | 德國之聲中文網 | 德國（聯邦及州稅收） | 版權保留（原則上唔准全文轉載） | list scrape |
| `dwenglish.py` | 德國之聲英文 DW English | 德國（聯邦及州稅收） | 版權保留（原則上唔准全文轉載） | feed |
| `kbschinese.py` | KBS World 中文 | 韓國（收視費＋政府出資） | 版權保留（須註明出處） | list scrape |
| `8world.py` | 8world 新傳媒中文 | 新加坡（政府全資擁有） | 版權保留（須註明出處） | list scrape |
| `bbcchinese.py` | BBC News 中文（繁體） | 英國（電視牌照費公帑） | 版權屬 BBC（須註明出處） | feedpage（feed 攞清單＋逐篇抓全文） |
| `bbcsimp.py` | BBC News 中文（簡體） | 英國（電視牌照費公帑） | 版權屬 BBC（須註明出處） | feedpage（feed 攞清單＋逐篇抓全文） |
| `bbcenglish.py` | BBC News English | 英國（電視牌照費公帑） | 版權屬 BBC（須註明出處） | feed |
| `voacantonese.py` | 美國之音粵語網 | 美國（國會撥款公帑） | Public domain（僅限 VOA 原創） | list scrape |
| `tdm.py` | 澳廣視 TDM 新聞 | 澳門（政府主要出資） | 版權保留（須註明出處） | 官方 JSON API（全文＋圖片＋日期） |
| `yna.py` | 韓聯社中文網 | 韓國（法定國家通訊社，公帑） | 版權保留（須註明出處） | list scrape |
| `titv.py` | 原視新聞網 TITV | 台灣（原民會／文化部公帑） | 版權保留（須註明出處） | WordPress REST API ＋ 逐篇抓全文 |
| `hakkanews.py` | 客新聞 HakkaNews | 台灣（客委會公帑基金會） | 版權保留（須註明出處） | list scrape |
| `zaobao.py` | 聯合早報 | 新加坡（SPH Media 信託，公帑資助） | 版權保留（須註明出處） | list scrape |
| `redants.py` | 紅螞蟻 RedAnts | 新加坡（SPH Media 信託，公帑資助） | 版權保留（須註明出處） | list scrape |
| `bernama.py` | 馬新社中文 BERNAMA | 馬來西亞（通訊部公帑） | 版權保留（須註明出處） | list scrape |
| `tvsarawak.py` | 砂拉越 TVS 華語 | 馬來西亞砂拉越（州政府全資） | 版權保留（須註明出處） | list scrape |
| `vietnamplus.py` | VietnamPlus 中文 | 越南（越通社，國家財政） | 版權保留（須註明出處） | list scrape |
| `nhandan.py` | 越南人民報網中文 | 越南（越共中央機關報） | 版權保留（須註明出處） | list scrape |
| `sggp.py` | 華文西貢解放日報 | 越南（胡志明市市委機關報） | 版權保留（須註明出處） | list scrape |
| `vovworld.py` | 越南之聲 VOV5 中文 | 越南（國家廣播電台，公帑） | 版權保留（須註明出處） | list scrape |
| `akp.py` | 柬埔寨新聞社 AKP 中文 | 柬埔寨（新聞部公帑） | 版權保留（須註明出處） | list scrape |
| `appchinese.py` | 巴基斯坦聯合通訊社中文 APP | 巴基斯坦（政府公帑） | 版權保留（須註明出處） | list scrape |
| `rnzchinese.py` | RNZ 中文 | 紐西蘭（Crown Entity 公帑） | 版權保留（RNZ 以 CC BY-NC 授權重用） | list scrape |
| `montsame.py` | 蒙通社 MONTSAME 中文 | 蒙古國（國家通訊社，公帑） | 版權保留（須註明出處） | list scrape |
| `kabar.py` | 卡巴爾 Kabar 中文 | 吉爾吉斯（國家通訊社） | 版權保留（須註明出處） | list scrape |
| `uza.py` | 烏通社 UzA 中文 | 烏茲別克（國家通訊社） | 版權保留（須註明出處） | list scrape |
| `armenpress.py` | 亞美尼亞通訊社 ARMENPRESS 中文 | 亞美尼亞（國有通訊社） | 版權保留（須註明出處） | list scrape |
| `belta.py` | 白通社 BelTA 中文 | 白俄羅斯（國家通訊社，國有） | 版權保留（須註明出處） | list scrape |
| `trtchinese.py` | TRT 中文 | 土耳其（國家公共廣播，公帑） | 版權保留（須註明出處） | list scrape |
| `apsdz.py` | 阿爾及利亞新聞社 APS 中文 | 阿爾及利亞（國家通訊社，公帑） | 版權保留（須註明出處） | list scrape |
| `shihang.py` | 世界銀行中文 | 跨國政府組織（成員國出資） | 版權保留（須註明出處） | list scrape |
| `rri.py` | 羅馬尼亞國際廣播 RRI 中文 | 羅馬尼亞（國會公帑） | 版權保留（須註明出處） | list scrape |
| `swissinfo.py` | 瑞士資訊 swissinfo.ch 中文 | 瑞士（SRG SSR，收視費＋聯邦撥款） | 版權保留（須註明出處） | sitemap（Google News sitemap） |
| `deutschland.py` | deutschland.de 中文版 | 德國（聯邦外交部資助） | 版權保留（須註明出處） | sitemap |

**注意**：多數 CC 媒體的攝影照片、影片與通訊社素材不在開放授權範圍內，轉載時預設只轉文字，並保留每篇文章文末的出處與授權署名（腳本已自動加上）。

**Note:** CC media photos, videos, and wire material are usually outside the open licenses, so reposts default to text only, keeping the per-article source and license attribution footer (added automatically by the scripts).

**公帑公共媒體**（即授權表內標明「及公眾」的 48 個來源）：由公眾／納稅人／政府資助，內容可作非營利重用；每篇文章文末自動附公帑資助聲明：this media source uses public funds, aka people's money; therefore, people get to use its contents for non-profit use cases. VOA 原創屬 public domain（第三方素材除外）；UN News 須註明引自「聯合國網站」；RFA／NHK／UN News 只轉文字。

**Publicly funded media** (the 48 sources marked “and the public” in the license table): funded by the public/taxpayers/governments, so their content may be reused for nonprofit purposes; every article footer carries the funding statement above automatically. VOA originals are public domain (third-party material excluded); UN News must credit the UN website; RFA/NHK/UN News are text-only.

## 執行方式 · How to run

```bash
pip install -r code/requirements.txt
python code/<slug>.py          # 逐個執行 · run one by one
```

每個腳本完全非同步執行（httpx HTTP/2＋多路複用＋asyncio，文章與圖片皆以 `asyncio.gather` 平行處理；每條 worker thread 使用獨立 event loop），GET／HEAD 請求經 hishel 強制 revalidation 快取（見下節）。執行期間會逐篇印出 `⏳ 剩 N 篇待抓` 的 pending 進度。worker 數量自動偵測：free-threaded 建置最多 8 條（可用 `RSS_WORKERS` 覆寫），一般 GIL 建置則對齊可用 CPU 核心數；lxml 在 free-threaded 下會重新啟用 GIL，腳本已抑制該 RuntimeWarning，不要強制 `PYTHON_GIL=0`。本機 RAM 有限時，請一次只執行一個腳本（先以 `MAX_ITEMS=3 python code/<slug>.py` 驗證）。

Each script is fully asynchronous (httpx over HTTP/2 with multiplexing + asyncio; articles and images are processed in parallel via `asyncio.gather`, one event loop per worker thread), and GET/HEAD requests go through the hishel always-revalidate cache (see below). Progress is printed per article (`⏳ N articles remaining`). Worker count is auto-detected: at most 8 threads on free-threaded builds (override with `RSS_WORKERS`), or matched to available CPU cores on regular GIL builds. lxml re-enables the GIL on free-threaded builds; the scripts already suppress that RuntimeWarning — do not force `PYTHON_GIL=0`. On RAM-limited machines, run one script at a time (verify first with `MAX_ITEMS=3 python code/<slug>.py`).

## HTTP 快取 · HTTP cache

- 文章與圖片嘅 GET／HEAD 請求全部經 [hishel](https://github.com/karpetrosyan/hishel) 快取並強制每次 revalidate（`max-age=0, must-revalidate`），304 時直接使用快取內容；快取 DB 在 `code/output/<slug>.httpcache*.sqlite3`（已 gitignore，不入 repo），每條 worker thread 一個。唯一例外係 POST（Cofacts GraphQL）：RFC 9111 唔存 POST 回應，hishel 實測唔會快取佢，靠 fetch retry 處理——係刻意設計，唔係漏咗。
- 來源故障時使用過期快取兜底（stale-on-error）；log 會印出 revalidated／from_cache／stale 次數。hishel 初始化失敗會出警告並降級直連，唔會靜默無快取。
- 快取 DB 超過 `HTTP_CACHE_MAX_BYTES`（預設 128 MB）會自動輪換重建；CI 經 `actions/cache` 跨輪保存 httpcache，唔使每輪冷啟動（key 綁 `_gen.py`／`requirements.txt` hash，code 變咗就換新快取）。
- Articles and images are fetched with GET/HEAD through the [hishel](https://github.com/karpetrosyan/hishel) cache with forced revalidation on every reuse (`max-age=0, must-revalidate`); a 304 reuses the cached body. Cache DBs live in `code/output/<slug>.httpcache*.sqlite3` (gitignored, not committed), one per worker thread. The only exception is POST (Cofacts GraphQL): RFC 9111 does not store POST responses and hishel measurably never caches them, so they rely on fetch retries — by design, not an oversight.
- On origin failure, stale cache is served as a fallback (stale-on-error); logs print revalidated/from_cache/stale counts. A hishel init failure logs a warning and degrades to direct fetch instead of silently running uncached.
- Cache DBs exceeding `HTTP_CACHE_MAX_BYTES` (default 128 MB) rotate and rebuild automatically; CI persists the httpcache across runs via `actions/cache` (keyed on the `_gen.py`/`requirements.txt` hashes), so rounds never start cold.

## 圖片處理 · Image handling (strip transforms, no cropping, proportional scaling)

- 所有圖片先經 `code/rss_imageopt.py` 的 `strip_image_transforms` 還原為原圖 URL：剝走各家 image CDN／虛擬主機的 resize／crop／format 參數與路徑段。支援範圍包括 Cloudinary（upload 轉換段＋fetch 遠端 URL）、Cloudflare Image Resizing（`/cdn-cgi/image/`）、imgix／Fastly／Bunny／Sirv／ImageKit（query 參數＋`tr:` 段）、WordPress Photon（`iN.wp.com`）、Google／Blogger（`=w800-h600`）、Next.js／Vercel／Netlify image optimizer、Statically、Thumbor（含簽名 URL）、wsrv／DuckDuckGo 代理包裝、WP 縮圖後綴（`-1024x683`）、RTHK 尺寸標記（`_L_/_M_/_S_` → `_`；實測剝走後是數倍大的原圖）等。例外：簽名 URL（如 media.rnztools.nz 的 Cloudinary 簽名）簽名涵蓋整段 transform，剝走會回 404，只能保留簽名版。
- Every image first goes through `strip_image_transforms` in `code/rss_imageopt.py`, which restores the original URL by removing resize/crop/format parameters and path segments from all major image CDNs/hosts: Cloudinary (upload transforms + fetch remote URLs), Cloudflare Image Resizing (`/cdn-cgi/image/`), imgix/Fastly/Bunny/Sirv/ImageKit (query parameters + `tr:` segments), WordPress Photon (`iN.wp.com`), Google/Blogger (`=w800-h600`), Next.js/Vercel/Netlify image optimizers, Statically, Thumbor (including signed URLs), wsrv/DuckDuckGo proxy wrappers, WordPress size suffixes (`-1024x683`), and RTHK size markers (`_L_/_M_/_S_` → `_`; measured several times larger originals). Exception: signed URLs (e.g. media.rnztools.nz Cloudinary signatures) cover the whole transform string, so stripping them returns 404 — those keep the signed version.
- 之後一律經 wsrv.nl 等比例縮到 `w=800`（不給 height、不裁剪）＋`trim=1`（剔除純黑／純白邊框，不改變影像語義）＋`output=webp`；品質由 q=75 每輪 −5 降到 q=1，確保每張 ≤100 KB。
- Every image is then served via wsrv.nl with proportional scaling only (`w=800`, no height, no cropping) + `trim=1` (trims pure black/white borders without changing image meaning) + `output=webp`; quality steps down from q=75 by 5 to q=1 so each image stays ≤100 KB.
- wsrv 拿不到原圖（被來源／CDN 阻擋、404 等）時自動走四級後備：wsrv 直連 → wsrv+duckduckgo（wsrv 包 `https://duckduckgo.com/iu/?u=`）→ i0.wp.com 直連（Photon，`quality` 參數行同一品質階梯）→ DuckDuckGo 圖片代理直連（`https://duckduckgo.com/iu/?u=`，直接包原圖 URL）；四級全敗再直接 HEAD 原圖，只有明確 404 才剔除該圖，403／連不上會保留原圖連結（可能只是針對機房 IP 不友善）。舊 `wsrv+i3.wp.com` 組合已移除：wsrv.nl 對 i3.wp.com 回 HTTP 400 `Domain or TLD blocked by policy`。
- When wsrv.nl cannot fetch the original (blocked by the site/CDN, 404, etc.), a four-level fallback runs automatically: wsrv direct → wsrv+duckduckgo (wsrv wrapping `https://duckduckgo.com/iu/?u=`) → i0.wp.com direct (Photon, with the `quality` parameter on the same quality ladder) → DuckDuckGo image proxy direct (`https://duckduckgo.com/iu/?u=`, wrapping the original URL directly). If all four fail, the original is HEAD-checked directly and dropped only on an explicit 404; 403/unreachable keeps the original link (possibly just datacenter-IP hostility). The former `wsrv+i3.wp.com` combination has been removed: wsrv.nl returns HTTP 400 `Domain or TLD blocked by policy` for i3.wp.com.
- 高清版（`_hd`）使用同一套剝 transform 與四級後備鏈，僅改為固定 `w=1200`、`q=75`（不走階梯、不卡 100 KB）；單張高清圖失敗時自動改用省流版同位置的圖片。
- The HD (`_hd`) edition uses the same transform stripping and four-level fallback chain, only with fixed `w=1200` and `q=75` (no quality ladder, no 100 KB cap); any image that fails at HD quality automatically falls back to the data-saver version's image at the same position.

## 架構 · Architecture (modular)

- `code/_gen.py` 是 generator：`TEMPLATE` 共用引擎＋61 個來源的 `CONFIGS`。改共用邏輯請改這裡，再用 `python3 code/_gen.py` 重新產生全部 `<slug>.py`，不要直接改產生出來的檔案。
- `code/_gen.py` is the generator: the shared `TEMPLATE` engine plus `CONFIGS` for all 61 sources. Change shared logic there and regenerate everything with `python3 code/_gen.py`; never hand-edit generated scripts.
- 共用模組：`code/_engine.py`（主流程引擎：文章處理、圖片優化調度、組 feed／Markdown、狀態 DB；每源常數經 `Ctx` 傳入）、`code/feed_clean.py`（內容清理、去重、標題清理、日期解析、畸形 URL 修復）、`code/rss_imageopt.py`（圖片 transform 剝除、wsrv 後備鏈＋DDG/Photon 直連、品質階梯）、`code/_httpclient.py`（hishel 快取客戶端＋重試抓取＋Jina 後備 header）、`code/_concurrency.py`（thread 數量自動偵測）。生成腳本喺運行時由呢啲獨立模組 import 共用函數（九個 mode 嘅 `fetch_items` 實作亦喺 `_engine.py` 參數化），template 只保留每個源嘅設定、`Ctx` 組裝同薄包裝。
- Shared modules: `code/_engine.py` (pipeline engine: article processing, image-optimisation dispatch, feed/Markdown assembly, state DB; per-source constants passed via `Ctx`), `code/feed_clean.py` (cleanup, dedup, title cleaning, date parsing, malformed-URL repair), `code/rss_imageopt.py` (transform stripping, wsrv fallback chain + DDG/Photon direct, quality ladder), `code/_httpclient.py` (hishel cached client + retry fetch + Jina fallback headers), `code/_concurrency.py` (auto-detected thread counts). Generated scripts import these shared modules at runtime (all nine mode `fetch_items` implementations also live parameterised in `_engine.py`); the template keeps only per-source configuration, `Ctx` assembly, and thin wrappers.
- 工具：`code/clean_feeds.py`（遷移清理已產生的 feeds）、`code/build_index.py`（產生 `feeds/README.md` 索引）、`code/scan_blocked_urls.py`（braveblock 廣告 URL 掃描）、`code/validate_feeds.py`（CI commit 前閘門：全部 XML 驗證＋壞檔 revert）。所有寫檔經 `feed_clean.atomic_write_text`（tmp＋fsync＋原子 replace，俾 timeout 殺死都唔會寫壞原檔）。
- Tools: `code/clean_feeds.py` (one-off migration cleanup of generated feeds), `code/build_index.py` (generates the `feeds/README.md` index), `code/scan_blocked_urls.py` (braveblock ad-URL scanner), `code/validate_feeds.py` (pre-commit gate in CI: validates every XML and reverts bad files). All writes go through `feed_clean.atomic_write_text` (tmp file + fsync + atomic replace, so a timeout kill can never corrupt the existing file).
- 回歸測試：`python3 -m unittest discover -s code/tests -v`（`code/tests/test_production.py`、`code/tests/test_braveblock_scan.py`，覆蓋 atomic write、日期解析、cache 輪換、feed 驗證、圖片 log、廣告剔除、braveblock 全 URL 掃描）。
- Regression tests: `python3 -m unittest discover -s code/tests -v` (`code/tests/test_production.py`, `code/tests/test_braveblock_scan.py`, covering atomic writes, date parsing, cache rotation, feed validation, image logs, ad removal, and braveblock all-URL scanning).
- 每個來源的狀態 DB（`code/output/<slug>.state.sqlite3`）有入 repo，記錄已處理文章，下一輪優先產出新文；抓取失敗／空殼文章不標記，會自動重試。
- Each source's state DB (`code/output/<slug>.state.sqlite3`) is committed to the repo, recording processed articles so unseen items come first next round; failed/empty fetches stay unmarked and retry automatically.
- 每個產生的腳本是自足的快照（方便 Actions 逐個平行執行、單一失敗不影響其他），但共用邏輯全部經上述模組重用，不要在單一腳本內複製一份。
- Each generated script is a self-contained snapshot (so Actions can run them in parallel and one failure cannot stop the round), while all shared logic is reused through the modules above — never copy it into a single script.

## GitHub Actions worker（`.github/workflows/refresh.yml`） · GitHub Actions worker

- cron 每 5 分鐘觸發（註冊了三組等價 cron 行做冗餘，避免一組註冊失敗）＋手動 `workflow_dispatch`＋`push` 觸發（只限 `code/**` 或 `refresh.yml` 有變更；排除 `code/output/**`，避免 worker 自推狀態 DB 又觸發自己形成無限迴圈）
- `concurrency: rss-refresh`（`cancel-in-progress: false`）保證整個 repo 同一時間只有一個 worker 在執行；新的觸發會排隊（GitHub 最多保留一個候補，再多會自動略過），所以不會斬斷執行到一半的那一輪
- 三層 timeout 層層包住：worker 層 `timeout-minutes: 120`（寬）→ 整輪 step `timeout-minutes: 90`（中）→ 每個腳本 `timeout 600`（窄），任何一層卡死都能殺掉，不會無限迴圈

- 每個腳本 `timeout 600`；全部腳本跑完＋`build_index.py` 執行完之後才**一次過 commit＋push**（label：`refresh: single upload (all feeds, one per run)`）；push 失敗會自動 `fetch`＋`reset origin/main` 重新 commit 再試（最多 3 次）
- sitemap mode 腳本如果 sitemap 抓不到文章（例如出口 IP 被目標站 Cloudflare 阻擋），會自動 fallback 使用 RSS 取得文章清單（事實查核實驗室已實測有效）
- 每輪跑完 61 個腳本（**8 個一批平行執行**以提速；每腳本單次執行 `timeout 600`，只跑一輪；任一腳本失敗只出 warning，不中斷整輪）→ `code/validate_feeds.py --revert-bad`（驗證全部 XML 合法、每篇有 `pubDate`、省流／高清配對齊全；壞檔 revert 返主線版，唔入 commit）→ 自動 commit＋push `feeds/`（最新 feed XML＋MD 檔案全部上 repo）＋ `code/output/`（每源文章狀態 DB 上 repo；hishel HTTP 快取 DB 已 gitignore，經 `actions/cache` 跨輪保存，不入 repo）
- 執行腳本前會安裝 [Cloudflare WARP](https://developers.cloudflare.com/warp-client/) 並用 `warp-cli` 連上 **MASQUE（QUIC/HTTP3）full-tunnel**，避免 GitHub runner IP reputation 太差被目標網站封鎖；protocol 強制 MASQUE，不會 fallback 到 WireGuard/Auto，驗證 step（`warp=on`＋MASQUE）失敗會令整個 job 失敗，不會直連照跑
- Python 優先使用 free-threaded `3.14t`
- English summary: a single worker runs every 5 minutes (plus manual/push triggers on code changes), batches of 8 scripts in parallel with a 600s per-script timeout inside 90/120-minute outer timeouts, validates every feed (well-formed XML, a pubDate per item, complete data-saver/HD pairs; bad files revert to the main-branch version and never enter the commit), then one commit+push per round (retried 3 times on push failure). Traffic goes through Cloudflare WARP in forced MASQUE mode; if WARP verification fails the job fails rather than running direct. Python prefers free-threaded `3.14t`.

## 查看 feeds 變化 · Tracking feed changes (new/updated articles)

- Worker 每輪是**一個 commit**（`refresh: single upload (all feeds, one per run)`）：該 commit 的 diff 就是那一輪的全部變化 — 綠色 `+` 是新文章／新內容，紅色 `-` 是被擠出 100 篇上限或改了內容的文章。可在 repo 的 [提交紀錄頁](https://github.com/a0m6hbm9/test3/commits/main/) 點任一 commit 查看，或在單一檔案看 [歷史](https://github.com/a0m6hbm9/test3/commits/main/feeds)。
- Each round is **one commit** (`refresh: single upload (all feeds, one per run)`): its diff is the whole round's change — green `+` lines are new/changed content, red `-` lines are articles pushed past the 100-item cap or edited. Open any commit on the [commits page](https://github.com/a0m6hbm9/test3/commits/main/), or a single file's [history](https://github.com/a0m6hbm9/test3/commits/main/feeds).
- 輸出是**確定性**的：XML `lastBuildDate` 與 MD「最新文章時間」用最新一篇文章的發布時間（不是產生當下時間），所以沒有新文章、也沒有內容變更時，檔案一個 byte 都不會變 → **diff 只會顯示真正的變化**，不會有時間戳噪音。
- Output is **deterministic**: XML `lastBuildDate` and the MD “latest article time” use the newest article's publish time (not generation time), so a round with no new or changed articles changes zero bytes — **diffs only ever show real changes**, never timestamp noise.

## 內容清理 · Content cleanup (boilerplate and ads out)

- 清理規則統一收在 [`code/feed_clean.py`](code/feed_clean.py)，三個地方共用同一套：抓取腳本抓完每篇文章後（`clean_article_html`）、組 feed 前跨文章剔除重複站飾（`dedup_items`）、以及一次性遷移工具 [`code/clean_feeds.py`](code/clean_feeds.py)（`python code/clean_feeds.py [slug ...]`，不帶參數即清理全部）。
- Cleaning rules live in one place, [`code/feed_clean.py`](code/feed_clean.py), shared by scrapers (`clean_article_html`), feed assembly (`dedup_items`), and the one-off migration tool [`code/clean_feeds.py`](code/clean_feeds.py) (`python code/clean_feeds.py [slug ...]`, no arguments = all).
- 分類只有 **junk**（不屬於文章的樣板／系統雜訊／廣告）同 **keep**：CMS debug 文字、cookie consent、相關新聞縮圖、跨大量文章重複出現的站方圖片與標題、以及來源網站自家廣告／推廣（贊助呼籲、APP 下載、宣傳橫幅等 house／self-promotion 內容）一律直接剔除。2026-12-22 用戶定版：廣告唔再搬文末保留；舊 feed 遺留嘅 `廣告說明` 分隔線同之後嘅廣告區塊亦會清走。Google 廣告等程式化廣告網絡內容同樣唔入 feed（抽取唔攞廣告位，`clean_article_html` 消毒亦會剝走 script／iframe／`<ins>` 廣告標籤同事件屬性）。
- Only two classes exist: **junk** (boilerplate/system noise/ads that are not part of the article) and **keep**. CMS debug text, cookie consent, related-story thumbnails, site images/headlines repeated across articles, and the source site's own ads/promotions (sponsorship appeals, app promos, promo banners — house/self-promotion) are all dropped. Per the user's 2026-12-22 decision, ads are no longer moved to the article end; legacy `廣告說明` dividers and the ad blocks after them in old feeds are cleaned out too. Programmatic ad-network content (Google Ads etc.) likewise never enters the feeds — extraction skips ad slots and `clean_article_html` sanitisation strips script/iframe/`<ins>` ad tags and event attributes.
- 跨文章去重門檻可按來源調整（`CROSSDUP_THRESHOLDS`／`TEXT_CROSSDUP_THRESHOLDS`）；廣告內容已按 junk 規則先剔走，唔使另設豁免。
- Cross-article dedup thresholds are tunable per source (`CROSSDUP_THRESHOLDS` / `TEXT_CROSSDUP_THRESHOLDS`); ad content is already dropped by the junk rules and needs no exemption.
- XML 輸出不做實體轉義：`content:encoded` 由 feedgen 原生 `type="CDATA"`（`lxml.etree.CDATA`）直接輸出 `<![CDATA[...]]>`；`title`／`description` 由後處理 `unescape_feed_xml` 還原為可讀原文，需要的地方都包 CDATA，方便閱讀與索引；沒有實體的元素原封不動。
- XML output is not entity-escaped: `content:encoded` is emitted directly as `<![CDATA[...]]>` via feedgen's native `type="CDATA"` (`lxml.etree.CDATA`); `title`/`description` are restored to readable text by the `unescape_feed_xml` post-process, wrapped in CDATA where needed; elements without entities are left untouched.
- 文章內重複圖片：同一篇文章裡同一張圖（剝走 transform 後同一 origin，包括不同尺寸版本）只保留第一次出現；產生時（`clean_article_html`）與遷移工具（`clean_feeds`）兩邊都做。
- Duplicate images within an article: the same image (same origin after stripping transforms, across size variants) is kept only at its first occurrence, both at generation (`clean_article_html`) and in the migration tool (`clean_feeds`).
- 標題去源名：`feed_clean.clean_title` 剝走標題裡的源名／媒體名與分類殘留段（例如 CNA 的 `| 政治 | 中央社 CNA`、`| annie lab`、`TRT 中文 - ` 前綴），產生與遷移兩邊共用同一套。
- Source names in titles: `feed_clean.clean_title` strips outlet-name and section leftovers from titles (e.g. CNA's `| 政治 | 中央社 CNA`, `| annie lab`, the `TRT 中文 - ` prefix), shared by generation and migration.
- 空殼／重複文章：主流程與 `clean_feeds` 都會剔除沒有實質內容（無正文、無圖、無摘要）與重複連結的文章；全部剔除時不寫新檔（exit 2）、保留上一輪 feed，狀態 DB 不標記已處理，下一輪自動重試。
- Empty/duplicate articles: both the main pipeline and `clean_feeds` drop contentless shells (no body, no image, no summary) and duplicate-link articles; if everything is dropped, no file is written (exit 2), the previous feed is kept, and the state DB stays unmarked so the next round retries.
- 廣告／追蹤 URL：`code/scan_blocked_urls.py` 用 braveblock（adblock-rust binding）＋指定隱私清單（EasyPrivacy、AdGuard Tracking/URL Tracking/Mail Tracking、uBlock Privacy、AdGuard/uBO URL Tracking Protection、Legitimate URL Shortener，已停用其內置預設清單）掃描全部 feeds 嘅**所有 URL**（XML＋MD，圖片＋非圖片）：圖片 URL 只盤點報告、永遠唔剔除（feed 圖片屬文章內容）；`--apply` 只過濾被 block 嘅**非圖片** URL（正文超連結解包保留文字、裸網址變主機名），文章原文連結永遠唔郁。需 Python 3.11 環境執行，見腳本頂部說明。2026-12-10 全量掃描：圖片 0 blocked、非圖片連結 16 條（DW 追蹤披露網址）已過濾歸零。
- Ad/tracking URLs: `code/scan_blocked_urls.py` scans **every URL** in all feeds (XML + MD, images and non-images) with braveblock (adblock-rust binding) plus the specified privacy lists (EasyPrivacy, AdGuard Tracking/URL Tracking/Mail Tracking, uBlock Privacy, AdGuard/uBO URL Tracking Protection, Legitimate URL Shortener; built-in defaults disabled). Image URLs are report-only and never removed (feed images are article content); `--apply` filters only blocked **non-image** URLs (hyperlinks are unwrapped keeping their text, bare URLs become hostnames); article permalinks are never touched. Needs a Python 3.11 environment (see the script header). Full scan on 2026-12-10: 0 images blocked, 16 non-image links blocked (DW tracking-disclosure URLs) since filtered to zero.

## 注意事項 · Notes

- 法庭線首頁間歇 403（混合模式仍可產出約 10 篇）；報導者約 33 篇、莽莽約 82 篇、沃草約 2 篇，視來源本身存量而定。
- The Witness homepage intermittently returns 403 (hybrid mode still yields ~10 articles); The Reporter ~33, Mangmang ~82, Watchout ~2, depending on each source's own stock.
- Cofacts 無圖（GraphQL 純文字）；inmediahk 部分 `column_images` 對機房 IP 回 403，保留原圖連結，其餘圖片正常經 wsrv。
- Cofacts has no images (GraphQL text only); some inmediahk `column_images` return 403 to datacenter IPs and keep their original links, while the rest go through wsrv normally.
- RFA、NHK、UN News 是純文字 feed（授權限制，只轉文字）。
- RFA, NHK, and UN News are text-only feeds (license restrictions, text only).
- 抓取失敗或擷取不到內文的文章會被剔除（不出空殼）；Belta 等來源會限流，晚一輪會自己補回。
- Articles whose fetch or extraction fails are dropped (no empty shells); sources like BelTA rate-limit, and later rounds refill automatically.
- 未能接入的來源：客家電視台、哈通社、UNESCO、早報校園、RCI（SPA 無 SSR）、CTS、RTI、UNDP、AZERTAC（403）、RFI（403 WAF）等。
- Sources not yet connected: Hakka TV, Kazinform, UNESCO, ZBSchools, RCI (SPA without SSR), CTS, RTI, UNDP, AZERTAC (403), RFI (403 WAF), etc.
