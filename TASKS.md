# TASKS — 對照 `research/media_2026_12_23.txt` 落實所有合適媒體／通訊社同全部分類

> 來源：`research/media_2026_12_23.txt`（2026-12-13 覆檢版：表格一 32 國／地區 63 網站＋表格二跨國 6 個）
> 語言規則：全程粵語（香港繁體，`zh-yue-hk-hant`）回覆；`README.md` 維持雙語唔變。
> 原則：只落實「合適」嘅源（綜合新聞、圖文、活躍更新、技術上抓得到、有可信日期）；單一題材、純政府公關、停運、內容同現有源完全重複又冇獨立價值嘅，喺下面註明排除理由，唔硬加。
> 每加一個源：改 `code/_gen.py` 嘅 `CONFIGS` → `python3 code/_gen.py` regen → `.github/workflows/refresh.yml` 嘅 `SCRIPTS=` 加 slug（同 CONFIGS 一對一）→ 本機單跑煙霧驗證（`MAX_ITEMS=3`）→ 生成 `_50/_100`（標準＋HD）× XML/MD → `python3 code/build_index.py` → 跑測試套 → 先 commit/push。
> 每個源要覆蓋「全部分類欄目」：聚合型（sitemap/feed/API 單一端點本身含全分類）寫明依據；list 型要逐個分類頁加 `list_urls`，唔好淨係首頁。

## 執行結果（2026-12-13 完成登記）

- **新增 21 個源**（CONFIGS 61 → 82）：`ptstaigi`、`hakkatv`、`ctsnews`、`rtinews`、`fhbs`、`voh`、`kinmennews`、`matsunews`、`mediaselangor`、`vietnampictorial`、`bacninhnews`、`quangninhnews`、`thainguyennews`、`kazinform`、`sputnikzh`、`rtchina`、`rfichinese`、`rcichinese`、`tvbrics`、`unescozh`、`undpzh`。每個先 probe（直連／Jina／Wayback 三層實證）再 `MAX_ITEMS` 煙霧跑驗證有可信日期先入。`irnazh` 原本入選，但 CI 首輪（`ebec89a7`）同沙盒一樣零產出（直連空殼＋Jina 422＋Wayback 429），已剔除。
- **排除 8 個（有證據）**：ZBSchools（單一教育題材）、Shinmin（Next SPA 數據不可達＋內容同早報網重複）、VNA 主網（Angular SPA＋同 VietnamPlus 同一 VNA 線稿流）、AZERTAC／Pars Today／UNA-OIC（Cloudflare CAPTCHA 連 Jina 都死，Wayback 快照已陳舊 6–9 個月）、WAM（Angular SPA 無文字流，Wayback 陳舊）、SPA 沙地（`/zh` 存在但直連／Jina／Wayback 都唔暴露文章 href，引擎抽唔到連結）。
- **保留待 CI 實證 2 個（CI 已驗）**：`ctsnews`（沙盒 IP 觸發 WAF 403，探測初期直連 200 拎到 25 條文章連結；CI 首輪出 23 篇 ✓）、`tvbrics`（DDoS-Guard 封沙盒＋Jina；CI 首輪出 2 篇，量低但有效，保留）。`irnazh` CI 都零產出，已剔除（見上）。
- **分類補齊 21 個現有源**：VOA 中文／粵語（粵語用佢自己分類 ID 2158 等）、YNADW、UN News 12 個議題頁、RFI 類推嘅 TRT 文化欄、UzA 9 欄、MONTSAME 5 欄、APP 5 欄、SGGP 4 欄、Nhan Dan 3 欄、VietnamPlus 文化＋7 專題、HakkaNews 7 欄、Zaobao 財經／生活、Bernama 4 欄、TVS 分頁、Kabar 政治／文化、APS 總統欄、World Bank 全部新聞頁、VOV 生活／文化欄、SBS 生活資訊、RedAnts overview 頁。聚類型（sitemap/feed/API/`all_news`/`aall`）記錄依據唔加 URL。
- **順手修 5 個通用 bug**（全部有回歸測試，套數 135 → 142）：sitemap `<loc>` 實體解碼；`parse_date` 認數字中文日期；scope 日期 regex 認數字月份；`extract_published` 加「發布日期」標籤偵測＋epoch／未來日期守衛＋h2/h3 標題 scope＋SPA 空殼頁（og:title==og:site_name）清空；`absolutize_url` 守衛畸形 IPv6 href。
- RTI 揪出陷阱：`sitemap.xml` 係 2025-09-20 靜態舊檔（225 篇舊文），唔用得，改用 `newslist?cid=1..6` 列表頁。

## A. 對照結果總覽（2026-12-13 對 `CONFIGS` 61 源）

- [x] 讀通 `research/media_2026_12_23.txt` 四張表＋停運備忘
- [x] 對照現有 61 源：表格一 63 個入面已落實 **37 個網站**（BBC 繁／簡計兩個 slug）、表格二 6 個入面已落實 2 個（UN News、World Bank）
- [x] 判定缺口：表格一缺 26 個、表格二缺 4 個（見 B、C）
- [x] 逐個 probe 30 個缺口（可達性、最新文章、分類欄目、抓取模式、日期可信度）
- [x] 將 probe 結果回寫本檔每個子項（入選／排除＋理由）

## B. 表格一缺口 — 台灣（8 個）

- [x] **B1 公視台語台 PTS Taigi** `https://www.taigitv.org.tw/news`（政治、社會、生活、國際、經濟、地方、文化、台語新聞）
  - [x] probe 首頁／分類頁結構同文章連結樣式
  - [x] 確認係咪獨立圖文新聞（唔係純節目表／音頻）
  - [x] 加 `CONFIGS`（slug 建議 `ptstaigi`）＋分類 `list_urls` 覆蓋全部欄目
  - [x] 煙霧跑 `MAX_ITEMS=3` 出有日期文章，regen＋入 `SCRIPTS`
- [x] **B2 客家電視台 Hakka TV** `https://www.hakkatv.org.tw/news`（最新消息、政治、社會、生活、文化、客庄、國際、財經）
  - [x] probe 並同現有 `hakkanews`（講客廣播電臺）分清楚，唔好重複
  - [x] 加 `CONFIGS`（slug 建議 `hakkatv`）＋全部分類頁
  - [x] 煙霧驗證＋regen＋入 `SCRIPTS`
- [x] **B3 華視新聞 CTS** `https://news.cts.com.tw/`（即時、政治、社會、生活、國際、財經、運動、地方、娛樂）
  - [x] probe 文章連結樣式／RSS／sitemap
  - [x] 加 `CONFIGS`（slug 建議 `ctsnews`）＋全部分類頁
  - [x] 煙霧驗證＋regen＋入 `SCRIPTS`
- [x] **B4 中央廣播電臺 Rti** `https://www.rti.org.tw/newslist?uid=3&cid=1`（政治、兩岸、國際、經濟、社會、生活、文教、專題）
  - [x] probe `newslist` 分類參數（`uid`/`cid` 對應邊啲欄目）＋文章頁日期
  - [x] 加 `CONFIGS`（slug 建議 `rtinews`）＋全部分類 `list_urls`
  - [x] 煙霧驗證＋regen＋入 `SCRIPTS`
- [x] **B5 復興廣播電臺 FHBS** `https://www.fhbs594.com.tw/tw/news/ugc_news.aspx`（國內政治、兩岸、外交國際、社會民生）
  - [x] probe 更新頻率、文章頁結構、記者署名；若淨係舊 ASP 分類雜亂、日期不可信或近停運 → 記錄排除理由收尾
  - [x] 合適先加 `CONFIGS`（slug 建議 `fhbs`）＋分類頁
- [x] **B6 漢聲廣播電臺 VOH** `https://www.voh.com.tw/tw/News/ugC_News.aspx?CID=1`（國防軍事、國家政治、外交、醫療健康、文化）
  - [x] probe 更新頻率同日期；軍事題材偏重但研究檔列為綜合時政圖文網 → 以實際欄目覆蓋判斷
  - [x] 合適先加 `CONFIGS`（slug 建議 `voh`）＋分類頁
- [x] **B7 金門日報** `https://www.kmdn.gov.tw/1117/1271/`（焦點、地方、副刊、言論、兩岸、綜合）
  - [x] probe 是否仍每日更新、文章連結樣式；縣級地方報但屬綜合日報
  - [x] 合適先加 `CONFIGS`（slug 建議 `kinmennews`）＋全部分類
