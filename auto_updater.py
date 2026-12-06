"""Private GitHub Releases updater for packaged RTA builds."""
from __future__ import annotations

import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

try:
    import certifi
except ImportError:
    certifi = None

REPOSITORY = "jurritskyy/Roblox-Task-Assistant"


def _credential_token():
    env = os.environ.copy()
    env.update({"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"})
    if sys.platform == "darwin":
        env["GIT_ASKPASS"] = "/usr/bin/false"
        # Finder does not inherit Homebrew's PATH. Git credential helpers and
        # GitHub CLI may live there, even when /usr/bin/git is available.
        paths = ["/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin"]
        env["PATH"] = os.pathsep.join(paths + [env.get("PATH", "")])

    git = shutil.which("git", path=env.get("PATH")) or ("/usr/bin/git" if sys.platform == "darwin" else "git")
    try:
        result = subprocess.run(
            [git, "credential", "fill"],
            input="protocol=https\nhost=github.com\n\n",
            text=True, capture_output=True, timeout=12, env=env,
        )
        values = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
        token = values.get("password", "")
        if result.returncode == 0 and token:
            return token
    except Exception:
        pass

    # A GitHub CLI sign-in is also a valid private-release credential.
    gh = shutil.which("gh", path=env.get("PATH"))
    if gh:
        try:
            result = subprocess.run(
                [gh, "auth", "token", "--hostname", "github.com"],
                text=True, capture_output=True, timeout=12, env=env,
            )
            token = result.stdout.strip()
            if result.returncode == 0 and token:
                return token
        except Exception:
            pass
    return ""


def _request(url, token, accept="application/vnd.github+json"):
    request = urllib.request.Request(url, headers={
        "Accept": accept,
        "Authorization": f"Bearer {token}",
        "User-Agent": "Roblox-Task-Assistant-Updater",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    context = ssl.create_default_context(cafile=certifi.where()) if certifi else ssl.create_default_context()
    return urllib.request.urlopen(request, timeout=20, context=context)


def _version_tuple(value):
    match = re.search(r"\d+(?:\.\d+){1,3}", value or "")
    return tuple(int(part) for part in match.group(0).split(".")) if match else ()


def download_latest_update(local_version):
    """Download the matching private release zip when newer; report check failures."""
    if not getattr(sys, "frozen", False):
        return None
    try:
        token = _credential_token()
        if not token:
            return {"error": "Could not check for updates: no GitHub sign-in was available. Sign in to the private repository or install the latest release manually."}
        with _request(f"https://api.github.com/repos/{REPOSITORY}/releases/latest", token) as response:
            release = json.loads(response.read().decode("utf-8"))
        tag = release.get("tag_name", "")
        if _version_tuple(tag) <= _version_tuple(local_version):
            return None
        suffix = "macos" if sys.platform == "darwin" else "windows" if sys.platform == "win32" else ""
        if not suffix:
            return None
        asset = next((item for item in release.get("assets", [])
                      if item.get("name", "").lower().endswith(f"-{suffix}.zip")), None)
        if not asset:
            return None
        with _request(asset["url"], token, "application/octet-stream") as response:
            payload = response.read()
        archive = Path(tempfile.gettempdir()) / f"rta-update-{_version_tuple(tag)}.zip"
        archive.write_bytes(payload)
        with zipfile.ZipFile(archive) as package:
            if not package.namelist() or package.testzip():
                archive.unlink(missing_ok=True)
                return None
        return {"version": tag.lstrip("v"), "archive": str(archive)}
    except Exception as exc:
        return {"error": f"Could not check for updates: {exc}"}


def schedule_install_and_restart(archive_path):
    """Install the downloaded release after this process exits, then relaunch."""
    archive = Path(archive_path).resolve()
    pid = os.getpid()
    if sys.platform == "darwin":
        app_bundle = Path(sys.executable).resolve().parents[2]
        work = Path(tempfile.mkdtemp(prefix="rta-update-"))
        script = work / "install-update.sh"
        script.write_text(
            "#!/bin/sh\n"
            f"while kill -0 {pid} 2>/dev/null; do sleep 0.5; done\n"
            f"/usr/bin/ditto -x -k '{archive}' '{work}'\n"
            f"APP='{app_bundle}'\n"
            f"NEW='{work / 'Roblox Task Assistant.app'}'\n"
            "if [ -d \"$NEW\" ]; then rm -rf \"$APP\"; mv \"$NEW\" \"$APP\"; open \"$APP\"; fi\n",
            encoding="utf-8",
        )
        script.chmod(0o700)
        subprocess.Popen(["/bin/sh", str(script)], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    if sys.platform == "win32":
        install_dir = Path(sys.executable).resolve().parent
        work = Path(tempfile.mkdtemp(prefix="rta-update-"))
        script = work / "install-update.bat"
        script.write_text(
            "@echo off\r\n"
            f"powershell -NoProfile -Command \"Wait-Process -Id {pid}\"\r\n"
            f"powershell -NoProfile -Command \"Expand-Archive -Force -LiteralPath '{archive}' -DestinationPath '{work}'\"\r\n"
            f"move /Y \"{install_dir}\" \"{install_dir}.old\" >nul\r\n"
            f"move /Y \"{work / 'Roblox Task Assistant'}\" \"{install_dir}\" >nul\r\n"
            f"start \"\" \"{install_dir / 'Roblox Task Assistant.exe'}\"\r\n"
            f"rmdir /S /Q \"{install_dir}.old\"\r\n",
            encoding="utf-8",
        )
        subprocess.Popen(["cmd.exe", "/c", "start", "", "/min", str(script)],
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return True
    return False
