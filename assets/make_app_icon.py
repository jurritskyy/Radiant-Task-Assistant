from pathlib import Path
import subprocess

from PIL import Image, ImageChops


ROOT = Path(__file__).resolve().parent
ICONSET = ROOT / "RadiantTaskAssistant.iconset"
ICONSET.mkdir(parents=True, exist_ok=True)

size = 1024
base = Image.new("RGBA", (size, size), (0, 0, 0, 0))
logo = Image.open(ROOT / "RTA.png").convert("RGBA")
white = Image.new("RGBA", logo.size, (255, 255, 255, 255))
alpha = ImageChops.difference(logo, white).convert("L").point(lambda p: 0 if p < 24 else 255)
logo.putalpha(alpha)
bounds = logo.getbbox()
logo = logo.crop(bounds)
logo.save(ROOT / "RTA-transparent.png")
logo.thumbnail((900, 900), Image.Resampling.LANCZOS)
base.alpha_composite(logo, ((size-logo.width)//2, (size-logo.height)//2))

sizes = ((16, "icon_16x16.png"), (32, "icon_16x16@2x.png"), (32, "icon_32x32.png"),
         (64, "icon_32x32@2x.png"), (128, "icon_128x128.png"), (256, "icon_128x128@2x.png"),
         (256, "icon_256x256.png"), (512, "icon_256x256@2x.png"), (512, "icon_512x512.png"),
         (1024, "icon_512x512@2x.png"))
for pixel_size, filename in sizes:
    base.resize((pixel_size, pixel_size), Image.Resampling.LANCZOS).save(ICONSET / filename)

subprocess.run(
    ["/usr/bin/iconutil", "-c", "icns", str(ICONSET), "-o", str(ROOT / "RadiantTaskAssistant.icns")],
    check=True,
)
