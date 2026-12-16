# -*- coding: utf-8 -*-
"""
每日路跑資訊機器人：可調整的設定都集中在這裡。
改關鍵字、優先順序、篇數，只要改這個檔案即可。

推播內容（LINE Flex carousel，左右滑動）：
  第 1 頁 🇹🇼 國內新開放報名（運動筆記賽事行事曆）
  第 2 頁 🌏 國外新開放報名（Ahotu 全球行事曆，AI 挑選）—— 目前關閉，見 INCLUDE_FOREIGN_RACES
  第 3 頁 📰 路跑新聞（國外＋國內；國外優先挑「開放報名／抽籤」新聞）
"""

# ═══════════════ A. 國內報名（運動筆記）═══════════════
BIJI_LIST_URL = "https://running.biji.co/index.php?q=competition"

# 報名開始時間落在「現在往前 N 小時 ～ 現在往後 M 小時」內，就算新開放報名
#（往後 M 小時：讓今天稍後、明天才開放的熱門賽事提早提醒）
BIJI_LOOKBACK_HOURS = 36
BIJI_LOOKAHEAD_HOURS = 30

# 第二個國內來源：跑者廣場全國賽會（http://www.taipeimarathon.org.tw/contest.aspx）
# 與運動筆記合併，同一場賽事只推一次；不想用就改成 False
INCLUDE_RUNNERSPLAZA = True

# ═══════════════ 重點賽事追蹤清單 ═══════════════
# 名稱含這些字的賽事：國內報名頁排最前面並加 ⭐；新聞也優先挑選（台／臺不分）
KEY_RACES = [
    "萬金石", "渣打", "臺北馬拉松", "田中馬拉松", "長榮航空", "國道馬拉松",
    "金門馬拉松", "臺中國際馬拉松", "高雄富邦馬拉松", "日月潭",
]

# 平台上新上架、且目前正在報名中的賽事也一起推（第一次執行只記錄、不推）
BIJI_INCLUDE_NEWLY_LISTED = True

# 國內每天最多列幾場（超過會依重點賽事、報名開始時間取前幾場，訊息底部註明還有幾場）
MAX_DOMESTIC_EVENTS = 30

# 場數多時往右滑分頁：第 1 頁（有封面插圖）放幾場、之後每頁幾場、最多幾頁
# LINE 輪播最多 12 頁（含新聞頁），單則訊息約 50KB，超過程式會自動減少場數
DOMESTIC_FIRST_PAGE = 3
DOMESTIC_PER_PAGE = 5
DOMESTIC_MAX_PAGES = 8

# ═══════════════ B. 國外報名（Ahotu）═══════════════
# Ahotu 會擋 GitHub Actions 的連線（回傳 403），所以先關閉這一頁。
# 國外開放報名／抽籤的消息改由「路跑新聞」的國外區優先挑選（見 C 段）。
# 之後找到可用的來源或 Ahotu 不再阻擋時，改回 True 即可。
INCLUDE_FOREIGN_RACES = False

# 依距離分頁抓取；不想要的距離整行刪掉即可
AHOTU_URLS = [
    "https://www.ahotu.com/calendar/registration/running/marathon",
    "https://www.ahotu.com/calendar/registration/running/half-marathon",
    "https://www.ahotu.com/calendar/registration/running/ultramarathon",
    "https://www.ahotu.com/calendar/registration/running/10k",
]
N_FOREIGN_RACES = 3
MAX_FOREIGN_CANDIDATES = 50

PRIORITY_FOREIGN_RACES = """
1. 六大馬（大滿貫）與 World Athletics 金／銀標籤賽事
2. 臺灣跑者常去的亞洲賽事：日本、韓國、香港、新加坡、泰國、越南、馬來西亞等
3. 歐美、澳洲具知名度的城市馬拉松或半馬
4. 有特色、適合跑旅的賽事（景觀、文化、時差好安排）
"""

# ═══════════════ 共用：排除越野跑 ═══════════════
# 賽事名稱含這些字就排除（使用者選擇不含越野跑）
EXCLUDE_RACE_KEYWORDS = ["越野", "山徑", "trail", "skyrace", "sky race", "ultra-trail", "utmb", "fell race",
                         "鐵人", "游泳", "自行車", "單車", "健行"]

# ═══════════════ LINE 訊息額度 ═══════════════
# 正常情況每天只推 1 則（3 頁滑動也只算 1 則）。
# 程式出錯時會另推 1 則文字通知；想完全省下這則，改成 False（錯誤仍可在 Actions log 查看）
NOTIFY_ON_ERROR = True

# ═══════════════ C. 路跑新聞（與原本相同）═══════════════
INCLUDE_NEWS = True

# ── 每區要推播幾則 ─────────────────────────────
N_FOREIGN = 3
N_DOMESTIC = 3

# ── 只看幾小時內的新聞（RSS 發布時間）────────────
MAX_AGE_HOURS = 48

# ── 每區最多送幾則候選給 LLM 挑選（控制 token 用量）──
MAX_CANDIDATES_PER_REGION = 60

# ── 國內搜尋關鍵字（Google News / Bing News，繁體中文、臺灣）──
DOMESTIC_QUERIES = [
    # 開放報名／抽籤（優先）
    "馬拉松 開放報名",
    "路跑 報名",
    "馬拉松 抽籤",
    "馬拉松 報名 額滿",
    "萬金石 馬拉松",
    "臺北馬拉松 報名",
    # 一般國內路跑新聞
    "路跑",
    "馬拉松",
    "半程馬拉松",
    "馬拉松 報名",
    "超級馬拉松",
    "越野跑",
    "馬拉松 全國紀錄",
    "跑者 訓練",
    "路跑 交通管制",
]

