#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每來源文章內容清理：剔除唔屬於文章本身嘅樣板／系統雜訊；廣告保留但一律搬到文章末尾。

同一套規則用喺三個地方：
  1. 生成腳本（<slug>.py）抓到內容之後（clean_article_html）
  2. 組 feed／MD 之前跨文章剔走重複出現嘅站方圖片（dedup_items）
  3. 郵票式清理已提交嘅 feeds/*.md 同 feeds/*.xml（clean_feeds.py）
"""
import html as html_mod
import os
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, quote, unquote, urljoin, urlparse

_ATTR_RE = re.compile(r"src=[\"']([^\"']*)[\"']")
_TAG_RE = re.compile(r"<[^>]+>")
_TAGLIKE_RE = re.compile(r"</?[A-Za-z][A-Za-z0-9]*(?:\s[^<>]*)?>")
_BLOCK_RE = re.compile(r"<p\b[^>]*>.*?</p\s*>|<h[1-6]\b[^>]*>.*?</h[1-6]\s*>|<img\b[^>]*/?>", re.S)
_WSRV_HOSTS = ("wsrv.nl", "images.weserv.nl")
_SRC_ATTR_RE = re.compile(r"(src\s*=\s*[\"'])([^\"']*)([\"'])", re.I)
_DOUBLE_SCHEME_RE = re.compile(r"^https?://[^/\s\"']+?(https?://\S+)$")
_PORT_443_RE = re.compile(r"^http://([^/\s\"']+):443(/.*)$")
_PORT_80_RE = re.compile(r"^https://([^/\s\"']+):80(/.*)$")
_IDENT_RTHK_RE = re.compile(r"_(?:L|M|S)_(?=\d{10,}\.)", re.I)
_IDENT_RTHK_END_RE = re.compile(r"_(?:L|M|S)(\.[a-z0-9]+)$", re.I)
_IDENT_WP_SIZE_RE = re.compile(r"-\d{2,5}x\d{2,5}(\.[a-z]+)$", re.I)


def _is_wsrv(src):
    return any(host in src for host in _WSRV_HOSTS)


def repair_malformed_url(url):
    """修復來源 HTML 入面嘅畸形絕對 URL。

    實測兩類：雙 scheme 黐連（``https://akp.gov.khhttps://cloud...``，來源站
    自己啲 HTML 已經壞咗）、scheme 同 port 對調（``http://host:443/...``）。
    只喺 host 之後直黐第二個 scheme 先當畸形，正常 path 含 ``https://``
    （如 wsrv.nl 嘅 url= 參數）唔會誤傷。
    """
    u = (url or "").strip()
    for _ in range(2):
        m = _DOUBLE_SCHEME_RE.match(u)
        if m:
            u = m.group(1)
            continue
        m = _PORT_443_RE.match(u)
        if m:
            u = "https://" + m.group(1) + m.group(2)
            continue
        m = _PORT_80_RE.match(u)
        if m:
            u = "http://" + m.group(1) + m.group(2)
            continue
        break
    return u


_LEGACY_PHOTON_RE = re.compile(r"^https?://i3\.wp\.com/([^/?#]+)(/[^?#]*)?(?:\?[^#]*)?(?:#.*)?$", re.I)


def strip_legacy_photon(url):
    """還原舊 Photon 直連（``i3.wp.com/<host>/<path>``）做原始圖片 URL。

    wsrv.nl 政策封 i3.wp.com（HTTP 400 Domain or TLD blocked by policy），
    新輸出已完全唔再產生呢類 URL；舊 feed 遷移時還原做
    ``https://<host>/<path>``，丟走 Photon 自己嘅 query（w／ssl／quality），
    原始簽名 path 保持不變。
    """
    u = (url or "").strip()
    m = _LEGACY_PHOTON_RE.match(u)
    if not m:
        return u
    return "https://" + m.group(1) + (m.group(2) or "")


def strip_legacy_photon_in_html(text):
    """HTML 內所有舊 Photon 直連圖片 src 還原（用於遷移既有 feed 內容）。"""
    if not text or "i3.wp.com" not in text:
        return text

    def _repl(match):
        return match.group(1) + strip_legacy_photon(html_mod.unescape(match.group(2))) + match.group(3)

    return _SRC_ATTR_RE.sub(_repl, text)


def real_src(src):
    """由 wsrv.nl 代理網址抽返真正原圖網址，方便做樣板比對。"""
    src = strip_legacy_photon(html_mod.unescape(src or "").strip())
    if _is_wsrv(src):
        try:
            qs = parse_qs(urlparse(src).query)
            url = qs.get("url", [""])[0]
            if url:
                return repair_malformed_url(unquote(url).strip())
        except Exception:
            pass
    return repair_malformed_url(src)


def img_identity(src):
    """圖片身份（去重用）：解包裝＋修畸形 URL＋剝走尺寸變體標記，淨返 host+path。

    同一張相嘅唔同尺寸／裁剪版本（RTHK ``_L_/_M_/_S_``、WP ``-800x450`` 後綴、
    wsrv 包裝）會歸一做同一身份；query 參數唔計入身份。
    """
    u = repair_malformed_url(real_src(src))
    try:
        p = urlparse(u)
    except Exception:
        return u
    path = p.path.lower()
    path = _IDENT_RTHK_RE.sub("_", path)
    path = _IDENT_RTHK_END_RE.sub(r"\1", path)
    path = _IDENT_WP_SIZE_RE.sub(r"\1", path)
    return p.netloc.lower() + path


def _compile_all(patterns):
    return tuple(re.compile(p) for p in patterns)


