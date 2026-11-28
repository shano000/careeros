"""Draws the CareerOS app icon and builds CareerOS.icns (macOS iconutil)."""
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
S = 1024


def draw() -> Image.Image:
    # macOS icon grid: 824px rounded square centered on a 1024 canvas
    pad, size = 100, 824
    grad = Image.new('RGB', (size, size))
    top, mid, bot = (64, 92, 255), (122, 76, 230), (233, 84, 140)
    px = grad.load()
    for y in range(size):
        for x in range(size):
            t = (x * 0.35 + y * 0.65) / size
            a, b, u = (top, mid, t / 0.55) if t < 0.55 else (mid, bot, (t - 0.55) / 0.45)
            px[x, y] = tuple(int(a[i] + (b[i] - a[i]) * u) for i in range(3))
    # soft light bloom top-left
    glow = Image.new('L', (size, size), 0)
    ImageDraw.Draw(glow).ellipse((-200, -260, 520, 380), fill=120)
    glow = glow.filter(ImageFilter.GaussianBlur(120))
    grad = Image.composite(Image.new('RGB', (size, size), (255, 255, 255)), grad, glow.point(lambda v: int(v * 0.55)))
    mask = Image.new('L', (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=185, fill=255)
    canvas = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    shadow = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((pad, pad + 18, pad + size, pad + size + 18), radius=185, fill=(20, 10, 60, 110))
    canvas = Image.alpha_composite(canvas, shadow.filter(ImageFilter.GaussianBlur(28)))
    tile = grad.convert('RGBA')
    tile.putalpha(mask)
    canvas.alpha_composite(tile, (pad, pad))
    d = ImageDraw.Draw(canvas)
    # rising path: three steps + arrow (career growth)
    cx, cy = pad, pad
    pts = [(cx + 220, cy + 600), (cx + 360, cy + 520), (cx + 470, cy + 560), (cx + 610, cy + 380)]
    d.line(pts, fill=(255, 255, 255, 235), width=34, joint='curve')
    for x, y in pts[:-1]:
        d.ellipse((x - 26, y - 26, x + 26, y + 26), fill=(255, 255, 255, 255))
    ax, ay = pts[-1]
    d.polygon([(ax + 40, ay - 52), (ax - 52, ay - 20), (ax + 18, ay + 48)], fill=(255, 255, 255, 255))
    # serif C
    try:
        font = ImageFont.truetype('/System/Library/Fonts/Supplemental/Georgia Bold.ttf', 330)
    except OSError:
        font = ImageFont.load_default()
    d.text((cx + 200, cy + 110), 'C', font=font, fill=(255, 255, 255, 245))
    return canvas


def main():
    img = draw()
    img.save(HERE / 'icon_1024.png')
    with tempfile.TemporaryDirectory() as t:
        iconset = Path(t) / 'CareerOS.iconset'
        iconset.mkdir()
        for s in (16, 32, 128, 256, 512):
            img.resize((s, s), Image.LANCZOS).save(iconset / f'icon_{s}x{s}.png')
            img.resize((s * 2, s * 2), Image.LANCZOS).save(iconset / f'icon_{s}x{s}@2x.png')
        subprocess.run(['iconutil', '-c', 'icns', str(iconset), '-o', str(HERE / 'CareerOS.icns')], check=True)
    print('icon ok')


if __name__ == '__main__':
    main()
