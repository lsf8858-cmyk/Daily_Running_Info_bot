# -*- coding: utf-8 -*-
"""
LINE Flex 版面（日系手繪風）：奶油色底、粉嫩配色、圓角卡片、三角旗裝飾。

輪播順序（左右滑動）：
  第 1 頁：封面插圖＋🇹🇼 國內新開放報名（沒有就顯示「今天沒有新開放報名的賽事」）
           場數多時往右多開幾頁（第 1 頁 3 場、之後每頁 5 場，可在 config.py 調整）
  （國外報名頁，只在 config.INCLUDE_FOREIGN_RACES = True 時出現）
  第 2 頁：🌏 國外路跑新聞（3 則）
  第 3 頁：🇹🇼 國內路跑新聞（3 則）

顏色與封面圖網址在 config.py 的「Flex 日系風格」段落調整。
"""
from datetime import datetime, timedelta, timezone

import config as C

TW = timezone(timedelta(hours=8))
WEEK = "一二三四五六日"

# ── 配色（可在 config.py 覆寫）──────────────────
CREAM = getattr(C, "STYLE_BG", "#FFF8EC")          # 底色：奶油
INK = getattr(C, "STYLE_TEXT", "#5B4636")          # 主文字：可可棕
SOFT = getattr(C, "STYLE_SUBTEXT", "#9C8A7A")      # 次要文字
LEAF = getattr(C, "STYLE_HEADER", "#8CC5A0")       # 頁首：嫩葉綠
SAKURA = getattr(C, "STYLE_DOMESTIC", "#F29CA3")   # 國內：櫻花粉
SKY = getattr(C, "STYLE_FOREIGN", "#7EB8DA")       # 國外：天空藍
SUN = getattr(C, "STYLE_ACCENT", "#F5B971")        # 強調：暖陽橘
FLAGS = getattr(C, "STYLE_FLAGS", ["#F7B2B7", "#F9D98C", "#A9D8E8", "#B8E0C2", "#F6C49B"])
HERO_URL = getattr(C, "HERO_IMAGE_URL", "")


def _roc(d):
    return f"{d.year - 1911}年{d.month}月{d.day}日（{WEEK[d.weekday()]}）"


def _t(text, **kw):
    d = {"type": "text", "text": (str(text) if text else " ")[:1900], "wrap": True,
         "size": "sm", "color": INK}
    d.update(kw)
    return d


def _flags(n=11):
    """一排小三角旗（用圓角小方塊模擬），呼應插圖裡的彩旗。"""
    return {"type": "box", "layout": "horizontal", "spacing": "xs", "margin": "sm",
            "contents": [{"type": "box", "layout": "vertical", "contents": [],
                          "backgroundColor": FLAGS[i % len(FLAGS)], "height": "8px",
                          "flex": 1, "cornerRadius": "2px"} for i in range(n)]}


def _header(title, sub, color=LEAF):
    return {"type": "box", "layout": "vertical", "backgroundColor": color,
            "paddingTop": "14px", "paddingBottom": "10px", "paddingStart": "16px", "paddingEnd": "16px",
            "contents": [_t(title, size="lg", weight="bold", color="#FFFFFF"),
                         _t(sub, size="xxs", color="#FFFFFFE6"),
                         _flags()]}


def _hero(url=None):
    url = url or HERO_URL
    if not url.startswith("https://"):
        return None
    return {"type": "image", "url": url, "size": "full",
            "aspectRatio": "20:13", "aspectMode": "cover"}


def _chip(text, color):
    return {"type": "box", "layout": "baseline", "flex": 0, "backgroundColor": color,
            "cornerRadius": "10px", "paddingStart": "8px", "paddingEnd": "8px",
            "paddingTop": "2px", "paddingBottom": "2px",
            "contents": [_t(text, size="xxs", color="#FFFFFF", weight="bold", flex=0)]}


def _empty(text):
    return {"type": "box", "layout": "vertical", "paddingAll": "14px", "cornerRadius": "14px",
            "backgroundColor": "#FFFFFF", "borderColor": "#EFE3D3", "borderWidth": "1px",
            "contents": [_t(text, size="sm", color=SOFT, align="center")]}


def _bubble(header, body, footer=None, hero=None, size="mega"):
    b = {"type": "bubble", "size": size, "header": header,
         "body": {"type": "box", "layout": "vertical", "spacing": "md", "paddingAll": "12px",
                  "backgroundColor": CREAM, "contents": body},
         "styles": {"header": {"backgroundColor": LEAF}, "body": {"backgroundColor": CREAM},
                    "footer": {"backgroundColor": CREAM}}}
    if hero:
        b["hero"] = hero
    if footer:
        b["footer"] = {"type": "box", "layout": "vertical", "paddingAll": "10px",
                       "backgroundColor": CREAM, "contents": footer}
    return b


