# 可轉載中文媒體 RSS 管線

[![Ask DeepWiki](https://deepwiki.com/badge.svg)](https://deepwiki.com/a0m6hbm9/test3)

61 個 Python 腳本，抓取 13 個獨立／公民媒體＋48 個公帑資助公共媒體源（繁簡／粵語／英文版本）嘅可全文轉載中文文章，生成 RSS 2.0（`feeds/<slug>.xml`）＋ Markdown 匯總（`feeds/<slug>.md`），每個 feed 上限 100 篇、完整全文。圖片經 wsrv.nl 等比例壓縮（唔裁剪，w=800、webp，每張 ≤100 KB），位置跟原文排版。各源來源資訊集中喺 [`feeds/README.md`](feeds/README.md) 索引。

## Feeds 訂閱連結（每輪自動更新）

Actions worker（每 5 分鐘觸發、單 worker 接力）會將最新 feed XML 同 Markdown 檔案 commit 上嚟呢個 repo。下面每個源嘅 XML／MD 連結都係 **blob**（喺 GitHub 網頁直接瀏覽／睇）；想入 RSS reader 訂閱就用下面示範嘅 **raw** 網址格式。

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

**公帑公共媒體**（即授權表入面標明「及公眾」嗰 48 個源）：由公眾／納稅人／政府資助，內容可作非營利重用；每篇文末自動附公帑資助聲明：this media source uses public funds, aka people's money; therefore, people get to use its contents for non-profit use cases. VOA 原創屬 public domain（第三方素材除外）；UN News 須註明引自「聯合國網站」；RFA／NHK／UN News 只轉文字。

## 運行

```bash
pip install -r code/requirements.txt
python code/<slug>.py          # 逐個跑
```

每個腳本完全異步（httpx HTTP/2＋多路復用＋asyncio，文章同圖片都用 `asyncio.gather` 並行；每條 worker thread 獨立 event loop），全部請求經 hishel 強制 revalidation 快取（見下節）。執行期間會逐篇印 `⏳ 剩 N 篇待抓` pending 進度。worker 數自動偵測：free-threaded build 最多 8 條（可用 `RSS_WORKERS` 覆蓋），一般 GIL build 就對齊可用 CPU 核心數；lxml 喺 free-threaded 下會重新啟用 GIL，腳本已壓制嗰個 RuntimeWarning，唔好強制 `PYTHON_GIL=0`。本機 RAM 有限時請一次只行一個腳本（`MAX_ITEMS=3 python code/<slug>.py` 先驗證）。

## HTTP 快取

- 全部請求經 [hishel](https://github.com/karpetrosyan/hishel) 快取並強制每次 revalidate（`max-age=0, must-revalidate`），304 直接用快取內容；快取 DB 喺 `code/output/<slug>.httpcache*.sqlite3`（已 gitignore，唔入 repo），每條 worker thread 一個。
- 來源故障時會用過期快取兜底（stale-on-error）；log 會印出 revalidated／from_cache／stale 次數。

## 圖片處理（剝 transform、唔裁剪、等比例壓縮）

- 所有圖片先經 `code/rss_imageopt.py` 嘅 `strip_image_transforms` 還原做原圖 URL：剝走各家 image CDN／虛擬主機嘅 resize／crop／format 參數同路徑段。支援範圍包括 Cloudinary（upload 轉換段＋fetch 遠端 URL）、Cloudflare Image Resizing（`/cdn-cgi/image/`）、imgix／Fastly／Bunny／Sirv／ImageKit（query 參數＋`tr:` 段）、WordPress Photon（`iN.wp.com`）、Google／Blogger（`=w800-h600`）、Next.js／Vercel／Netlify image optimizer、Statically、Thumbor（含簽名 URL）、wsrv／DuckDuckGo 代理包裝、WP 縮圖後綴（`-1024x683`）、RTHK 尺寸標記（`_L_/_M_/_S_` → `_`；實測剝走後係幾倍大嘅原圖）等。例外：簽名 URL（如 media.rnztools.nz 嘅 Cloudinary 簽名）簽名覆蓋成段 transform，剝走會 404，只好保留簽名版。
- 之後一律經 wsrv.nl 等比例縮到 `w=800`（唔畀 height、唔裁剪）＋`trim=1`（剔純黑／純白邊框，唔改變影像語義）＋`output=webp`；質素由 q=75 每輪 −5 降到 q=1，確保每張 ≤100 KB。
- wsrv 拎唔到原圖（被來源／CDN 擋、404 等）時自動行三級後備：wsrv 直連 → wsrv＋DuckDuckGo 圖片代理 → wsrv＋i3.wp.com（只收冇 query 參數嘅 URL，參數會先剝走）；三級全敗再直接 HEAD 原圖，只有明確 404 先剔除張圖，403／連唔到會保留原圖連結（可能只係對機房 IP 唔友善）。

## 架構（模組化）

- `code/_gen.py` 係 generator：`TEMPLATE` 共用引擎＋61 個源嘅 `CONFIGS`。改共用邏輯改呢度再 `python3 code/_gen.py` 重新生成全部 `<slug>.py`，唔好直接改生成檔。
- 共用模組：`code/feed_clean.py`（內容清理、去重、標題清理、畸形 URL 修復）、`code/rss_imageopt.py`（圖片 transform 剝除、wsrv 三級後備鏈、質素階梯）。
- 工具：`code/clean_feeds.py`（遷移清理已生成 feeds）、`code/build_index.py`（生成 `feeds/README.md` 索引）、`code/scan_blocked_urls.py`（braveblock 廣告 URL 掃描）。
- 每源狀態 DB（`code/output/<slug>.state.sqlite3`）有入 repo，記錄已處理文章，下輪優先出新文；抓取失敗／空殼文章唔標記，會自動重試。
- 每個生成腳本係自足快照（方便 Actions 逐個平行跑、單個失敗唔影響其他），但共用邏輯全部經上述模組 reuse，唔好喺單個 script 入面複製一份。

## GitHub Actions worker（`.github/workflows/refresh.yml`）

- cron 每 5 分鐘觸發（註冊咗三組等價 cron 行做冗餘，防一組註冊失敗）＋手動 `workflow_dispatch`＋`push` 觸發（只當 `code/**` 或 `refresh.yml` 有變更；排除 `code/output/**`，免得 worker 自己推狀態 DB 又觸發自己變無限 loop）
- `concurrency: rss-refresh`（`cancel-in-progress: false`）保證全 repo 同一時間只有一個 worker 行緊；新觸發嘅會排隊（GitHub 最多留一個候補，再多會自動略過），所以唔會斬斷行到一半嗰輪
- 三層 timeout 層層包住：worker 層 `timeout-minutes: 120`（wide）→ 成輪 step `timeout-minutes: 90`（中）→ 每個腳本 `timeout 600`（窄），邊層卡死都 kill 得返，一定唔會無限 loop

- 每個腳本 `timeout 600`；全部腳本跑完＋`build_index.py` 行完之後先**一次過 commit＋push**（label：`refresh: single upload (all feeds, one per run)`）；push 失敗會自動 `fetch`＋`reset origin/main` 重新 commit 再試（最多 3 次）
- sitemap mode 腳本如果 sitemap 抓唔到文（例如出口 IP 被目標站 Cloudflare 擋），會自動 fallback 用 RSS 攞文單（事實查核實驗室已實測生效）
- 每輪跑晒 61 個腳本（**8 個一批平行執行**提速；每個腳本單次執行 `timeout 600`，一輪為止；任一腳本失敗只出 warning，唔殺成輪）→ 自動 commit＋push `feeds/`（最新 feed XML＋MD 檔案全部上 repo）＋ `code/output/`（每源文章狀態 DB 上 repo；hishel HTTP 快取 DB 已 gitignore，唔入 repo）
- 跑腳本之前會安裝 [Cloudflare WARP](https://developers.cloudflare.com/warp-client/) 並用 `warp-cli` 接上 **MASQUE（QUIC/HTTP3）full-tunnel**，避免 GitHub runner IP reputation 太差被目標網站封鎖；protocol 強制 MASQUE，唔會 fallback 去 WireGuard/Auto，驗證 step（`warp=on`＋MASQUE）失敗會令成個 job 失敗，唔會直連照跑
- Python 優先用 free-threaded `3.14t`

## 睇 feeds 變化（新文章／內容變更）

- Worker 每輪係**一個 commit**（`refresh: single upload (all feeds, one per run)`）：該 commit 嘅 diff 就係嗰輪全部變化 — 綠色 `+` 係新文章／新內容，紅色 `-` 係俾擠出 100 篇上限或者改咗內容嘅文章。喺 repo 嘅 [Commits 頁](https://github.com/a0m6hbm9/test3/commits/main/) 點任何一個 commit 就睇到，或者喺單一檔案度睇 [歷史](https://github.com/a0m6hbm9/test3/commits/main/feeds)。
- 輸出係**確定性**嘅：XML `lastBuildDate` 同 MD「最新文章時間」用最新一篇文章嘅發布時間（唔係生成嗰刻），所以冇新文章又冇內容變更嘅話，檔案一個 byte 都唔會變 → **diff 只會顯示真正嘅變化**，唔會有時間戳噪音。

## 內容清理（剔樣板垃圾，廣告搬文末）

- 清理規則統一收喺 [`code/feed_clean.py`](code/feed_clean.py)，三個地方共用同一套：抓取腳本抓完每篇文（`clean_article_html`）、組 feed 之前跨文章剔重複站飾（`dedup_items`）、同一次性遷移工具 [`code/clean_feeds.py`](code/clean_feeds.py)（`python code/clean_feeds.py [slug ...]`，冇參數就清晒全部）。
- 分三級：**junk**（唔屬於文章嘅樣板／系統雜訊，例如 CMS debug 文字、cookie consent、相關新聞縮圖、跨大量文章重複出現嘅站方圖片同標題）直接剔除；**ad**（贊助呼籲、APP 下載、宣傳橫額）**保留但一律搬到文章末尾**（出處署名尾註之前）；其餘照留。
- 跨文章去重門檻可以按來源調（`CROSSDUP_THRESHOLDS`／`TEXT_CROSSDUP_THRESHOLDS`）；廣告圖片同廣告文字有豁免，唔會當站飾誤殺。
- XML 輸出唔做實體轉義：`content:encoded` 由 feedgen 原生 `type="CDATA"`（`lxml.etree.CDATA`）直接輸出 `<![CDATA[...]]>`；`title`／`description` 就由後處理 `unescape_feed_xml` 還原成可讀原文，需要嘅地方都包 CDATA，方便閱讀同索引；冇實體嘅元素原封不動。
- 文章內重複圖片：同一篇文章入面同一張圖（剝走 transform 後同一 origin，包括唔同尺寸版本）只留第一次出現；生成時（`clean_article_html`）同遷移工具（`clean_feeds`）兩邊都做。
- 標題去源名：`feed_clean.clean_title` 剝走標題入面嘅源名／媒體名同分類殘留段（例如 CNA 嘅 `| 政治 | 中央社 CNA`、`| annie lab`、`TRT 中文 - ` 前綴），生成同遷移兩邊共用同一套。
- 空殼／重複文章：主流程同 `clean_feeds` 都會剔走冇實質內容（冇正文、冇圖、冇摘要）同重複連結嘅文章；全部剔晒就唔寫新檔（exit 2）保留上輪 feed，狀態 DB 唔標記已處理，下輪自動重試。
- 廣告／追蹤圖片：分類器處理唔到嘅廣告圖，另有 `code/scan_blocked_urls.py` 用 braveblock（adblock-rust binding）＋指定隱私清單（EasyPrivacy、AdGuard Tracking/URL Tracking/Mail Tracking、uBlock Privacy、AdGuard/uBO URL Tracking Protection、Legitimate URL Shortener，已停用其內置預設清單）掃描全部 feed 圖片 URL，`--apply` 剔走被 block 嘅廣告／追蹤圖片（文章原文連結唔郁）；需 Python 3.11 環境行，見腳本頂部說明。現時全部 feeds 掃描結果係 0。

## 注意事項

- 法庭線首頁間歇 403（混合模式仍可出約 10 篇）；報導者約 33 篇、莽莽約 82 篇、沃草約 2 篇，視乎來源本身存量。
- Cofacts 無圖（GraphQL 純文字）；inmediahk 部分 `column_images` 對機房 IP 回 403，保留原圖連結，其餘圖片正常經 wsrv。
- RFA、NHK、UN News 係純文字 feed（授權限制，只轉文字）。
- 抓取失敗或提取唔到內文嘅文章會被剔除（唔出空殼）；Belta 等來源會限流，遲一輪會自己補返。
- 未能接入嘅源：客家電視台、哈通社、UNESCO、早報校園、RCI（SPA 無 SSR）、CTS、RTI、UNDP、AZERTAC（403）、RFI（403 WAF）等。
