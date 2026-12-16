# -*- coding: utf-8 -*-
"""
每日路跑資訊 LINE 推播機器人（主程式）

每天推 1 則 Flex carousel（左右滑動）：
  第 1 頁 🇹🇼 國內新開放報名 —— 運動筆記賽事行事曆（不需 AI）
  第 2 頁 🌏 國外新開放報名 —— Ahotu 全球行事曆，AI 挑 3 場並寫理由
  第 3 頁 📰 路跑新聞 —— 國外 3 則＋國內 3 則（config.INCLUDE_NEWS 可關閉）

用法：
  python running_bot.py            # 正式推播
  python running_bot.py --dry-run  # 只印結果，不推播、不寫歷史
  python running_bot.py --force    # 今天已推過也強制再推

環境變數（GitHub Secrets）：
  LINE_CHANNEL_ACCESS_TOKEN、LINE_TO
  GEMINI_API_KEY / GROQ_API_KEY / ANTHROPIC_API_KEY（至少一個；國內報名不需要 AI）
  LLM_PROVIDER（gemini / groq / claude，預設 gemini）
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

import config as C
import flex_style as FS
import hero as HERO
import news
import source_ahotu as AH
import source_biji as BJ
import source_runnersplaza as RP
from llm import LLMError, as_obj, ask_json

TW = timezone(timedelta(hours=8))
HISTORY_FILE = Path(__file__).with_name("history.json")
_t = news._t


# ═════════════════════════ 歷史紀錄 ═════════════════════════
def load_history():
    h = {}
    if HISTORY_FILE.exists():
        try:
            h = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            print("[警告] history.json 格式錯誤，重新建立")
    if "items" in h and "news_items" not in h:  # 舊版（純新聞）格式轉換
        h["news_items"] = h.pop("items")
    h.setdefault("last_push_date", "")
    h.setdefault("news_items", [])
    return h


def save_history(h):
    h["news_items"] = h["news_items"][-C.HISTORY_KEEP:]
    HISTORY_FILE.write_text(json.dumps(h, ensure_ascii=False, indent=1), encoding="utf-8")


# ═════════════════════════ 國外報名：AI 挑選 ═════════════════════════
SYSTEM = ("你是熟悉國際路跑賽事的臺灣跑旅編輯，讀者是會出國參賽的臺灣跑者。"
          "一律使用臺灣繁體中文。只根據提供的資料撰寫，不得捏造日期、地點或報名費。")


def select_foreign_races(cands):
    if not cands:
        return []
    lines = [f"[{i}] {'★剛開放 ' if c['just_opened'] else ''}{c['slug']}｜{c['text']}"
             for i, c in enumerate(cands)]
    n = C.N_FOREIGN_RACES
    prompt = f"""以下是 Ahotu 上新開放報名或新上架的國外路跑賽事（編號｜網址代稱｜卡片文字，★ 表示 Ahotu 標示剛開放報名）：

{chr(10).join(lines)}

請依下列優先順序挑出最多 {n} 場最值得臺灣跑者注意的賽事：
{C.PRIORITY_FOREIGN_RACES}
規則：
- 排除越野跑、山徑賽、障礙賽、健走、自行車、鐵人三項。
- 同一賽事系列只選一場。
- 從卡片文字整理欄位；文字裡沒有的欄位填空字串，不要猜。

