# -*- coding: utf-8 -*-
"""
Ahotu 全球賽事行事曆：找出國外「新開放報名」的賽事候選，再交給 AI 挑選。

判斷方式（兩種都用）：
  1. 頁面上的「Registration just opened」區塊（Ahotu 自己標示剛開放報名）
  2. 報名中清單裡第一次出現的賽事（與 history.json 的 ahotu_seen 比對；
     第一次執行只記錄、不推）

Ahotu 版面可能變動，所以每張賽事卡片只取「連結＋卡片文字」，
名稱、日期、地點交給 AI 從文字整理，不寫死 HTML class。
"""
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

import config as C

TW = timezone(timedelta(hours=8))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
      "Accept-Language": "en-US,en;q=0.9"}
EVENT_RE = re.compile(r"^(?:https?://(?:www\.)?ahotu\.com)?(?:/[a-z]{2})?/event/([a-z0-9][a-z0-9-]+)/?$")
JUST_OPENED_RE = re.compile(r"registration\s+just\s+opened", re.I)
DATE_RE = re.compile(r"\d{1,2}(?:\s*-\s*\d{1,2})?\s+[A-Z][a-z]{2}(?:\s*-\s*\d{1,2}\s+[A-Z][a-z]{2})?,?\s+20\d{2}")


def _slug(href):
    m = EVENT_RE.match(href.split("?")[0])
    return m.group(1) if m else None


def _card_text(a):
    """往上找到包含日期的最小區塊當作賽事卡片，回傳精簡文字。"""
    node = a
    for _ in range(6):
        if node.parent is None:
            break
        node = node.parent
        text = node.get_text(" ", strip=True)
        if DATE_RE.search(text):
            # 太長代表抓到整個列表了，退回連結本身文字
            if len(text) > 500:
                break
            return re.sub(r"\s+", " ", text)[:300]
    return a.get_text(" ", strip=True)[:300]


def parse_page(html, base="https://www.ahotu.com"):
    soup = BeautifulSoup(html, "html.parser")
    cards = {}
    for a in soup.find_all("a", href=True):
        slug = _slug(a["href"])
        if not slug or slug in cards:
            continue
        text = _card_text(a)
        if len(text) < 8:
            continue
        cards[slug] = {"slug": slug, "url": urljoin(base, f"/event/{slug}"), "text": text,
                       "just_opened": False}

    # 「Registration just opened」區塊
    for node in soup.find_all(string=JUST_OPENED_RE):
        el = node.parent
        for _ in range(6):
            if el is None:
                break
            links = {_slug(x["href"]) for x in el.find_all("a", href=True)} - {None}
            if 2 <= len(links) <= 30:
                for s in links:
                    if s in cards:
                        cards[s]["just_opened"] = True
                break
            el = el.parent
    return list(cards.values())


def fetch_candidates(history):
    seen = history.setdefault("ahotu_seen", {})
    pushed = set(history.setdefault("ahotu_pushed", []))
    first_run = not seen
    today = datetime.now(TW).strftime("%Y-%m-%d")

    all_cards, ok_pages = {}, 0
    for url in C.AHOTU_URLS:
        try:
            r = requests.get(url, headers=UA, timeout=40)
            if r.status_code != 200:
                print(f"[Ahotu] {r.status_code} {url}")
                continue
            ok_pages += 1
            for c in parse_page(r.text):
                old = all_cards.get(c["slug"])
                if old:
                    old["just_opened"] |= c["just_opened"]
                else:
                    all_cards[c["slug"]] = c
        except requests.RequestException as e:
            print(f"[Ahotu] 失敗 {url}：{e}")

    print(f"[Ahotu] {ok_pages}/{len(C.AHOTU_URLS)} 頁成功，共 {len(all_cards)} 場賽事卡片")

    cands = []
    for c in all_cards.values():
        low = (c["slug"] + " " + c["text"]).lower()
        if c["slug"] in pushed or any(k.lower() in low for k in C.EXCLUDE_RACE_KEYWORDS):
            continue
        is_new = c["slug"] not in seen
        if c["just_opened"] or (is_new and not first_run):
            c["why_candidate"] = "Ahotu 標示剛開放報名" if c["just_opened"] else "報名清單新出現"
            cands.append(c)

    for slug in all_cards:
        seen.setdefault(slug, today)
    if first_run:
        print(f"[Ahotu] 第一次執行：已記錄 {len(seen)} 場既有賽事")

    cands.sort(key=lambda c: not c["just_opened"])
    return cands[:C.MAX_FOREIGN_CANDIDATES], ok_pages > 0


def mark_pushed(history, races):
    history.setdefault("ahotu_pushed", []).extend(r["slug"] for r in races)
    history["ahotu_pushed"] = history["ahotu_pushed"][-2000:]
    cutoff = (datetime.now(TW) - timedelta(days=400)).strftime("%Y-%m-%d")
    history["ahotu_seen"] = {k: v for k, v in history.get("ahotu_seen", {}).items() if v >= cutoff}
