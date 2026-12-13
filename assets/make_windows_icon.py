from pathlib import Path
from PIL import Image, ImageChops

root = Path(__file__).resolve().parent
output = root / "RadiantTaskAssistant.ico"
logo = Image.open(root / "RTA.png").convert("RGBA")
white = Image.new("RGBA", logo.size, (255, 255, 255, 255))
alpha = ImageChops.difference(logo, white).convert("L").point(lambda p: 0 if p < 24 else 255)
logo.putalpha(alpha)
logo = logo.crop(logo.getbbox())
logo.save(root / "RTA-transparent.png")
logo.thumbnail((900, 900), Image.Resampling.LANCZOS)
icon = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
icon.alpha_composite(logo, ((1024 - logo.width) // 2, (1024 - logo.height) // 2))
icon.save(output, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print(f"Created {output}")
