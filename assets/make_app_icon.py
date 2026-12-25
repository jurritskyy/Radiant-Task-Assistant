from pathlib import Path
import struct
import subprocess

from PIL import Image, ImageChops


ROOT = Path(__file__).resolve().parent
ICONSET = ROOT / "RadiantTaskAssistant.iconset"
ICONSET.mkdir(parents=True, exist_ok=True)

# Each size iconutil accepts in an .iconset, as the ICNS OSType that stores it.
ICNS_TYPES = {
    16: b"icp4",
    32: b"icp5",
    64: b"icp6",
    128: b"ic07",
    256: b"ic08",
    512: b"ic09",
    1024: b"ic10",
}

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


def build_icns():
    """Pack the iconset's PNGs into an .icns container.

    iconutil -c icns rejects valid iconsets on newer macOS ("Invalid
    Iconset"), so write the container directly: an 'icns' header and one
    type/length/payload block per image.
    """
    images = {}
    for pixel_size, filename in sizes:
        images.setdefault(
            pixel_size, (ICONSET / filename).read_bytes()
        )
    entries = b"".join(
        ICNS_TYPES[pixel_size]
        + struct.pack(">I", len(payload) + 8)
        + payload
        for pixel_size, payload in sorted(images.items())
        if pixel_size in ICNS_TYPES
    )
    (ROOT / "RadiantTaskAssistant.icns").write_bytes(
        b"icns" + struct.pack(">I", len(entries) + 8) + entries
    )


try:
    subprocess.run(
        ["/usr/bin/iconutil", "-c", "icns", str(ICONSET), "-o", str(ROOT / "RadiantTaskAssistant.icns")],
        check=True,
        capture_output=True,
    )
except (OSError, subprocess.CalledProcessError):
    build_icns()

