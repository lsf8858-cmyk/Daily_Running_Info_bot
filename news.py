# -*- coding: utf-8 -*-
"""
路跑新聞模組（由 running_bot.py 呼叫）

流程：
  1. 從 Google News / Bing News RSS 抓國內、國外路跑新聞候選
  2. 過濾：發布時間、排除字、已推播過的（history.json）、同標題重複
  3. LLM 第一階段：依優先順序從候選中各挑 3 則（不同事件）
  4. LLM 第二階段：盡量抓內文，寫「挑選理由／新聞摘要」（國外標題譯成繁中）
  5. 組成 1 則 Flex Message（6 個框）推播到 LINE，更新 history.json

"""
import html
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, quote_plus, urlparse

import feedparser
import requests
from bs4 import BeautifulSoup

import config as C
from llm import LLMError, as_obj, ask_json

TW = timezone(timedelta(hours=8))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"}

REGION = {
    "domestic": {"name": "國內", "queries": C.DOMESTIC_QUERIES, "n": C.N_DOMESTIC,
                 "priority": C.PRIORITY_DOMESTIC, "lang": "zh"},
    "foreign": {"name": "國外", "queries": C.FOREIGN_QUERIES, "n": C.N_FOREIGN,
                "priority": C.PRIORITY_FOREIGN, "lang": "en"},
}


# ═════════════════════════ 工具 ═════════════════════════
def now_tw():
    return datetime.now(TW)


def roc_date(d):
    return f"{d.year - 1911}年{d.month}月{d.day}日"


def norm_title(t):
    t = re.sub(r"\s+-\s+[^-]{1,40}$", "", t)  # 去掉「 - 媒體名」
    return re.sub(r"[\W_]+", "", t.lower())


def clean_html(s):
    if not s:
        return ""
    return re.sub(r"\s+", " ", BeautifulSoup(html.unescape(s), "html.parser").get_text(" ")).strip()


# ═════════════════════════ 1. 抓 RSS ═════════════════════════
def google_rss(q, lang):
    if lang == "zh":
        return (f"https://news.google.com/rss/search?q={quote_plus(q + ' when:2d')}"
                "&hl=zh-TW&gl=TW&ceid=TW:zh-Hant")
    return (f"https://news.google.com/rss/search?q={quote_plus(q + ' when:2d')}"
            "&hl=en-US&gl=US&ceid=US:en")


def bing_rss(q, lang):
    mkt = "zh-TW" if lang == "zh" else "en-US"
    return f"https://www.bing.com/news/search?q={quote_plus(q)}&format=rss&mkt={mkt}&setlang={mkt}"


def unwrap_bing(url):
    """Bing 的連結是 apiclick 轉址，真正網址在 url= 參數裡。"""
    if "bing.com" in url:
        u = parse_qs(urlparse(url).query).get("url")
        if u:
            return u[0]
    return url


def parse_time(entry):
    for k in ("published", "updated", "pubDate"):
        v = entry.get(k)
        if v:
            try:
                dt = parsedate_to_datetime(v)
                return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                pass
    return None


def fetch_feed(url, engine):
    try:
        r = requests.get(url, headers=UA, timeout=30)
        r.raise_for_status()
    except requests.RequestException as e:
        print(f"[RSS 失敗] {engine} {url[:90]}… {e}")
        return []
    feed = feedparser.parse(r.content)
    out = []
    for e in feed.entries:
        title = clean_html(e.get("title", ""))
        link = e.get("link", "")
        if not title or not link:
            continue
        source = ""
        if e.get("source") and isinstance(e.source, dict):
            source = e.source.get("title", "")
        if engine == "bing":
            link = unwrap_bing(link)
            source = source or e.get("news_source", "") or urlparse(link).netloc
        if engine == "google" and not source:
            m = re.search(r"\s-\s([^-]{1,40})$", title)
            source = m.group(1) if m else ""
        out.append({
            "title": re.sub(r"\s+-\s+[^-]{1,40}$", "", title) if engine == "google" else title,
            "link": link,
            "source": source,
            "desc": clean_html(e.get("summary", ""))[:300],
            "time": parse_time(e),
            "engine": engine,
        })
    return out