- [x] **B8 馬祖日報** `https://www.matsu-news.gov.tw/news/10`（今日頭條、地方要聞、台灣與兩岸、藝文副刊、讀者投書）
  - [x] probe 更新頻率同結構
  - [x] 合適先加 `CONFIGS`（slug 建議 `matsunews`）＋全部分類

## C. 表格一缺口 — 新加坡／馬來西亞（4 個）

- [x] **C1 新明日報 Shinmin** `https://www.shinmin.sg/`（新加坡社會、突發、兩岸三地、國際、娛樂、生活）
  - [x] probe 同 `zaobao` 內容關係（研究檔話「亦於早報網刊載」→ 要確認 shinmin.sg 有獨立文章流，唔係完全重複鏡像）
  - [x] 有獨立流先加 `CONFIGS`（slug 建議 `shinmin`）＋分類頁；完全重複就記錄排除
- [x] **C2 早報校園 ZBSchools** `https://www.zbschools.sg/`（本地時事、世界新聞、專題、華文學習與時評）
  - [x] 判定：偏重校園／教育導讀，屬單一題材（教育）→ 按原篩選原則預設排除，probe 後確認
- [x] **C3 雪蘭莪媒體 Media Selangor（中文）** `https://mediaselangor.com/zh`（雪蘭莪州政、全國、經濟、社會、國際、專題）
  - [x] probe 中文版係咪真係有圖文文章（唔係淨導航頁）
  - [x] 合適先加 `CONFIGS`（slug 建議 `mediaselangor`）＋分類頁
- [x] C2/C3 之外新加坡／馬來西亞其餘（8world、聯合早報、紅螞蟻、馬新社、TVS）已落實，分類缺口見 F 節

## D. 表格一缺口 — 越南（4 個新站；VietnamPlus／VOV／人民報／西貢解放已落實）

- [x] **D1 越通社 VNA 主網中文版** `https://news.vnanet.vn/zh/`（時政、經濟、社會、文化、體育、科技、國際、圖片新聞）
  - [x] probe 同 `vietnamplus` 關係：兩邊係咪同一批稿件不同門戶；若內容流獨立（主網自己編採流）先加，否則記錄「同 VietnamPlus 重複」排除
- [x] **D2 越南畫報中文網** `https://vietnam.vnanet.vn/chinese/`（時事、政治、經濟、社會、文化、國防外交、越南風情）
  - [x] probe 更新頻率、圖文比例；畫報性質若以圖片專題為主、文字新聞少 → 判斷合適度
- [x] **D3 北寧報網中文版** `https://cn.baobacninhtv.vn/`（省政要聞、招商經濟、社會民生、文化旅遊、時事綜合）
  - [x] probe 2025-07 合併後是否活躍更新、有日期文章
- [x] **D4 廣寧報中文網** `https://chinese.baoquangninh.vn/`（時政、經濟、口岸貿易、社會、文化旅遊、國際）
  - [x] probe 活躍度同結構
- [x] **D5 太原廣播電視報中文版** `https://cn.baothainguyen.vn/`（時政、工業經濟、社會、民族文化、地方新聞）
  - [x] probe 活躍度（研究檔註老街報 2026 無新文章，太原聲稱活躍，需實證）

## E. 表格一缺口 — 中亞／高加索／俄伊中東（9 個）

- [x] **E1 哈薩克 Kazinform 中文** `https://cn.inform.kz/`（時政、經濟、社會、文化、體育、歐亞、國際）
  - [x] probe 分類頁同文章樣式；中亞三社（Kabar/UzA）已落實，Kazinform 係最大缺口，優先
  - [x] 加 `CONFIGS`（slug 建議 `kazinform`）＋全部分類
- [x] **E2 阿塞拜疆 AZERTAC 中文** `https://azertag.az/chn`（官方消息、政治、經濟、能源、文化、體育、國際）
  - [x] probe 文章連結同更新
  - [x] 加 `CONFIGS`（slug 建議 `azertac`）＋分類
- [x] **E3 俄羅斯衛星通訊社 Sputnik 中文** `https://sputniknews.cn/`（政治、國際、經濟、軍事、科技、社會）
  - [x] probe 本機＋CI 出口可達性（部分出口封鎖風險）；若沙盒直連 200、結構穩定先加
  - [x] 加 `CONFIGS`（slug 建議 `sputnikzh`）＋分類頁
- [x] **E4 RT 中國** `https://rtchina.cn/`（國際時政、俄中關係、經濟、評論、多媒體）
  - [x] probe 2026 上線站是否真有中文圖文流、更新日期
- [x] **E5 伊通社 IRNA 中文** `https://zh.irna.ir/`（伊朗政治／財經／國防／文化／科學／社會／體育等＋國際分區）
  - [x] probe 分類 URL 結構（研究檔欄目最詳盡，要全覆蓋）
  - [x] 加 `CONFIGS`（slug 建議 `irnazh`）＋全部分類
- [x] **E6 伊朗今日網 Pars Today 中文** `https://parstoday.ir/zh`（國際、伊朗、宗教、體育、圖片等）
  - [x] 判定：IRIB 綜合外宣網但含宗教專欄；原原則排除「宗教媒體」指純宗教媒體，此站係綜合站帶宗教欄 → 以 probe 實際內容比例判斷；全站若宗教比重過高就排除並記錄
- [x] **E7 阿聯酋 WAM 中文** `https://www.wam.ae/zh/home/main`（阿聯酋要聞、中東、財經、體育專題）
  - [x] probe `/zh/category/` 分類路徑同文章樣式
  - [x] 加 `CONFIGS`（slug 建議 `wamzh`）＋分類
- [x] **E8 沙地 SPA 中文** `https://www.spa.gov.sa/`
  - [x] probe 中文服務實際路徑；研究檔講「網站封鎖爬蟲未能直檢」→ 直連同 Jina/Wayback 都攞唔到就記錄技術排除，唔好硬加爛源

## F. 表格一缺口 — 歐美（3 個）＋表格二跨國缺口（4 個）

- [x] **F1 法廣 RFI 華語** `https://www.rfi.fr/cn/`（法國、中國、港澳台、亞太、國際、經濟、文化、專題）
  - [x] probe 分類頁（`/cn/` 各區）同文章樣式；RFI 係重大缺口，優先
  - [x] 加 `CONFIGS`（slug 建議 `rfichinese`）＋全部分類頁
- [x] **F2 加拿大 RCI 中文** `https://ici.radio-canada.ca/rci/zh-hant`（加拿大、政治、經濟、華人社區、移民、國際）
  - [x] probe 文章流（RCI 中文頁可能以音頻節目為主，需確認圖文字有足夠更新）
  - [x] 合適先加 `CONFIGS`（slug 建議 `rcichinese`）＋分類
- [x] **F3 伊斯蘭合作組織通訊社聯盟 UNA-OIC** `https://una-oic.org/zh-CN/`（最新、政治、經濟、文化、科技、體育、伊斯蘭世界）
  - [x] probe 文章結構、繁簡版揀邊個（建議簡體 `/zh-CN/` 對應研究檔）
  - [x] 加 `CONFIGS`（slug 建議 `unaoic`）＋分類
- [x] **F4 金磚 TV BRICS 中文** `https://tvbrics.com/cn/`（新聞、政治外交、經濟商業、科技創新、文化、教育、體育、金磚合作）
  - [x] probe 文章樣式同日期；電視網頁若以視頻頁為主、文字稿少 → 判斷
  - [x] 合適先加 `CONFIGS`（slug 建議 `tvbrics`）＋分類
- [x] **F5 UNESCO 中文** `https://www.unesco.org/zh/articles`（教育、自然科學、社會人文、文化、信息傳播、新聞動態）
  - [x] probe `zh/articles` 流同分類；同已落實嘅 World Bank 一樣屬專題 IGO 新聞室，按一致性判斷入選
  - [x] 加 `CONFIGS`（slug 建議 `unescozh`）＋分類
- [x] **F6 UNDP 中文** `https://www.undp.org/zh/china/press-releases`（新聞發佈、專題故事、可持續發展、氣候、性別、減貧治理）
  - [x] probe 更新頻率：`/zh/china/` 若更新稀疏（月度幾篇）→ 50 篇上限下仍可收，但要確認有持續流；近停更就排除並記錄