def _fmt_date(d):
    return f"{d.month}/{d.day}（{WEEK[d.weekday()]}）" if d else "日期未定"


def _fmt_reg(e):
    def f(x):  # 只有日期（跑者廣場）時不顯示 00:00／23:59
        return f"{x:%m/%d}" if (x.hour, x.minute) in ((0, 0), (23, 59)) else f"{x:%m/%d %H:%M}"
    s, t = e.get("reg_start"), e.get("reg_end")
    a = f(s) if s else "即日起"
    b = f(t) if t else "額滿為止"
    return f"{a} ～ {b}"


# ═════════════════════ 第 1 頁：封面＋國內報名 ═════════════════════
def _domestic_card(e):
    open_now = "開放報名" in e["tag"] and "明天" not in e["tag"] and "今天" not in e["tag"]
    dist = " / ".join(e["distances"]) if e.get("distances") else "距離見報名頁"
    rows = [
        {"type": "box", "layout": "horizontal", "spacing": "sm", "contents": [
            _chip(e["tag"], SAKURA if open_now else SUN),
            {"type": "filler"}]},
        _t(("⭐ " if e.get("is_key") else "") + e["name"], weight="bold", size="sm", maxLines=2),
        _t(f"📅 {_fmt_date(e.get('race_date'))}　📍 {e.get('city') or '—'}", size="xs", color=INK),
        _t(f"🏃 {dist}", size="xs", color=INK, maxLines=1),
        _t(f"📝 報名 {_fmt_reg(e)}" + (f"　💰 {e['fee']}" if e.get("fee") else ""),
           size="xxs", color=SOFT, wrap=True),
    ]
    if e.get("postponed"):
        rows.append(_t("⚠️ 有延期／改期紀錄，請以報名頁為準", size="xxs", color="#D9534F"))
    return {"type": "box", "layout": "vertical", "spacing": "xs", "paddingAll": "10px",
            "cornerRadius": "14px", "backgroundColor": "#FFFFFF",
            "borderColor": "#F6D5D8", "borderWidth": "1px",
            "action": {"type": "uri", "label": "報名頁", "uri": e["url"][:1000]},
            "contents": rows}


def bubbles_domestic(dom, dom_total, dom_ok, list_url, hero_url=None,
                     first_n=3, per_page=5, max_pages=8):
    """
    國內新開放報名：第 1 頁（有封面插圖）放 first_n 場，之後每頁 per_page 場往右滑。
    回傳 (bubbles, 實際顯示的賽事清單)。
    """
    today = datetime.now(TW)
    sub = f"{_roc(today)}｜國內新開放報名 {dom_total} 場"
    btn = [{"type": "button", "style": "primary", "height": "sm", "color": SAKURA,
            "action": {"type": "uri", "label": "運動筆記全部賽事", "uri": list_url}}]
    if not dom_ok:
        body = [_empty("今天讀不到賽事行事曆（網站可能暫時連不上）")]
        return [_bubble(_header("🌸 今日路跑小報", sub), body, btn, hero=_hero(hero_url))], []
    if not dom:
        body = [_t("🇹🇼 國內新開放報名", weight="bold", color=SAKURA),
                _empty("今天沒有新開放報名的賽事喔～\n滑過去看看路跑新聞吧 ➜")]
        return [_bubble(_header("🌸 今日路跑小報", sub), body, btn, hero=_hero(hero_url))], []

    pages = [dom[:first_n]]
    rest = dom[first_n:]
    while rest and len(pages) < max_pages:
        pages.append(rest[:per_page])
        rest = rest[per_page:]
    shown = [e for pg in pages for e in pg]
    n = len(pages)

    out = []
    for i, pg in enumerate(pages):
        body = ([_t(f"🇹🇼 國內新開放報名" + (f"　1/{n}" if n > 1 else ""), weight="bold", color=SAKURA)]
                if i == 0 else [])                       # 第 2 頁起標題已在頁首
        body += [_domestic_card(e) for e in pg]
        last = i == n - 1
        if not last:
            body.append(_t(f"還有 {len(shown) - sum(len(p) for p in pages[:i + 1])} 場，往右滑 ➜",
                           size="xxs", color=SAKURA, align="end", weight="bold"))
        elif dom_total > len(shown):
            body.append(_t(f"…另有 {dom_total - len(shown)} 場，請到運動筆記或跑者廣場查看",
                           size="xxs", color=SOFT, align="center"))
        if i == 0:
            out.append(_bubble(_header("🌸 今日路跑小報", sub), body, btn if last else None,
                               hero=_hero(hero_url)))
        else:
            out.append(_bubble(_header(f"🇹🇼 國內新開放報名 {i + 1}/{n}", sub, SAKURA), body,
                               btn if last else None))
    return out, shown


