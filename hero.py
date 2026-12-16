# -*- coding: utf-8 -*-
"""
每日封面插圖：從 assets/ready/ 的插圖庫輪流抽一張。

規則：
  - 只抽「已經存在 repo 裡」的圖（git 有追蹤的檔案），確保 LINE 讀得到網址
  - 抽過的記在 history.json 的 hero_used；全部抽過一輪後重新開始
  - 同一天不論跑幾次（試跑、重推）都抽到同一張
  - 插圖庫是空的就用 config.HERO_IMAGE_URL（assets/hero.jpg）
圖片網址會自動用目前 repo 名稱組成（GitHub Actions 提供 GITHUB_REPOSITORY），
repo 改名也不用改設定。
"""
import os
import random
import subprocess
from pathlib import Path
from urllib.parse import quote

import config as C

ROOT = Path(__file__).resolve().parent
READY = "assets/ready"


def _raw_base():
    repo = os.getenv("GITHUB_REPOSITORY", "").strip()
    if repo:
        return f"https://raw.githubusercontent.com/{repo}/main/"
    url = getattr(C, "HERO_IMAGE_URL", "")
    return url.split("assets/")[0] if "assets/" in url else ""


def _ready_files():
    try:
        # -z：檔名含中文時不會被 git 轉成 \346... 的跳脫字元
        out = subprocess.run(["git", "ls-files", "-z", READY], cwd=ROOT, capture_output=True,
                             text=True, encoding="utf-8", timeout=20, check=True).stdout
        files = [Path(x).name for x in out.split("\0") if x.lower().endswith(".jpg")]
    except (OSError, subprocess.SubprocessError):
        files = [p.name for p in (ROOT / READY).glob("*.jpg")]
    return sorted(files)


def pick(history, today):
    """回傳 (圖片網址, 檔名)。檔名為空代表用預設封面。"""
    files = _ready_files()
    base = _raw_base()
    if not files or not base:
        print("[封面] 插圖庫沒有可用的圖，使用預設封面")
        return getattr(C, "HERO_IMAGE_URL", ""), ""
    used = history.get("hero_used", [])
    if history.get("hero_date") == today and history.get("hero_today") in files:
        name = history["hero_today"]               # 同一天固定同一張
    else:
        left = [f for f in files if f not in used] or files
        name = random.Random(today).choice(left)
    print(f"[封面] 今天的插圖：{name}（插圖庫共 {len(files)} 張，本輪已用 {len(used)} 張）")
    return base + quote(f"{READY}/{name}"), name


def mark_used(history, name, today):
    if not name:
        return
    files = set(_ready_files())
    used = [f for f in history.get("hero_used", []) if f in files]
    if name not in used:
        used.append(name)
    if files and set(used) >= files:               # 一輪用完，重新開始（保留今天這張避免明天重複）
        used = [name]
    history["hero_used"] = used
    history["hero_date"] = today
    history["hero_today"] = name
