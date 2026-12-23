"""
High-precision procedural quantum studio art generator (Hero 1344x756 & Emblem 512x512).
Renders real 1/sqrt(x) photonic phase-compression contours, interference rings,
and a geometric Toffoli-lattice emblem on deep obsidian (#080c14) with supersampling.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

OUT_DIR = Path(__file__).resolve().parent.parent / "web" / "public"
BG = (8, 12, 20)
GOLD = (245, 184, 46)
CYAN = (34, 211, 238)
EMERALD = (16, 185, 129)


def make_hero() -> Path:
    W, H = 1344 * 2, 756 * 2  # 2x supersample
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    cx, cy = W * 0.72, H * 0.50
    dx = (xx - cx) / (H * 0.5)
    dy = (yy - cy) / (H * 0.5)
    r = np.sqrt(dx * dx + dy * dy) + 1e-4

    # Base deep obsidian gradient with subtle radial glow
    img = np.zeros((H, W, 3), dtype=np.float32)
    img[:, :, 0] = BG[0]
    img[:, :, 1] = BG[1]
    img[:, :, 2] = BG[2]

    # Ambient cyan / emerald / gold photonic glow around quantum lattice core
    glow_cyan = np.exp(-((r * 0.95) ** 2)) * 42.0
    glow_em = np.exp(-(((r - 0.55) / 0.22) ** 2)) * 34.0
    glow_gold = np.exp(-((r * 2.2) ** 2)) * 75.0
    # Subtle left-side calm dark veil for crisp text readability
    vignette_left = np.clip((xx / W - 0.12) / 0.55, 0.25, 1.0)

    # Real photonic phase wave field inspired by exp(2*pi*i / sqrt(x))
    phase_wave = 0.5 + 0.5 * np.cos(14.0 / np.sqrt(r + 0.12) - 4.0 * np.arctan2(dy, dx))
    ring_sharp = np.power(phase_wave, 8.0) * np.exp(-r * 0.85) * 95.0

    # Faint diagonal quantum grid
    g1 = np.abs(np.sin((xx + yy) * math.pi / 120.0)) < 0.018
    g2 = np.abs(np.sin((xx - yy) * math.pi / 120.0)) < 0.018
    grid = (g1 | g2).astype(np.float32) * np.exp(-r * 0.65) * 20.0

    img[:, :, 0] += (glow_gold * 1.0 + ring_sharp * 0.88 + grid * 0.2) * vignette_left
    img[:, :, 1] += (glow_gold * 0.72 + glow_cyan * 0.78 + glow_em * 0.9 + ring_sharp * 0.76 + grid * 0.7) * vignette_left
    img[:, :, 2] += (glow_cyan * 1.0 + glow_em * 0.58 + ring_sharp * 0.45 + grid * 0.85) * vignette_left

    base = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Concentric crystalline phase-compression rings centered on (cx, cy)
    for idx, rad in enumerate([160, 240, 330, 440, 560, 700, 860]):
        col = [GOLD, CYAN, EMERALD][idx % 3]
        alpha = max(35, 175 - idx * 20)
        draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), outline=col + (alpha,), width=3 if idx < 3 else 2)

    # Converging photonic compression beams (from wide left rails into compressed core)
    for k in range(11):
        frac = (k - 5) / 5.0
        y0 = cy + frac * 620
        y1 = cy + frac * 115
        col = GOLD if k in (2, 5, 8) else (CYAN if k % 2 == 0 else EMERALD)
        alpha = 180 if k == 5 else 95
        draw.line([(W * 0.28, y0), (cx - 110, y1)], fill=col + (alpha,), width=4 if k == 5 else 2)
        draw.ellipse((cx - 116, y1 - 6, cx - 104, y1 + 6), fill=col + (220,))

    # Geometric Toffoli-gate nodes on the inner rings
    for i in range(12):
        ang = i * (2.0 * math.pi / 12.0) + 0.15
        rx, ry = cx + math.cos(ang) * 330, cy + math.sin(ang) * 330
        col = GOLD if i % 3 == 0 else (CYAN if i % 3 == 1 else EMERALD)
        draw.ellipse((rx - 14, ry - 14, rx + 14, ry + 14), fill=BG + (255,), outline=col + (240,), width=4)
        draw.ellipse((rx - 5, ry - 5, rx + 5, ry + 5), fill=col + (255,))
        # Connecting lattice chords
        ang2 = ((i + 3) % 12) * (2.0 * math.pi / 12.0) + 0.15
        draw.line([(rx, ry), (cx + math.cos(ang2) * 330, cy + math.sin(ang2) * 330)], fill=col + (60,), width=2)

    # Sharp glowing core prism
    pts = [(cx, cy - 95), (cx + 82, cy), (cx, cy + 95), (cx - 82, cy)]
    draw.polygon(pts, fill=(14, 24, 38, 220), outline=GOLD + (255,))
    draw.line(pts + [pts[0]], fill=GOLD + (255,), width=5)
    draw.ellipse((cx - 24, cy - 24, cx + 24, cy + 24), fill=CYAN + (235,))
    draw.ellipse((cx - 10, cy - 10, cx + 10, cy + 10), fill=(255, 252, 235, 255))

    glow_layer = overlay.filter(ImageFilter.GaussianBlur(radius=14))
    comp = Image.alpha_composite(base, glow_layer)
    comp = Image.alpha_composite(comp, overlay).convert("RGB")
    final = comp.resize((1344, 756), Image.Resampling.LANCZOS)
    out = OUT_DIR / "vqcc-hero.png"
    final.save(out, format="PNG", optimize=True)
    return out


def make_logo() -> Path:
    S = 1024  # 2x supersample for 512x512
    img = Image.new("RGBA", (S, S), BG + (255,))
    overlay = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    c = S // 2

    # Hexagonal obsidian badge with gold rim
    hex_pts = [(c + math.cos(i * math.pi / 3 - math.pi / 2) * 430, c + math.sin(i * math.pi / 3 - math.pi / 2) * 430) for i in range(6)]
    d.polygon(hex_pts, fill=(12, 19, 32, 255))
    d.line(hex_pts + [hex_pts[0]], fill=GOLD + (245,), width=20)

    # Inner subtle cyan ring
    d.ellipse((c - 300, c - 300, c + 300, c + 300), outline=CYAN + (150,), width=10)

    # Stylized Toffoli gate (2 control dots + vertical line + XOR target circle)
    d.line([(c, c - 240), (c, c + 240)], fill=EMERALD + (245,), width=18)
    # Horizontal rails
    for ry, col in [(c - 170, GOLD), (c - 10, CYAN), (c + 150, EMERALD)]:
        d.line([(c - 220, ry), (c + 220, ry)], fill=col + (220,), width=14)
    # Control dots
    for ry, col in [(c - 170, GOLD), (c - 10, CYAN)]:
        d.ellipse((c - 34, ry - 34, c + 34, ry + 34), fill=col + (255,), outline=(255, 255, 255, 230), width=6)
    # Target XOR ring
    ty = c + 150
    d.ellipse((c - 78, ty - 78, c + 78, ty + 78), fill=BG + (255,), outline=GOLD + (255,), width=16)
    d.line([(c - 58, ty), (c + 58, ty)], fill=GOLD + (255,), width=12)
    d.line([(c, ty - 58), (c, ty + 58)], fill=GOLD + (255,), width=12)

    glow = overlay.filter(ImageFilter.GaussianBlur(radius=16))
    comp = Image.alpha_composite(img, glow)
    comp = Image.alpha_composite(comp, overlay).convert("RGB")
    final = comp.resize((512, 512), Image.Resampling.LANCZOS)
    out = OUT_DIR / "vqcc-logo.png"
    final.save(out, format="PNG", optimize=True)
    return out


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    p1 = make_hero()
    p2 = make_logo()
    print(f"HERO={p1} ({p1.stat().st_size} bytes)")
    print(f"LOGO={p2} ({p2.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