# 樣板／系統雜訊文字（唔屬於文章，直接剔除）
JUNK_TEXT = {
    "cna": (
        r"^本網站之文字、圖片及影音",
        r"^請同意我們的隱私權規範",
    ),
    "bbcchinese": (
        r"此文包含Google\s*YouTube提供",
    ),
    "rnzchinese": (
        # 翻譯意見回饋 callout＋文末版權行（Jina 文章頁實證 2026-12-16，29/43 篇）
        r"^您对我们的翻译满意吗",
        r"^© RNZ, original at\b",
    ),
    "rfacantonese": (
        # 「關於亞洲事實查核實驗室」自我介紹盒：14/61 篇逐字重複嘅站方樣板（2026-12-16 實證）
        r"^亞洲事實查核實驗室（Asia Fact Check Lab）針對當今複雜媒體環境",
    ),
    "bbcsimp": (
        r"此文包含Google\s*YouTube提供",
    ),
    "dwchinese": (
        r"^To view this video please enable JavaScript",
        r"德國之聲版權聲明",
        r"^Time schedule:",
        r"^Measures: dw\.com is constantly being improved",
        r"You can learn more about Chartbeat",
        r"privacy policy of the service provider AT Internet",
        r"opt-out procedure of the service provider",
    ),
    "twreporter": (
        r"^Copyright © The Reporter",
    ),
    "globalvoices": (
        r"·\s*所有文章\s*$",
        r"本文來自全球之聲發聲計畫",
        r"本文來自「築橋」計畫",
    ),
    "tfc": (
        r"特別感謝排行榜技術提供",
        r"特別感謝排行榜資料來源",
    ),
    "abcchinese": (
        r"^Topic: ",
    ),
    "8world": (
        r"Set 8world as your preferred source on Google",
        r"Vertical Video grid list items",
        r"start of custom page design",
    ),
    "rthkch": (
        r"googleoff",
        r"Snowplow",
        r"st-module-content",
        r"K2 Plugins",
        r"K2 Item Layout",
        r"Modules Anywhere",
        r"avatar-go-to-top",
        r"JoomlaWorks",
        r"Social sharing added by RTHK",
        r"^width: \d+px",
        r"gh_btn_share",
        r"class=\"youtube\"",
        r"class=\"instagram\"",
    ),
    "rthken": (
        r"googleoff",
        r"Snowplow",
        r"st-module-content",
        r"K2 Plugins",
        r"K2 Item Layout",
        r"Modules Anywhere",
        r"avatar-go-to-top",
        r"JoomlaWorks",
        r"Social sharing added by RTHK",
        r"^width: \d+px",
        r"gh_btn_share",
        r"class=\"youtube\"",
        r"class=\"instagram\"",
    ),
    "belta": (
        r"Copyright ©Belarusian Telegraph Agency",
        r"必須有指向資料來源",
        r"使用資料條件",
    ),
    "hakkanews": (
        r"fb-comment-title",
        r"fb-root",
        r"class=\"fb-comments\"",
    ),
    "vovworld": (
        r"\[if IE",
        r"^45 Ba Trieu, Hanoi, Vietnam\s*$",
        r"^关注 VOVworld:\s*$",
        r"^Listen on$",
        r"^##\s",
        r"^Menu footer",
        r"^版权所有 © VOV5",
        r"^Viết bình luận\s*$",
        r"^This site is protected by reCAPTCHA",
        r"^您的评论将在发布前经过审核",
        r"^您的评论将在审核后发布",
        r"^提交评论",
        r"^发表评论或提问",
        r"^发送评论",
        r"^Video Player is loading",
        r"^Play Video$",
        r"^Play Skip Backward Skip Forward",
        r"^Mute$",
        r"^Current Time",
        r"^Duration-:-:-",
        r"^Loaded: \d+(?:\.\d+)?%$",
        r"^0:00:00$",
        r"^Stream Type LIVE",
        r"^Seek to live",
        r"^Remaining Time",
        r"^1x$",
        r"^Playback Rate",
        r"^Chapters$",
        r"^\* Chapters",
        r"^Descriptions$",
        r"^\* descriptions off",
        r"^\* subtitles settings",
        r"^\* subtitles off",
        r"^Subtitles$",
        r"^Audio Track$",
        r"^\* default, selected",
        r"^Picture-in-Picture Fullscreen",
        r"^Fullscreen$",
        r"^This is a modal window",
        r"^Beginning of dialog window",
        r"^Text Color Opacity",
        r"^Font Size Text Edge Style",
        r"^Reset restore all settings",
        r"^Close Modal Dialog End of dialog window",
        r"^[0-9][0-9]:[0-9][0-9]$",
        r"^/$",
        # 冇 alt 嘅圖 Jina 會用「Image N」做圖說文字（em 段）；呢啲唔係真圖說，
        # 連埋張 junk 圖（bg-audio 呢啲站飾）同佢嘅殘留圖說一齊剔
        r"^Image \d+$",
        r"^Image \d+: (?:Facebook Share|Arrow Right|BÁO ĐIỆN TỬ TIẾNG NÓI VIỆT NAM)$",
        # 站尾分享列／相關列表分隔點／查看全部／頁腳職員名單／Tag 模板行（2026-12-15 實證）
        r"^Facebook$",
        r"^●$",
        r"^查看全部\s*$",
        r"^Tag:VOV",
        r"^越南之声对外部\s*$",
        r"^\[VOVWORLD\] -\s*$",
        r"^VOV5\s*$",
        r"^VOVWORLD\s*$",
        r"^Director: ",
        r"^Deputy Director: ",
        r"^\(084\) 38266707",
    ),
    "redants": (
        r"^请电邮[:：]\s*antseditorial@redants\.sg",
        r"^Red Anthill Ventures Pte\. Ltd\. 版权所有",
    ),
    "hkcitycreation": (
        r"^分享到 (?:Facebook|WhatsApp|Telegram)",
        r"^以電子郵件將連結傳送給朋友",
    ),
    "yna": (
        r"^【版权归韩联社所有",
    ),
    "akp": (
        r"Address\s*:\s*\u200b?#62, Preah Monivong",
        r"^© Copyright AKP",
    ),
    "twreporter": (
        r"^© \d{4} All rights reserved\.?$",
        r"^(?:Spotify|Apple Podcast|Google Podcast|KKBOX)｜",
    ),
    "hakkatv": (
        r"^(?:返回|分享|收藏|APP下載|社群媒體|接受|客家焦點|A)$",
        r"^本站採用 reCAPTCHA",
        r"^本網站使用 Cookies",
        r"^© \d{4} Hakka TV",
    ),
    "voacantonese": (
        r"^前進$",
        r"^關閉 後退 前進$",
        r"^Print Options:",
        r"^\* - \[x\]",
        r"^取消 打印$",
        r"^關注我們$",
        r"^檢索$",
        r"^直播$",
        r"^分享$",
        r"^突發新聞$",
        r"^代碼已複製到剪貼板。$",
        r"^彈出播放器$",
        r"^嵌入 分享$",
        r"^source switch$",
        r"^\* \d+ kbps\b",
        r"^\*(?: \*)+$",
        r"^Follow us$",
        r"^打印$",
        r"^\* 關注我們$",
        r"^\* 視頻$",
        r"^\* 音頻$",
        r"^\* 聯絡我們$",
        r"^\* 新聞報導$",
        r"^\* 聚合新聞$",
        r"^\* 關於我們$",
        r"^\* 其他信息$",
        r"^(?:XS|SM|MD|LG)$",
        r"^Image \d+: site logo$",
        r"^\* Copy link\b",
        r"^\[.{1,120}\]\(https://www\.voacantonese\.com/",
        r"^Image \d+: Google Translate$",
        r"^Powered by Translate$",
        r"^Video \d+$",
        r"^VOA快訊$",
        r"^(?:中國時間|中国时间) \d{1,2}:\d{2}\b",
        r"^播放$", r"^暫停$", r"^暂停$", r"^音量$", r"^嵌入$",
        r"^下載$", r"^下载$",
        r"^沒有媒體可用資源$", r"^没有媒体可用资源$",
        r"^代碼已複製到剪貼板。$", r"^代码已经复制到剪贴板。$",
        r"^(?:更換播放源|更换播放源)",
        r"^\* \d+p\b",
        r"^(?:寬度 px 高度 px|宽度 px 高度 px)$",
        r"^(?:北京時間|北京时间) 星期日\b",
        r"^\* (?:更換播放源|更换播放源)",
        r"^\* (?:網上服務|网上服务|衛星資訊|衛星信息|卫星信息)$",
        r"^(?:中國時間|中国时间)$",
        r"^This item is part of$",
    ),
    "voachinese": (
        r"^\* 复制链接",
        r"^前进$",
        r"^关闭 后退 前进$",
        r"^Print Options:",
        r"^\* - \[x\]",
        r"^取消 打印$",
        r"^关注我们$",
        r"^检索$",
        r"^直播$",
        r"^分享$",
        r"^突出新闻$",
        r"^代码已复制到剪贴板。$",
        r"^弹出播放器$",
        r"^嵌入 分享$",
        r"^source switch$",
        r"^\* \d+ kbps\b",
        r"^\*(?: \*)+$",
        r"^Follow us$",
        r"^打印$",
        r"^\* 关注我们$",
        r"^\* 视频$",
        r"^\* 音频$",
        r"^\* 联系我们$",
        r"^\* 新闻报道$",
        r"^\* 聚合新闻$",
        r"^\* 关于我们$",
        r"^\* 其他信息$",
        r"^(?:XS|SM|MD|LG)$",
        r"^Image \d+: site logo$",
        r"^\* Copy link\b",
        r"^\[.{1,120}\]\(https://www\.voachinese\.com/",
        r"^Image \d+: Google Translate$",
        r"^Powered by Translate$",
        r"^Video \d+$",
        r"^VOA快讯$",
        r"^(?:中國時間|中国时间) \d{1,2}:\d{2}\b",
        r"^播放$", r"^暫停$", r"^暂停$", r"^音量$", r"^嵌入$",
        r"^下載$", r"^下载$",
        r"^沒有媒體可用資源$", r"^没有媒体可用资源$",
        r"^代碼已複製到剪貼板。$", r"^代码已经复制到剪贴板。$",
        r"^(?:更換播放源|更换播放源)",
        r"^\* \d+p\b",
        r"^(?:寬度 px 高度 px|宽度 px 高度 px)$",
        r"^(?:北京時間|北京时间) 星期日\b",
        r"^\* (?:更換播放源|更换播放源)",
        r"^\* (?:網上服務|网上服务|衛星資訊|衛星信息|卫星信息)$",
        r"^(?:中國時間|中国时间)$",
        r"^This item is part of$",
    ),
    "sggp": (
        r"^热线:",
        r"^编辑部:",
        r"^电子信箱:",
        r"^由越南新闻与传播部所属报刊局",
        r"^西贡解放日报版权所有$",
    ),
    "unnews": (
        r"^欢迎来到联合国",
        r"^全球视野, 常人故事$",
        r"^(?:搜索|语言|菜单)$",
        r"^Audio and Subscription$",
        r"^直接通过您的邮箱接收每日更新",
        # 段落內有 <a> 標籤，文字化後會變「下載適用於您的 iOS 或 Android 設備」；
        # 另有連結文字缺失變體「下载适用于您的或设备的联合国新闻应用程序」，一律按前綴剔
        r"^下载适用于您的.*联合国新闻应用程序$",
        r"^(?:Weibo|Twitter|Facebook)\b.*\b(?:电子邮件|打印|列印)$",
        r"^\d{4}年\d{1,2}月\d{1,2}日\s+\S{2,12}$",
        r"^收听音频$",
        r"正在播放\s*当前正在播放的音频项目$",
        r"^本节目音频不得用于人工智能训练和应用。$",
    ),
}

# 廣告／宣傳文字（屬於廣告，保留但搬到文章末尾）
AD_TEXT = {
    "cna": (
        r"^選擇與事實站在一起",
        r"^下載中央社「一手新聞」APP",
    ),
    "dwchinese": (
        r"DW\s*中文\s*有\s*Instagram",
    ),
    "sbschinese": (
        r"^Share this with family and friends\s*$",
        # 舊 pattern 有「的」字 typo（請登上的 SBS）永遠唔中，改前綴配對（2026-12-16 實證 16 篇）
        r"^瀏覽更多最新時事資訊，請登上\s*SBS",
        r"SBS\s*中文堅守",
    ),
    "twreporter": (
        r"這篇文章的完成有賴讀者的贊助",
        r"這篇文章有賴讀者的贊助完成",
        r"邀請你加入 3 種支持方案",
        r"衛部救字第",
        r"獨立的精神，是自由思想的條件",
        r"在艱困的媒體環境，《報導者》堅持",
        r"台灣第一個由公益基金會成立的網路媒體",
        r"你的支持能幫助《報導者》",
    ),
    "thewitness": (
        r"訂閱／贊助／購物",
    ),
    "kbschinese": (
        r"《漫話國樂》\s*水龍吟 / 御史登場 / 珍島喪輿遊戲歌",
    ),
}

# 樣板／系統雜訊圖片（唔屬於文章，直接剔除）
JUNK_IMG = {
    "bbcchinese": (
        r"static\.files\.bbci\.co\.uk",
    ),
    "bbcsimp": (
        r"static\.files\.bbci\.co\.uk",
    ),
    "twreporter": (
        r"logo-header\.release\.svg",
        r"logo-footer-white\.release\.svg",
    ),
    "globalvoices": (
        r"secure\.gravatar\.com",
        r"cc-by-icons-300\.png",
        r"gv-static/img/",
        r"local-avatars/",
        r"-400x300\.(?:jpe?g|png|webp)$",
        r"the-bridge-600\.png$",
    ),
    "annielab": (
        r"secure\.gravatar\.com",
        r"-60x60\.",
    ),
    "ptsnews": (
        r"news\.pts\.org\.tw/images/icon-",
    ),
    "rthkch": (
        r"newsstatic\.rthk\.hk/frontend_images/",
        r"waiting\.gif",
    ),
    "rthken": (
        r"newsstatic\.rthk\.hk/frontend_images/",
        r"waiting\.gif",
    ),
    "belta": (
        r"informer\.yandex\.ru",
    ),
    "kabar": (
        r"/static/images/banner_kg\.png$",
    ),
    "rri": (
        r"RRI-logo-banner",
        r"logo-rri-fundal",
        r"stiri-chineza",
        r"themes/rri/images/foto-default",
    ),
    "sputnikzh": (
        r"cdn\.sputniknews\.cn/i/loader\.svg",
        r"cdn\.sputniknews\.cn/i/logo/logo\.svg",
        r"cdn\.sputniknews\.cn/i/wechat\.png",
        r"cdn\.sputniknews\.cn/i/sites/cn/cn-license\.png",
    ),
    "matsunews": (
        r"www\.matsu-news\.gov\.tw/frontend/img/I?top2\.png",
        r"www\.matsu-news\.gov\.tw/logo520\.png",
    ),
    "mangmang": (
        r"substackcdn\.com/image/fetch/.*w_36,h_36",
    ),
    "vovworld": (
        r"vovworld\.vn/themes/custom/[^\"']*\.svg",
        r"vovworld\.vn/sites/default/files/2026-04/logovov5\.png",
        r"vovworld\.vn/themes/custom/vov_5/images/bg-audio\.png",
        r"vovworld\.vn/sites/default/files/2026-03/Frame[^\"']*\.png",
    ),
    "kinmennews": (
        r"kmdn\.gov\.tw/media/\d+/fblogo-ss\.jpg",
    ),
    "rcichinese": (
        r"images\.radio-canada\.ca/q_auto,w_160/",
    ),
    "voacantonese": (
        r"voacantonese\.com/Content/responsive/",
        r"gstatic\.com/images/branding/(?:googlelogo|productlogos/translate)",
        r"(?:t\.co|analytics\.twitter\.com)/i/adsct",
    ),
    "voachinese": (
        r"voachinese\.com/Content/responsive/",
        r"gstatic\.com/images/branding/(?:googlelogo|productlogos/translate)",
        r"(?:t\.co|analytics\.twitter\.com)/i/adsct",
    ),
}

