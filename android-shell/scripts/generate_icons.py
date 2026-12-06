#!/usr/bin/env python3
"""Generate the Android launcher icons and splash screens for Jyotish AI."""
from math import cos, pi, sin
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "android" / "app" / "src" / "main" / "res"
BRANDING = ROOT / "branding"

# The web product uses a dark warm background (#14110d), ivory text (#ece5d8),
# and amber accent (#e09a4e). The launcher adds a restrained indigo cast so the
# icon reads as a deep night-sky surface rather than flat black.
NIGHT_TOP = (31, 24, 48)       # deep indigo-violet
NIGHT_BOTTOM = (20, 17, 13)    # brand dark #14110d
ADAPTIVE_BACKGROUND = "#171321"
GOLD = (224, 154, 78, 255)     # brand accent #e09a4e
LIGHT_GOLD = (242, 190, 117, 255)
IVORY = (236, 229, 216, 255)   # brand foreground #ece5d8

LEGACY_SIZES = {
    "mipmap-mdpi": 48,
    "mipmap-hdpi": 72,
    "mipmap-xhdpi": 96,
    "mipmap-xxhdpi": 144,
    "mipmap-xxxhdpi": 192,
}
FOREGROUND_SIZES = {
    "mipmap-mdpi": 108,
    "mipmap-hdpi": 162,
    "mipmap-xhdpi": 216,
    "mipmap-xxhdpi": 324,
    "mipmap-xxxhdpi": 432,
}
SPLASH_SIZES = {
    "drawable/splash.png": (480, 320),
    "drawable-land-mdpi/splash.png": (480, 320),
    "drawable-land-hdpi/splash.png": (800, 480),
    "drawable-land-xhdpi/splash.png": (1280, 720),
    "drawable-land-xxhdpi/splash.png": (1600, 960),
    "drawable-land-xxxhdpi/splash.png": (1920, 1280),
    "drawable-port-mdpi/splash.png": (320, 480),
    "drawable-port-hdpi/splash.png": (480, 800),
    "drawable-port-xhdpi/splash.png": (720, 1280),
    "drawable-port-xxhdpi/splash.png": (960, 1600),
    "drawable-port-xxxhdpi/splash.png": (1280, 1920),
}