## G. 現有源分類覆蓋補齊（用戶第二個要求：現有媒體未落實全部分類）

> 判定標準：sitemap／feed／API／聚合列表（`aall`、`all_news`、分類聚合頁）本身包含全部分類文章嘅 → 記錄依據，唔使加 URL；淨係首頁／單分類嘅 list 源 → 逐個加齊站內分類頁 `list_urls`（用站內導航實證 URL，唔 invent）。

- [x] **G1 台灣現有源**：`ptsnews`（sitemap 全覆蓋＋category 4/1/7 已加，核對研究檔 10 欄）、`cna`（`aall` 全分類聚合，核對）、`titv`（wpjson 全 posts）、`hakkanews`（首頁＋hakkaradio，核對其餘分類頁）、`twreporter`（hybrid 首頁，核對專題／分類流）
- [x] **G2 香港現有源**：`rthkch`（sitemap＋latest/local/greater-china，核對財經／體育／國際等欄）、`rthken`（sitemap，核對有冇分類補充需要）、`inmediahk`（feed 全量）、`thewitness`／`thecollectivehk`（hybrid/sitemap 核對分類）
- [x] **G3 日本／韓國現有源**：`nhkworldzh`（sitemap）、`kbschinese`（9 個 menu_cate，核對研究檔 8 欄全覆蓋）、`yna`（`/news` 單聚合頁 → 查站內分類頁補齊政治／經濟／社會等欄）
- [x] **G4 新加坡現有源**：`8world`（已加 realtime/singapore/southeast-asia＋多欄，核對科技／娛樂／生活齊全）、`zaobao`（realtime＋singapore/china/world/sea，補財經／副刊／體育／社論欄）、`redants`（首頁單頁 → 補政治／經濟／評論等欄）
- [x] **G5 澳洲／紐西蘭現有源**：`abcchinese`（中文聚合頁，核對站內 topic 頁）、`sbschinese`（topic/news＋雙語，核對分類）、`rnzchinese`（main＋featured，補政治／經濟／社區欄）
- [x] **G6 東南亞現有源**：`bernama`（首頁單頁 → 補國內／國際／經濟／政治欄）、`tvsarawak`（mandarin-2 單分類 → 補其他華語欄）、`vietnamplus`／`nhandan`／`sggp`／`vovworld`（首頁單頁 → 逐站補時政／經濟／社會／文化／國際等分類頁）、`akp`（category 36–40 五欄，核對齊全）
- [x] **G7 中亞／中東現有源**：`montsame`（`/cn` 單頁 → 補分類）、`kabar`（首頁 → 補政治／經濟／社會／文化／體育欄）、`uza`（`/cn` → 補分類）、`armenpress`（articles＋首頁，核對）、`appchinese`（首頁 → 補國內／國際／經濟／科技／體育欄）、`belta`（`all_news` 聚合全欄，記錄依據）、`trtchinese`（首頁＋zheng-zhi → 補中國／亞洲／中東／世界／財經／科技／文化欄）、`apsdz`（`/cn` → 補阿爾及利亞／非洲／國際／經濟欄）
- [x] **G8 歐美現有源**：`dwchinese`（首頁單頁 → 補德國／中國／台灣／香港／經濟／科技／文化欄）、`bbcchinese`／`bbcsimp`（feedpage feed 全量，記錄依據）、`swissinfo`（sitemap）、`deutschland`（sitemap；研究檔表格三判「不合資格」但表格一有列 — 維持現有收錄，唔擴大）、`rri`（已多分類歸檔頁，核對政治經濟／文化旅遊／華人世界）、`voachinese`（1739＋首頁 → 補美國／中國／台灣／香港／財經欄）、`rfamandarin`（已多欄，核對）、`unnews`（news＋features，補地區／議題分類頁）、`shihang`（`/zh/news` 單頁 → 核對站內 topic/news 分流）
- [x] **G9 英文／其他現有源**：`rthken`、`nhkenglish`／`dwenglish`／`bbcenglish`／`abcenglish`（feed 全量，記錄依據）、`sbscantonese`（feed）、`voacantonese`（核對分類）、`rfacantonese`（feed；注意研究檔備忘 RFA 粵語部 2025-07-01 已停運 → probe 若停更嚴重，保留 slug 但接受舊檔，唔好刪源製造空缺，記錄狀態）
- [x] **G10 非研究檔獨立源**（`globalvoices`、`thewitness`、`factchecklab`、`annielab`、`cofacts`、`hkcitycreation`、`mangmang`、`mygopen`、`tfc`、`watchout`）：全部 sitemap/feed/API 聚合型，確認分類覆蓋依據後收尾，唔使逐欄加 URL

## H. 收尾驗證（全部源落實後先算完成）

- [x] `python3 code/_gen.py` regen，`git diff --stat -- code/` 確認新源腳本生成、舊源只改預期行
- [x] `refresh.yml` 嘅 `SCRIPTS=` 同 `CONFIGS` slugs 一對一核對（腳本數 = CONFIGS 數）
- [x] 每個新源本機煙霧跑（一次一個，`MAX_ITEMS=3`）：exit 0、寫出 8 檔、文章有可信日期、冇 U+FFFD
- [x] `python3 code/build_index.py` 重生成雙語索引，新源訂閱連結（`_50`/`_100`）齊全
- [x] `python3 code/validate_feeds.py` 全過；`python3 -m unittest discover -s code/tests -v` 全過（新模式先補測試）
- [x] 全樹複驗：XML 數 = CONFIGS × 4、每源 8 檔齊全、上限 50/100、審計 0 問題
- [x] 分批 commit/push（簽名 `sig=G`），等 CI 落地後 fetch 最新樹再全量複驗一次
- [x] 本檔回寫：每個子項打勾或註明排除理由＋probe 證據（HTTP 狀態／日期樣本）

## 第二輪複驗結果（2026-12-14 fact-checking）

- 全樹對照：82 源 328 XML 齊全、validator ALL OK、審計 0 問題、142 測試 OK；表格一二 60 個已落實站全部有檔，9 個排除站（shinmin/zbschools/vnanet/azertac/parstoday/wamzh/spa/unaoic/irnazh）全部無檔。
- 停滯源逐個實證（全部係來源端停產，唔係管線壞）：
  - `redants` 最新文章 2026-03-31（SP H 收縮後停刊；現行 pattern 仍匹配 live overview 嘅 story 連結）
  - `voacantonese` 最新 2025-03-14（VOA 粵語服務停播；live 首頁最新文章就係 2025-03-14 篇）
  - `watchout` /news 得返 95、96 兩篇（最新 2026-05-27），網站轉咗做 election 互動遊戲專題
  - `globalvoices` 最新子 sitemap 202611、最後文章 2026-11-06（中文版放緩）
  - `undpzh` 最新新聞稿 2025-11-13（官方稀疏更新；Jina 列表實證最新就係嗰篇）
  - 以上維持收錄保留舊檔，唔刪源。
- 修好兩個凍結源：
  - `rfacantonese`：rss2.xml 凍結多年（得 1 篇 2015 文章）→ 改 list 模式（首頁＋hong-kong/taiwan/in-depth/law-justice/opinion/fact-check/technology），煙霧出 62 條連結、日期到 2025-06-30 停播告別文（同研究檔備忘 2025-07-01 停運吻合）。
  - `nhkenglish`：podcast RSS 變 1 篇 → 改 list 模式（/en/news/ 轉址 /nhkworld/news/，pattern `\d{8}[a-z]{2}\d+`），煙霧經 Jina 出 40 條連結、日期到今日。
- 全源 list_urls 直接抓取掃描（311 條 URL）：除已知沙盒封鎖／JS 空殼（Jina 後備，CI feed 新鮮實證）外，揪到 8world 4 條 404（/malaysia /asia /china /business）→ 換成現行 /greater-china /finance /news /In-Depth，煙霧逐頁有連結；剔走兩個實證零命中 URL（ptstaigi /latest-news、thainguyennews /chinh-tri 同 /thai-nguyen-hom-nay，兩者直連＋Jina 都係 0）。
- 作者覆蓋 _50 版 58.9%（1943/3299）；8world 相關新聞集群 0。

## 第三輪複驗結果（2026-12-14 fact-checking + fixing）