# 廣告／宣傳圖片（屬於廣告，保留但搬到文章末尾）
AD_IMG = {
    "cna": (
        r"imgcdn\.cna\.com\.tw/www/website/img/(?:support|appstore|googleplay)\.(?:svg|png)",
        r"imgcdn\.cna\.com\.tw/www/website/img/google-news\.png",
        r"imgcdn\.cna\.com\.tw/www/website/img/ad300x223\.jpg",
    ),
    "twreporter": (
        r"membership-promo",
    ),
    "thecollectivehk": (
        r"/Payme(?:-|\.|_)",
    ),
    "kbschinese": (
        r"worldimg\.kbs\.co\.kr/src/images/tmusic/",
    ),
    "8world": (
        r"/vibes_(?:mailing|app|telegram)_graphic",
    ),
    "matsunews": (
        r"www\.matsu-news\.gov\.tw/uploads/ad/",
    ),
    "rtinews": (
        r"d1qd3zoyy91a2c\.cloudfront\.net/image/rti/images/bannersmallimg/",
    ),
}

# 同一張圖喺大量文章重複出現＝站方站飾（相關文章縮圖、橫額等），唔屬於文章，剔除
CROSSDUP_SLUGS = frozenset({
    "bbcchinese",
    "bbcsimp",
    "globalvoices",
    "annielab",
    "8world",
    # 以下係逐源實測：同一張圖喺 ≥30% 文章重複出現（站方橫額／主題圖／
    # 預設圖漏入正文），先擴充入嚟；廣告圖由 classify 豁免，唔會被誤剔。
    "akp",
    "appchinese",
    "belta",
    "bernama",
    "cna",
    "factchecklab",
    "hakkanews",
    "kbschinese",
    "rnzchinese",
    "shihang",
    "swissinfo",
    "thecollectivehk",
    "trtchinese",
    "twreporter",
    "yna",
    # ctsnews 每篇文章頁都嵌同一組 4 張 YouTube 影片縮圖（19/19 篇完全相同的相關影片
    # widget，2026-12-15 實證），當站方樣板剔走；文章自己嘅相片唔受影響
    "ctsnews",
    # 以下兩個源每頁都嵌「相關文章」縮圖組，同一批圖喺幾十篇文章重複（2026-12-15 實證）：
    # ptstaigi 3 張 -small.png 39/39 篇；unescozh small_fixed 縮圖 94/100 篇；
    # rcichinese 嘅 w_160 縮圖已入 JUNK_IMG 精準剔（保留 w_635/w_740 文章圖），唔使 crossdup
    "ptstaigi",
    "unescozh",
    # rcichinese 相關文章 rail 喺 w_635 尺吋都重複同一批縮圖（putin 圖 49/50 篇實證）；
    # crossdup 只剔跨篇重複，文章獨有圖保留（2026-12-15 模擬 480->431，零空殼）
    "rcichinese",
})
CROSSDUP_MIN_COUNT = 5
CROSSDUP_MIN_RATIO = 0.3

# 個別來源可以用返低啲門檻（例如 8world 唔多相關新聞圖只重複十幾次）
CROSSDUP_THRESHOLDS = {
    "8world": (10, 0.2),
}

# 跨文章重複出現嘅樣板文字行（例如 8world 嘅相關新聞標題、twreporter 嘅延伸閱讀摘要）都剔走
TEXT_CROSSDUP_SLUGS = frozenset({"8world", "twreporter", "rfacantonese", "rcichinese", "undpzh"})
TEXT_CROSSDUP_MIN_COUNT = 6
TEXT_CROSSDUP_MIN_RATIO = 0.2
TEXT_CROSSDUP_MIN_LEN = 12

# 文字去重個別來源可以用返低啲門檻
TEXT_CROSSDUP_THRESHOLDS = {
    "twreporter": (5, 0.12),
    "rfacantonese": (6, 0.15),
    # Jina 文章頁會將其他文章段落黐喺文末（5 段分別出現喺 48-50% 篇，2026-12-16 實證）；
    # 照片 credit 行最多 12%，唔會誤中
    "rcichinese": (10, 0.35),
    # UNDP 中文站將同一篇英文新聞稿全文黐喺每篇文末（4/4 篇實證），全段剔走
    "undpzh": (3, 0.5),
}

_JUNK_TEXT = {slug: _compile_all(pats) for slug, pats in JUNK_TEXT.items()}
_AD_TEXT = {slug: _compile_all(pats) for slug, pats in AD_TEXT.items()}
_JUNK_IMG = {slug: _compile_all(pats) for slug, pats in JUNK_IMG.items()}
_AD_IMG = {slug: _compile_all(pats) for slug, pats in AD_IMG.items()}

# 廣告搬文末時插入嘅分隔線＋說明（廣告由來源網站提供）
AD_DIVIDER = (
    '<hr/><p>⚠️ <b>廣告說明：</b>以下廣告由來源網站提供。'
    'Ads below are served by the source website.</p>'
)


def _match_any(patterns, value):
    return any(p.search(value) for p in patterns)


def unescape_text_deep(text):
    """反覆解碼 HTML entities 至收斂（站方雙重編碼 &amp;amp;ldquo; 嗰類）。

    順手剝走 U+FFFD：有啲來源嘅 meta description／lead 段落喺站方 CMS
    已經按 bytes 截斷到半個 UTF-8 字元，解碼後會留低 �，原字救唔返，
    剝走好過留低亂碼符號。
    """
    prev = text
    for _ in range(6):
        new = html_mod.unescape(prev)
        if new == prev:
            break
        prev = new
    return prev.replace("\ufffd", "")


def clean_text_line(text):
    """純文字行清理：解碼 entities＋剝走殘留 tag 形狀字串＋收窄空白。"""
    text = unescape_text_deep(text)
    text = _TAGLIKE_RE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


# 標題入面嘅源名／分類殘留（實測各源標題格式）：規則逐源對照置於此處共用，
# 生成腳本（template）同 clean_feeds 遷移工具用同一套。
_TITLE_RULES = {
    "cna": (r"(?:[\s　]+[^\s|]{1,10})?\s*\|\s*中央社\s*CNA\s*$",),
    "annielab": (r"\s*\|\s*annie\s*lab\s*$",),
    "factchecklab": (r"\s*[｜|]\s*(?:factcheck\s*lab|事實查核實驗室)\s*$",),
    "hakkanews": (r"\s*-\s*客新聞\s*HakkaNews\s*$",),
    "tvsarawak": (r"\s*-\s*TVS\s*$",),
    "trtchinese": (r"^TRT\s*中文\s*-\s*",),
    "nhkenglish": (
        r"^NHK\s+WORLD\s+RADIO\s+JAPAN\s*-\s*",
        r"\s*[|｜]\s*NHK\s+WORLD(?:-|\s*)JAPAN(?:\s+News)?\s*$",
    ),
    "rtinews": (r"\s*[-–—|｜]\s*Rti\s*央廣\s*$",),
    "redants": (r"\s*[-–—|｜]\s*[红紅]蚂蚁\s*$",),
    "rri": (r"\s*[-–—|｜]\s*罗马尼亚国际广播电台\s*$",),
    "yna": (r"\s*[|｜]\s*韩联社\s*$",),
    "rcichinese": (r"\s*[|｜]\s*RCI\s*$",),
    "ptsnews": (r"\s*[|｜]\s*公視新聞\s*PNN\s*$",),
    # CTS 標題尾帶欄目名（2026-12-15 實證 19/19 篇），欄目唔屬於標題
    "ctsnews": (
        r"\s*[-–—]\s*(?:綜合|國際|政治|生活|娛樂|藝文|社會|產業|氣象|運動|財經|科技|地方|兩岸|影音|焦點)\s*$",
    ),
    "tvbrics": (
        r"\s*\|\s*TV BRICS\s*$",
        r"\s*\|\s*TV BRICS\s*,\s*\d{2}\.\d{2}\.\d{2}\s*$",
    ),
}
_TITLE_RULES_RE = {
    slug: tuple(re.compile(p, re.I) for p in pats) for slug, pats in _TITLE_RULES.items()
}


def _title_name_candidates(site, source):
    cands = []
    if site:
        stem = site.split(".")[0].strip()
        if len(stem) >= 2 and stem not in cands:
            cands.append(stem)
    if source:
        head = re.split(r"[（(]", source)[0].strip()
        toks = head.split()
        for cand in (head, toks[0] if toks else "", " ".join(toks[:2]) if len(toks) >= 2 else ""):
            if cand and len(cand) >= 2 and cand not in cands:
                cands.append(cand)
    cands.sort(key=lambda s: -len(s))
    return cands


def clean_title(title, slug="", suffixes=(), site="", source=""):
    """標題清理：剝走源名／媒體名殘留（尾綴或前綴），唔好將源名留喺標題度。"""
    t = unescape_text_deep(title or "").strip()
    t = re.sub(r"[ \t]{2,}", " ", t).strip()
    for suf in suffixes or ():
        if suf and len(t) > len(suf) and t.lower().endswith(suf.lower()):
            t = t[: -len(suf)].rstrip()
    for pat in _TITLE_RULES_RE.get(slug, ()):
        t = pat.sub("", t).strip()
    for name in _title_name_candidates(site, source):
        if len(t) <= len(name) + 1:
            continue
        t = re.sub(
            r"[\s\-–—|｜·・•:：]+" + re.escape(name) + r"\s*$", "", t, flags=re.I
        ).strip()
        t = re.sub(
            r"^" + re.escape(name) + r"\s*[-–—|｜·・•:：]+\s*", "", t, flags=re.I
        ).strip()
    return t.rstrip(" |-–—｜·・•:：").strip()


def fix_fragment_entities(fragment):
    """HTML 片段入面淨係解碼文字節點嘅 entities，唔掂屬性值。"""
    parts = re.split(r"(<[^>]+>)", fragment)
    return "".join(
        part if part.startswith("<") else unescape_text_deep(part)
        for part in parts
    )


def _text_of(fragment):
    text = _TAG_RE.sub(" ", fragment)
    text = unescape_text_deep(text)
    return re.sub(r"\s+", " ", text).strip()


def _norm_key(text):
    return " ".join((text or "").split()).casefold()