def collect(region_key, history):
    cfg = REGION[region_key]
    seen_titles = {norm_title(i["title"]) for i in history["items"]}
    seen_links = {i["link"] for i in history["items"]}
    cutoff = datetime.now(timezone.utc) - timedelta(hours=C.MAX_AGE_HOURS)

    pool, keys = [], set()
    for q in cfg["queries"]:
        for engine, url in (("google", google_rss(q, cfg["lang"])), ("bing", bing_rss(q, cfg["lang"]))):
            for it in fetch_feed(url, engine):
                k = norm_title(it["title"])
                low = it["title"].lower()
                if not k or k in keys or k in seen_titles or it["link"] in seen_links:
                    continue
                if any(w.lower() in low for w in C.EXCLUDE_KEYWORDS):
                    continue
                if it["time"] and it["time"] < cutoff:
                    continue
                # 國內區只收含中文的標題；國外區排除中文標題
                has_cjk = bool(re.search(r"[一-鿿]", it["title"]))
                if (region_key == "domestic") != has_cjk:
                    continue
                keys.add(k)
                pool.append(it)

    pool.sort(key=lambda x: x["time"] or datetime(1970, 1, 1, tzinfo=timezone.utc), reverse=True)
    # 標題像「開放報名／抽籤」或含重點賽事名稱的排到最前面，避免被候選數上限截掉
    kw_name = "FOREIGN_REG_KEYWORDS" if region_key == "foreign" else "DOMESTIC_REG_KEYWORDS"
    reg_kw = [w.lower() for w in getattr(C, kw_name, [])]
    key_kw = [re.sub(r"[\W_]+", "", k.replace("台", "臺").lower()) for k in getattr(C, "KEY_RACES", [])]
    for it in pool:
        low = it["title"].lower()
        flat = re.sub(r"[\W_]+", "", low.replace("台", "臺"))
        it["is_reg"] = bool(reg_kw) and any(w in low for w in reg_kw)
        it["is_key"] = bool(key_kw) and any(k and k in flat for k in key_kw)
    pool.sort(key=lambda x: (not (x["is_reg"] and x["is_key"]), not x["is_reg"], not x["is_key"]))
    pool = pool[:C.MAX_CANDIDATES_PER_REGION]
    n_reg = sum(1 for x in pool if x["is_reg"])
    print(f"[{cfg['name']}] 候選 {len(pool)} 則" + (f"（其中報名／抽籤類 {n_reg} 則）" if reg_kw else ""))
    return pool


# ═════════════════════════ 2. 抓內文 ═════════════════════════
def fetch_article_text(url):
    if not C.FETCH_ARTICLE_TEXT or "news.google.com" in url:
        return ""  # Google News 連結是加密轉址，抓不到原文
    try:
        r = requests.get(url, headers=UA, timeout=20)
        if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
            return ""
        r.encoding = r.apparent_encoding or r.encoding
        soup = BeautifulSoup(r.text, "html.parser")
        for t in soup(["script", "style", "nav", "header", "footer", "aside", "form"]):
            t.decompose()
        paras = [p.get_text(" ", strip=True) for p in soup.find_all("p")]
        text = " ".join(p for p in paras if len(p) > 25)
        return text[:C.ARTICLE_TEXT_MAX_CHARS]
    except requests.RequestException:
        return ""


# ═════════════════════════ 3. LLM 挑選 ═════════════════════════
SYSTEM = ("你是臺灣的路跑與馬拉松新聞編輯，讀者是規律練跑、會參加國內外賽事的跑者。"
          "一律使用臺灣繁體中文與臺灣用語。只根據提供的資料撰寫，不得捏造成績、日期或數字。")