輸出 JSON：{{"picks":[{{"id":編號,"name_zh":"賽事中文名稱（可保留英文原名於括號）",
"date":"比賽日期，格式 YYYY/MM/DD 或 YYYY/MM/DD–DD","location":"城市, 國家（中文）",
"distances":"距離，如 全馬／半馬／10K","price":"報名費（如 From 50 USD，沒有就空字串）",
"reason":"為何值得注意，35 字內"}}]}}"""
    try:
        data = as_obj(ask_json(SYSTEM, prompt), "picks")
    except Exception as e:  # noqa: BLE001
        print(f"[國外報名] AI 挑選失敗，改列 Ahotu 標示剛開放的前 {n} 場：{e}")
        return [{**c, "name_zh": c["text"][:40], "date": "", "location": "", "distances": "",
                 "price": "", "reason": c["why_candidate"]} for c in cands[:n]]
    out, used = [], set()
    for p in data.get("picks", []):
        if not isinstance(p, dict):
            continue
        try:
            i = int(p.get("id"))
        except (TypeError, ValueError):
            continue
        if 0 <= i < len(cands) and i not in used:
            used.add(i)
            out.append({**cands[i], **{k: str(p.get(k, "")).strip() for k in
                                      ("name_zh", "date", "location", "distances", "price", "reason")}})
    return out[:n]


# ═════════════════════════ Flex ═════════════════════════
def header(title, sub, color):
    return {"type": "box", "layout": "vertical", "backgroundColor": color, "paddingAll": "14px",
            "contents": [_t(title, size="lg", weight="bold", color="#FFFFFF"),
                         _t(sub, size="xs", color="#FFFFFFCC")]}


def domestic_row(e):
    rows = [
        _t(e["name"], weight="bold", size="md"),
        {"type": "box", "layout": "baseline", "spacing": "sm", "contents": [
            _t(e["tag"], size="xxs", color="#FFFFFF", flex=0)]
         , "backgroundColor": C.COLOR_REG if "開放報名" in e["tag"] else "#6A1B9A",
         "cornerRadius": "sm", "paddingStart": "6px", "paddingEnd": "6px", "paddingTop": "2px",
         "paddingBottom": "2px", "width": "130px" if len(e["tag"]) > 6 else "90px"},
        _t(f"📅 {BJ.fmt_date(e['race_date'])}　📍 {e['city']}", size="sm", color="#333333"),
        _t("🏃 " + (" / ".join(e["distances"]) if e["distances"] else "距離請見報名頁"),
           size="sm", color="#333333"),
        _t(f"📝 報名 {BJ.fmt_reg(e)}", size="xs", color="#666666"),
    ]
    if e.get("postponed"):
        rows.append(_t("⚠️ 此賽事有延期／改期紀錄，請以報名頁為準", size="xxs", color="#C62828"))
    return {"type": "box", "layout": "vertical", "spacing": "xs", "paddingAll": "10px",
            "cornerRadius": "md", "backgroundColor": "#FFF8F1", "margin": "md",
            "action": {"type": "uri", "label": "報名頁", "uri": e["url"][:1000]},
            "contents": rows + [_t("點此查看賽事與報名 ›", size="xxs", color=C.COLOR_REG, align="end")]}


def bubble_domestic(events, total, ok):
    today = news.roc_date(datetime.now(TW))
    if not ok:
        body = [_t("今天無法讀取運動筆記賽事行事曆（網站可能暫時無法連線或改版）。",
                   size="sm", color="#999999")]
    elif not events:
        body = [_t("今日無最新國內路跑報名資訊。", size="sm", color="#999999")]
    else:
        body = [domestic_row(e) for e in events]
        if total > len(events):
            body.append(_t(f"…另有 {total - len(events)} 場，請至運動筆記查看", size="xs",
                           color="#999999", margin="md"))
    return {"type": "bubble", "size": "giga",
            "header": header("🇹🇼 國內新開放報名", f"{today}｜共 {total} 場｜資料來源：運動筆記", C.COLOR_REG),
            "body": {"type": "box", "layout": "vertical", "paddingAll": "10px", "contents": body},
            "footer": {"type": "box", "layout": "vertical", "contents": [
                {"type": "button", "style": "secondary", "height": "sm",
                 "action": {"type": "uri", "label": "運動筆記全部賽事", "uri": C.BIJI_LIST_URL}}]}}


def foreign_row(no, r):
    meta = "　".join(x for x in (f"📅 {r['date']}" if r.get("date") else "",
                                f"📍 {r['location']}" if r.get("location") else "") if x)
    rows = [_t(f"{no}. {r['name_zh']}", weight="bold", size="md")]
    if meta:
        rows.append(_t(meta, size="sm", color="#333333"))
    extra = "　".join(x for x in (f"🏃 {r['distances']}" if r.get("distances") else "",
                                 f"💲 {r['price']}" if r.get("price") else "") if x)
    if extra:
        rows.append(_t(extra, size="sm", color="#333333"))
    rows.append(_t(f"🎯 {r.get('reason', '')}", size="sm", color=C.COLOR_FOREIGN))
    return {"type": "box", "layout": "vertical", "spacing": "xs", "paddingAll": "10px",
            "cornerRadius": "md", "backgroundColor": "#F1F6FD", "margin": "md",
            "action": {"type": "uri", "label": "賽事頁", "uri": r["url"][:1000]},
            "contents": rows + [_t("點此查看賽事與報名 ›", size="xxs", color=C.COLOR_FOREIGN, align="end")]}


def bubble_foreign(races, ok):
    today = news.roc_date(datetime.now(TW))
    if not ok:
        body = [_t("今天無法讀取 Ahotu 賽事行事曆（網站可能擋爬蟲或暫時無法連線）。", size="sm", color="#999999")]
    elif not races:
        body = [_t("今日無最新國外路跑報名資訊。", size="sm", color="#999999")]
    else:
        body = [foreign_row(i + 1, r) for i, r in enumerate(races)]
    return {"type": "bubble", "size": "giga",
            "header": header("🌏 國外新開放報名", f"{today}｜AI 挑選｜資料來源：Ahotu", C.COLOR_FOREIGN),
            "body": {"type": "box", "layout": "vertical", "paddingAll": "10px", "contents": body},
            "footer": {"type": "box", "layout": "vertical", "contents": [
                _t("賽事日期與報名費請以賽事官網為準", size="xxs", color="#999999", align="center")]}}


def bubble_news(foreign, domestic):
    b = news.build_flex(foreign, domestic)["contents"]
    b["header"]["contents"][0]["text"] = "📰 路跑新聞"
    return b


def bubble_none(dom_ok, races_ok):
    """國內外都沒有新報名資訊時，用一頁簡短告知取代兩頁空白。"""
    today = news.roc_date(datetime.now(TW))
    scope = "國內外" if getattr(C, "INCLUDE_FOREIGN_RACES", True) else "國內"
    body = [_t("今日無最新路跑資訊", size="lg", weight="bold", align="center", color="#555555"),
            _t(f"{scope}都沒有新開放報名的賽事", size="sm", align="center", color="#999999")]
    if not dom_ok:
        body.append(_t("（運動筆記今日讀取失敗）", size="xxs", align="center", color="#C62828"))
    if not races_ok and getattr(C, "INCLUDE_FOREIGN_RACES", True):
        body.append(_t("（Ahotu 今日讀取失敗）", size="xxs", align="center", color="#C62828"))
    return {"type": "bubble", "size": "kilo",
            "header": header("🏃 路跑報名資訊", today, C.COLOR_HEADER),
            "body": {"type": "box", "layout": "vertical", "spacing": "sm", "paddingAll": "16px",
                     "justifyContent": "center", "contents": body},
            "footer": {"type": "box", "layout": "vertical", "contents": [
                {"type": "button", "style": "secondary", "height": "sm",
                 "action": {"type": "uri", "label": "運動筆記全部賽事", "uri": C.BIJI_LIST_URL}}]}}


def build_message(dom, dom_total, dom_ok, races, races_ok, nf, nd, hero_url=None):
    """日系風格輪播：封面＋國內報名（多頁往右滑）→（國外報名）→ 國外新聞 → 國內新聞。"""
    foreign_on = getattr(C, "INCLUDE_FOREIGN_RACES", True)
    news_pages = len(FS.bubbles_news(nf, nd)) if C.INCLUDE_NEWS else 0
    # LINE 輪播最多 12 頁：先保留新聞與國外報名頁，剩下的給國內報名
    max_dom_pages = max(1, 12 - news_pages - (1 if foreign_on else 0))
    max_dom_pages = min(max_dom_pages, getattr(C, "DOMESTIC_MAX_PAGES", 8))

    def assemble(dom_list):
        bubbles, shown = FS.bubbles_domestic(
            dom_list, dom_total, dom_ok, C.BIJI_LIST_URL, hero_url,
            first_n=getattr(C, "DOMESTIC_FIRST_PAGE", 3),
            per_page=getattr(C, "DOMESTIC_PER_PAGE", 5), max_pages=max_dom_pages)
        if foreign_on:
            bubbles.append(FS.bubble_foreign_races(races, races_ok))
        if C.INCLUDE_NEWS:
            bubbles += FS.bubbles_news(nf, nd)
        return {"type": "flex", "contents": {"type": "carousel", "contents": bubbles[:12]}}, shown

    msg, shown = assemble(dom)
    # LINE 單則訊息上限約 50KB；超過就減少國內場數
    while len(json.dumps(msg, ensure_ascii=False).encode()) > 45000 and dom:
        dom = dom[:-1]
        msg, shown = assemble(dom)

    today = news.roc_date(datetime.now(TW))
    if dom_total:
        alt = f"{C.BOT_TITLE} {today}：國內新開放報名 {dom_total} 場"
        alt += "｜" + "、".join(e["name"] for e in shown[:3])
    else:
        alt = f"{C.BOT_TITLE} {today}：今日無新開放報名" + ("，附路跑新聞" if (nf or nd) else "")
    if foreign_on and races:
        alt += f"｜國外 {len(races)} 場"
    msg["altText"] = alt[:390]
    return msg, shown


# ═════════════════════════ LINE ═════════════════════════
def push_line(message):
    token = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
    to = os.getenv("LINE_TO", "").strip()
    if not token or not to:
        raise SystemExit("缺少 LINE_CHANNEL_ACCESS_TOKEN 或 LINE_TO")
    r = requests.post("https://api.line.me/v2/bot/message/push",
                      headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                      json={"to": to, "messages": [message]}, timeout=30)
    if r.status_code != 200:
        raise SystemExit(f"LINE 推播失敗：{r.status_code} {r.text}")
    print("[LINE] 推播成功")


def push_text(text):
    if not C.NOTIFY_ON_ERROR:
        return
    try:
        token, to = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", ""), os.getenv("LINE_TO", "")
        if token and to:
            requests.post("https://api.line.me/v2/bot/message/push",
                          headers={"Authorization": f"Bearer {token}"},
                          json={"to": to, "messages": [{"type": "text", "text": text[:4900]}]}, timeout=30)
    except requests.RequestException:
        pass


# ═════════════════════════ 主程式 ═════════════════════════
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    dry = a.dry_run or os.getenv("DRY_RUN", "").lower() in ("1", "true", "yes")
    force = a.force or os.getenv("FORCE", "").lower() in ("1", "true", "yes")

    # 整理插圖庫（assets/pool → assets/ready）；失敗也不影響推播
    try:
        from tools import prepare_pool
        prepare_pool.main()
    except Exception as e:  # noqa: BLE001
        import traceback
        print(f"[插圖庫] 整理失敗：{e}")
        traceback.print_exc()

    history = load_history()
    today = datetime.now(TW).strftime("%Y-%m-%d")
    if not dry and not force and history.get("last_push_date") == today:
        print(f"今天（{today}）已推播過，略過。如需重推請用 force。")
        return

    # A. 國內報名：運動筆記＋跑者廣場（任一個成功就照常推播）
    try:
        events = BJ.fetch_events()
    except requests.RequestException as e:
        print(f"[運動筆記] 抓取失敗：{e}")
        events = []
    if getattr(C, "INCLUDE_RUNNERSPLAZA", True):
        try:
            events = BJ.merge_sources(events, RP.fetch_events())
        except Exception as e:  # noqa: BLE001 —— 第二來源失敗不影響第一來源
            print(f"[跑者廣場] 抓取或解析失敗：{e}")
    dom_ok = bool(events)
    dom, dom_total = BJ.pick_new_registrations(events, history) if dom_ok else ([], 0)

    # B. 國外報名（config.INCLUDE_FOREIGN_RACES = False 時略過）
    races, races_ok = [], True
    if getattr(C, "INCLUDE_FOREIGN_RACES", True):
        cands, races_ok = AH.fetch_candidates(history)
        print(f"[Ahotu] 候選 {len(cands)} 場")
        races = select_foreign_races(cands)
    else:
        print("[Ahotu] 已關閉（INCLUDE_FOREIGN_RACES = False），國外報名改由新聞頁呈現")

    # C. 新聞
    nf, nd = [], []
    if C.INCLUDE_NEWS:
        nh = {"items": history["news_items"]}
        nf = news.select_region("foreign", news.collect("foreign", nh))
        nd = news.select_region("domestic", news.collect("domestic", nh))

    hero_url, hero_name = HERO.pick(history, today)
    msg, dom_shown = build_message(dom, dom_total, dom_ok, races, races_ok, nf, nd, hero_url)
    print(f"[Flex] {len(json.dumps(msg, ensure_ascii=False).encode()):,} bytes")

    print(f"\n===== 國內新開放報名（{dom_total} 場，顯示 {len(dom_shown)}）=====")
    for e in dom_shown:
        print(f"・[{e['tag']}] {e['name']}｜{BJ.fmt_date(e['race_date'])}｜{e['city']}｜"
              f"{'/'.join(e['distances'])}｜報名 {BJ.fmt_reg(e)}\n  {e['url']}")
    print(f"\n===== 國外新開放報名（{len(races)} 場）=====")
    for r in races:
        print(f"・{r['name_zh']}｜{r['date']}｜{r['location']}｜{r['distances']}｜{r['price']}\n"
              f"  理由：{r['reason']}\n  {r['url']}")
    print(f"\n===== 新聞 國外 {len(nf)}／國內 {len(nd)} =====")
    for it in nf + nd:
        print(f"・{it['title_zh']}（{it['source']}）\n  {it['link']}")

    if dry:
        Path("flex_preview.json").write_text(json.dumps(msg, ensure_ascii=False, indent=1), encoding="utf-8")
        print("\n[DRY RUN] 未推播、未寫入歷史；Flex JSON 已存成 flex_preview.json")
        return

    push_line(msg)
    history["last_push_date"] = today
    HERO.mark_used(history, hero_name, today)
    BJ.mark_pushed(history, dom_shown)
    AH.mark_pushed(history, races)
    for it in nf + nd:
        history["news_items"].append({"date": today, "title": it["title"], "link": it["link"]})
    save_history(history)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001
        if not ("--dry-run" in sys.argv or os.getenv("DRY_RUN", "").lower() in ("1", "true", "yes")):
            push_text(f"⚠️ 路跑資訊機器人執行失敗：{type(e).__name__}: {e}")
        raise