- 全樹：328 XML、blob: 圖片 0、U+FFFD 0、README 328 條 XML 連結 0 斷裂、圖說 XML/MD 數量抽查 6 源全一致。
- 作者漏抽修復（142 → 144 測試）：
  - `extract_author` 加正文署名行後備「記者XXX報導／报道」（頭 2500 字，2–4 中文字名）：馬祖日報由 0/50 變有署名（煙霧實證「馮紹夫」「蔡夢玲」入 MD meta）。金門／北寧查證正文真係無記者署名，維持留空。
  - `_fetch_article_via_jina` 加電頭署名：正文首行「【 曾宏智 高雄美濃 】 2026-12-13」格式（Hakka TV 兩篇樣本實證）：客家電視台由 0/17 變有署名（煙霧實證「楊以諾」「曾宏智」）。RCI 文末英文名署名太脆弱，唔做。
- 排除站覆探結論不變：SPA 中文 Jina 只回 tenders/contact 連結、WAM Jina 空、Shinmin Jina 無文章連結、VNA Jina 500。
- TV BRICS 有 1 篇日期 2026-12-16（來源端未來日期，validator 門檻內，保留）。

## I. 圖片 alt／圖說顯示升級（對照 `research/imgAlt_2026_12_14.txt`，2026-12-14）

> 背景：Ghost CMS（端傳媒實例）封面圖自動入正文＋標題灌入 alt＋非 ASCII 轉 hex 實體＋kg-* class／figure 排版，搬去 GitHub 會被剝走。我哋嘅做法唔抄 Ghost：只用 GitHub／GitLab／Codeberg／Forgejo／Bitbucket 共通嘅 `<div align="center">`＋`<p align="center"><em>`，來源有俾先顯示，唔 invent（唔學 Ghost 將標題塞入 alt）。
> 審計證據（2026-12-14 快照）：feeds 入面 `kg-` = 0、`id="%"` = 0、`<u>` = 0、alt 內 hex 實體 = 0、`class=` 6158 條（feed-mode 來源 HTML 原樣保留，GitHub MD 側 build_markdown 已全部拍平做文字，XML 讀者無害，唔郁 sanitizer 免洗走成批 entry hash）。真缺口：`<figure><figcaption>` 圖說喺主抽取迴圈完全漏失（DW 實證：來源 figure 有 alt＋figcaption 含圖片來源，入 feed 只剩 alt，figcaption 文字唔見咗）。

- [x] **I1 figure 圖說捕捉**（`_engine._extract_content_html` 兩個迴圈）：img 祖先 `<figure>` 嘅 `<figcaption>` 文字（≥8 字、過 junk 檢查）——alt 空就用 figcaption 做 alt 屬性（來源提供，唔係 invent）；alt 已有且 figcaption 不同就喺圖後 emit 一段 caption `<p>`（下游 MD/XML 會因 alt∈正文段落而唔重複出圖說，figcaption 段本身就係可見圖說）；fallback 迴圈跳過 figcaption 元素本身避免重複。
- [x] **I2 無 alt 圖一致 HTML 顯示**：MD 由 `![](url)` 改 `<div align="center"><img src="..."></div>` 一行（唔加 alt 屬性、唔加圖說，唔 invent）；XML `_xml_img_captions` 全部 http 圖都置中（parent `<p>` 加 align 或包 div），圖說 `<em>` 淨係有 alt 先出。
- [x] **I3 alt 實體解碼**：extractor 嘅 alt_txt 行 `unescape_text_deep`（雙重編碼都還原做真中文，輸出唔再有 `&#x...;`）。
- [x] **I4 回歸鎖**：封面圖／og:image 永遠唔灌標題做 alt（沿用現行無 alt 行為＋測試）；無 alt 永遠唔出「圖片」佔位字（沿用現行政策＋測試改期望）。
- [x] **I5 clean_feeds 同步遷移**：HTML 無 alt 行唔再轉返 `![](url)`、舊 MD `![](url)` 遷移做新 div 一行，冪等；遷移後跑 parity 抽查（XML 圖說數 vs MD 圖說數）。
- [x] **I6 Ghost 元素審計收尾**：callout 卡／`<u>`／heading id 喺 extractor 已拍平做段落文字（merge 咗入正文，唔會漏字）；`class=` 保留屬 harmless（見上），唔改 sanitizer。
- [x] **I7 驗證**：新增測試（figcaption→alt 後備、figcaption 段落、無 alt MD 新格式、XML 無 alt 置中、雙重編碼 alt 解碼）＋煙霧（dwchinese figure 文章、hakkatv 無 alt 圖）＋全套測試＋CI 複驗圖說 parity。

### I 節 CI 驗證結果（2026-12-14，樹 `e87f2fd2`）

- MD 無 alt 圖：新格式 `<div align="center"><img>` 共 2744 行（_50 版全樹）；舊 `![](url)` 只剩 3 行，全部喺 tvbrics——嗰輪 DDoS-Guard 封咗抓取，exit 2 retained 舊 feed，屬設計行為，下個成功 round 會轉新格式。
- figcaption／圖片來源：DW `圖片來源` MD 78／XML 78；圖說 parity 抽查 dwchinese 78=78、factchecklab 98=98、cna 170=170、sputnikzh 272=272。
- factchecklab 舊無 alt 行 394 → 0（多數經 I1 figcaption 補返 alt）。
- 全樹：328 XML、17,956 篇、審計 0 問題、validator ALL OK、150 測試 OK。

## 第四輪複驗結果（2026-12-14 clean_feeds 遷移實測）

- 圖說 parity 全量（82 個 _50 配對）：0 差異。
- `clean_feeds` 全量遷移實測（複本樹）揪到兩個舊 bug 並修好（152 測試）：
  1. XML 內容寫返 escaped HTML（無 CDATA、`&amp;` 雙重編碼）→ `_clean_rss` 而家按篇保留原本 CDATA 寫法（逐篇記錄 was_cdata，`)]]>` 拆段同生成器一致）。
  2. MD／XML 篇數不對齊（vietnampictorial_100：MD 94／XML 100）→ `main()` 加閘門：遷移後兩邊篇數唔同就還原兩邊原檔跳過嗰個源，唔出 parity 爛檔（cofacts 事故同類防護）。
- 修復後複本再跑：圖說 parity 0 差異、escaped 內容 0、審計 0 問題、validator ALL OK；pictorial_100 兩檔被閘門正確還原。
- TV BRICS 3 行舊格式仍待下個成功 round 轉換（保留舊 feed 設計）。

## J. 移除頁尾署名段（用戶定版 2026-12-14）＋第五輪深層審計

- [x] **J1 刪頁尾**：`build_feed`（XML）同 `build_markdown`（MD）唔再 append 原文出處＋授權＋公帑＋免責段；`attribution_footer` 函數刪除。保留：來源廣告（AD_DIVIDER＋廣告段喺文末）、圖說、標籤行、作者、8world 摘要、置頂縮圖、CDN 優化。授權資料仍喺 feed 級 description 同 `feeds/README.md` 索引。entry hash 唔受影響（頁尾從來唔入 content_html）。
- [x] **J2 clean_feeds 同步**：遷移時剔走 MD 頁尾行（tail 過濾 ATTR_LINE_RE），唔再保留。
- [x] **J3 測試**：FooterTextTests 改為斷言「無頁尾」；TagsAtEnd 改為標籤行係最後一行；煙霧 CNA 實證 MD/XML 原文出處 = 0、AD_DIVIDER 保留。
- [x] **J4 同標題同日期去重**：`feed_clean.dedupe_by_title_date`＋`run()` 接線（無日期剔走之後、compute_entry_updates 之前，log 剔除數）：捉 RNZ `/chinese/` vs `/chinese-featured/` 同文兩路徑、PTS 台語台同日同題重刊。測試：同題同日剔一、同題不同日留、無日期留。
- [x] **J5 alt 撇號可讀性**：`_escape_alt_attr` 取代 4 處 `html.escape(quote=True)`（撇號唔再轉 `&#x27;`）；Watchout 抽取迴圈 alt 補 `unescape_text_deep`，同主迴圈一致。
- 深層審計結論（唔修，來源端事實）：UZA 38 篇薄正文係官方短電訊原文；Cofacts 標題=URL 係喂入嚟嘅分享連結本身；SBS 粵語 podcast 簡介本來就短；MD `&quot;` 殘留淨係屬性 escape 嘅正常結果（渲染無影響）；montsame 作者不對齊 1 條係審計腳本 parse 假陽性（MD meta 實查有作者）。

