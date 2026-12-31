# -*- coding: utf-8 -*-
"""生成 DailyPulse PWA 图标（深蓝渐变 + 地球经纬线 + “日报”字样）。

运行：python scripts/make_icons.py
输出到 web/：icon-512.png、icon-192.png、apple-touch-icon.png、favicon-32.png
"""
import os
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "web")
os.makedirs(OUT, exist_ok=True)

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyhbd.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def _font(size: int):
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size), ("CJK" if ("Noto" in path or "msyh" in path) else "LATIN")
            except Exception:
                continue
    return ImageFont.load_default(), "LATIN"


def make(size: int) -> Image.Image:
    s = size * 4  # 超采样后缩小，边缘更干净
    img = Image.new("RGB", (s, s))
    px = img.load()
    c1, c2 = (15, 23, 42), (37, 99, 235)
    for y in range(s):
        ty = y / s * 0.45
        for x in range(0, s, 2):
            t = x / s * 0.55 + ty
            px[x, y] = (
                int(c1[0] + (c2[0] - c1[0]) * t),
                int(c1[1] + (c2[1] - c1[1]) * t),
                int(c1[2] + (c2[2] - c1[2]) * t),
            )
            if x + 1 < s:
                px[x + 1, y] = px[x, y]

    d = ImageDraw.Draw(img, "RGBA")
    cx, cy, rad = s / 2, s / 2, s * 0.40
    lw = max(2, int(s * 0.012))
    white = (255, 255, 255, 78)
    d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=white, width=lw)
    d.ellipse([cx - rad * 0.52, cy - rad, cx + rad * 0.52, cy + rad], outline=white, width=lw)
    d.line([cx - rad, cy, cx + rad, cy], fill=white, width=lw)
    d.arc([cx - rad, cy - rad * 0.55, cx + rad, cy + rad * 0.55], 0, 360, fill=white, width=lw)

    f1, kind = _font(int(s * 0.34))
    f2, _ = _font(int(s * 0.105))
    main_text, sub_text = ("日报", "国际时事") if kind == "CJK" else ("NEWS", "DAILY BRIEF")
    box = d.textbbox((0, 0), main_text, font=f1)
    tw, th = box[2] - box[0], box[3] - box[1]
    d.text(((s - tw) / 2 - box[0], (s - th) / 2 - box[1] - s * 0.02), main_text, font=f1, fill=(255, 255, 255, 255))
    box2 = d.textbbox((0, 0), sub_text, font=f2)
    sw_, _ = box2[2] - box2[0], box2[3] - box2[1]
    d.text(((s - sw_) / 2 - box2[0], s * 0.785), sub_text, font=f2, fill=(255, 255, 255, 225))
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    for sz, name in [(512, "icon-512.png"), (192, "icon-192.png"), (180, "apple-touch-icon.png"), (32, "favicon-32.png")]:
        path = os.path.join(OUT, name)
        make(sz).save(path, "PNG", optimize=True)
        print(f"icon written: {name} ({os.path.getsize(path)} bytes)")


if __name__ == "__main__":
    main()
