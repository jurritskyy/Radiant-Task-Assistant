"""Draw the branded drag-to-Applications background used by the macOS DMG."""
from pathlib import Path
import sys

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parent
OUTPUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dmg-background.png"
SCALE = 2
WIDTH, HEIGHT = 760, 440

image = Image.new("RGB", (WIDTH * SCALE, HEIGHT * SCALE))
pixels = image.load()
for y in range(image.height):
    t = y / max(1, image.height - 1)
    for x in range(image.width):
        glow = max(0.0, 1.0 - (((x / image.width) - 0.5) ** 2 + ((y / image.height) - 0.48) ** 2) ** 0.5 * 1.6)
        pixels[x, y] = (
            int(18 + 19 * t + 20 * glow),
            int(10 + 5 * t + 7 * glow),
            int(31 + 34 * t + 48 * glow),
        )

draw = ImageDraw.Draw(image, "RGBA")
for x, y, radius, alpha in ((74, 80, 3, 90), (680, 96, 3, 80), (100, 372, 2, 70), (656, 360, 2, 80)):
    draw.ellipse(((x-radius)*SCALE, (y-radius)*SCALE, (x+radius)*SCALE, (y+radius)*SCALE), fill=(195, 148, 255, alpha))

# Keep the caption centered above Finder's app and Applications icons.
font_path = "/System/Library/Fonts/Supplemental/Arial.ttf"
try:
    font = ImageFont.truetype(font_path, 18 * SCALE)
except OSError:
    font = ImageFont.load_default(size=18 * SCALE)
caption = "Drag the app to Applications"
bbox = draw.textbbox((0, 0), caption, font=font)
caption_width = bbox[2] - bbox[0]
draw.text(((WIDTH * SCALE - caption_width) / 2, 72 * SCALE), caption, font=font, fill=(239, 226, 255, 235))

# Large, clean right arrow in the open space between the two Finder icons.
arrow_points = [
    (303, 201), (420, 201), (420, 169), (489, 220),
    (420, 271), (420, 239), (303, 239),
]
mask = Image.new("L", image.size, 0)
ImageDraw.Draw(mask).polygon([(x*SCALE, y*SCALE) for x, y in arrow_points], fill=255)
arrow = Image.new("RGBA", image.size, (0, 0, 0, 0))
arrow_pixels = arrow.load()
for y in range(arrow.height):
    t = y / max(1, arrow.height - 1)
    color = (125 + int(43*t), 70 + int(25*t), 255, 226)
    for x in range(arrow.width):
        if mask.getpixel((x, y)):
            arrow_pixels[x, y] = color
image = Image.alpha_composite(image.convert("RGBA"), arrow)
image.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS).convert("RGB").save(OUTPUT, quality=95)
print(f"Wrote {OUTPUT}")