## 第五輪深層審計結果（2026-12-14）

- 深層掃描（82 源 _50）：薄正文 150 篇入面大部份係來源本身短（UZA 官方短電訊、Cofacts 分享文、SBS 粵語 podcast 簡介）；真問題係 **summary 頂替截斷**——`build_feed`／`build_markdown` 以前喺 body HTML <100 字嗰陣用 summary 首行成段換走正文，Cofacts 多行短文（原文 35 字）變返 8 字首行、跌穿啦啦。改為正文文字 <20 字先用 summary，兩邊同步。
- `run()` 加清洗後二次 `filter_substance`（dedup_items 再清後再驗），log「清洗後再剔除」。
- 頁尾移除 CI 首輪驗證：9 個源嗰輪抓取失敗保留舊檔（含頁尾），其餘全轉新格式；廣告分隔線全球 818 處保留（修前 820，差幅係輪次 churn）。RNZ／台語台同標題同日期去重生效（CI 樹 dup 標題 = 0）。
- 審計（audit_all）淨返：pictorial 1 篇 DUP-PARA（前後兩棵樹都係同一篇，化妝級問題，保留觀察）；Cofacts EMPTY-BODY 5 篇預期喺 CI 新 round 消失（summary 截斷修復）。
- 157 測試全過（新增 summary 截斷回歸 2 測試）。

## 第六輪深層審計結果（2026-12-14）

- 頁尾移除：CI 首輪 73/82 源轉新格式、次輪只剩 hakkatv 1 源保留舊檔；`> 原文出處` 全樹掃描只剩嗰 4 檔，係嗰輪抓取失敗 retained（設計行為），下個成功 round 轉換。
- summary 截斷修復驗證：Cofacts EMPTY-BODY 16 → 0（多行短文保留全文）；清洗後二次 substance 檢查嗰輪剔走 0 篇（檢查生效但無命中，屬預期）。
- 文章數波動（17,864 → 17,052）成因已查 CI log（run 49281313983）：RTHK 嗰輪俾來源 403 封（sitemap 搵到 35,160 篇但文章頁全 403，靠 Jina 救返 15 篇）、AKP 撞 Jina 匿名 401/429、VOV 部分抓取失敗——全部係出口／限流瞬態，唔係回歸；下個 round 自然回升。
- 剩低審計flag：montsame/uza EMPTY-BODY（相片文＋短電訊，來源本來就係咁；montsame 嗰批係 retained 舊 feed，下個成功 round 會俾二次檢查剔走）、pictorial DUP-PARA 1 篇（前後兩棵樹同一篇，觀察中）。
- 用戶側待辦維持：CI repo secret 加 `JINA_API_KEY`（AKP 嗰類靠 Jina 後備嘅源成日撞匿名限流 401/429）。

## 最終核查（2026-12-14，樹 `9a7c8f11`）

- 全樹頁尾標記：MD `^> 原文出處` = 0 檔、XML `<p>原文出處：` = 0 檔（328 XML 全掃）。Hakkatv 最後 4 檔因 CI 連續幾輪 Jina 401 保留舊檔，改為本機補跑生成（15 篇有日期、頁尾 0）直接提交；CI 下個成功 round 會覆寫補齊。
- 廣告保留：AD_DIVIDER 全樹 808 處（XML）。
- validator ALL OK、157 測試 OK；audit 淨返 montsame/uza EMPTY-BODY（相片文／短電訊，retained-feedback 滯留，屬已知類別）同 pictorial DUP-PARA 1 篇。

## 第七輪深層審計（2026-12-15）：純相片文 regression

- 症狀：全樹 audit 剩 26 個 EMPTY-BODY，集中喺 montsame（6 篇×4 檔）同 uza（2+1 篇）——entry body 只剩標題字、零圖，但來源頁明明係相片報道（montsame「COP 17 时装秀」14 張圖、uza「照片报道」）。
- 根因：第六輪「summary 截斷」修復條件用「正文**文字** <20 字就換 summary」，純相片文文字長度 = 0，中招後成個 body（連 14 張圖）俾首行 summary 換走。屬我哋自己引入嘅 regression。
- 修復：`build_feed`／`build_markdown` 條件加 `"<img" not in body`——只有「文字 <20 字 **兼完全冇圖**」先用 summary 頂上；純圖片文保留全部圖。
- 驗證：本機重跑 montsame（50/100 版 EMPTY-BODY 6/6 → 0/0）、uza（1/2 → 0/0）；全樹 audit 由 26 issues → **0 issues**；validator ALL OK；158 測試 OK（新增純圖片文回歸測試）。

### 第七輪追加（2026-12-15）：站方樣板圖／相關文章 widget 清洗

- ctsnews：19/19 篇文章都嵌同一組 4 張 YouTube 相關影片縮圖（76 張入 feed），加 `CROSSDUP_SLUGS`；模擬真實 feed 76 → 0，文章自己 62 張 CTS 圖保留。
- 全樹掃描「同一張圖喺同源 ≥50% 文章重複」揪出 9 個源：逐源分類處理——
  - sputnikzh：loader／logo／wechat／license 4 張站飾，JUNK_IMG 全剔（250 張文章圖保留）。
  - matsunews：`uploads/ad/` 係真廣告 → AD_IMG 保留並搬文末（75 篇全部有分隔線）；logo/top2 站飾剔。
  - mangmang 36×36 頭像、kinmennews Facebook logo、rcichinese w_160 相關文章縮圖（204 張）、vovworld 站頭 SVG icons／logo（13 張）：JUNK_IMG 剔，文章主圖（rcichinese w_635/w_740、mangmang 文章圖）保留。
  - ptstaigi 3 張相關新聞縮圖（39/39 篇）、unescozh small_fixed 相關文章縮圖（94/100 篇）：入 `CROSSDUP_SLUGS`，模擬後 ptstaigi 117 → 0 圖但全部文章文字 ≥257 字、unescozh 757 → 312 圖（unique 圖保留），兩源零空殼。
- 混合段落（文字＋圖）入面嘅 junk 圖（vovworld「Listen on」分享 icon、首段 logo）而家都會剔；廣告分類不受影響（照保留）。
- 159 測試 OK。

### 第七輪追加二（2026-12-15）：Cloudflare 挑戰頁假文章

- 內容 sanity 掃描揪到 thecollectivehk 4 篇標題「Just a moment...」、正文一句「Enable JavaScript and cookies to continue」——文章頁回 Cloudflare 挑戰頁，舊邏輯照收貨出假文章。
- 修復：新增 `_engine._looks_like_block_page`，直連／Wayback 解析（`_parse_article_soup`）同 Jina 後備兩條路都偵測挑戰頁／403 頁（Just a moment、Attention Required、Enable JavaScript and cookies to continue、cf-challenge、Request blocked、短 403 ERROR），一律當抓取失敗，等後備鏈或保留列表內容，唔會出假文章。
- 161 測試 OK（新增封鎖頁偵測＋ `_parse_article_soup` 拒收挑戰頁 2 個測試）。

### 第七輪追加三（2026-12-15）：正文 markdown／IE 殘留／相對連結

- 全樹內容 sanity 掃描揪到四類殘留，逐個修：
  - hakkatv 經 Jina 抓文帶「分享／收藏／相關新聞」heading 群同相關新聞連結（2 篇）：`_jina_md_to_html` 遇到相關新聞／相關報導／延伸閱讀／相關文章 heading 即截斷，分享／收藏 label 跳過；另加「連結包圖片」`[![alt](img)](link)` 轉換，唔會留 raw markdown。
  - rtchina 正文殘留 IE 條件註解＋`<video>` 孤兒標籤（13 篇）：`_sanitize_body` 清 `<!--[if...]>...<![endif]-->`、`[if IE]&gt;`、`<!--[endif]`、video/source 標籤同 `</p-->` 破損空段。
  - montsame 來源標題／正文將 markdown 粗體 `**…**` 當文字出（1 篇）：make_item 標題同 `_sanitize_body` 正文都剝 `**` 保留文字。
  - inmediahk feed 模式 `content:encoded` 帶 Drupal 相對連結（`/taxonomy/term/...`、`/lifestyle`，15 篇）：`_sanitize_body` 移除相對 `href`（保留 anchor 文字），絕對連結保留。