# ═════════════════════ 國外報名頁（預設關閉）═════════════════════
def bubble_foreign_races(races, ok):
    today = datetime.now(TW)
    head = _header("🌏 國外新開放報名", f"{_roc(today)}｜AI 挑選｜資料來源：Ahotu", SKY)
    if not ok:
        body = [_empty("今天讀不到 Ahotu 賽事行事曆")]
    elif not races:
        body = [_empty("今天沒有新的國外報名資訊")]
    else:
        body = []
        for i, r in enumerate(races, 1):
            meta = "　".join(x for x in (f"📅 {r['date']}" if r.get("date") else "",
                                        f"📍 {r['location']}" if r.get("location") else "") if x)
            rows = [_t(f"{i}. {r['name_zh']}", weight="bold", size="sm", maxLines=2)]
            if meta:
                rows.append(_t(meta, size="xs"))
            rows.append(_t(f"💡 {r.get('reason', '')}", size="xs", color=SKY))
            body.append({"type": "box", "layout": "vertical", "spacing": "xs", "paddingAll": "10px",
                         "cornerRadius": "14px", "backgroundColor": "#FFFFFF",
                         "borderColor": "#D3E8F3", "borderWidth": "1px",
                         "action": {"type": "uri", "label": "賽事頁", "uri": r["url"][:1000]},
                         "contents": rows})
    return _bubble(head, body)


# ═════════════════════ 新聞頁：國外、國內各一頁 ═════════════════════
def _news_card(it, no, color, border):
    t = it["time"].astimezone(TW).strftime("%m/%d") if it.get("time") else ""
    meta = "｜".join(x for x in (it.get("source", ""), t) if x)
    rows = [
        {"type": "box", "layout": "horizontal", "spacing": "sm", "contents": [
            {"type": "box", "layout": "vertical", "flex": 0, "width": "22px", "height": "22px",
             "cornerRadius": "11px", "backgroundColor": color, "justifyContent": "center",
             "contents": [_t(str(no), size="xs", weight="bold", color="#FFFFFF", align="center")]},
            _t(it.get("title_zh") or it.get("title"), weight="bold", size="sm", maxLines=2, flex=1)]},
        _t(f"💡 {it.get('reason', '')}", size="xxs", color=color, maxLines=1),
        _t(it.get("summary", ""), size="xs", color=INK, maxLines=3),
    ]
    link = it.get("link", "")
    foot = [_t(meta, size="xxs", color=SOFT, flex=1, maxLines=1, gravity="center")]
    if link.startswith("http") and len(link) <= 1000:
        foot.append(_t("看新聞 ›", size="xs", color=color, weight="bold", flex=0, align="end",
                       gravity="center"))
    rows.append({"type": "box", "layout": "horizontal", "contents": foot})
    box = {"type": "box", "layout": "vertical", "spacing": "xs", "paddingAll": "10px",
           "cornerRadius": "14px", "backgroundColor": "#FFFFFF",
           "borderColor": border, "borderWidth": "1px", "contents": rows}
    if link.startswith("http") and len(link) <= 1000:
        box["action"] = {"type": "uri", "label": "看新聞", "uri": link}  # 整張卡片都可點
    return box


def _news_bubble(title, items, color, border, empty_text, show_note):
    today = datetime.now(TW)
    head = _header(title, f"{_roc(today)}｜共 {len(items)} 則", color)
    body = ([_news_card(it, i + 1, color, border) for i, it in enumerate(items)]
            or [_empty(empty_text)])
    footer = None
    if show_note:
        footer = [_t("摘要由 AI 依新聞內容整理，成績與日期請以原文為準 🙏", size="xxs",
                     color=SOFT, align="center")]
    return _bubble(head, body, footer)


def bubbles_news(foreign, domestic):
    """國外新聞一頁、國內新聞一頁；每則精簡成標題 2 行＋摘要 3 行，點卡片開新聞。"""
    if not foreign and not domestic:
        return []
    return [
        _news_bubble("🌏 國外路跑新聞", foreign, SKY, "#D3E8F3", "今天沒有國外路跑新聞～", False),
        _news_bubble("🇹🇼 國內路跑新聞", domestic, SAKURA, "#F6D5D8", "今天沒有國內路跑新聞～", True),
    ]
