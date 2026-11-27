"""Generate the v1.3.1 微信档案 app icon.

One deterministic master drawn at 2048 px, then downsampled. The desk variant
uses a rounded, transparent tile; Android uses a full-bleed dark square plus an
adaptive foreground layer.
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent
S = 2048
INK = (17, 18, 15, 255)
BONE = (242, 238, 229, 255)
BRASS = (138, 106, 59, 255)
FONT_PATH = r"C:\Windows\Fonts\CENTAUR.TTF"

# Coordinates are for the 2048 master, doubled from the inspected 1024 draft.
W_SIZE = 1200
W_CY = 900
RULE = (684, 1520, 1344, 1540)
DOT = (1400, 1484, 1472, 1556)


def font():
    return ImageFont.truetype(FONT_PATH, W_SIZE)


def draw_mark(img, color, cy=W_CY, size=W_SIZE):
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT_PATH, size)
    b = d.textbbox((0, 0), "W", font=f)
    w, h = b[2] - b[0], b[3] - b[1]
    x = (S - w) / 2 - b[0]
    y = cy - h / 2 - b[1]
    d.text((x, y), "W", font=f, fill=color)
    return x, y, w, h


def draw_accent(img):
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(RULE, radius=10, fill=BRASS)
    d.ellipse(DOT, fill=BRASS)


def desk_master():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((60, 60, S - 60, S - 60), radius=352, fill=INK)
    draw_mark(img, BONE)
    draw_accent(img)
    return img


def android_master():
    img = Image.new("RGBA", (S, S), INK)
    draw_mark(img, BONE)
    draw_accent(img)
    return img


def foreground_master():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    draw_mark(img, BONE)
    draw_accent(img)
    return img


def save_square(img, path, size):
    img.resize((size, size), Image.Resampling.LANCZOS).save(path, "PNG", optimize=True)


def main():
    # Preserve the previous icon for traceability without putting it in the app.
    history = ROOT / "icon_history"
    history.mkdir(exist_ok=True)
    old_png = ROOT / "app.png"
    old_ico = ROOT / "app.ico"
    if old_png.exists() and not (history / "app_v1.3.0.png").exists():
        history.joinpath("app_v1.3.0.png").write_bytes(old_png.read_bytes())
    if old_ico.exists() and not (history / "app_v1.3.0.ico").exists():
        history.joinpath("app_v1.3.0.ico").write_bytes(old_ico.read_bytes())

    desk = desk_master()
    save_square(desk, ROOT / "app.png", 1024)
    # Windows ICO from the high-resolution master, with explicit sizes.
    desk.resize((1024, 1024), Image.Resampling.LANCZOS).save(
        ROOT / "app.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
               (128, 128), (256, 256)],
        bitmap_format="png",
    )

    android = android_master()
    android_root = PROJECT / "mobile_android/app/src/main/res"
    densities = {
        "mdpi": 48,
        "hdpi": 72,
        "xhdpi": 96,
        "xxhdpi": 144,
        "xxxhdpi": 192,
    }
    for name, size in densities.items():
        out = android_root / f"mipmap-{name}" / "ic_launcher.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        save_square(android, out, size)

    # Adaptive foreground: transparent, with the mark inside the 72/108 safe zone.
    fg_dir = android_root / "drawable-nodpi"
    fg_dir.mkdir(parents=True, exist_ok=True)
    foreground_master().resize((1024, 1024), Image.Resampling.LANCZOS).save(
        fg_dir / "ic_launcher_foreground.png", "PNG", optimize=True
    )

    # Adaptive icon definitions for API 26+.
    anydpi = android_root / "mipmap-anydpi-v26"
    anydpi.mkdir(parents=True, exist_ok=True)
    adaptive = """<?xml version="1.0" encoding="utf-8"?>
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="@color/icon_bg" />
    <foreground android:drawable="@drawable/ic_launcher_foreground" />
</adaptive-icon>
"""
    (anydpi / "ic_launcher.xml").write_text(adaptive, encoding="utf-8")
    (anydpi / "ic_launcher_round.xml").write_text(adaptive, encoding="utf-8")

    # A 48 px preview on a neutral background for visual review.
    preview = Image.new("RGBA", (1024, 1024), (245, 241, 233, 255))
    preview.alpha_composite(desk.resize((1024, 1024), Image.Resampling.LANCZOS))
    preview.save(ROOT / "icon_preview_1024.png", "PNG", optimize=True)
    print("generated", ROOT / "app.png", ROOT / "app.ico")


if __name__ == "__main__":
    main()