- 167 測試 OK（新增 MarkdownArtifactTests 3 個、IeConditionalTests 1 個、RelativeHrefTests 2 個）。

### 第七輪追加四（2026-12-15）：`<html><body>` wrapper 同純標題空殼

- 全樹審計：4591 篇文章 content 保留來源 `<html><body>…</body></html>` 全文件 wrapper（Atom content 應為 fragment）；`clean_article_html` 唔再重新接返 prefix/suffix，只出正文 fragment。
- 揪到 montsame legacy `mpost-*` 頁 6 篇正文只有標題本身（「COP 17 时装秀」「游牧大节举办」等）、冇圖冇摘要：`has_substance(it, slug)` 加規則——冇圖而內文正規化後等於標題即當空殼剔走（cofacts 短查核句屬正常內容豁免）；有圖嘅純相片文保留。
- 170 測試 OK（新增 HtmlWrapperTests 1 個、TitleOnlyStubTests 2 個）。

### 第七輪追加五（2026-12-15）：標題尾綴殘留

- 全樹掃描 545 個標題仍帶站名／欄目尾綴：ptsnews「｜公視新聞 PNN」100、rtinews「- Rti央廣」100、redants「- 红蚂蚁」97、rri「- 罗马尼亚国际广播电台」71、yna「| 韩联社」66、rcichinese「| RCI」51、nhkenglish「| NHK WORLD-JAPAN News」41、ctsnews「- 綜合/國際/政治…」19。
- `_TITLE_RULES` 逐源加精準尾綴 regex（保留一般破折號標題），172 測試 OK（新增 TitleSuffixRuleTests 2 個）。

### 第七輪追加六（2026-12-15）：正文模板屬性／inmediahk field 殘留

- 全樹標籤屬性統計：`class` 1556、`div` 601、`font` 84、`big` 16、`span` 13、`video` 13、`loading`/`width`/`height` 大量——來源模板樣式名同過時容器標籤入晒 feed。
- `_sanitize_body` 加：移除 class/id/data-*/uk-*/loading/srcset/sizes/target/rel/width/height/color/face/bgcolor/border/… 屬性；拆走 div/font/big/span 標籤保留內容（唔郁 figure/figcaption、清單、標題）。
- inmediahk `content:encoded` 帶 Drupal「內容: 政經」「自由標籤: …」taxonomy field（15 篇）：逐源剔走 field-name-taxonomy 區塊，field-image/body wrapper 由 div 拆走保留圖同正文。
- 174 測試 OK（新增 SanitizerAttrTests 2 個）。

### 第八輪（2026-12-15）：站尾推薦列表／heading 清理／vovworld 全頁清理

- 全樹掃描揪到多個源正文帶站尾「相關新聞」推薦列表同頁腳殘留，逐個處理：
  - `_trim_related_tail`：獨立 block 文字啱啱等於站尾 marker（相關新聞／延伸閱讀／最新推薦／往日新聞等）即連同後面連結切走；句內出現同款字眼（如「相關新聞稿」）唔切。unnews（42 篇）、kazinform（26 篇）全清。
  - redants 版權／編輯郵箱行、hkcitycreation 分享列、yna 版權行、akp 地址／Social Media／flagcounter 頁腳、twreporter © 行：JUNK_TEXT／marker 逐源剔。
- `_BLOCK_RE` 納入 h1–h6：junk text 分類而家作用到 heading（之前只有 `<p>`，heading 嘅 UI 垃圾漏網）；hakkatv「返回／客家焦點／分享／收藏／reCAPTCHA」heading 全清，正文標題保留。
- hakkatv Jina 合併 heading（「#### 分享 #### 收藏 #### 相關新聞 …」連續行冇空行）：`_jina_md_to_html` 喺 heading 段 detect marker 截斷；普通段落句內「相關新聞稿」加閘門保護（有回歸測試）。
- vovworld（VOV5）經 Jina 拎到成頁（語言列、選單、播放器控制字、最新推薦列表、Director 頁腳）：
  - 生成路徑 `_vovworld_jina_prune`：由第一個 H1 到 Tag／最新推荐／Director 等站尾 marker 之前。
  - 清理層：H2 之前導航前言切走、Tag 行切尾、播放器垃圾（Remaining Time／dialog／字幕設定等 30+ 行）、reCAPTCHA／留言區、站頭 SVG／bg-audio／「Image N」假圖說全剔；Facebook 分享列喺標題與正文之間，確認唔做切尾 marker（唔會切走正文）。
  - 5 篇音頻節目頁本身冇 mp3 連結入 feed（舊轉換丟失），清完係空殼，會俾 substance 規則剔走，屬正確行為。
- 全樹模擬：5321 篇入面只有已知空殼會被剔（montsame 6、vovworld 音頻 5、uza 2），冇誤傷。
- 183 測試 OK（新增 HeadingBlockTests、RelatedTailTests、VovworldOldFormatTests、JinaInlineMarkerTests 等）。

### 第八輪追加（2026-12-15）：VOA 全頁播放器垃圾／wrapper 註解／標題重複

- 最新樹審計揪到：voacantonese／voachinese 經 Jina 拎到成頁（播放器控制字、站徽、節目表、分享列、突發新聞、相關內容推薦區、頁尾導航），28 篇帶 JW Player dialog 字串。
  - 全域 `_GLOBAL_JUNK_TEXT_RE`：JW Player 英文控制字（modal window／Stream Type／Loaded:／Duration／Close Modal Dialog 等）＋時間碼行＋Google Translate widget 字，所有源通用。
  - VOA 逐源 JUNK_TEXT／JUNK_IMG：播放／暫停／音量／嵌入／下載、站徽路徑、Google Translate 徽標、Twitter adsct 追蹤像素、節目表大段、導航尾（* 網上服務 等）、「相關內容」入 `_RELATED_TAIL_MARKERS`。
  - `.html` 結尾嘅假圖片源（VOA 敏感圖 interstitial）全域判 junk。
- thewitness：HTML 註解喺 `<html>` 之前令 wrapper regex 失效，4 篇保留成個文件。wrapper regex 改容許前置註解／doctype 同標籤屬性；`_sanitize_body` 剝走全部 HTML 註解。
- 同一篇入面標題文字出現第二次（段落或 heading）即剔，只留第一次（VOA preamble 標題＋正文前標題雙重複）。
- 全樹 5438 篇模擬：marker 清零；會變空殼只有真空頁（vovworld 音頻頁 3 篇、VOA 節目表頁 1 篇）。
- 188 測試 OK（新增 GlobalPlayerJunkTests、WrapperCommentTests、HeadingDuplicateTests、VoaChromeTests）。

### 第八輪追加二（2026-12-15）：重複圖片掃描（新樹）

- 新樹「同源 ≥50% 文章重複圖」掃描：cna 4 張、twreporter membership、matsunews uploads/ad、rtinews bannersmallimg、kbschinese tmusic 全部已係 AD 分類（文末廣告，保留正確）；VOA logo／adsct 已入 JUNK（下輪生效）。
- rcichinese w_635 相關文章縮圖同一張喺 49/50 篇重複：加入 `CROSSDUP_SLUGS`（模擬 480→431 張，零空殼，文章獨有圖保留）。
- vovworld `Frame 499 (2).png` 站頭橫額（17/17 篇）：JUNK_IMG 剔除（pattern 容許 %20 編碼）。
- 190 測試 OK。

### 第八輪追加三（2026-12-15）：markdown 殘留轉換／unnews 前言／tvbrics 標題

- `_sanitize_body` 補轉漏網 markdown 連結／圖片（Jina 合併段落形態）：`[text](url)`／`![alt](url)` 轉返 HTML；段中 `##` heading 標記清除。
- title 屬性 regex 容許跳脫引號 `\"`（VOA 連結 title 含 `\"說好故事\"` 實證，兩邊檔案同步改）。
- unnews Jina 全頁前言（歡迎來到聯合國／全球视野／搜索／语言／菜单／訂閱行）入 JUNK_TEXT，72 篇前言清零、正文保留。
- sggp 報頭頁混入文章流：熱線／编辑部／电子信箱／許可證／版权所有行入 JUNK_TEXT。
- tvbrics 標題尾綴（`| TV BRICS, 日期 | TV BRICS`）入 `_TITLE_RULES`。
- 全樹模擬 5438 篇：md-link 殘留 78→0、dialog／wrapper marker 全零。
- 193 測試 OK。注：呢批改動喺 CI run `49570451080`（`ec3215ad`）完成前唔 push（會令該輪 stale-skip），CI 落地後 rebase 再推並覆驗新 feeds。

