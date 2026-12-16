# 🏃 每日路跑資訊 LINE 推播機器人

每天推播 1 則 Flex Message，**左右滑動共 3 頁**：

| 頁 | 內容 | 資料來源 | 需要 AI？ |
|---|---|---|---|
| 1 | 🇹🇼 **國內新開放報名**：賽事名稱、比賽日期、縣市、距離、報名起迄，點框直接進報名頁 | 運動筆記賽事行事曆 | 否 |
| 2 | 🌏 **國外新開放報名**：AI 挑 3 場，附日期、地點、距離、報名費、推薦理由 | Ahotu 全球行事曆 | 是 |
| 3 | 📰 **路跑新聞**：國外 3 則＋國內 3 則（為何被挑選／摘要／連結） | Google／Bing News | 是 |

越野跑、山徑賽會自動排除；路跑距離（10K 以下、半馬、全馬、超馬）都收。

**當天沒有新報名資訊時**：第 1、2 頁合併成一頁「今日無最新路跑資訊」，新聞頁照常刊登。
只有一邊沒有時，該頁顯示「今日無最新國內（國外）路跑報名資訊」。

## LINE 訊息額度

- **每天固定只推 1 則**：3 頁滑動是同一則訊息裡的多個頁面，LINE 依「推播次數 × 收件人數」計算，不依頁數計算。
- 推給自己（userId）：每月約 30–31 則。推到群組：每天 1 則 × 群組人數。
- 程式出錯時會多推 1 則文字通知；不想用額度可在 `config.py` 設 `NOTIFY_ON_ERROR = False`。
- 同一個 LINE 官方帳號（同一組 token）的所有機器人共用額度。

## 「新開放報名」怎麼判斷

**國內（運動筆記）**：每場賽事的「加入行事曆」連結裡有報名起迄時間。符合任一項就推：
- 報名開始時間在 **過去 36 小時～未來 30 小時** 內，會標示「已開放報名」或「明天 12:00 開放報名」，熱門賽事可以提早準備搶名額
- 平台**新上架**且目前正在報名中，標示「新上架・報名中」

**國外（Ahotu）**：Ahotu 頁面標示「Registration just opened」的賽事，加上報名清單裡第一次出現的賽事，交給 AI 依優先順序（六大馬與金標賽事 → 亞洲熱門 → 歐美澳知名賽事 → 跑旅特色賽事）挑 3 場。

同一場賽事只推一次（記在 `history.json`）。

> ⚠️ **第一次正式執行**只會「記錄」平台上現有的賽事，不會把它們當成新上架推出來；
> 國內頁仍會列出報名時間落在上述範圍內的賽事。第二天起就是正常運作。

## 檔案說明

| 檔案 | 用途 |
|---|---|
| `running_bot.py` | 主程式：三個來源 → 組 Flex carousel → 推 LINE → 寫歷史 |
| `source_biji.py` | 運動筆記賽事行事曆解析 |
| `source_ahotu.py` | Ahotu 賽事卡片解析 |
| `news.py` | 路跑新聞（RSS＋AI 挑選與摘要） |
| `llm.py` | AI 呼叫（Gemini 預設／Groq／Claude，失敗自動換備援） |
| `config.py` | **要改的設定都在這裡** |
| `history.json` | 推播紀錄，workflow 自動寫回 |
| `.github/workflows/daily_running.yml` | GitHub Actions |

## 設定步驟

1. **建立 repo 並上傳**：建議名稱 `Daily_Running_Info_bot`，所有檔案（**含 `.github` 資料夾**）都要上傳。
2. **Secrets**（Settings → Secrets and variables → Actions → New repository secret）：

   | 名稱 | 內容 |
   |---|---|
   | `LINE_CHANNEL_ACCESS_TOKEN` | LINE Messaging API 的 Channel access token |
   | `LINE_TO` | 接收者 userId（U 開頭）或 groupId（C 開頭） |
   | `GEMINI_API_KEY` | Google AI Studio API key（免費額度） |
   | `GROQ_API_KEY`／`ANTHROPIC_API_KEY` | 選填，AI 備援 |

   可沿用污染物新聞機器人的同一組 LINE token、userId、Gemini key。
3. **Variables（選填）**：`LLM_PROVIDER`（gemini／groq／claude）；模型下架時填 `GEMINI_MODEL` 等新名稱。
4. **測試**：Actions → **每日路跑資訊推播** → Run workflow → 勾 **dry_run**。
   看 log 裡三個區塊的結果；Flex JSON 存在 artifact `flex_preview`，可貼到
   [LINE Flex Message Simulator](https://developers.line.biz/flex-simulator/) 預覽。
   - log 出現「`[運動筆記] 解析到 0 場`」或「`[Ahotu] 0/4 頁成功`」→ 把 log 貼給 Claude 調整。
5. **排程（cron-job.org）**：
   - URL：`https://api.github.com/repos/<帳號>/<repo>/actions/workflows/daily_running.yml/dispatches`
   - POST；Headers：`Authorization: Bearer <fine-grained PAT>`、`Accept: application/vnd.github+json`、`Content-Type: application/json`
   - Body：`{"ref":"main"}`；每天 07:30（Asia/Taipei）；回應 204 為成功
   - workflow 另有 GitHub schedule 備援（約 08:07），當天推過會自動略過。

## 常改的設定（`config.py`）

| 想改的 | 設定 |
|---|---|
| 新開放報名的時間範圍 | `BIJI_LOOKBACK_HOURS`、`BIJI_LOOKAHEAD_HOURS` |
| 國內每天最多列幾場 | `MAX_DOMESTIC_EVENTS` |
| 國外要抓哪些距離 | `AHOTU_URLS`（刪掉不要的那行） |
| 國外挑幾場、優先順序 | `N_FOREIGN_RACES`、`PRIORITY_FOREIGN_RACES` |
| 排除的賽事類型 | `EXCLUDE_RACE_KEYWORDS` |
| 不要新聞頁 | `INCLUDE_NEWS = False` |
| 新聞篇數、關鍵字 | `N_FOREIGN`、`N_DOMESTIC`、`DOMESTIC_QUERIES`、`FOREIGN_QUERIES` |

## 失敗處理

- 某個來源抓不到 → 該頁顯示「今天無法讀取」，其他頁照常推播
- AI 失敗 → 國外報名改列 Ahotu 標示剛開放的賽事；新聞改用 RSS 摘要
- 程式錯誤 → 推一則文字通知到 LINE
- 今天要重推 → Run workflow 勾 **force**
