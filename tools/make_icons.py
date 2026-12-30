# -*- coding: utf-8 -*-
"""U-뉴스 앱 아이콘 생성.

만드는 파일
- docs/icon-192.png, docs/icon-512.png  (PWA 매니페스트 아이콘)
- docs/apple-touch-icon.png             (iOS 홈 화면 아이콘 180x180, 불투명 배경)
- android/app/src/main/res/mipmap-<dpi>/ic_launcher.png

실행: python3 tools/make_icons.py
"""
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
RES = os.path.join(ROOT, "android", "app", "src", "main", "res")
FONT_PATH = "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"
SIZES = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}

TOP = (47, 107, 255)     # #2f6bff
BOTTOM = (29, 78, 216)   # #1d4ed8
ACCENT = (255, 92, 76)   # #ff5c4c


def vertical_gradient(size, c1, c2):
    grad = Image.new("RGBA", (size, size))
    gd = ImageDraw.Draw(grad)
    for y in range(size):
        t = y / max(1, size - 1)
        gd.line(
            [(0, y), (size, y)],
            fill=(
                int(c1[0] + (c2[0] - c1[0]) * t),
                int(c1[1] + (c2[1] - c1[1]) * t),
                int(c1[2] + (c2[2] - c1[2]) * t),
                255,
            ),
        )
    return grad


def make_master(size=1024, rounded=True):
    """둥근 사각형 배경 위 흰 'U' + 우상단 빨간 알림 점."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    grad = vertical_gradient(size, TOP, BOTTOM)
    if rounded:
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            [0, 0, size - 1, size - 1], radius=int(size * 0.22), fill=255
        )
        img.paste(grad, (0, 0), mask)
    else:
        img.paste(grad, (0, 0))

    d = ImageDraw.Draw(img)
    # 흰 'U'
    font = ImageFont.truetype(FONT_PATH, int(size * 0.62))
    text = "U"
    box = d.textbbox((0, 0), text, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    tx = size * 0.44 - tw / 2 - box[0]
    ty = size * 0.52 - th / 2 - box[1]
    d.text((tx, ty), text, font=font, fill=(255, 255, 255, 255))

    # 우상단 알림 점(뉴스 속보)
    cx, cy, r = size * 0.755, size * 0.255, size * 0.085
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=ACCENT)

    # 아래쪽 얇은 밑줄(기사 줄 느낌)
    lw = size * 0.08
    x0, x1 = size * 0.20, size * 0.68
    y = size * 0.845
    d.rounded_rectangle([x0, y, x1, y + lw], radius=lw / 2, fill=(255, 255, 255, 220))
    return img


def main():
    os.makedirs(DOCS, exist_ok=True)
    master = make_master(1024, rounded=True)

    master.resize((192, 192), Image.LANCZOS).save(os.path.join(DOCS, "icon-192.png"))
    master.resize((512, 512), Image.LANCZOS).save(os.path.join(DOCS, "icon-512.png"))

    # iOS 는 투명 영역을 검게 채우므로 꽉 찬 배경으로 따로 만든다.
    full = make_master(1024, rounded=False).convert("RGB")
    full.resize((180, 180), Image.LANCZOS).save(os.path.join(DOCS, "apple-touch-icon.png"))

    for dpi, px in SIZES.items():
        folder = os.path.join(RES, "mipmap-" + dpi)
        os.makedirs(folder, exist_ok=True)
        master.resize((px, px), Image.LANCZOS).save(os.path.join(folder, "ic_launcher.png"))

    print("icons written")


if __name__ == "__main__":
    main()