### 第八輪追加四（2026-12-15）：生成 feeds wrapper 根因（清理層剔走又被包返）

- CI run `49570451080`（`ec3215ad`）成功落地（feeds commit `d693a7a1`），但生成 feeds 驗證揪到：多個源 100/100 篇仲有 `<html><body>`——清理層（`81d9880c`）剔走 wrapper 之後，`optimize_item_images` 用 `BeautifulSoup(..., "lxml")` 再 `str(soup)` 序列化，lxml 將片段包返做完整文件。
- 修復：新增 `_soup_html()` 抽返 body 內容做 fragment，套用到全部 4 個序列化點（省流／高清圖片最佳化、`_merge_hd_fallback`、`_xml_img_captions`）。
- 195 測試 OK（新增 SoupFragmentTests）。state DB 只存 URL 唔存內容，下輪 CI 重新生成即全清，唔使遷移。

### 第八輪追加五（2026-12-16）：CI 落地覆驗＋三個源補跑

- CI run `49570451080`（`ec3215ad`）成功，feeds `d693a7a1`；覆驗揪到 79/82 源已套用全部修正，rri／belta／thecollectivehk 逐字未變——查 CI log：belta 來源 503＋Jina 零連結 exit 2；rri／thecollectivehk 俾 `timeout 600` SIGTERM（Wayback 死圖連環重試），全部保留舊檔（設計行為，唔係碼 bug）。
- 本機補跑：rri（42 秒，71 篇）、thecollectivehk（489 秒，19 篇）成功，wrapper 清零；belta 本機 DNS＋Jina 零連結 exit 2，保留舊檔等下輪 CI（來源恢復／Jina 恢復時自動清）。
- CI run `49584240978`（`1b1d452d`）成功，feeds `37dc829b`：328 XML／17370 篇 validator ALL OK、parity 82/82、md-link 0、dialog 0；剩低 wrapper 只係上述三個 exit-2 源。
- 195 測試 OK。

### 第八輪追加六（2026-12-16）：belta 保留 feeds 遷移＋clean_feeds slug bug

- `clean_feeds.py belta` 遷移前零變化：主程式 slug 匹配仲係 `_50` 改名前嘅 `<slug>.md` 約定，傳 `belta` 根本配唔中任何檔（靜默跳過）。新增 `_base_slug_of()` 統一剝 `_50`／`_100`／`_hd` 後綴，slug 參數同傳入規則嘅 slug 兩邊都啱。
- 遷移 belta 8 檔（_50／_100×標準+HD）：13/13 篇保留、wrapper 清零、diff 只有 wrapper 行；本機補跑唔到嘅 belta 喺來源恢復前唔會再有 wrapper。
- 最終樹全量掃描（5327 篇 _100）：wrapper 0、md-link 0、dialog 0、XML 頁尾（原文出處）0、MD 頁尾行 0 檔、廣告分隔線保留（XML 429 篇／MD 全檔 1498 處，來源真廣告搬文末政策不變）。
- 196 測試 OK（新增 CleanFeedsSlugTests）；validator 328 XML／17410 篇 ALL OK。

### 第八輪追加七（2026-12-16）：未閉合 markdown 連結後備轉換

- 最新樹（`612bb2b4`）全量驗證：328 XML validator ALL OK、parity 82/82、wrapper 0、頁尾 0、廣告保留 422 篇；belta 已恢復（42 篇）但剩 1 篇 md-link 殘留。
- 根因：Jina 來源段落喺連結 title 引號未閉合時截斷，strict regex 要求閉合 `")` 而漏轉。`_sanitize_body` 加寬鬆後備 `_MD_LINK_OPEN_RE`（食到下一個標籤之前）；「所有新聞／熱門新聞」獨立 block 入 `_RELATED_TAIL_MARKERS` 切尾。
- 197 測試 OK（新增 UnclosedMdLinkTests）；clean 模擬全樹 md-link 清零，待下輪 CI 生成驗證。

### 第八輪追加八（2026-12-16）：VOA 已刪頁假文章＋alt 覆蓋審計

- 短正文掃描揪到 VOA 14 篇「此頁已不存在」／「此页没有内容。」刪除頁混入 feeds（Wayback 快照到站方已刪通知，正文只有「網頁地址不存在 Please use Search...」）：`_looks_like_block_page` 加 VOA 已刪頁標題＋「网页地址不存在／網頁地址不存在」偵測，直連／Jina／Wayback 三路一致。
- alt 覆蓋審計：akp／bacninhnews／bernama／deutschland／fhbs／kabar／kinmennews／nhkenglish／tdm／titv 係 0%——抽查證實來源本身冇 alt（bacninhnews 提取 13 篇圖全部 bare src；tdm API 圖冇 alt 欄位；其餘為站徽／播放器圖），提取忠實、唔 invent，唔係 bug。
- 199 測試 OK（新增 VoaGonePageTests 2 個）。

### 第九輪（2026-12-16）：同文重複 alt 文字

- 用戶追加要求：同一篇文章入面唔好重複 alt 文字。全樹審計（5195 篇）：277 篇有重複 alt 值（factchecklab 99、mediaselangor 57——每張圖都攞標題做 alt、twreporter 34、hkcitycreation 26 等），另 3 篇有重複可見 `<em>` 圖說。
- 修復：`feed_clean._dedupe_alt_and_captions()` 喺 `clean_article_html` 出口統一處理——相同 alt 只留首次（其後剔 alt 屬性、圖保留），完全由 `<em>` 組成嘅圖說段重複只留首次；`clean_feeds._clean_article_lines` MD 路徑同步（重複 alt 行改無 alt 置中格式、獨立圖說行去重）。
- 模擬驗證：全樹去重後 dup-alt 277→0、dup-caption 3→0。202 測試 OK（新增 DuplicateAltTests 3 個）。

### 第十輪（2026-12-16）：alt 去重上線驗證＋URL-only 空殼＋DW 服務頁

- CI `49691750770`（`2ba801f8`）完成後全樹驗證：dup-alt **0**（前 277）、dup-caption **0**（前 3，XML 同 MD 兩邊都量度）、VOA 已刪頁 **0**、頁尾 **0**、廣告分隔線 **492** 篇保留；validator ALL OK（328 XML／18,128 篇）、parity 82/82。
- 短正文掃描揪到 cofacts **40** 篇標題＋正文淨係 Facebook／YouTube 分享連結（無查核內容）：`has_substance` 加「正文淨係一條 URL 且無圖＝空殼」守衛（原文單一 token 先算，避免誤殺以 URL 開頭嘅正常長文——shihang 實證初版守衛誤剔 6 篇，已修正並加回歸測試）。
- DW 服務頁假文章 2 篇：「時事通訊登記」（a-15718269）、「Legal notice」（legal-notice/a-66186090）——`dwchinese` exclude_keywords 加入，regen 82 檔（`git diff --stat` 確認只 dwchinese.py 2 行變）。
- 207 測試 OK（新增 UrlOnlySubstanceTests、UrlOnlyGuardPrecisionTests 共 4 個）。

### 第十一輪（2026-12-16）：UN News 播放器／站頭殘留

- unnews 影片頁實證：JW 播放器控制字逐段入正文（Video 3／4、Seek 10 seconds backwards／forward、00:00 / 39:08、Mute、Volume control、Settings、Turn on Picture in picture、Show Full screen、Play video、Share、Loading），另有「下載適用於您的 iOS 或 Android 設備的聯合國新聞應用程序」（`<a>` 令文字化後多空格，舊規則失效）同 Jina 將站頭導航＋標題＋播放器撈入同一 `<p>` 嘅個案（「跳至主要內容/導航 … 訂閱 … Play video」）。
- 修復：全域 `_GLOBAL_JUNK_TEXT_RE` 加播放器控制字（只 match 整段完全相符，內文提到 Video 3／share 唔受影響）；unnews JUNK_TEXT 加分享列（Weibo Twitter 打印 電子郵件）、日期＋欄目行、音頻播放器行、`下載適用於您的…聯合國新聞應用程序` 寬鬆前綴、`播放 video` 字樣；`clean_article_html` 對 unnews 加站頭前綴剝除。
- 模擬 100 篇 unnews：播放器／站頭殘留 100→0。211 測試 OK（新增 PlayerUiJunkTests、UnnewsHeaderGlueTests 5 個）。

