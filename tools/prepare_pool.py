# -*- coding: utf-8 -*-
"""
整理插圖庫：把 assets/pool/ 裡的原始插圖，裁成 LINE 封面用的橫幅（20:13）並壓縮，
存到 assets/ready/。已經處理過的不會重做。

使用方式：
  - 你只要把在 Gemini 畫好的圖（jpg / png / webp）丟進 assets/pool/ 再 Push 即可
  - GitHub Actions 每次執行都會先跑這支程式，處理好的圖會自動存回 repo
  - 新放進去的圖「下一次執行」才會開始被抽到（確保 LINE 讀得到圖片網址）

裁切方式：保留整個寬度、上下置中偏上（人物的臉通常在上半部）。
直式的圖會被裁掉不少，建議在 Gemini 就畫成「橫式 3:2」。
"""
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
POOL = ROOT / "assets" / "pool"
READY = ROOT / "assets" / "ready"
EXTS = {".jpg", ".jpeg", ".png", ".webp"}
OUT_W, OUT_H = 1040, 676          # 20:13，對應 flex_style 的 aspectRatio
TOP_BIAS = 0.35                    # 0＝貼齊上緣，0.5＝正中間


def prepare(src: Path, dst: Path):
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    w, h = im.size
    target = OUT_W / OUT_H
    if w / h > target:             # 太寬：左右裁
        nw = round(h * target)
        x = (w - nw) // 2
        im = im.crop((x, 0, x + nw, h))
    else:                          # 太高：上下裁，偏上
        nh = round(w / target)
        y = round((h - nh) * TOP_BIAS)
        im = im.crop((0, y, w, y + nh))
    im = im.resize((OUT_W, OUT_H), Image.LANCZOS)
    im.save(dst, "JPEG", quality=85, optimize=True, progressive=True)


def main():
    READY.mkdir(parents=True, exist_ok=True)
    done = 0
    for src in sorted(POOL.iterdir()) if POOL.exists() else []:
        if src.suffix.lower() not in EXTS:
            continue
        dst = READY / (src.stem + ".jpg")
        if dst.exists():
            continue
        try:
            prepare(src, dst)
            done += 1
            print(f"[插圖庫] 新增 {dst.name}")
        except Exception as e:  # noqa: BLE001 —— 壞圖跳過，不影響推播
            print(f"[插圖庫] 無法處理 {src.name}：{e}")
    total = len(list(READY.glob("*.jpg")))
    print(f"[插圖庫] 本次處理 {done} 張，可用 {total} 張")


if __name__ == "__main__":
    main()
