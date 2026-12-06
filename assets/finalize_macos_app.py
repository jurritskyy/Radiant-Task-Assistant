import ast
import plistlib
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "dist" / "Roblox Task Assistant.app"
SOURCE = ROOT / "roblox_task_assistant.py"
PLIST = APP / "Contents" / "Info.plist"

tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
version = next(
    ast.literal_eval(node.value)
    for node in tree.body
    if isinstance(node, ast.Assign)
    and any(isinstance(target, ast.Name) and target.id == "APP_VERSION" for target in node.targets)
)

with PLIST.open("rb") as file:
    info = plistlib.load(file)
info["CFBundleDisplayName"] = "Radiant Task Assistant"
info["CFBundleName"] = "Radiant Task Assistant"
info["CFBundleShortVersionString"] = version
info["CFBundleVersion"] = version
info["NSHighResolutionCapable"] = True
info["NSScreenCaptureUsageDescription"] = (
    "RTA reads the visible Roblox task prompt to recognize and assist with supported tasks."
)
with PLIST.open("wb") as file:
    plistlib.dump(info, file, sort_keys=False)

subprocess.run(
    ["/usr/bin/codesign", "--force", "--deep", "--sign", "-", "--timestamp=none", str(APP)],
    check=True,
)