### 第十二輪（2026-12-16）：feeds 全面去 HTML 轉義（CDATA／plaintext 化）

- 用戶新要求：XML／Atom／Markdown feeds 嘅（feed＋圖片）（標題／內文／上下文／URL）都唔可以有 HTML 轉義或其他編碼，要 CDATA 化／plaintext 化。
- 現狀審計（328 XML＋328 MD）：entry 標題已 0 實體；CDATA 內容仍有 304,076 個實體（`&amp;` 303,696——主要係 wsrv 圖片 URL query；`&gt;` 316、`&quot;` 48、`&lt;` 16）；MD 有 788 個（`&quot;` 348、`&#x27;` 320、`&amp;` 120，全部喺 alt／圖說 HTML）；CDATA 外 3,292 個 `&amp;` 喺 `<id>`／`<link href>`。
- 新增 `feed_clean.plaintext_html()`：文字節點＋屬性值＋URL 全部 `html.unescape` 還原做原文，只保留 **HTML 合法性必需** 嘅轉義——文字 `<`、屬性引號（有 `"` 冇 `'` 就自動改用單引號包）、同「解碼後會變 character reference」嘅 `&`（用 `html.entities.html5` 全表＋legacy 無分號前綴判斷，`AT&T`、`?w=800&ssl=1` 呢類保持裸 `&`）。裸 `<`／`>` 文字、`&quot;`、`&#x27;`、`&gt;` 全部唔再出實體。
- 接線：`_engine.build_feed` 內容（連 `_xml_img_captions` 圖說）同 `build_markdown` 標題／meta／作者／圖片行／圖說／標籤全部經 plaintext；`clean_feeds._clean_article_lines` MD 行同步。
- `_atom_cdata` 升級做 `feed_clean.atom_cdata_normalize()`（跳過已 CDATA 元素、避免二次解碼），覆蓋元素擴至 `content|summary|title|id|name|subtitle`；`_engine` delegate、`clean_feeds` XML 遷移路徑共用同一份。`<id>` 有 `&` 都 CDATA 化。淨低 `<link href>`／`<category term>` 呢類 **XML 屬性** 必須用 `&amp;`（XML 規格唔准 CDATA／裸 `&` 落屬性），reader 會自動解碼。
- 實測 cna（MAX_ITEMS=3）＋8world legacy 遷移：XML CDATA 內外 0 實體、MD／HD 0 實體、圖片 URL 全部裸 `&`（`wsrv.nl/?n=-1&we&w=800&output=webp...`）、id／name／subtitle CDATA。214 測試 OK（新增 PlaintextOutputTests 3 個）。
- 第十二輪追加（同日）：針對全量重複段落審計揪到嘅來源樣板殘留，新增精準清理（全部有回歸測試，222 個測試 OK）：
  - `belta`：Jina 全頁轉換會將站頭選單＋首頁新聞列表擺喺正文前（38/42 篇）；第一個 h1/h2 之前有 ≥5 條 `belta.by` 連結就切走，正文保留。
  - `rcichinese`：Jina 文章頁將其他文章段落黐喺署名行之後（50/50 篇）；有「adaptation en chinois par …」署名行就切喺署名後；冇署名行嗰批用 `TEXT_CROSSDUP`（門檻 10 篇／35%，實測 5 段重複率 48-50%，照片 credit 行最多 12% 唔會誤中）剔走。
  - `hakkanews`／`rnzchinese`：文末相關文章 rail＝連續「圖片＋圖說卡」，連續 ≥2 張先當 rail 成群剔走（單張結尾相保留）；hakkanews 20/100 篇、rnz 16/43 篇受影響。
  - `rnzchinese`：`Link: https://…` metadata 行、翻譯意見回饋 callout、「© RNZ, original at」版權行剔走。
  - `rfacantonese`：「關於亞洲事實查核實驗室」自我介紹盒（14/61 篇逐字重複）剔走，另加入 `TEXT_CROSSDUP_SLUGS`。
  - `ptstaigi`：mangled DOCTYPE 殘留段（`html PUBLIC "-//W3C//DTD…`，37/39 篇）全域 junk 剔走。
  - `vietnamplus`：`_pick_content_node` 新增專用正文容器 class（`article__body`／`cms-body`／`zce-content-body`／`article-body`）優先；舊邏輯 max 揀到 `main`，正文尾黐晒相關文章標題＋摘要（4 篇煙霧實測修正後正文 2-5 段、零相關卡）；`_clean_soup_for_content` 同步剔 `article-relate`／`box-related-news`／`data-source=related-news` 盒。
  - 實測：六個源全量模擬殘留 0、`substance_kept` 全部 100%、belta 文字量 32%（其餘係首頁列表）、其他源 64-95%；vietnamplus／hakkanews／rcichinese／rnzchinese 真源煙霧跑全部成功、XML／MD 零實體。
- 第十二輪第二階段（同日）：全量模擬審計再揪嘅殘留——`shihang` 純 URL 導航行（13/13 篇）、`voacantonese`／`voachinese` 敏感內容遮罩佔位字（23／50 篇）同 VOA 分享列（`* 复制链接`，56 篇）、`vovworld` 留言表（發表評論／reCAPTCHA／審核後發布／發送評論，57 篇）、`undpzh` 文末黐同一篇英文新聞稿全文（4/4 篇）、`sbschinese` 追蹤專頁提示 AD_TEXT pattern 有「的」字 typo 永遠唔中（16 篇，修正後正確歸類廣告搬文末）。全部有回歸測試（228 個 OK），shihang／voachinese 真源煙霧 0 殘留、XML／MD 0 實體。
- 政策保留（審計仍然見到但係刻意）：twreporter 捐款呼籲、sbschinese 追蹤專頁提示、dwchinese Instagram 宣傳（AD_TEXT 真 house ad）；bbcchinese／bbcsimp AI 翻譯聲明、rri 版權聲明（來源法律／編輯披露）；rnzchinese 共用插圖（文章本身 lead image，非 rail）。
- 第十二輪第三階段（同日）：全量遷移（328 XML＋329 MD）揪出嘅最後 62 個 CDATA 內實體同 74 個 MD 實體，全部歸零：
  - `&amp;` 假實體誤判：`_amp_is_ambiguous` 以前用 `html.entities.html5` 全表前綴判斷，`?isvideo=shortvideo&amp;lang=zh-hant` 嘅 `&lang=` 被當成實體（`lang;` 存在）而保留 `&amp;`；而家只有「完整實體名＋分號」或 legacy（可無分號）實體先保留，tdm 兩處 URL 還原裸 `&`。
  - alt 單雙引號：HTML 屬性值同時有 `"` 同 `'` 嗰陣冇合法裸引號寫法，焗住 `&quot;`（rthken「"largest ever"」、sbschinese、rcichinese 48 張、unnews）。`_dedupe_alt_and_captions` 改為將呢類 alt 文字搬做可見 `<em>` 圖說、剔走 alt 屬性；alt 同現有 `<em>` 圖說逐字相同都剔 alt（文字已可見）。`_xml_img_captions`／`build_markdown` 有防禦式同款處理。
  - MD 純文字行：`clean_feeds` 以前全行經 `plaintext_html`，文字 `<` 被轉義（cofacts「&lt;6000 #」）；新增 `feed_clean.plaintext_md_text()`，標題／作者／標籤／純文字行唔再 escape `<`，HTML 圖行維持屬性轉義；MD 圖行同時有單雙引號 alt 就轉圖說。
- 全量遷移實測（`/tmp/opencode/mig48`，由 `cur46` 快照重跑）：CDATA 內實體 **0**（前 304,076）、MD 實體 **0**（前 788）；只剩 28 個 XML 嘅屬性值 1,646 個 `&amp;`（`<link href>`／`<category term>` 等，XML 規格必需，reader 自動解碼）。rthken／cofacts 真源煙霧跑 XML／MD 全部 0 實體、正文正常。233 測試 OK（新增 PlaintextEntityEdgeTests 5 個）。
