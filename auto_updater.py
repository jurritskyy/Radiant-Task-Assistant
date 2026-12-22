"""Public GitHub Releases updater for packaged RTA builds."""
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

REPOSITORY = "jurritskyy/Radiant-Task-Assistant"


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

    # A GitHub CLI sign-in is also a valid release credential.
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
    headers = {
        "Accept": accept,
        "User-Agent": "Radiant Task Assistant Updater",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    context = ssl.create_default_context(cafile=certifi.where()) if certifi else ssl.create_default_context()
    return urllib.request.urlopen(request, timeout=20, context=context)


def _version_tuple(value):
    match = re.search(r"\d+(?:\.\d+){1,3}", value or "")
    return tuple(int(part) for part in match.group(0).split(".")) if match else ()


def _designated_requirement(app_path):
    """Return the app's normalized macOS designated requirement, or an empty string."""
    try:
        result = subprocess.run(
            ["/usr/bin/codesign", "-d", "-r-", str(app_path)],
            text=True, capture_output=True, timeout=30,
        )
    except Exception:
        return ""
    output = f"{result.stdout or ''}\n{result.stderr or ''}"
    for line in output.splitlines():
        line = line.strip()
        if line.startswith("designated =>"):
            return " ".join(line.split("=>", 1)[1].split())
    return ""


def _current_app_bundle():
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        return None
    try:
        return Path(sys.executable).resolve().parents[2]
    except Exception:
        return None


def update_identity_matches(archive_path):
    """Return (ok, detail) after comparing the update app with the running app."""
    current = _current_app_bundle()
    if current is None:
        return True, ""
    current_requirement = _designated_requirement(current)
    # Unsigned and ad-hoc builds have no stable TCC identity. They may move to
    # a certificate-signed release once, but never continue with an unstable
    # identity that would drop permissions again.
    current_is_ad_hoc = not current_requirement or current_requirement.startswith("cdhash")
    work = Path(tempfile.mkdtemp(prefix="rta-update-verify-"))
    try:
        result = subprocess.run(
            ["/usr/bin/ditto", "-x", "-k", str(archive_path), str(work)],
            text=True, capture_output=True, timeout=180,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "ditto failed").strip()
            return False, f"The update archive could not be opened: {detail}"
        apps = [path for path in work.glob("*.app") if path.is_dir()]
        if len(apps) != 1:
            return False, "The update archive did not contain exactly one app."
        new_requirement = _designated_requirement(apps[0])
        if not new_requirement or new_requirement.startswith("cdhash"):
            return False, "The update app is not signed with a stable macOS identity."
        if current_is_ad_hoc:
            # Ad-hoc builds get a new identity for every build. Allow the
            # one-time transition to a certificate-signed release; the app
            # offers to clear the stale TCC rows after relaunch.
            return True, ""
        if new_requirement != current_requirement:
            return False, "The update app is signed with a different macOS identity."
        return True, ""
    except Exception as exc:
        return False, f"The update signature could not be checked: {exc}"
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _fetch_latest_release(token):
    with _request(f"https://api.github.com/repos/{REPOSITORY}/releases/latest", token) as response:
        return json.loads(response.read().decode("utf-8"))


def _download_update_with_token(local_version, token):
    release = _fetch_latest_release(token)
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
    identity_ok, identity_detail = update_identity_matches(archive)
    if not identity_ok:
        archive.unlink(missing_ok=True)
        return {
            "error": (
                f"Update {tag.lstrip('v')} is available, but it was not installed automatically: "
                f"{identity_detail} Install it manually from Releases so macOS can ask for "
                "permissions once."
            ),
            "manual_update": True,
        }
    return {"version": tag.lstrip("v"), "archive": str(archive)}


def download_latest_update(local_version):
    """Download the matching public release zip when newer; report check failures.

    Public releases are checked anonymously first. If the repository is not
    publicly reachable, the saved GitHub sign-in is used as a fallback.
    """
    if not getattr(sys, "frozen", False):
        return None
    try:
        return _download_update_with_token(local_version, None)
    except Exception:
        pass
    token = _credential_token()
    if not token:
        return {"error": "Could not check for updates: no GitHub sign-in was available. Install the latest release manually."}
    try:
        return _download_update_with_token(local_version, token)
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
            f"NEW='{work / 'Radiant Task Assistant.app'}'\n"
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
        script = work / "install-update.ps1"
        # Run from the temporary folder, not the install folder: cmd/PowerShell
        # inherit their working directory, and a process whose cwd is inside
        # the install folder keeps that folder locked against the rename.
        script.write_text(
            _windows_update_script(pid, archive, work, install_dir),
            encoding="utf-8-sig",
        )
        subprocess.Popen(
            [
                _windows_powershell_executable(), "-NoProfile",
                "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
                "-File", str(script),
            ],
            cwd=str(work),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True
    return False


def _windows_powershell_executable() -> str:
    system_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or r"C:\Windows"
    candidate = (
        Path(system_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    )
    if candidate.is_file():
        return str(candidate)
    return shutil.which("powershell") or "powershell.exe"


def _ps_quote(value) -> str:
    """Quote a value as a PowerShell single-quoted string literal."""
    return "'" + str(value).replace("'", "''") + "'"


def _windows_update_script(pid, archive, work, install_dir) -> str:
    """Build the detached update script that replaces the Windows install."""
    template = r"""$ErrorActionPreference = 'Stop'
$targetProcessId = __TARGET_PID__
$archive = __ARCHIVE__
$work = __WORK__
$installDir = __INSTALL_DIR__
$exeName = 'Radiant Task Assistant.exe'
$logPath = Join-Path $env:TEMP 'rta-update-install.log'
function Write-UpdateLog([string]$message) {
    try {
        Add-Content -LiteralPath $logPath -Value ("[{0}] {1}" -f (Get-Date).ToString('s'), $message)
    } catch {}
}
function Wait-ForProcessExit([int]$processId, [int]$timeoutSeconds) {
    $deadline = (Get-Date).AddSeconds($timeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (-not (Get-Process -Id $processId -ErrorAction SilentlyContinue)) { return $true }
        Start-Sleep -Milliseconds 200
    }
    return -not (Get-Process -Id $processId -ErrorAction SilentlyContinue)
}
function Move-DirectoryWithRetry([string]$source, [string]$destination, [int]$attempts) {
    for ($attempt = 1; $attempt -le $attempts; $attempt++) {
        try {
            [System.IO.Directory]::Move($source, $destination)
            return $true
        } catch {
            Start-Sleep -Milliseconds 250
        }
    }
    return $false
}
$backup = $installDir + '.old'
$oldExe = Join-Path $installDir $exeName
$processExitConfirmed = $false
$relaunched = $false
try {
    Set-Location -LiteralPath $env:TEMP
    Write-UpdateLog "Waiting for RTA process $targetProcessId to exit."
    if (-not (Wait-ForProcessExit $targetProcessId 45)) {
        throw "Timed out waiting for RTA to exit."
    }
    $processExitConfirmed = $true
    Start-Sleep -Milliseconds 350

    $newDir = Join-Path $work 'Radiant Task Assistant'
    $newExe = Join-Path $newDir $exeName
    if (-not (Test-Path -LiteralPath $newExe)) {
        Write-UpdateLog "Expanding update archive."
        Expand-Archive -LiteralPath $archive -DestinationPath $work -Force
    }
    if (-not (Test-Path -LiteralPath $newExe)) {
        throw "The update archive did not contain $exeName."
    }

    if (Test-Path -LiteralPath $backup) {
        for ($attempt = 1; $attempt -le 20; $attempt++) {
            try {
                Remove-Item -LiteralPath $backup -Recurse -Force -ErrorAction Stop
                break
            } catch {
                Start-Sleep -Milliseconds 250
            }
        }
    }
    if (Test-Path -LiteralPath $backup) {
        throw "The previous update backup could not be removed."
    }

    if (-not (Move-DirectoryWithRetry $installDir $backup 60)) {
        throw "Could not move the current installation aside. It may still be in use."
    }
    if (-not (Move-DirectoryWithRetry $newDir $installDir 60)) {
        try { [System.IO.Directory]::Move($backup, $installDir) } catch {}
        throw "Could not place the new version into the installation folder."
    }

    Write-UpdateLog "Update installed; launching RTA."
    Start-Process -FilePath (Join-Path $installDir $exeName) -WorkingDirectory $installDir
    $relaunched = $true
    Start-Sleep -Milliseconds 1500
    try { Remove-Item -LiteralPath $backup -Recurse -Force -ErrorAction SilentlyContinue } catch {}
    try { Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue } catch {}
    Write-UpdateLog "Update finished."
} catch {
    Write-UpdateLog ("Update failed: " + $_.Exception.Message)
    if ($processExitConfirmed -and -not $relaunched) {
        $fallbackExe = $oldExe
        if (-not (Test-Path -LiteralPath $fallbackExe)) {
            $backupExe = Join-Path $backup $exeName
            if (Test-Path -LiteralPath $backupExe) { $fallbackExe = $backupExe }
        }
        if (Test-Path -LiteralPath $fallbackExe) {
            try {
                Start-Process -FilePath $fallbackExe -WorkingDirectory (Split-Path -Parent $fallbackExe)
                Write-UpdateLog "Relaunched the existing installation."
            } catch {
                Write-UpdateLog ("Could not relaunch the existing installation: " + $_.Exception.Message)
            }
        }
    }
    exit 1
}
exit 0
"""
    replacements = {
        "__TARGET_PID__": str(int(pid)),
        "__ARCHIVE__": _ps_quote(archive),
        "__WORK__": _ps_quote(work),
        "__INSTALL_DIR__": _ps_quote(install_dir),
    }
    for marker, value in replacements.items():
        template = template.replace(marker, value)
    return template