def _trim_trailing_media_cards(body):
    """文末連續「圖片＋圖說卡」＝來源相關文章 rail，成群剔走（≥2 張圖先當 rail）。"""
    blocks = list(_BLOCK_RE.finditer(body))
    if len(blocks) < 2:
        return body
    allowed_alts = set()
    img_count = 0
    cut_pos = None

    def _is_img_only(blk):
        return "<img" in blk and not _text_of(blk)

    def _img_alts(blk):
        return {_norm_key(a) for a in re.findall(r'alt="([^"]*)"', blk) if a.strip()}

    for i in range(len(blocks) - 1, -1, -1):
        blk = blocks[i].group(0)
        if blk.startswith("<h"):
            break
        if not blk.startswith("<p"):
            break
        if _is_img_only(blk):
            allowed_alts |= _img_alts(blk)
            img_count += 1
            cut_pos = blocks[i].start()
            continue
        if "<img" in blk:
            break  # 圖＋字混合段＝正文，停
        text = _text_of(blk)
        if not text:
            cut_pos = blocks[i].start()
            continue
        key = _norm_key(text)
        neighbours = []
        if i > 0:
            neighbours.append(blocks[i - 1].group(0))
        if i + 1 < len(blocks):
            neighbours.append(blocks[i + 1].group(0))
        is_caption = key in allowed_alts or any(
            _is_img_only(nb) and key in _img_alts(nb) for nb in neighbours)
        if not is_caption and "<em>" in blk and len(key) <= 100:
            is_caption = True  # <em> 短圖說（alt 已喺上游去重清走都照認）
        if is_caption:
            cut_pos = blocks[i].start()
            continue
        break
    if cut_pos is not None and img_count >= 2:
        return body[:cut_pos]
    return body


_RELATED_TAIL_MARKERS = frozenset((
    "相關新聞", "相关新闻", "相關報導", "相关报道", "相關文章", "相关文章",
    "延伸閱讀", "延伸阅读", "延伸阅读", "推薦閱讀", "推荐阅读",
    "往日新闻", "往日新聞", "最新推荐", "最新推薦", "热点新闻", "熱點新聞",
    "熱門推薦", "热门推荐", "猜你喜歡", "猜你喜欢", "更多新聞", "更多新闻",
    "相關內容", "相关内容", "所有新聞", "所有新闻", "熱門新聞", "热门新闻",
))


def _trim_related_tail(body, slug=""):
    """文章後半出現獨立「相關新聞／延伸閱讀／最新推薦」heading／段落＝站尾推薦列表，
    連同後面所有連結一齊切走（unnews／kazinform／hakkatv 等實證 2026-12-15）。
    只認獨立 block（唔係句內出現，例如「論文及相關新聞稿」），並要求喺後 85% 位置，
    避免剪走文章中段嵌入嘅延伸閱讀盒後面嘅正文。"""
    markers = _RELATED_TAIL_MARKERS
    if slug == "akp":
        markers = markers | {"Social Media"}
    if slug == "hakkatv":
        markers = markers | {"分享", "收藏"}
    if slug == "vovworld":
        # 舊格式 Jina 輸出冇「最新推荐」heading：相關列表以「●」子彈／「查看全部」結束列
        # 注意：Facebook 分享列喺標題之後、正文之前（0.32 處實證），唔可以做切尾 marker；
        # 站尾切點用正文之後嘅 Tag: 行／● 列表／查看全部／Director: 頁腳
        markers = markers | {"●", "查看全部"}
    cut = None
    for m in re.finditer(r"<(p|h[1-6])\b[^>]*>(.*?)</\1\s*>", body, re.S | re.I):
        inner = re.sub(r"<[^>]+>", "", m.group(2)).strip().strip(":：").strip()
        hit = inner in markers
        if slug == "vovworld" and (inner.startswith("Tag:VOV") or inner.startswith("Director:")):
            hit = True
        if hit and m.start() >= len(body) * 0.15:
            cut = m.start()
            break
    return body[:cut] if cut is not None else body


# JW Player 等播放器控制字（vovworld／VOA 經 Jina 全頁實證）：全部源通用，精準行匹配
_GLOBAL_JUNK_TEXT_RE = tuple(re.compile(pat, re.I) for pat in (
    r"^This is a modal window\.",
    r"^Beginning of dialog window\.",
    r"^Text Color Opacity\b",
    r"^Font Size Text Edge Style\b",
    r"^Close Modal Dialog End of dialog window\.",
    r"^Video Player is loading\.",
    r"^Link has been copied to clipboard$",
    r"^The URL has been copied to your clipboard$",
    r"^The media could not be loaded\b",
    r"^No media source currently available$",
    r"^Stream Type\s?(?:Live|LIVE|直播)",
    r"^Remaining Time",
    r"^Playback Rate$",
    r"^Picture-in-Picture Fullscreen$",
    r"^Reset restore all settings to the default values",
    r"^Reset Done$",
    r"^Seek to live\b",
    r"^Current Time \d+:\d+$",
    r"^Duration-",
    r"^Loaded: \d+(?:\.\d+)?%$",
    r"^\d{1,2}:\d{2}:\d{2}$",
    r"^1x$",
    r"^Chapters$",
    r"^\* Chapters",
    r"^Descriptions$",
    # JW／HTML5 播放器控制字（UN News 影片頁實證：Video 3/4、Mute、Settings 等逐段出現）
    r"^Video \d+$",
    r"^Share$",
    r"^Loading(?:\.\.\.)?$",
    r"^Seek 10 seconds backwards$",
    r"^Seek 10 seconds forward$",
    r"^\d{1,2}:\d{2} / \d{1,2}:\d{2}$",
    r"^Mute$",
    r"^Unmute$",
    r"^Volume control$",
    r"^Press TAB to open volume control\b",
    r"^Settings$",
    r"^Turn on Picture in picture$",
    r"^Show Full screen$",
    r"^Play video$",
    r"^Pause video$",
    r"^\* descriptions off\b",
    r"^\* subtitles settings\b",
    r"^\* subtitles off\b",
    r"^Audio Track$",
    r"^\* default, selected",
    r"^Fullscreen$",
    r"^Subtitles$",
    r"^volume$",
    r"^play$",
    r"^Image \d+$",
    r"^Image \d+: please wait$",
    r"^\d{1,2}:\d{2}$",
    r"^Duration \d+:\d{2}(?::\d{2})?$",
    r"^Original text$",
    r"^Rate this translation$",
    r"^Your feedback will be used to help improve Google Translate$",
    # 抽取殘留：mangled DOCTYPE 段（ptstaigi 37 篇實證）、Jina 出處 metadata 行
    r'^html PUBLIC "-//W3C//DTD',
    r"^Link: https?://\S+$",
    # 成段淨係 URL（導航列殘留；shihang 實證）：一個或多個空白分隔 URL
    r"^(?:https?://\S+\s*)+$",
    # 敏感內容遮罩佔位字（VOA 中英文，2026-12-16 實證 23／50 篇）
    r"^This image contains sensitive content",
    r"^此图片内容敏感",
    r"^此圖片內容敏感",
))


def classify(slug, kind, value):
    """回傳 'junk'（剔除）／'ad'（搬到文末）／'keep'。kind: 'text' 或 'img'。"""
    if _match_any(_JUNK_TEXT.get(slug, ()), value):
        return "junk"
    if kind == "text" and _match_any(_GLOBAL_JUNK_TEXT_RE, value):
        return "junk"
    if _match_any(_AD_TEXT.get(slug, ()), value):
        return "ad"
    if kind == "img":
        real = real_src(value)
        _path = real.split("?")[0].lower()
        if _path.endswith((".html", ".htm")):
            return "junk"
        if _match_any(_JUNK_IMG.get(slug, ()), real):
            return "junk"
        if _match_any(_AD_IMG.get(slug, ()), real):
            return "ad"
    return "keep"


def _img_srcs(fragment):
    return _ATTR_RE.findall(fragment)


_SANITIZE_PAIRED_RE = re.compile(r"<(script|iframe|object|form|style|noscript|template|svg|math|title)\b[^>]*>.*?</\1\s*>", re.I | re.S)
_SANITIZE_INS_RE = re.compile(r"<ins\b[^>]*>.*?</ins\s*>", re.I | re.S)
_SANITIZE_VOID_RE = re.compile(r"<(embed|base|link|meta|input)\b[^>]*>", re.I)
_SANITIZE_EVENT_ATTR_RE = re.compile(r"""\s+on\w+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)""", re.I)
_SANITIZE_STYLE_ATTR_RE = re.compile(r"""\s+style\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)""", re.I)
_SANITIZE_JS_URL_RE = re.compile(r"\b(href|src)\s*=\s*([\"'])\s*(?:javascript|vbscript|data\s*:\s*text/html)[^\"']*\2", re.I)
_SANITIZE_STRAY_RE = re.compile(r"</?(script|iframe|object|form|style|noscript|template|svg|math|ins)\b[^>]*>", re.I)
# IE 條件註解殘留（來源舊模板）：rtchina 正文出現「[if IE 9]&gt;<video ...><!--[endif]」
# 同埋 <video> 孤兒標籤；feed 內容只用 <img>，影片由縮圖機制處理，全部清走
_SANITIZE_IE_COND_RE = re.compile(r"<!--\[if[^\]]*\]>.*?<!\[endif\]-->", re.I | re.S)
_SANITIZE_IE_LEFTOVER_RE = re.compile(r"\[if [^\]]*\]\s*&gt;|<!--\[endif\]|<!\[endif\]|\[endif\]", re.I)
_SANITIZE_VIDEO_RE = re.compile(r"<video\b[^>]*>.*?</video\s*>|<video\b[^>]*/?>|</video\s*>|<source\b[^>]*/?>", re.I | re.S)
_SANITIZE_EMPTY_P_RE = re.compile(r"<p\b[^>]*>\s*</p\s*>|<p\b[^>]*>\s*</p-->|</p-->", re.I)
# 來源 CMS 有時將 markdown 粗體標記當文字出（montsame 標題／正文「**…**」，2026-12-15 實證）
_MD_BOLD_RE = re.compile(r"\*\*([^*<>\n]{1,200})\*\*")
_SANITIZE_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
# Jina 合併段落漏轉嘅 markdown 連結／圖片（unnews／voa 實證）：喺消毒層補轉
_MD_IMG_CLEAN_RE = re.compile(r"!\[([^\]]*)\]\((https?://[^)\s]+)(?:\s+\"(?:\\.|[^\"\\])*\")?\)")
_MD_LINK_CLEAN_RE = re.compile(r"\[([^\]]{1,200})\]\((https?://[^)\s]+)(?:\s+\"(?:\\.|[^\"\\])*\")?\)")
# 未閉合 title（Jina 段落截斷實證，belta 2026-12-16）：唔要求閉合引號同 )，食到下一個標籤之前
_MD_LINK_OPEN_RE = re.compile(r"\[([^\]]{1,200})\]\((https?://[^)\s]+)(?:\s+\"[^\"<]{0,300})?(?=<)")
_MD_HASH_P_RE = re.compile(r"(<p\b[^>]*>)\s*#{1,6}\s+")