# ── 國外搜尋關鍵字（英文）──────────────────────
FOREIGN_QUERIES = [
    # 開放報名／抽籤（優先）
    "marathon registration opens",
    "marathon registration now open",
    "marathon ballot opens",
    "marathon ballot results",
    "marathon lottery entry",
    "marathon entries open",
    "half marathon registration opens",
    "World Marathon Majors ballot",
    "Tokyo Marathon entry",
    "Osaka Marathon registration",
    "Seoul Marathon registration",
    "Hong Kong Marathon registration",
    "Gold Coast Marathon entries",
    # 一般國際路跑新聞
    "marathon",
    "marathon world record",
    "World Marathon Majors",
    "World Athletics road running",
    "half marathon record",
    "trail running UTMB",
    "ultramarathon",
    "running study runners research",
]

# ── 選稿優先順序（會原文放進 LLM 提示詞，可直接改）────
PRIORITY_DOMESTIC = """
1. 國內賽事開放報名、抽籤登記／結果、名額或額滿公告（重點賽事如萬金石、渣打、臺北馬、田中馬等優先；
   須寫出報名或抽籤日期）
2. 國內賽事動態：新賽事公告、改期、停辦、交通管制
3. 國內重要賽事成績：全國紀錄、國手表現、知名賽事（如臺北馬、渣打、萬金石、田中馬等）結果
4. 政策與制度：體育署、路跑賽事認證、賽事安全規範
5. 跑步訓練、運動傷害、運動醫學或科學研究（須有具體內容）
6. 跑者故事、跑團、公益路跑
"""

PRIORITY_FOREIGN = """
1. 國外賽事開放報名、抽籤開始／截止、抽籤結果公布、名額或報名方式公告
   （六大馬與臺灣跑者常去的日本、韓國、香港、新加坡、澳洲等賽事優先；
    有就盡量多選，可佔滿全部名額；須寫出報名或抽籤日期）
2. 世界紀錄、六大馬（含新增大滿貫賽事）與 World Athletics 金標賽事成績
3. 國際賽事重大消息：賽事規則、禁藥案件、賽事異動
4. 跑步訓練、運動生理或運動醫學研究（須有具體研究發現）
5. 跑鞋與裝備的重大規則或技術變化（非單純商品促銷）
"""

# ── 標題含這些字的國內新聞視為「報名／抽籤」類（送給 AI 前排在前面）──
DOMESTIC_REG_KEYWORDS = ["報名", "抽籤", "登記", "額滿", "名額"]

# ── 標題含這些字的國外新聞視為「報名／抽籤」類，送給 AI 前排在最前面，
#    確保不會因候選太多被截掉（不分大小寫）──
FOREIGN_REG_KEYWORDS = [
    "registration", "register", "ballot", "lottery", "entries", "entry",
    "sign up", "sign-up", "sold out", "general entry", "qualifying time",
]

# ── 標題含這些字就直接排除（業配、抽獎、非路跑的「跑」）──
EXCLUDE_KEYWORDS = [
    "抽獎", "開箱", "團購", "優惠碼", "折扣", "業配",
    "跑票", "跑路", "跑單", "跑馬燈", "選舉", "競選",
    "giveaway", "discount", "coupon", "deal", "sale",
    "horse racing", "presidential race", "election",
]

# ── 歷史紀錄最多保留幾筆（用來避免重複推播）────────
HISTORY_KEEP = 600

# ── 文章內文抓取（給 LLM 寫摘要用；抓不到就只用標題與 RSS 摘要）──
FETCH_ARTICLE_TEXT = True
ARTICLE_TEXT_MAX_CHARS = 2500

# ── Flex Message 顯示 ──────────────────────────
BOT_TITLE = "🌸 今日路跑小報"

# ── Flex 日系風格（flex_style.py 使用）────────────
# 封面插圖：每天從 assets/ready/ 插圖庫輪流抽一張（見 hero.py）。
#   新增插圖：把圖丟進 assets/pool/ 再 Push，下次執行會自動裁好放進 assets/ready/。
#   插圖庫是空的時才用下面這張預設封面。repo 必須是 Public，LINE 才讀得到圖片。
HERO_IMAGE_URL = "https://raw.githubusercontent.com/lsf8858-cmyk/Daily_Running_Info_bot/main/assets/hero.jpg"
STYLE_BG = "#FFF8EC"         # 底色：奶油
STYLE_TEXT = "#5B4636"       # 主文字：可可棕
STYLE_SUBTEXT = "#9C8A7A"    # 次要文字
STYLE_HEADER = "#8CC5A0"     # 頁首：嫩葉綠
STYLE_DOMESTIC = "#F29CA3"   # 國內：櫻花粉
STYLE_FOREIGN = "#7EB8DA"    # 國外：天空藍
STYLE_ACCENT = "#F5B971"     # 強調（即將開放報名）：暖陽橘
STYLE_FLAGS = ["#F7B2B7", "#F9D98C", "#A9D8E8", "#B8E0C2", "#F6C49B"]  # 三角旗顏色
COLOR_REG = "#E65100"
COLOR_HEADER = "#0B6E4F"
COLOR_FOREIGN = "#1565C0"
COLOR_DOMESTIC = "#C62828"
