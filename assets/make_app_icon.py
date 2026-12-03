from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parent
ICONSET = ROOT / "RobloxTaskAssistant.iconset"
ICONSET.mkdir(parents=True, exist_ok=True)

size = 1024
base = Image.new("RGBA", (size, size), (0, 0, 0, 0))
gradient = Image.new("RGBA", (size, size), (0, 0, 0, 0))
pixels = gradient.load()
for y in range(size):
    t = y / (size - 1)
    color = (
        round(34 + (59 - 34) * t),
        round(22 + (29 - 22) * t),
        round(49 + (73 - 49) * t),
        255,
    )
    for x in range(size):
        pixels[x, y] = color

mask = Image.new("L", (size, size), 0)
ImageDraw.Draw(mask).rounded_rectangle((24, 24, size - 24, size - 24), radius=220, fill=255)
base.paste(gradient, (0, 0), mask)
draw = ImageDraw.Draw(base)
draw.rounded_rectangle((24, 24, size - 24, size - 24), radius=220, outline=(190, 155, 225, 180), width=12)

badge_box = (148, 322, 876, 702)
draw.rounded_rectangle(badge_box, radius=130, fill=(139, 92, 246, 255), outline=(207, 183, 255, 255), width=10)
font_paths = (
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)
font = next((ImageFont.truetype(path, 210) for path in font_paths if Path(path).exists()), ImageFont.load_default())
text = "RTA"
text_box = draw.textbbox((0, 0), text, font=font)
text_x = (size - (text_box[2] - text_box[0])) // 2
text_y = (size - (text_box[3] - text_box[1])) // 2 - text_box[1]
draw.text((text_x, text_y), text, font=font, fill=(255, 255, 255, 255))

sizes = ((16, "icon_16x16.png"), (32, "icon_16x16@2x.png"), (32, "icon_32x32.png"),
         (64, "icon_32x32@2x.png"), (128, "icon_128x128.png"), (256, "icon_128x128@2x.png"),
         (256, "icon_256x256.png"), (512, "icon_256x256@2x.png"), (512, "icon_512x512.png"),
         (1024, "icon_512x512@2x.png"))
for pixel_size, filename in sizes:
    base.resize((pixel_size, pixel_size), Image.Resampling.LANCZOS).save(ICONSET / filename)

subprocess.run(
    ["/usr/bin/iconutil", "-c", "icns", str(ICONSET), "-o", str(ROOT / "RobloxTaskAssistant.icns")],
    check=True,
)