def _md_img_clean_repl(mm):
    alt = html_mod.escape(mm.group(1), quote=True)
    return '<img src="' + mm.group(2) + '" alt="' + alt + '">'


def _md_link_clean_repl(mm):
    return '<a href="' + mm.group(2) + '">' + mm.group(1) + "</a>"
# 來源模板屬性（class/id/data-*/uk-*/loading/尺寸等）對 feed 冇用，仲會帶住站方樣式名
_SANITIZE_JUNK_ATTR_RE = re.compile(
    r"\s+(?:class|id|data-[\w:-]+|uk-[\w-]+|loading|srcset|sizes|target|rel|"
    r"width|height|color|face|bgcolor|border|cellpadding|cellspacing|decoding|fetchpriority)"
    r"\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.I)
# 過時／純排版容器：拆標籤保留內容（div／font／big／span）
_SANITIZE_UNWRAP_RE = re.compile(r"</?(?:div|font|big|span)\b[^>]*>", re.I)
_SANITIZE_UNCLOSED_RE = re.compile(r"<(script|style)\b[^>]*>.*$", re.I | re.S)
_SANITIZE_ATTR_URL_RE = re.compile(r"\b(href|src|xlink:href)\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.I)
# 相對連結喺 feed 入面解析唔到（會對住 feed 檔自身解析）：保留連結文字、移除 href。
# inmediahk feed 模式 content:encoded 帶 Drupal 分類連結 /taxonomy/term/...（2026-12-15 實證）
_REL_HREF_RE = re.compile(r"\s+href\s*=\s*(\"(?!(?:https?://|mailto:|//|#))[^\"]*\"|'(?!(?:https?://|mailto:|//|#))[^']*')", re.I)


def _neutralise_dangerous_url(m):
    # 解碼 entities + 剝走 scheme 入面嘅空白/控制字元先檢測（瀏覽器會咁解），
    # 企圖用 &#106;avascript:、java<TAB>script:、未加引號 href 撈亂嘅都中和
    raw = m.group(2)
    val = raw[1:-1] if raw[:1] in ("\"", "'") else raw
    decoded = html_mod.unescape(val)
    probe = "".join(ch for ch in decoded if ord(ch) > 0x20).lower()
    if probe.startswith(("javascript:", "vbscript:", "data:text/html")):
        return m.group(1) + '="#"'
    return m.group(0)


_HREF_ATTR_RE = re.compile(r"href\s*=\s*[\"']([^\"']+)[\"']", re.I)
_AD_NETWORK_MARKERS = ("taboola", "outbrain", "mgid.", "revcontent", "content.ad")
_AD_CTA_SUFFIXES = ("Learn More", "Shop Now")


def _is_nav_link_block(block):
    # 頁眉導航連結列（例如 8world 嘅 Edition: 8world/vibes/SO YOUNG）：
    # 成段淨係兩個以上連結＋分隔符，頂多加個短標籤（Edition:），唔係文章內容
    hrefs = _HREF_ATTR_RE.findall(block)
    if len(hrefs) < 2:
        return False
    outside = re.sub(r"<a\b[^>]*>.*?</a\s*>", " ", block, flags=re.I | re.S)
    outside = html_mod.unescape(_TAG_RE.sub(" ", outside))
    core = "".join(ch for ch in outside if not ch.isspace() and ch not in "*|·•-–—/\\、，,:：;；()（）[]【】")
    return len(core) <= 12


def _is_ad_widget_block(block, text):
    # 原生廣告 widget 段落（Taboola/Outbrain 嗰類）：連結全部指向廣告網絡，
    # 或者單連結段落以廣告 CTA（Learn More/Shop Now）結尾；正常新聞段落唔會中
    hrefs = _HREF_ATTR_RE.findall(block)
    if not hrefs:
        return False
    if all(any(mk in h.lower() for mk in _AD_NETWORK_MARKERS) for h in hrefs):
        return True
    return len(hrefs) == 1 and text.endswith(_AD_CTA_SUFFIXES)


def _sanitize_body(body, slug=""):
    # ammonia 等價嘅基本消毒（Python 版）：剝走可執行/廣告嵌入標籤、事件屬性、style 屬性，javascript: 連結中和
    # paired 標籤迭代剝到定點（巢狀 script 剩低孤兒 </script> 嗰種），
    # 未閉合嘅 script/style 當截斷佐料成段吞到尾（跟瀏覽器 script-data 行為），
    # 淨低嘅危險孤兒標籤（未閉合 svg/iframe 等）一併清走
    for _ in range(3):
        new_body = _SANITIZE_INS_RE.sub("", _SANITIZE_PAIRED_RE.sub("", body))
        if new_body == body:
            break
        body = new_body
    body = _SANITIZE_VOID_RE.sub("", body)
    body = _SANITIZE_UNCLOSED_RE.sub("", body)
    body = _SANITIZE_STRAY_RE.sub("", body)
    body = _SANITIZE_EVENT_ATTR_RE.sub("", body)
    body = _SANITIZE_STYLE_ATTR_RE.sub("", body)
    body = _SANITIZE_ATTR_URL_RE.sub(_neutralise_dangerous_url, body)
    body = _REL_HREF_RE.sub("", body)
    if slug == "inmediahk":
        # Drupal 分類／自由標籤 field（「內容: 政經」「自由標籤: …」）係 metadata，
        # 唔屬於正文；連 field wrapper 一齊剔（2026-12-15 實證 15 篇）
        body = re.sub(
            r'<div class="field field-name-taxonomy[^"]*"[^>]*>.*?'
            r'(?=<div class="field field-name-(?:field-image|body)\b)', "", body, flags=re.S)
    body = _SANITIZE_JUNK_ATTR_RE.sub("", body)
    body = _SANITIZE_UNWRAP_RE.sub("", body)
    body = _SANITIZE_IE_COND_RE.sub("", body)
    body = _SANITIZE_IE_LEFTOVER_RE.sub("", body)
    body = _SANITIZE_VIDEO_RE.sub("", body)
    body = _SANITIZE_EMPTY_P_RE.sub("", body)
    body = _MD_BOLD_RE.sub(r"\1", body)
    body = _SANITIZE_COMMENT_RE.sub("", body)
    if "](" in body:
        body = _MD_IMG_CLEAN_RE.sub(_md_img_clean_repl, body)
        body = _MD_LINK_CLEAN_RE.sub(_md_link_clean_repl, body)
        body = _MD_LINK_OPEN_RE.sub(_md_link_clean_repl, body)
    body = _MD_HASH_P_RE.sub(r"\1", body)
    body = re.sub(r"\s+#{1,6}\s+", " ", body)
    body = re.sub(r"#{2,6}\s+", " ", body)
    return body


def _is_headline_like(text):
    return 8 <= len(text) <= 45 and text[-1] not in "。！？；"


def _trim_trailing_headlines(body):
    # 由文末逐段數（_BLOCK_RE 已識分段；唔好用 regex $ 錨：lazy 會由第一個 <p> 食到尾）。
    # 相關 rail 兩種形態都認：純標題文字段、純圖段（alt 即標題）；圖段 alt 係完整句子嗰陣唔剔
    matches = [m for m in _BLOCK_RE.finditer(body) if m.group(0).startswith("<p")]
    removed = 0
    cut = len(body)
    for m in reversed(matches):
        if body[m.end():cut].strip():
            break  # 段落之間夾住非空白內容就唔係連續文末標題群
        block = m.group(0)
        text = re.sub(r"\s+", " ", _text_of(block)).strip()
        if _is_headline_like(text):
            cut = m.start()
            removed += 1
            continue
        if not text and "<img" in block:
            _am = re.search(r'alt="([^"]*)"', block)
            _alt = re.sub(r"\s+", " ", html_mod.unescape(_am.group(1))).strip() if _am else ""
            if _is_headline_like(_alt):
                cut = m.start()
                removed += 1
                continue
        break
    return body[:cut].rstrip(), removed


_HTML5_ENTITY_NAMES = frozenset(k.rstrip(";").casefold() for k in html_mod.entities.html5)
# 可以無分號就解碼嘅 legacy 實體（&amp &copy …）；html5 表入面冇分號嘅 key 就係呢批
_HTML5_LEGACY_ENTITY_NAMES = frozenset(
    k.casefold() for k in html_mod.entities.html5 if not k.endswith(";")
)
_ATTR_PAIR_RE = re.compile(r"""([a-zA-Z_:][-a-zA-Z0-9_:.]*)(\s*=\s*)("([^"]*)"|'([^']*)')""")
_TAG_SPLIT_RE = re.compile(r"(<[^>]*>)")


def _amp_is_ambiguous(s, i):
    """s[i] == '&'：解碼後呢個 & 會唔會俾瀏覽器當 character reference？
    係就保留 &amp;（HTML 合法性必需），否則出返裸 &（用戶 2026-12-16 要求：可讀原文）。"""
    n = len(s)
    j = i + 1
    if j >= n:
        return False
    if s[j] == "#":
        return True
    k = j
    while k < n and s[k].isalnum():
        k += 1
    if k == j:
        return False
    name = s[j:k].casefold()
    # 完整實體名＋分號：瀏覽器一定解碼（&copy; &lang; 等），要保留 &amp;
    if k < n and s[k] == ";" and name in _HTML5_ENTITY_NAMES:
        return True
    # 冇分號：只有 legacy 實體（&amp &copy …）先會解碼；
    # &lang=zh-hant／&shortvideo=1 呢類唔算（tdm 實證，2026-12-16）
    for end in range(1, len(name) + 1):
        if name[:end] in _HTML5_LEGACY_ENTITY_NAMES:
            return True
    return False


def _plaintext_amp(s):
    if "&" not in s:
        return s
    out = []
    last = 0
    for i, ch in enumerate(s):
        if ch == "&" and _amp_is_ambiguous(s, i):
            out.append(s[last:i])
            out.append("&amp;")
            last = i + 1
    if not last:
        return s
    out.append(s[last:])
    return "".join(out)


def plaintext_text(text):
    """文字節點 plaintext 化：解晒 HTML 實體（&quot; &#x27; &amp; 等），
    只保留 HTML 合法性必需嘅 <（同睇落似實體嘅 &）轉義。"""
    s = html_mod.unescape(text or "")
    s = _plaintext_amp(s)
    # 最後先轉義裸 <（HTML 必需）；排喺 & 處理之後，避免啱啱加嘅 &lt; 俾人再 escape 一次
    if "<" in s:
        s = s.replace("<", "&lt;")
    return s


def plaintext_md_text(text):
    """MD 純文字（標題／作者／標籤／正文行）plaintext 化：唔使 HTML 轉義，
    連 < 都還原做原文（cofacts 實證「&lt;6000」；MD 平台唔會當佢標籤）。
    只保留睇落似實體嘅 &，避免平台誤解碼。"""
    return _plaintext_amp(html_mod.unescape(text or ""))


def _plaintext_attr(raw):
    return _plaintext_amp(html_mod.unescape(raw or ""))


def _rewrite_attr_pair(m):
    name, eq = m.group(1), m.group(2)
    raw = m.group(4) if m.group(4) is not None else m.group(5)
    v = _plaintext_attr(raw)
    if '"' not in v:
        return name + eq + '"' + v + '"'
    if "'" not in v:
        return name + eq + "'" + v + "'"
    return name + eq + '"' + v.replace('"', "&quot;") + '"'


def plaintext_html(html_text):
    """成段 HTML fragment plaintext 化：文字節點、屬性值、圖片 URL 全部還原做原文，
    只保留 HTML 合法性必需嘅轉義（文字 <、屬性引號、似實體嘅 &）。
    feed 標題／內文／圖說／圖片 URL 喺輸出前全部經呢度（用戶 2026-12-16 要求）。"""
    if not html_text:
        return html_text
    parts = _TAG_SPLIT_RE.split(html_text)
    out = []
    for idx, part in enumerate(parts):
        if idx % 2 == 0:
            out.append(plaintext_text(part))
        elif part.startswith("</") or part.startswith("<!") or part.startswith("<?"):
            out.append(part)
        else:
            out.append(_ATTR_PAIR_RE.sub(_rewrite_attr_pair, part))
    return "".join(out)


_ALT_ATTR_RE = re.compile(r"\s+alt\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.I)
_IMG_TAG_RE = re.compile(r"<img\b[^>]*/?>", re.I)
_CAPTION_PARA_RE = re.compile(r"<p\b[^>]*>\s*<em>([^<]+)</em>\s*</p\s*>", re.I)


def _alt_key(v):
    return " ".join(html_mod.unescape(v or "").split()).casefold()


# 無意義 alt 佔位符（由來源 CMS 自動灌入，不具實質圖說價值，唔應顯示）
_MEANINGLESS_ALT = frozenset({
    "無標題", "untitled", "no title", "image", "photo", "picture", "img",
})


def _dedupe_alt_and_captions(body, visible_texts=None):
    """同一篇文章入面唔重複 alt 文字（用戶 2026-12-16 要求）：相同 alt 只留第一次，
    其後嘅圖剔走 alt 屬性（圖本身保留）；完全由 <em> 圖說組成嘅段落重複出現都只留首次。
    另外，任何有可見圖說（<p><em> 或 純 <p> 段落，內容與 alt 逐字相同）嘅 img，
    其 alt 屬性都會剔走，避免 alt 文字印兩次。無意義 alt 佔位符（如「無標題」）會被直接剔走。
    實證：factchecklab 99 篇/mediaselangor 57 篇（每圖都攞標題做 alt）同文重複。
    visible_texts：可選，預先收集好的可見文本集合（用於 clean_article_html 在段落
    被修剪之前收集快照，避免段落被剔走後反而保留了重複的 img alt）。"""
    seen_alts = set()
    # 先收集全部可見圖說文本（<p><em> 或 純 <p> 段落）：有圖說嘅 img 上就唔再保留 alt
    if visible_texts is None:
        visible_texts = set()
    for _m in re.finditer(r"<p\b[^>]*>(.*?)</p\s*>", body, re.S | re.I):
        _inner = _m.group(1)
        # 跳過含 <img> 的段落（圖片本身）
        if re.search(r"<img\b", _inner, re.I):
            continue
        # 提取純文本（剔除 <em>…</em> 標籤，只取文字）
        _text = re.sub(r"</?em\b[^>]*>", "", _inner, flags=re.I)
        _text = re.sub(r"\s+", " ", _text).strip()
        if _text:
            visible_texts.add(_alt_key(_text))
    # 可變狀態：_img_repl 剔除 alt 時需同步告知後續不再輸出 <p><em> 圖說
    _alt_state = {"drop_caption": False}

    def _img_repl(mm):
        tag = mm.group(0)
        am = _ALT_ATTR_RE.search(tag)
        if not am:
            return tag
        raw = am.group(1)
        val = raw[1:-1] if raw[:1] in ("\"", "'") else raw
        key = _alt_key(val)
        if not key:
            # 空 alt：直接剔走 alt 屬性（無意義佔位符，避免顯示空 alt）
            return tag[:am.start()] + tag[am.end():]
        # 無意義 alt 佔位符（如「無標題」）：直接剔走 alt，不顯示（用戶要求）
        if key in _MEANINGLESS_ALT:
            return tag[:am.start()] + tag[am.end():]
        if key in seen_alts:
            _alt_state["drop_caption"] = True
            return tag[:am.start()] + tag[am.end():]
        if key in visible_texts:
            # 可見圖說已經顯示同樣內容，img 上剔走重複 alt
            _alt_state["drop_caption"] = True
            return tag[:am.start()] + tag[am.end():]
        seen_alts.add(key)
        return tag

    body = _IMG_TAG_RE.sub(_img_repl, body)
    seen_caps = set()
    # 段內圖說（Flickr 式 <img><br/><em>圖說</em> 同段）重複都剔：只處理含圖嘅段落，
    # 純文字段嘅 <em> 強調唔郁（inmediahk 實證）
    _EM_IN_PARA_RE = re.compile(r"(?:<br\s*/?>\s*)?<em>([^<]+)</em>", re.I)

    def _para_cap_repl(mm):
        block = mm.group(0)
        if "<img" not in block:
            return block

        def _em_repl(em):
            key = _alt_key(em.group(1))
            if key and key in seen_caps:
                return ""
            if key:
                seen_caps.add(key)
            return em.group(0)

        return _EM_IN_PARA_RE.sub(_em_repl, block)

    body = re.sub(r"<p\b[^>]*>.*?</p\s*>", _para_cap_repl, body, flags=re.S | re.I)

    def _cap_repl(mm):
        key = _alt_key(mm.group(1))
        if key and key in seen_caps:
            return ""
        if key:
            seen_caps.add(key)
        return mm.group(0)

    body = _CAPTION_PARA_RE.sub(_cap_repl, body)

    # alt 同文章入面 <em> 圖說逐字相同（rcichinese 實證 48 張）：文字已經可見，
    # alt 屬性多餘；而且佢同時有單雙引號，焗住輸出 &quot;，raw feed 睇唔順
    em_texts = set()
    for em in re.finditer(r"<em>(.*?)</em>", body, re.S | re.I):
        key = _alt_key(_text_of(em.group(1)))
        if key:
            em_texts.add(key)
    # 同時含單雙引號嘅 alt 喺 HTML 屬性入面冇辦法完全唔轉義（rthken「"largest ever"」、
    # sbschinese 實證）：改為可見圖說段落，alt 屬性剔走，正文 text 節點可以出裸引號
    seen_both_quotes = set()

    def _alt_text(am):
        raw = am.group(1)
        val = raw[1:-1] if raw[:1] in ("\"", "'") else raw
        return " ".join(html_mod.unescape(val).split())

    def _para_both_quote(mm):
        block = mm.group(0)
        if "<img" not in block:
            return block
        caps = []

        def _img_clean(im):
            tag = im.group(0)
            am = _ALT_ATTR_RE.search(tag)
            if not am:
                return tag
            text = _alt_text(am)
            key = _alt_key(text)
            if not key:
                return tag
            if key in em_texts:
                return tag[: am.start()] + tag[am.end():]
            if '"' in text and "'" in text:
                caps.append(text)
                return tag[: am.start()] + tag[am.end():]
            return tag

        block = _IMG_TAG_RE.sub(_img_clean, block)
        for cap in caps:
            key = _alt_key(cap)
            if not key or key in seen_both_quotes:
                continue
            seen_both_quotes.add(key)
            block += '\n<p align="center"><em>' + html_mod.escape(cap, quote=False) + "</em></p>"
        return block

    body = re.sub(r"<p\b[^>]*>.*?</p\s*>", _para_both_quote, body, flags=re.S | re.I)

    # <p> 以外嘅圖：同 em 圖說重複就淨係剔 alt（唔亂插圖說位置）
    def _img_outside_p(im):
        tag = im.group(0)
        am = _ALT_ATTR_RE.search(tag)
        if not am:
            return tag
        text = _alt_text(am)
        if _alt_key(text) in em_texts:
            return tag[: am.start()] + tag[am.end():]
        return tag

    return _IMG_TAG_RE.sub(_img_outside_p, body)


def clean_article_html(slug, html_text, drop_srcs=frozenset(), drop_texts=frozenset(),
                       extra_visible_texts=None):
    """清理單篇文章 HTML：<p>／<img> 逐塊分類；廣告搬文末；雜訊剔除。"""
    if not html_text:
        return html_text
    if slug == "unnews":
        # 影片頁經 Jina 轉換會將站頭導航＋標題＋播放器掣撈入同一 <p>（實證）：
        # 剝走「跳至主要內容/導航 … 訂閱」前綴同殘留 Play video 字樣
        html_text = re.sub(r"(?is)<p\b[^>]*>\s*跳至主要内容/导航.*?订阅\s*", "<p>", html_text)
        html_text = re.sub(r"\s*Play video\s*", " ", html_text)
    footer = ""
    # 只將「署名尾註」嗰個 <hr/> 當文末分界；正文中間嘅 <hr> 唔好誤判（生成時未加尾註就唔分）
    # 新頁尾（無 emoji）同舊頁尾（📄 開頭）都認得，遷移期兩種檔都啱
    idx = html_text.find("<hr/><p>原文出處：")
    _old_idx = html_text.find("<hr/><p>📄")
    if _old_idx >= 0 and (idx < 0 or _old_idx < idx):
        idx = _old_idx
    if idx >= 0:
        footer = html_text[idx:]
        body = html_text[:idx]
    else:
        body = html_text
    wrapper = re.match(
        r"\s*(?:<!--.*?-->|<!DOCTYPE[^>]*>)?\s*<html\b[^>]*>\s*<body\b[^>]*>(.*)</body\s*>\s*</html>\s*$",
        body, re.S)
    if wrapper:
        body = wrapper.group(1)
    # 在 _sanitize_body 之前收集可見純文本／<em> 圖說快照，供 _dedupe_alt_and_captions
    # 使用。這樣即使 _sanitize_body 後續剔走了重複的純文本段落，img 上的重複 alt
    # 亦已根據快照被清走（inmediahk 等源實證）。
    _visible_texts = set()
    for _vm in re.finditer(r"<p\b[^>]*>(.*?)</p\s*>", body, re.S | re.I):
        _vinner = _vm.group(1)
        if re.search(r"<img\b", _vinner, re.I):
            continue
        _vtext = re.sub(r"</?em\b[^>]*>", "", _vinner, flags=re.I)
        _vtext = re.sub(r"\s+", " ", _vtext).strip()
        if _vtext:
            _visible_texts.add(_alt_key(_vtext))
    body = _sanitize_body(body, slug)
    if slug == "vovworld":
        # 舊格式 Jina 全頁：H2 文章標題之前成段導航（語言列／選單／聯絡方式）切走，
        # 標題之後到 Tag: 頁腳之前先係正文（2026-12-15 實證，nav 佔成頁三成）
        _h2 = re.search(r"<h2\b", body)
        if _h2 and _h2.start() > 0:
            body = body[_h2.start():]
        body = _trim_related_tail(body, slug)
    body = _SRC_ATTR_RE.sub(
        lambda m: m.group(1) + repair_malformed_url(m.group(2)) + m.group(3), body
    )
    out = []
    ads = []
    pos = 0
    seen_img_ids = set()
    seen_texts = set()
    seen_headings = set()
    seen_short_texts = set()
    for m in _BLOCK_RE.finditer(body):
        out.append(body[pos:m.start()])
        block = m.group(0)
        if block.startswith(("<p", "<h")):
            text = _text_of(block)
            srcs = _img_srcs(block)
            if not text and not srcs:
                pos = m.end()
                continue  # 空段落（來源占位 <p></p>）係垃圾，剔走
            if srcs and not text:
                ids = [img_identity(s) for s in srcs]
                if all(i in seen_img_ids for i in ids):
                    pos = m.end()
                    continue
                seen_img_ids.update(ids)
                verdicts = [classify(slug, "img", s) for s in srcs]
                if all(v == "junk" or real_src(s) in drop_srcs for v, s in zip(verdicts, srcs)):
                    pos = m.end()
                    continue
                if any(v == "ad" for v in verdicts) and all(
                    v == "ad" or real_src(s) in drop_srcs for v, s in zip(verdicts, srcs)
                ):
                    if block not in ads:
                        ads.append(block)
                    pos = m.end()
                    continue
            if srcs and text:
                def _dedup_img_tag(mm):
                    sm = _ATTR_RE.search(mm.group(0))
                    if not sm:
                        return mm.group(0)
                    ident = img_identity(sm.group(1))
                    if ident in seen_img_ids:
                        return ""
                    # 混合段落（文字＋圖）都要剔 junk 圖：vovworld 站頭 logo／分享 icon
                    # 同「Listen on」文字綁埋一齊，舊邏輯只處理純圖段落會漏（2026-12-15 實證）
                    if classify(slug, "img", sm.group(1)) == "junk":
                        return ""
                    seen_img_ids.add(ident)
                    return mm.group(0)

                block = re.sub(r"<img\b[^>]*/?>", _dedup_img_tag, block)
            verdict = classify(slug, "text", text) if text else "keep"
            if verdict == "junk" or (drop_texts and text in drop_texts):
                pos = m.end()
                continue
            if verdict == "ad":
                if block not in ads:
                    ads.append(block)
                pos = m.end()
                continue
            if _is_ad_widget_block(block, text) or _is_nav_link_block(block):
                pos = m.end()
                continue  # 程式化原生廣告 widget（Taboola 等）唔入 feed，唔使搬文末
            # 同一篇文章入面逐字重複嘅段落只留第一次（頁眉頁腳導航／重複抽取實例，全量審計揪出）
            _tkey = re.sub(r"\s+", " ", text).strip()
            if block.startswith("<h"):
                if len(_tkey) >= 8 and (_tkey in seen_headings or _tkey in seen_short_texts):
                    pos = m.end()
                    continue  # 同一標題喺後文再出現（VOA 全頁 preamble＋正文前標題）
                if _tkey:
                    seen_headings.add(_tkey)
            elif len(_tkey) >= 8 and _tkey in seen_headings:
                pos = m.end()
                continue  # 段落文字同前面 heading 一字不差＝標題重複行，剔走
            if 8 <= len(_tkey) <= 80:
                seen_short_texts.add(_tkey)
            if len(_tkey) >= 30:
                if _tkey in seen_texts:
                    pos = m.end()
                    continue
                seen_texts.add(_tkey)
        else:
            src = _ATTR_RE.search(block)
            src = src.group(1) if src else ""
            if src:
                ident = img_identity(src)
                if ident in seen_img_ids:
                    pos = m.end()
                    continue
                seen_img_ids.add(ident)
            verdict = classify(slug, "img", src) if src else "keep"
            if verdict == "junk" or (src and real_src(src) in drop_srcs):
                pos = m.end()
                continue
            if verdict == "ad":
                ad_block = "<p>" + block + "</p>"
                if ad_block not in ads:
                    ads.append(ad_block)
                pos = m.end()
                continue
        out.append(block)
        pos = m.end()
    out.append(body[pos:])
    body = "".join(out)
    body = re.sub(
        r"<p\b[^>]*>.*?</p\s*>",
        lambda m: re.sub(
            r"(<p\b[^>]*>)(.*)(</p\s*>)",
            lambda mm: mm.group(1) + fix_fragment_entities(mm.group(2)) + mm.group(3),
            m.group(0),
            flags=re.S,
        ),
        body,
        flags=re.S,
    )
    body = _trim_related_tail(body, slug)
    if slug == "belta":
        # Jina 全頁轉換會將站頭選單＋首頁新聞列表擺喺正文前（38/42 篇實證 2026-12-16）：
        # 第一個 h1/h2（文章標題）之前有 ≥5 條本站連結＝列表頁殘留，切走
        _h = re.search(r"<h[12]\b", body)
        if _h and _h.start() > 0 and body[: _h.start()].count("belta.by") >= 5:
            body = body[_h.start():]
    if slug == "rcichinese":
        # Jina 文章頁會將其他文章段落黐喺署名行之後（50/50 篇實證 2026-12-16）：
        # 第一條「adaptation en chinois par …」署名行之後全部切走（署名行本身保留）
        _credits = re.search(
            r"<p\b[^>]*>[^<]*adaptation en chinois par[^<]*</p\s*>", body, re.I)
        if _credits:
            body = body[: _credits.end()]
    if slug in ("hakkanews", "rnzchinese"):
        # 文末相關文章 rail：連續「圖片＋圖說／標題卡」成群剔走（hakkanews 20 篇、
        # rnzchinese 29 篇實證 2026-12-16）；單張結尾相保留
        body = _trim_trailing_media_cards(body)
    if slug == "8world":
        # 文末相關新聞標題群（實證：正文後接 3+ 行純標題短段，係 8world 相關文章 rail 抽落嚟）：
        # 連續 ≥3 行「短（≤45字）＋無句號收尾」段落喺文末嗰陣成群剔走；得一兩行唔郁
        _trimmed, _removed = _trim_trailing_headlines(body)
        if _removed >= 3:
            body = _trimmed
    if ads:
        divider = "" if AD_DIVIDER in body else AD_DIVIDER + "\n"
        body = body.rstrip() + "\n" + divider + "\n".join(ads) + "\n"
    # 唔好把 <html><body> wrapper 帶入 feed：Atom content 應該係 HTML fragment，
    # 全文件 wrapper 有啲閱讀器會渲染怪（2026-12-15 全樹審計 4591 篇受影響）
    if extra_visible_texts:
        _visible_texts |= set(extra_visible_texts)
    return _dedupe_alt_and_captions(body, _visible_texts) + footer


def _iter_item_srcs(items):
    for it in items:
        seen = set()
        for m in _BLOCK_RE.finditer(it.get("content_html") or ""):
            if m.group(0).startswith("<img"):
                src = _ATTR_RE.search(m.group(0))
                src = real_src(src.group(1)) if src else ""
            else:
                for s in _img_srcs(m.group(0)):
                    r = real_src(s)
                    if r and r not in seen:
                        seen.add(r)
                        yield r
                continue
            if src and src not in seen:
                seen.add(src)
                yield src


def _iter_item_texts(items):
    for it in items:
        seen = set()
        for m in _BLOCK_RE.finditer(it.get("content_html") or ""):
            if not m.group(0).startswith("<p"):
                continue
            text = _text_of(m.group(0))
            if len(text) >= TEXT_CROSSDUP_MIN_LEN and text not in seen:
                seen.add(text)
                yield text


def _crossdup_threshold(slug, total, min_count, min_ratio, overrides=None):
    c, r = (overrides or CROSSDUP_THRESHOLDS).get(slug, (min_count, min_ratio))
    return max(c, int(total * r))


def crossdup_srcs(slug, items):
    """計算跨文章重複出現嘅站方圖片（只對 CROSSDUP_SLUGS 生效；廣告圖唔當站飾剔，依規則搬文末）。"""
    if slug not in CROSSDUP_SLUGS or not items:
        return frozenset()
    counts = {}
    for src in _iter_item_srcs(items):
        counts[src] = counts.get(src, 0) + 1
    threshold = _crossdup_threshold(slug, len(items), CROSSDUP_MIN_COUNT, CROSSDUP_MIN_RATIO)
    return frozenset(
        src for src, n in counts.items()
        if n >= threshold and classify(slug, "img", src) != "ad"
    )


def crossdup_texts(slug, items):
    """計算跨文章重複出現嘅樣板文字（只對 TEXT_CROSSDUP_SLUGS 生效；廣告文字唔當樣板剔，依規則搬文末）。"""
    if slug not in TEXT_CROSSDUP_SLUGS or not items:
        return frozenset()
    counts = {}
    for text in _iter_item_texts(items):
        counts[text] = counts.get(text, 0) + 1
    threshold = _crossdup_threshold(
        slug, len(items), TEXT_CROSSDUP_MIN_COUNT, TEXT_CROSSDUP_MIN_RATIO,
        TEXT_CROSSDUP_THRESHOLDS,
    )
    return frozenset(
        text for text, n in counts.items()
        if n >= threshold and classify(slug, "text", text) != "ad"
        and text != "本摘要由AI辅助生成，仅供参考"  # 8world AI 摘要標籤係刻意顯示，唔當樣板剔
    )


def dedup_items(slug, items):
    """組 feed 之前：剔走跨文章重複出現嘅站方圖片同樣板文字。"""
    drop = crossdup_srcs(slug, items)
    drop_t = crossdup_texts(slug, items)
    if not drop and not drop_t:
        return items
    for it in items:
        it["content_html"] = clean_article_html(
            slug, it.get("content_html") or "", drop_srcs=drop, drop_texts=drop_t
        )
        if it.get("content_hd") is not None:
            it["content_hd"] = clean_article_html(
                slug, it["content_hd"], drop_srcs=drop, drop_texts=drop_t
            )
    return items


def _norm_text(s):
    return re.sub(r"\s+", "", html_mod.unescape(s or ""))


def has_substance(it, slug=None):
    """空殼判斷：內文冇文字、冇圖、連摘要都冇（通常係抓取失敗／提取唔到內文）。"""
    body = it.get("content_html") or ""
    text = re.sub(r"<[^>]+>", " ", body).strip()
    # 正文淨係一條 URL、冇圖（cofacts 分享影片條目實證 35 篇：標題同正文都係
    # Facebook/YouTube 連結，冇任何查核內容）＝空殼，唔可以當文章收貨
    if "<img" not in body and re.fullmatch(r"https?://\S+", text):
        return False
    # 內文只係標題本身、又冇圖（montsame legacy mpost 頁實證，2026-12-15）＝空殼；
    # cofacts 文章本身就係短事實查核句、標題等於全文，屬正常內容唔剔
    if slug != "cofacts" and "<img" not in body and _norm_text(text) and \
            _norm_text(text) == _norm_text(it.get("title") or ""):
        return False
    if len(text) >= 20 or "<img" in body:
        return True
    return len((it.get("summary") or "").strip()) >= 20


def filter_substance(items, slug=None):
    """剔走空殼文章，只留有實質內容嘅。"""
    return [it for it in items if has_substance(it, slug)]


def dedupe_by_link(items):
    """同一 URL 只留第一篇（保持原順序）；空連結唔當重複，逐個保留。"""
    seen = set()
    out = []
    for it in items:
        link = it.get("link")
        if link and link in seen:
            continue
        if link:
            seen.add(link)
        out.append(it)
    return out


def dedupe_by_title_date(items):
    """同標題＋同發布日期（UTC）只留第一篇：捉同一篇文章經唔同路徑／重刊入嚟嘅重複
    （RNZ chinese vs chinese-featured 同一 article id 兩條路、PTS 台語台同日同題兩條 id 實證）。
    標題空或者無日期唔當重複（嗰啲交返 link 去重／無日期剔走處理）。"""
    seen = set()
    out = []
    for it in items:
        title = re.sub(r"\s+", " ", (it.get("title") or "")).strip()
        pub = it.get("published")
        if title and pub is not None and getattr(pub, "tzinfo", None) is not None:
            try:
                key = (title, pub.astimezone(timezone.utc).date().isoformat())
            except Exception:
                key = None
            if key is not None:
                if key in seen:
                    continue
                seen.add(key)
        out.append(it)
    return out


_ENTITY_RE = re.compile(r"&(?:[a-zA-Z][a-zA-Z0-9]{1,31}|#\d{1,7}|#[xX][0-9a-fA-F]{1,6});")
_CDATA_TARGETS_RE = re.compile(r"<(content:encoded|description|title)>(.*?)</\1>", re.S)


def cdata_wrap(text):
    return "<![CDATA[" + text.replace("]]>", "]]]]><![CDATA[>") + "]]>"


def unescape_feed_xml(xml_text):
    """
    XML 輸出後處理：將 title / description / content:encoded 入面被實體轉義咗嘅
    文字（&lt;p&gt;、&amp; 等）還原成可讀原文，仲有 & 或 < 嘅就用 CDATA 包住，
    免得讀者／搜尋引擎見到一串轉義符。冇實體嘅元素原封不動。
    """
    def _conv(m):
        tag, inner = m.group(1), m.group(2)
        if "<![CDATA[" in inner or not _ENTITY_RE.search(inner):
            return m.group(0)
        unescaped = html_mod.unescape(inner)
        if "&" in unescaped or "<" in unescaped:
            return "<" + tag + ">" + cdata_wrap(unescaped) + "</" + tag + ">"
        return "<" + tag + ">" + unescaped + "</" + tag + ">"

    return _CDATA_TARGETS_RE.sub(_conv, xml_text)


_ATOM_TEXT_ELEM_RE2 = re.compile(r"<(content|summary|title|id|name|subtitle)(\b[^>]*)?>(.*?)</\1>", re.S)


def atom_cdata_normalize(xml_text):
    """Atom 文字元素 plaintext／CDATA 化（用戶 2026-12-16 要求）：
    title／subtitle／id／name／summary／content 有實體轉義嘅，還原做原文再包 CDATA；
    已經係 CDATA 嘅元素原封不動（避免二次解碼）。feedgen 輸出同舊檔遷移共用呢一份。"""
    def _repl(m):
        inner = m.group(3)
        if inner.lstrip().startswith("<![CDATA["):
            return m.group(0)
        if not _ENTITY_RE.search(inner):
            return m.group(0)
        payload = html_mod.unescape(inner).replace("]]>", "]]]]><![CDATA[>")
        return "<" + m.group(1) + (m.group(2) or "") + "><![CDATA[" + payload + "]]></" + m.group(1) + ">"

    return _ATOM_TEXT_ELEM_RE2.sub(_repl, xml_text)


def atomic_write_text(path, text):
    """原子寫檔：先寫同目錄 tmp（帶 pid 避開平行撞名）＋fsync，成功先 os.replace。

    程式俾 timeout 殺死嗰陣，原檔保持完整；tmp 殘留會即刻清，唔會變孤兒檔入 git。
    """
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    tmp = f"{path}.tmp{os.getpid()}"
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        try:
            dir_fd = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def md_url_encode(url):
    """Markdown 連結目的地專用編碼：空格、括號、角括號等會令 parser 斷 syntax 嘅字元轉做 %XX。

    例如 blogger 檔案名 `merged-images-stamped (1).png` 含空格同括號，原文入
    `![alt](url)` 會俾 GitHub 當文字顯示（leftover syntax）；編碼後先識 render 做圖片。
    已有嘅 %XX 唔會雙重編碼（% 喺 safe 入面）。HTML（XML）唔使行呢個，quoted attr 本身安全。
    """
    return quote(url, safe=":/?#[]@!$&'*,;=%-._~")

# ---- 日期解析／小工具（原 template 內置，2026-12-11 抽出共用） ----


def og_text(soup, prop):
    tag = soup.find("meta", attrs={"property": prop})
    if tag is None:
        tag = soup.find("meta", attrs={"name": prop})
    return (tag.get("content") or "").strip() if tag else ""


def absolutize_url(href, page_url):
    if href.startswith("//"):
        return "https:" + href
    try:
        return urljoin(page_url, href)
    except ValueError:
        # Jina markdown 偶然回帶括號嘅畸形 href（bernama 實證：[::1] 類字串令 urljoin 爆
        # Invalid IPv6 URL 殺成個腳本）：原樣回返，交俾上層 pattern／scheme 檢查剔走佢
        return href


def parse_date(raw):
    if not raw:
        return None
    raw = raw.strip()
    if raw.isdigit():
        # 純數字緊湊日期（RTHK livetime 202612092219 之類）要優先行 strptime，
        # parsedate_to_datetime 會將佢誤讀成另一時間；按位數揀格式，
        # 因為 strptime 會寬鬆將 12 位字串錯拆做 %H%M%S
        fmt = {14: "%Y%m%d%H%M%S", 12: "%Y%m%d%H%M", 8: "%Y%m%d"}.get(len(raw))
        if fmt:
            try:
                return datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                pass
    try:
        dt = parsedate_to_datetime(raw)
        if dt:
            # 無時區嘅解析結果補 UTC，否則 build_feed 會當冇日期丟棄
            return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
    except Exception:
        pass
    # JST+0900 類「時區縮寫+offset」格式（NHK JSON-LD）：標準 parser 都唔認縮寫，
    # 剝走縮寫、offset 補冒號再試；唔修會跌落正文日期線 fallback 撞中內文歷史日期（1996 年事件）
    norm = re.sub(r"\s*([A-Z]{2,5})([+-]\d{2}:?\d{2}(?::\d{2})?)\s*$", r"\2", raw)
    norm = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", norm)
    if norm != raw:
        try:
            dt = datetime.fromisoformat(norm.replace("Z", "+00:00"))
            return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
        except Exception:
            pass
    # 淨縮寫冇 offset：只認無歧義嘅亞洲時區縮寫（CST 有歧義唔好亂估）
    m_abbr = re.match(r"^(\d{4}-\d{1,2}-\d{1,2})[T ](\d{1,2}:\d{2}(?::\d{2})?)\s+([A-Z]{2,5})$", raw)
    _TZ_ABBR = {"JST": "+09:00", "KST": "+09:00", "UTC": "+00:00", "GMT": "+00:00"}
    if m_abbr and m_abbr.group(3) in _TZ_ABBR:
        try:
            dt = datetime.fromisoformat(m_abbr.group(1) + "T" + m_abbr.group(2) + _TZ_ABBR[m_abbr.group(3)])
            return dt
        except Exception:
            pass
    raw = re.sub(r"(\d)\s+(年|月|日)", r"\1\2", raw)
    raw = re.sub(r"(年|月)\s+(\d)", r"\1\2", raw)
    m_cn = re.search(r"((?:19|20)\d\d)年([一二三四五六七八九十]{1,3})月(\d{1,2})日", raw)
    if m_cn:
        cn_months = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "十一": 11, "十二": 12}
        if m_cn.group(2) in cn_months:
            t_m = re.search(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", raw[m_cn.end():])
            hh, mm, ss = (int(t_m.group(1)), int(t_m.group(2)), int(t_m.group(3) or 0)) if t_m else (0, 0, 0)
            try:
                return datetime(int(m_cn.group(1)), cn_months[m_cn.group(2)], int(m_cn.group(3)), hh, mm, ss, tzinfo=timezone.utc)
            except ValueError:
                pass
    # 數字中文日期「2026年12月13日」（北寧報／太原等越南中文站標題日期實證，2026-12-13）：
    # 上面只認中文月份數字（十二月），數字月份要喺度補返，否則 scope 日期候選全部 parse 唔到跌落 None
    m_cn_num = re.search(r"((?:19|20)\d\d)年(\d{1,2})月(\d{1,2})日", raw)
    if m_cn_num:
        t_m = re.search(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", raw[m_cn_num.end():])
        hh, mm, ss = (int(t_m.group(1)), int(t_m.group(2)), int(t_m.group(3) or 0)) if t_m else (0, 0, 0)
        try:
            return datetime(int(m_cn_num.group(1)), int(m_cn_num.group(2)), int(m_cn_num.group(3)), hh, mm, ss, tzinfo=timezone.utc)
        except ValueError:
            pass
    for fmt in (
        "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M",
        "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y",
        "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y/%m/%d",
        "%d %b %Y %H:%M:%S %z", "%d %b %Y %H:%M", "%d %b %Y",
        "%B %d, %Y %H:%M", "%B %d, %Y",
        "%d/%m/%Y %I:%M:%S %p", "%d/%m/%Y %I:%M %p",
        "%Y-%m-%d %I:%M:%S %p", "%Y-%m-%d %I:%M %p",
        "%Y%m%d%H%M%S", "%Y%m%d%H%M", "%Y%m%d",
    ):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None