def llm_pick(region_key, cands):
    cfg = REGION[region_key]
    if len(cands) <= cfg["n"]:
        return [{"id": i, "reason": ""} for i in range(len(cands))]
    lines = []
    for i, c in enumerate(cands):
        t = c["time"].astimezone(TW).strftime("%m/%d %H:%M") if c["time"] else "時間不明"
        tag = ("★報名/抽籤 " if c.get("is_reg") else "") + ("⭐重點賽事 " if c.get("is_key") else "")
        lines.append(f"[{i}] {tag}{c['title']}｜{c['source']}｜{t}｜{c['desc'][:120]}")
    prompt = f"""以下是{cfg['name']}路跑相關新聞候選（編號｜標題｜來源｜時間｜摘要片段；★ 表示標題含報名／抽籤字詞、⭐ 表示使用者追蹤的重點賽事，僅供參考，仍須確認內容）：

{chr(10).join(lines)}

請依下列優先順序挑出 {cfg['n']} 則最值得跑者知道的新聞：
{cfg['priority']}
規則：
- 必須與跑步（路跑、馬拉松、越野跑、超馬、田徑長跑）直接相關；排除只是名稱含「跑」的無關新聞。
- {cfg['n']} 則必須是不同事件；同一事件多家媒體報導只選一則（優先選來源較權威、資訊較完整者）。
- 排除業配、商品促銷、抽獎。
- 若符合的不足 {cfg['n']} 則，就選最接近的。

輸出 JSON：{{"picks":[{{"id":編號,"reason":"挑選理由（對應第幾優先、為何重要，30字內）"}}]}}"""
    data = as_obj(ask_json(SYSTEM, prompt), "picks")
    picks, used = [], set()
    for p in data.get("picks", []):
        if not isinstance(p, dict):
            p = {"id": p}
        try:
            i = int(p.get("id"))
        except (TypeError, ValueError):
            continue
        if 0 <= i < len(cands) and i not in used:
            used.add(i)
            picks.append({"id": i, "reason": str(p.get("reason", "")).strip()})
    # LLM 選不夠時，用最新的補滿
    for i in range(len(cands)):
        if len(picks) >= cfg["n"]:
            break
        if i not in used:
            used.add(i)
            picks.append({"id": i, "reason": "最新報導（自動補位）"})
    return picks[:cfg["n"]]


def llm_write(region_key, items):
    cfg = REGION[region_key]
    blocks = []
    for k, it in enumerate(items):
        body = it.get("text") or it["desc"] or "（無內文，僅有標題）"
        blocks.append(f"### [{k}]\n標題：{it['title']}\n來源：{it['source']}\n"
                      f"初步挑選理由：{it.get('reason', '')}\n內容：{body}")
    translate = "國外新聞標題請譯為通順的繁體中文（title_zh）。" if region_key == "foreign" \
        else "title_zh 直接沿用原標題（可刪去媒體名稱或贅字）。"
    prompt = f"""請為以下 {len(items)} 則{cfg['name']}路跑新聞撰寫推播內容。

{chr(10).join(blocks)}

要求：
- {translate}
- reason：挑選理由，說明為何值得跑者關注，35 字以內。
- summary：新聞摘要，80 字以內，包含人、事、時、地與關鍵數字（成績、日期、名額等）；
  內容只能取自上方資料，若只有標題就只根據標題簡述，不得補寫資料中沒有的細節。
- 成績用「2:05:30」格式；距離用公里。
- 若是賽事開放報名或抽籤的新聞，summary 要寫出賽事日期、報名或抽籤的起訖日期與報名方式（資料中有才寫）。

輸出 JSON：{{"items":[{{"idx":編號,"title_zh":"…","reason":"…","summary":"…"}}]}}"""
    data = as_obj(ask_json(SYSTEM, prompt), "items")
    out = {}
    for n, d in enumerate(data.get("items", [])):
        if not isinstance(d, dict):
            continue
        try:
            out[int(d.get("idx", n))] = d
        except (TypeError, ValueError):
            continue
    for k, it in enumerate(items):
        d = out.get(k, {})
        it["title_zh"] = (d.get("title_zh") or it["title"]).strip()
        it["reason"] = (d.get("reason") or it.get("reason") or "").strip()
        it["summary"] = (d.get("summary") or it["desc"] or "（摘要產生失敗，請點連結閱讀）").strip()
    return items


