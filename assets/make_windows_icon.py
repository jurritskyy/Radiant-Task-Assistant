from pathlib import Path
from PIL import Image

root = Path(__file__).resolve().parent
source = root / "RobloxTaskAssistant.iconset" / "icon_512x512.png"
output = root / "RobloxTaskAssistant.ico"
with Image.open(source) as image:
    image.save(output, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print(f"Created {output}")