def lerp(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def night_background(size):
    """Deep indigo-to-brand-charcoal vertical gradient with a faint amber aura."""
    width, height = size
    im = Image.new("RGB", size)
    px = im.load()
    for y in range(height):
        # Slightly eased gradient, avoiding a harsh linear banding appearance.
        t = y / max(1, height - 1)
        t = t * t * (3 - 2 * t)
        row = lerp(NIGHT_TOP, NIGHT_BOTTOM, t)
        for x in range(width):
            px[x, y] = row

    glow_size = max(size)
    glow = Image.new("RGBA", (glow_size, glow_size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    centre = glow_size // 2
    # Concentric ellipses are cheap and, after blur, become a soft halo.
    for i in range(18, 0, -1):
        r = int(glow_size * 0.12 + i * glow_size * 0.014)
        alpha = int(2.2 * i)
        gd.ellipse((centre - r, centre - r, centre + r, centre + r), fill=(224, 154, 78, alpha))
    glow = glow.filter(ImageFilter.GaussianBlur(glow_size // 18))
    # Keep the halo behind the wheel, slightly above centre.
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    gx = width // 2 - glow_size // 2
    gy = int(height * 0.45) - glow_size // 2
    layer.alpha_composite(glow, (gx, gy))
    return Image.alpha_composite(im.convert("RGBA"), layer)


def draw_zodiac_wheel(size):
    """Transparent geometric zodiac wheel: outer ring, 12 ticks, spokes, centre dot.

    Coordinates are designed on the 432 px xxxhdpi adaptive foreground canvas,
    then rendered at 4x and downsampled for clean antialiasing. The visible glyph
    stays within the adaptive-icon central safe zone.
    """
    supersample = 4
    canvas = size * supersample
    im = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = canvas / 2
    u = canvas / 432.0

    def point(radius, degrees):
        angle = (degrees - 90) * pi / 180
        return (c + radius * cos(angle), c + radius * sin(angle))

    def ring(radius, width, fill):
        d.ellipse((c - radius, c - radius, c + radius, c + radius), outline=fill, width=max(1, round(width)))

    # Fine inner division spokes establish the zodiac-wheel structure without
    # becoming busy at launcher sizes.
    spoke_color = (224, 154, 78, 112)
    for i in range(12):
        x1, y1 = point(18 * u, i * 30)
        x2, y2 = point(70 * u, i * 30)
        d.line((x1, y1, x2, y2), fill=spoke_color, width=max(1, round(2.2 * u)))

    # Concentric rings.
    ring(70 * u, 2.8 * u, (224, 154, 78, 168))
    ring(105 * u, 6.8 * u, GOLD)

    # Twelve outer ticks. Cardinal ticks are a little longer and brighter.
    for i in range(12):
        cardinal = i % 3 == 0
        inner = (112 if cardinal else 115) * u
        outer = (132 if cardinal else 126) * u
        width = (5.6 if cardinal else 4.3) * u
        x1, y1 = point(inner, i * 30)
        x2, y2 = point(outer, i * 30)
        d.line((x1, y1, x2, y2), fill=LIGHT_GOLD if cardinal else GOLD, width=max(1, round(width)))

    # A subtle ivory inner highlight gives the gold linework a crafted finish.
    highlight_radius = 99 * u
    d.arc((c - highlight_radius, c - highlight_radius, c + highlight_radius, c + highlight_radius),
          start=205, end=318, fill=(236, 229, 216, 150), width=max(1, round(2.4 * u)))

    # Centre dot with a fine ivory rim: compact enough to survive very small sizes.
    dot = 12.5 * u
    rim = 16 * u
    d.ellipse((c - rim, c - rim, c + rim, c + rim), outline=(236, 229, 216, 185), width=max(1, round(2.0 * u)))
    d.ellipse((c - dot, c - dot, c + dot, c + dot), fill=LIGHT_GOLD)

    return im.resize((size, size), Image.Resampling.LANCZOS)


def composite_legacy(size):
    im = night_background((size, size))
    glyph = draw_zodiac_wheel(size)
    im.alpha_composite(glyph)
    return im


def circular(im):
    size = im.size[0]
    mask = Image.new("L", (size * 4, size * 4), 0)
    md = ImageDraw.Draw(mask)
    md.ellipse((0, 0, size * 4, size * 4), fill=255)
    mask = mask.resize((size, size), Image.Resampling.LANCZOS)
    out = im.copy()
    out.putalpha(mask)
    return out


def splash(size):
    width, height = size
    im = night_background(size)
    glyph_size = round(min(width, height) * 0.42)
    glyph = draw_zodiac_wheel(glyph_size)
    im.alpha_composite(glyph, ((width - glyph_size) // 2, (height - glyph_size) // 2))
    return im.convert("RGB")


def main():
    BRANDING.mkdir(exist_ok=True)

    # Adaptive foregrounds and legacy icons.
    for folder, size in FOREGROUND_SIZES.items():
        target = RES / folder / "ic_launcher_foreground.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        draw_zodiac_wheel(size).save(target, optimize=True)

    for folder, size in LEGACY_SIZES.items():
        legacy = composite_legacy(size)
        legacy.convert("RGB").save(RES / folder / "ic_launcher.png", optimize=True)
        circular(legacy).save(RES / folder / "ic_launcher_round.png", optimize=True)

    master = composite_legacy(512)
    master.convert("RGB").save(BRANDING / "play-store-icon.png", optimize=True)

    # Replace the default Capacitor robot splash with the same quiet brand mark.
    for relative, dimensions in SPLASH_SIZES.items():
        target = RES / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        splash(dimensions).save(target, optimize=True)

    (RES / "values" / "ic_launcher_background.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<resources>\n'
        f'    <color name="ic_launcher_background">{ADAPTIVE_BACKGROUND}</color>\n'
        '</resources>\n'
    )
    print(f"generated launcher icons, splash screens and {BRANDING / 'play-store-icon.png'}")


if __name__ == "__main__":
    main()
