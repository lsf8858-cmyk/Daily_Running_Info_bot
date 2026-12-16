# -*- coding: utf-8 -*-
"""
運動筆記賽事行事曆解析：找出「新開放報名」的國內賽事。

資料來源：https://running.biji.co/index.php?q=competition
頁面每筆賽事都有：
  - 賽事名稱連結：...?q=competition&act=info&cid=13063&subtitle=...
  - 「加入行事曆」Google Calendar 連結：
      ...calendar/event?action=TEMPLATE&text=賽事名稱&dates=20261212/20261213
         &location=...&details=...報名日期:2026-05-27 12:00:00~2026-08-03 23:59:00...
程式從這兩個連結取出 cid、名稱、比賽日期、地點、報名起迄時間；
距離（42.195K、21K…）從同一筆賽事區塊的文字抓。
"""
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

import config as C

TW = timezone(timedelta(hours=8))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
      "Accept-Language": "zh-TW,zh;q=0.9"}

CITIES = ["臺北市", "台北市", "新北市", "桃園市", "臺中市", "台中市", "臺南市", "台南市", "高雄市",
          "基隆市", "新竹市", "嘉義市", "新竹縣", "苗栗縣", "彰化縣", "南投縣", "雲林縣", "嘉義縣",
          "屏東縣", "宜蘭縣", "花蓮縣", "臺東縣", "台東縣", "澎湖縣", "金門縣", "連江縣"]
CITY_RE = re.compile("|".join(CITIES))
REG_RE = re.compile(r"報名日期[:：]\s*(\d{4}-\d{2}-\d{2}(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?)"
                    r"\s*[~～至-]+\s*(\d{4}-\d{2}-\d{2}(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?)")
DIST_RE = re.compile(r"(\d+(?:\.\d+)?)\s*[Kk](?![a-zA-Z])")
WEEK = "一二三四五六日"


def _parse_dt(s):
    s = s.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=TW)
        except ValueError:
            pass
    return None


def _cid(href):
    q = parse_qs(urlparse(href).query)
    return (q.get("cid") or [""])[0]


def _container_of(cal_a):
    """從「加入行事曆」連結往上找，直到區塊內也有賽事名稱連結為止。"""
    node = cal_a
    for _ in range(10):
        node = node.parent
        if node is None:
            return None
        links = node.find_all("a", href=re.compile(r"act=info.*cid=\d+"))
        if links:
            name = (parse_qs(urlparse(cal_a["href"]).query).get("text") or [""])[0].strip()
            for lk in links:  # 優先選名稱相同的連結，避免抓到隔壁賽事
                if name and name in lk.get_text(" ", strip=True):
                    return node, lk
            return node, links[0]
    return None


def parse_list(html, base_url=C.BIJI_LIST_URL):
    soup = BeautifulSoup(html, "html.parser")
    events, seen = [], set()
    for cal in soup.find_all("a", href=re.compile(r"calendar/(?:render|event)")):
        found = _container_of(cal)
        if not found:
            continue
        box, link = found
        href = urljoin(base_url, link.get("href", ""))
        cid = _cid(href)
        if not cid or cid in seen:
            continue

        q = parse_qs(urlparse(cal["href"]).query)
        name = (q.get("text") or [link.get_text(" ", strip=True)])[0].strip()
        details = (q.get("details") or [""])[0]
        location = (q.get("location") or [""])[0]
        dates = (q.get("dates") or [""])[0]

        m = REG_RE.search(details) or REG_RE.search(box.get_text(" ", strip=True))
        reg_start = _parse_dt(m.group(1)) if m else None
        reg_end = _parse_dt(m.group(2)) if m else None

        race_date = None
        dm = re.match(r"(\d{8})", dates)
        if dm:
            race_date = datetime.strptime(dm.group(1), "%Y%m%d").replace(tzinfo=TW)

        text = box.get_text(" ", strip=True)
        cm = CITY_RE.search(location) or CITY_RE.search(text)
        city = cm.group(0).replace("台", "臺") if cm else ""

        dists = []
        for d in DIST_RE.findall(text.replace(name, "")):
            k = f"{d}K"
            if k not in dists and float(d) <= 300:
                dists.append(k)
        dists.sort(key=lambda x: -float(x[:-1]))

        seen.add(cid)
        events.append({
            "cid": cid, "name": name, "url": href, "city": city, "location": location,
            "race_date": race_date, "reg_start": reg_start, "reg_end": reg_end,
            "distances": dists,
            "postponed": "延期" in text or "改期" in text,
        })
    return events


def fetch_events():
    r = requests.get(C.BIJI_LIST_URL, headers=UA, timeout=40)
    r.raise_for_status()
    r.encoding = "utf-8"
    events = parse_list(r.text)
    print(f"[運動筆記] 解析到 {len(events)} 場賽事")
    if not events:
        print("[運動筆記] ⚠️ 解析結果為 0，網站版面可能改了")
    return events


def _norm(s):
    return re.sub(r"[\W_]+", "", s.replace("台", "臺").lower())


