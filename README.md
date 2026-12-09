# 可轉載中文媒體 RSS 管線

[![Ask DeepWiki](https://deepwiki.com/badge.svg)](https://deepwiki.com/a0m6hbm9/test3)

61 個 Python 腳本，涵蓋 13 個獨立／公民媒體 ＋ 48 個公帑資助公共媒體源（含繁簡／粵語／英文 i18n 變體）（中文版源全部仲喺更新），從網頁（sitemap／混合模式／GraphQL／列表頁／官方 JSON API／WordPress REST API）抓取可全文轉載嘅中文媒體文章，生成 RSS 2.0（`feeds/<slug>.xml`）＋ Markdown 匯總（`feeds/<slug>.md`），每個 feed 上限 100 篇（部分站每輪只提供少量最新文章，以實際抓到為準）、完整全文、圖片全部經 wsrv.nl CDN 化（w=800、webp、q=75 起步每輪 -5 至 q=1，確保每張 ≤100 KB）。MD 同 feed 內嘅圖片一律跟原文網頁排版擺位（頂部圖喺頂、中間圖喺中間），並有每源 SQLite 狀態 DB（`code/output/<slug>.state.sqlite3`）記錄已處理文章，下輪 worker 優先出新文章。每個 MD 淨係收文章內容；各源嘅來源資訊（官方網站、授權條款、轉載條件、公帑聲明、最新文章時間）集中喺 `feeds/README.md` 索引，由 `code/build_index.py` 喺每輪 refresh 結束時生成。

## Feeds 訂閱連結（每輪自動更新）

Actions worker（每 10 分鐘觸發、單 worker 接力）會將最新 feed XML 同 Markdown 檔案 commit 上嚟呢個 repo。下面每個源嘅 XML／MD 連結都係 **blob**（喺 GitHub 網頁直接瀏覽／睇）；想入 RSS reader 訂閱就用下面示範嘅 **raw** 網址格式。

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

**注意**：多數 CC 媒體嘅攝影相、影片同通訊社素材唔受開放授權涵蓋，轉載時預設只轉文字，並保留每篇文末嘅出處＋授權署名尾註（腳本已自動加）。

**公帑公共媒體**（`voachinese.py`、`voacantonese.py`、`rfamandarin.py`、`rfacantonese.py`、`unnews.py`、`rthkch.py`、`rthken.py`、`ptsnews.py`、`nhkworldzh.py`、`nhkenglish.py`、`abcchinese.py`、`abcenglish.py`、`cna.py`、`sbschinese.py`、`sbscantonese.py`、`dwchinese.py`、`dwenglish.py`、`kbschinese.py`、`8world.py`、`bbcchinese.py`、`bbcsimp.py`、`bbcenglish.py`、`tdm.py`、`yna.py`、`titv.py`、`hakkanews.py`、`zaobao.py`、`redants.py`、`bernama.py`、`tvsarawak.py`、`vietnamplus.py`、`nhandan.py`、`sggp.py`、`vovworld.py`、`akp.py`、`appchinese.py`、`rnzchinese.py`、`montsame.py`、`kabar.py`、`uza.py`、`armenpress.py`、`belta.py`、`trtchinese.py`、`apsdz.py`、`shihang.py`、`rri.py`、`swissinfo.py`、`deutschland.py`）：呢 48 個源由公眾／納稅人／政府資助（美國國會 USAGM、聯合國成員國、香港政府、台灣政府、日本收視費、澳洲聯邦政府、德國稅收、韓國收視費、新加坡政府、英國電視牌照費、澳門特區政府、韓國政府、台灣原民會／客委會、新加坡 SPH Media 信託、馬來西亞通訊部、砂拉越州政府、越南國家財政、柬埔寨新聞部、巴基斯坦政府、紐西蘭政府、蒙古國政府、吉爾吉斯／烏茲別克／亞美尼亞／白俄羅斯／阿爾及利亞國家通訊社、土耳其政府、羅馬尼亞國會、瑞士公帑、德國聯邦外交部、世界銀行成員國），因此公眾可以將其內容用於非營利用途；呢類源嘅授權行會加「及公眾」，MD 同 feed 尾註會自動加一條公帑資助聲明行：this media source uses public funds, aka people's money; therefore, people get to use its contents for non-profit use cases.VOA 原創內容屬 public domain（第三方通訊社素材除外）；UN News 文字新聞轉載須註明引自「聯合國網站」；RFA 同 NHK 條款對圖片／音訊／影片有特別限制，所以呢兩個 feed 係純文字。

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

- cron 每 5 分鐘觸發（註冊咗三組等價 cron 行做冗餘，防一組註冊失敗）＋手動 `workflow_dispatch`＋`push` 觸發（只當 `code/**` 或 `refresh.yml` 有變更；排除 `code/output/**`，免得 worker 自己推狀態 DB 又觸發自己變無限 loop）
- `concurrency: rss-refresh`（`cancel-in-progress: false`）保證全 repo 同一時間只有一個 worker 行緊；新觸發嘅會排隊（GitHub 最多留一個候補，再多會自動略過），所以唔會斬斷行到一半嗰輪
- 三層 timeout 層層包住：worker 層 `timeout-minutes: 120`（wide）→ 成輪 step `timeout-minutes: 90`（中）→ 每個腳本 `timeout 600`（窄），邊層卡死都 kill 得返，一定唔會無限 loop

- `GITHUB_TOKEN: ${{ github.token }}` 明設喺 job env（修復：舊版冇定義，令 push 次次 `Invalid username or token` 失敗，feeds 永遠冇更新）
- 每個腳本 `timeout 600`；全部腳本跑完＋`build_index.py` 行完之後先**一次過 commit＋push**（label：`refresh: single upload (all feeds, one per run)`）；push 失敗會自動 `fetch`＋`reset origin/main` 重新 commit 再試（最多 3 次）
- sitemap mode 腳本如果 sitemap 抓唔到文（例如出口 IP 被目標站 Cloudflare 擋），會自動 fallback 用 RSS 攞文單（事實查核實驗室已實測生效）
- 每輪跑晒 61 個腳本（**8 個一批平行執行**提速；每個腳本單次執行 `timeout 600`，一輪為止；任一腳本失敗只出 warning，唔殺成輪）→ 自動 commit＋push `feeds/`（最新 feed XML＋MD 檔案全部上 repo）＋ `code/output/`（每源文章狀態 DB 上 repo；hishel HTTP 快取 DB 已 gitignore，唔入 repo）
- 跑腳本之前會安裝 [Cloudflare WARP](https://developers.cloudflare.com/warp-client/) 並用 `warp-cli` 接上 **MASQUE（QUIC/HTTP3）full-tunnel**，避免 GitHub runner IP reputation 太差被目標網站封鎖；protocol 強制 MASQUE，唔會 fallback 去 WireGuard/Auto，驗證 step（`warp=on`＋MASQUE）失敗會令成個 job 失敗，唔會直連照跑
- Python 優先用 free-threaded `3.14t`

## 睇 feeds 變化（新文章／內容變更）

- Worker 每輪係**一個 commit**（`refresh: single upload (all feeds, one per run)`）：該 commit 嘅 diff 就係嗰輪全部變化 — 綠色 `+` 係新文章／新內容，紅色 `-` 係俾擠出 100 篇上限或者改咗內容嘅文章。喺 repo 嘅 [Commits 頁](https://github.com/a0m6hbm9/test3/commits/main/) 點任何一個 commit 就睇到，或者喺單一檔案度睇 [歷史](https://github.com/a0m6hbm9/test3/commits/main/feeds)。
- 輸出係**確定性**嘅：XML `lastBuildDate` 同 MD「最新文章時間」用最新一篇文章嘅發布時間（唔係生成嗰刻），所以冇新文章又冇內容變更嘅話，檔案一個 byte 都唔會變 → **diff 只會顯示真正嘅變化**，唔會有時間戳噪音。
- rebase 只係搬 commit 嘅歷史位置，唔會產生／消滅 diff；diff 一直都記錄喺每個 commit 入面。

## 內容清理（剔樣板垃圾，廣告搬文末）

- 清理規則統一收喺 [`code/feed_clean.py`](code/feed_clean.py)，三個地方共用同一套：抓取腳本抓完每篇文（`clean_article_html`）、組 feed 之前跨文章剔重複站飾（`dedup_items`）、同一次性遷移工具 [`code/clean_feeds.py`](code/clean_feeds.py)（`python code/clean_feeds.py [slug ...]`，冇參數就清晒全部）。
- 分三級：**junk**（唔屬於文章嘅樣板／系統雜訊，例如 CMS debug 文字、cookie consent、相關新聞縮圖、跨大量文章重複出現嘅站方圖片同標題）直接剔除；**ad**（贊助呼籲、APP 下載、宣傳橫額）**保留但一律搬到文章末尾**（出處署名尾註之前）；其餘照留。
- 跨文章去重門檻可以按來源調（`CROSSDUP_THRESHOLDS`／`TEXT_CROSSDUP_THRESHOLDS`）；廣告圖片同廣告文字有豁免，唔會當站飾誤殺。
- XML 輸出唔做實體轉義：`content:encoded` 由 feedgen 原生 `type="CDATA"`（`lxml.etree.CDATA`）直接輸出 `<![CDATA[...]]>`；`title`／`description` 就由後處理 `unescape_feed_xml` 還原成可讀原文，需要嘅地方都包 CDATA，方便閱讀同索引；冇實體嘅元素原封不動。

## 已知可接受情況（唔係 bug）

- 法庭線首頁間歇 403（hybrid 模式照樣出 10 篇）
- 報導者 34 篇、莽莽 82 篇、沃草 2 篇（sitemap／列表本身存量）
- Cofacts 無圖；inmediahk 嘅 `column_images` 俾來源對機房 IP 回 403（經 wsrv／DDG／wp.com 代理都攞唔到，保留原圖連結），其餘圖片已正常經 wsrv 壓縮
- Annie Lab 部分原圖 gif 曾出現 404（2026-12-09 實測：現時 feed 內圖片全部可達）
- RFA 同 NHK 係純文字 feed（RFA 條款嚴禁圖片；NHK 縮圖被 wsrv.nl 代理 404）
- CNA 嘅 aall.aspx 列表頁一次過畀晒 130＋篇，所以 feed 由最新嗰 100 篇組成
- 澳廣視 TDM 已改用官方 JSON API 接入（`/api/v1.0/news`，全文＋圖片＋日期齊）；RCI 加拿大國際廣播電台中文（React SPA 無 SSR 內容，需 headless browser）、VOA 粵語（403）、RFI／RTI／法國 24 中文（403 WAF）暫時未能接入
- RFA 粵語組已於 2025-06-30 停播（官方告別文），冇得接入
- Cofacts 用 GraphQL POST，RFC 9111 規定 POST 唔 cacheable，所以無 revalidation 統計
- 第十九階段擴展（2026-12）：新增 25 個公帑源（yna、titv、hakkanews、zaobao、redants、bernama、tvsarawak、vietnamplus、nhandan、sggp、vovworld、akp、appchinese、rnzchinese、montsame、kabar、uza、armenpress、belta、trtchinese、apsdz、shihang、rri、swissinfo、deutschland），全部改為**抓網站實際文章頁／站方 API 取全文**，每源上限 100 篇；各列表頁／sitemap 每輪只提供少量最新文章嘅源（yna 20、zaobao／vietnamplus／sggp 依列表存量、redants 約 3、akp 19、bernama 18、appchinese 8、tvsarawak 10、apsdz 10、shihang 7、swissinfo 27）就取該站每輪提供嘅最新文章
- BelTA 白通社：沙盒內首次大量抓取後 chn.belta.by 對出口 IP 暫時全站 503（限流），state DB 已記錄進度，worker 下輪會自動補返；主流程已加空殼過濾，抓取失敗／提取唔到內文嘅文章（標題得 URL、正文空）會剔除，唔會再出垃圾 feed 項，狀態 DB 亦唔會標記已處理，下輪自動重試
- 未接入嘅公帑源及原因：客家電視台 hakkaTV（Vue SPA 無 SSR，config.js 嘅 apibase 為空、挖唔到可用 JSON API）、哈通社 Kazinform 中文（SPA，bundle 內搵唔到 REST 端點）、CTS 華視（403 CloudFront）、RTI 央廣（403 CloudFront）、UNDP（403 Akamai）、AZERTAC 阿新社（403 Cloudflare）、UNESCO（SPA＋API 404）、早報校園 ZBSchools（SPA shell 無 SSR）、RCI 加拿大國際廣播（React SPA 無 SSR）
