# -*- coding: utf-8 -*-
"""
跑者廣場「全國賽會」解析：http://www.taipeimarathon.org.tw/contest.aspx

頁面是一張表（id=GridView1），每列一場賽事：
  名稱（多半有報名或官網連結）｜日期「MM/DD 星期 HH:MM」｜地點｜里程按鈕（title 有費用、限額）
  ｜承辦單位｜報名日期「12月05日 ~ 1月15日」「~ 1月31日」「已截止」或空白
頁面沒寫年份，依今天日期推算：比賽月日早於今天一週以上的視為明年。
輸出格式與 source_biji.parse_list() 相同，可直接合併。
"""
import re
from datetime import datetime, timedelta, timezone

import requests
from bs4 import BeautifulSoup

TW = timezone(timedelta(hours=8))
URL = "http://www.taipeimarathon.org.tw/contest.aspx"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
      "Accept-Language": "zh-TW,zh;q=0.9"}

CITIES = ["臺北市", "台北市", "新北市", "桃園市", "臺中市", "台中市", "臺南市", "台南市", "高雄市",
          "基隆市", "新竹市", "嘉義市", "新竹縣", "苗栗縣", "彰化縣", "南投縣", "雲林縣", "嘉義縣",
          "屏東縣", "宜蘭縣", "花蓮縣", "臺東縣", "台東縣", "澎湖縣", "金門縣", "連江縣"]
CITY_RE = re.compile("|".join(CITIES))
DATE_RE = re.compile(r"(\d{1,2})/(\d{1,2})(?:\s+\S)?(?:\s+(\d{1,2}):(\d{2}))?")
REG_RE = re.compile(r"(?:(\d{1,2})月(\d{1,2})日)?\s*~\s*(?:(\d{1,2})月(\d{1,2})日)?")
DIST_RE = re.compile(r"(\d+(?:\.\d+)?)\s*K", re.I)


def _race_date(text, now):
    m = DATE_RE.search(text)
    if not m:
        return None
    mo, d = int(m.group(1)), int(m.group(2))
    hh, mm = (int(m.group(3)), int(m.group(4))) if m.group(3) else (0, 0)
    for year in (now.year, now.year + 1):
        try:
            dt = datetime(year, mo, d, hh, mm, tzinfo=TW)
        except ValueError:
            continue
        if dt >= now - timedelta(days=7):   # 列表從今天附近開始往後排
            return dt
    return None


def _reg_dates(text, race_date):
    """「12月05日 ~ 1月15日」→ (開始, 截止)；年份以「不晚於比賽日」推算。"""
    if not text or "截止" in text or "~" not in text or race_date is None:
        return None, None, ("截止" in (text or ""))
    m = REG_RE.search(text)
    if not m:
        return None, None, False

    def pick(mo, d, end=False):
        if not mo:
            return None
        mo, d = int(mo), int(d)
        for year in (race_date.year, race_date.year - 1, race_date.year + 1):
            try:
                t = datetime(year, mo, d, 23 if end else 0, 59 if end else 0, tzinfo=TW)
            except ValueError:
                continue
            if t <= race_date + timedelta(days=1) and t >= race_date - timedelta(days=400):
                return t
        return None

    start, end = pick(m.group(1), m.group(2)), pick(m.group(3), m.group(4), end=True)
    if start and end and end < start:
        end = end.replace(year=end.year + 1)
    return start, end, False


def _key(name, race_date):
    n = re.sub(r"20\d{2}|第.{1,4}屆|[\W_]+", "", name)
    return f"rp:{race_date:%Y%m%d}:{n[:30]}" if race_date else f"rp:{n[:30]}"


def parse_list(html, now=None):
    now = now or datetime.now(TW)
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", id="GridView1")
    if not table:
        return []
    events, seen = [], set()
    for tr in table.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 8:
            continue
        a = tds[1].find("a", href=True)
        name = re.sub(r"\s+", " ", tds[1].get_text(" ", strip=True))
        if not name:
            continue
        race_date = _race_date(tds[3].get_text(" ", strip=True), now)
        location = tds[4].get_text(" ", strip=True)
        cm = CITY_RE.search(location)
        dists, fees = [], []
        for b in tds[5].find_all("button"):
            dm = DIST_RE.search(b.get_text(strip=True))
            if dm and f"{dm.group(1)}K" not in dists:
                dists.append(f"{dm.group(1)}K")
            fm = re.search(r"費用[:：]\s*(\d+)", b.get("title", ""))
            if fm:
                fees.append(int(fm.group(1)))
        reg_text = tds[7].get_text(" ", strip=True)
        reg_start, reg_end, closed = _reg_dates(reg_text, race_date)
        key = _key(name, race_date)
        if key in seen:
            continue
        seen.add(key)
        events.append({
            "cid": key, "name": name, "url": a["href"] if a else URL,
            "city": cm.group(0).replace("台", "臺") if cm else "", "location": location,
            "race_date": race_date, "reg_start": reg_start, "reg_end": reg_end,
            "reg_closed": closed, "distances": dists,
            "fee": f"{min(fees)}～{max(fees)} 元" if fees and min(fees) != max(fees)
                   else (f"{fees[0]} 元" if fees else ""),
            "organizer": tds[6].get_text(" ", strip=True),
            "is_new": bool(tds[0].find("img", src=re.compile("new", re.I))),
            "postponed": "延期" in name or "改期" in name,
            "source": "跑者廣場",
        })
    return events


def fetch_events():
    r = requests.get(URL, headers=UA, timeout=40)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "utf-8"
    events = parse_list(r.text)
    print(f"[跑者廣場] 解析到 {len(events)} 場賽事")
    if not events:
        print("[跑者廣場] ⚠️ 解析結果為 0，網站版面可能改了")
    return events