def is_key_race(name):
    n = _norm(name)
    return any(_norm(k) in n for k in getattr(C, "KEY_RACES", []))


def merge_sources(primary, others):
    """把其他來源的賽事併進運動筆記清單；同一天比賽且名稱相近的視為同一場，只留一筆。"""
    from difflib import SequenceMatcher

    def core(name):
        return _norm(re.sub(r"20\d{2}|第.{1,4}屆", "", name))

    merged, added = list(primary), 0
    for e in others:
        dup = None
        for p in primary:
            if not (p.get("race_date") and e.get("race_date")
                    and p["race_date"].date() == e["race_date"].date()):
                continue
            a, b = core(p["name"]), core(e["name"])
            if a and b and (a in b or b in a or SequenceMatcher(None, a, b).ratio() >= 0.6):
                dup = p
                break
        if dup:
            for k in ("fee", "reg_start", "reg_end", "distances", "url"):
                if not dup.get(k) and e.get(k):
                    dup[k] = e[k]                      # 運動筆記缺的欄位用跑者廣場補
        else:
            merged.append(e)
            added += 1
    print(f"[國內報名] 合併後共 {len(merged)} 場（跑者廣場補進 {added} 場運動筆記沒有的）")
    return merged


def _excluded(name):
    low = name.lower()
    return any(k.lower() in low for k in C.EXCLUDE_RACE_KEYWORDS)


def pick_new_registrations(events, history, now=None):
    """
    回傳 (要推播的賽事清單, 總數)。
    條件（任一）：
      A. 報名開始時間落在 [now - LOOKBACK, now + LOOKAHEAD]
      B. 平台新上架（cid 第一次看到）且目前正在報名中（第一次執行不算）
    且：國內縣市、非越野、報名尚未截止、沒推過。
    """
    now = now or datetime.now(TW)
    seen = history.setdefault("biji_seen", {})
    pushed = set(history.setdefault("biji_pushed", []))
    # 「第一次執行」依來源分開判斷（跑者廣場的 cid 以 rp: 開頭），避免新加來源時把既有賽事全當成新上架
    first_run_src = {
        "rp": not any(k.startswith("rp:") for k in seen),
        "biji": not any(not k.startswith("rp:") for k in seen),
    }
    first_run = all(first_run_src.values())
    lo = now - timedelta(hours=C.BIJI_LOOKBACK_HOURS)
    hi = now + timedelta(hours=C.BIJI_LOOKAHEAD_HOURS)

    out = []
    for e in events:
        is_new_listing = e["cid"] not in seen
        if not e["city"] or _excluded(e["name"]):
            continue
        if e["cid"] in pushed or not e["reg_start"]:
            continue
        if e["reg_end"] and e["reg_end"] < now:
            continue
        if lo <= e["reg_start"] <= hi:
            e["tag"] = "已開放報名" if e["reg_start"] <= now else _upcoming_label(e["reg_start"], now)
            out.append(e)
        elif (C.BIJI_INCLUDE_NEWLY_LISTED and is_new_listing
              and not first_run_src["rp" if e["cid"].startswith("rp:") else "biji"]
              and e["reg_start"] <= now):
            e["tag"] = "新上架・報名中"
            out.append(e)

    today = now.strftime("%Y-%m-%d")
    for e in events:
        seen.setdefault(e["cid"], today)

    # 重點賽事（config.KEY_RACES）排最前面，其餘依報名開始時間
    for e in out:
        e["is_key"] = is_key_race(e["name"])
    out.sort(key=lambda e: (not e["is_key"], e["reg_start"]))
    total = len(out)
    for src, first in first_run_src.items():
        if first:
            name = "跑者廣場" if src == "rp" else "運動筆記"
            print(f"[{name}] 第一次執行：先記錄既有賽事，之後才推新上架的")
    return out[:C.MAX_DOMESTIC_EVENTS], total


def _upcoming_label(t, now):
    day = "今天" if t.date() == now.date() else ("明天" if t.date() == (now + timedelta(days=1)).date()
                                              else f"{t.month}/{t.day}")
    return f"{day} {t:%H:%M} 開放報名"


def mark_pushed(history, events):
    history.setdefault("biji_pushed", []).extend(e["cid"] for e in events)
    history["biji_pushed"] = history["biji_pushed"][-2000:]
    # biji_seen 只留 400 天內，避免檔案無限長大
    cutoff = (datetime.now(TW) - timedelta(days=400)).strftime("%Y-%m-%d")
    history["biji_seen"] = {k: v for k, v in history.get("biji_seen", {}).items() if v >= cutoff}


def fmt_date(d):
    return f"{d.year - 1911}/{d.month:02d}/{d.day:02d}（{WEEK[d.weekday()]}）" if d else "日期未定"


def fmt_reg(e):
    s, t = e["reg_start"], e["reg_end"]
    a = f"{s:%m/%d %H:%M}" if s else "?"
    b = f"{t:%m/%d %H:%M}" if t else "額滿為止"
    return f"{a} ～ {b}"