def select_region(region_key, cands):
    cfg = REGION[region_key]
    if not cands:
        return []
    try:
        picks = llm_pick(region_key, cands)
    except Exception as e:  # noqa: BLE001 —— AI 任何狀況都不該讓整個推播失敗
        print(f"[{cfg['name']}] LLM 挑選失敗，改用最新排序：{e}")
        picks = [{"id": i, "reason": "依發布時間排序（AI 挑選失敗）"} for i in range(min(cfg["n"], len(cands)))]
    items = []
    for p in picks:
        it = dict(cands[p["id"]])
        it["reason"] = p["reason"]
        it["text"] = fetch_article_text(it["link"])
        items.append(it)
    try:
        items = llm_write(region_key, items)
    except Exception as e:  # noqa: BLE001
        print(f"[{cfg['name']}] LLM 摘要失敗，改用 RSS 摘要：{e}")
        for it in items:
            it["title_zh"] = it["title"]
            it["summary"] = it["desc"] or "（無摘要，請點連結閱讀）"
            it["reason"] = it["reason"] or "AI 摘要失敗"
    return items


# ═════════════════════════ 4. Flex Message ═════════════════════════
def _t(text, **kw):
    d = {"type": "text", "text": (text or " ")[:1900], "wrap": True, "size": "sm"}
    d.update(kw)
    return d


def news_box(no, it, color):
    t = it["time"].astimezone(TW).strftime("%m/%d %H:%M") if it.get("time") else ""
    meta = "｜".join(x for x in (it.get("source", ""), t) if x)
    contents = [
        {"type": "box", "layout": "horizontal", "spacing": "sm", "contents": [
            _t(f"{no}", size="sm", weight="bold", color="#FFFFFF", flex=0, align="center",
               gravity="center"),
        ], "backgroundColor": color, "cornerRadius": "md", "paddingAll": "4px", "width": "26px"},
    ]
    title_row = {"type": "box", "layout": "horizontal", "spacing": "md",
                 "contents": contents + [_t(it["title_zh"], weight="bold", size="md", flex=1)]}
    body = [
        title_row,
        _t(meta, size="xxs", color="#888888"),
        {"type": "box", "layout": "vertical", "spacing": "xs", "margin": "md", "contents": [
            _t("🎯 為何被挑選", size="xs", weight="bold", color=color),
            _t(it.get("reason", ""), size="sm", color="#333333"),
            _t("📝 新聞摘要", size="xs", weight="bold", color=color, margin="sm"),
            _t(it.get("summary", ""), size="sm", color="#333333"),
        ]},
    ]
    link = it.get("link", "")
    if link.startswith("http") and len(link) <= 1000:
        body.append({"type": "button", "style": "link", "height": "sm", "margin": "sm",
                     "action": {"type": "uri", "label": "🔗 新聞連結", "uri": link}})
    return {"type": "box", "layout": "vertical", "paddingAll": "12px", "cornerRadius": "lg",
            "backgroundColor": "#F7F9FA", "borderColor": "#E0E0E0", "borderWidth": "1px",
            "contents": body}


def section(title, items, color, start_no):
    if not items:
        return [_t(f"{title}：今日無符合條件的新聞", size="sm", color="#999999", margin="lg")]
    out = [_t(title, size="lg", weight="bold", color=color, margin="lg")]
    for k, it in enumerate(items):
        box = news_box(start_no + k, it, color)
        box["margin"] = "md"
        out.append(box)
    return out


def build_flex(foreign, domestic):
    today = now_tw()
    body = (section("🌏 國外", foreign, C.COLOR_FOREIGN, 1)
            + section("🇹🇼 國內", domestic, C.COLOR_DOMESTIC, len(foreign) + 1))
    bubble = {
        "type": "bubble", "size": "giga",
        "header": {"type": "box", "layout": "vertical", "backgroundColor": C.COLOR_HEADER,
                   "paddingAll": "16px", "contents": [
                       _t(C.BOT_TITLE, size="xl", weight="bold", color="#FFFFFF"),
                       _t(f"{roc_date(today)}（國外 {len(foreign)} 則＋國內 {len(domestic)} 則）",
                          size="xs", color="#E0F2F1"),
                   ]},
        "body": {"type": "box", "layout": "vertical", "paddingAll": "12px", "contents": body},
        "footer": {"type": "box", "layout": "vertical", "contents": [
            _t("摘要由 AI 依新聞內容整理，成績與日期請以原文為準", size="xxs",
               color="#999999", align="center")]},
    }
    alt = f"{C.BOT_TITLE} {roc_date(today)}：" + "／".join(i["title_zh"] for i in (foreign + domestic)[:3])
    return {"type": "flex", "altText": alt[:390], "contents": bubble}


