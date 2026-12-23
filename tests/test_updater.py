"""Tests for the Windows self-update script."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import auto_updater


class WindowsUpdateScriptTests(unittest.TestCase):
    def test_script_tolerates_exited_process_and_unlocks_install_folder(self):
        script = auto_updater._windows_update_script(
            1234,
            r"C:\Temp\rta-update-1.0.10.zip",
            r"C:\Temp\rta-update-work",
            r"C:\Users\MEDION\AppData\Local\Programs\Radiant Task Assistant",
        )
        self.assertIn("$targetProcessId = 1234", script)
        self.assertIn("Get-Process -Id $processId -ErrorAction SilentlyContinue", script)
        self.assertNotIn("Wait-Process", script)
        self.assertIn("Set-Location -LiteralPath $env:TEMP", script)
        self.assertIn("[System.IO.Directory]::Move($source, $destination)", script)
        self.assertIn("Move-DirectoryWithRetry $installDir $backup 60", script)
        self.assertIn("Expand-Archive -LiteralPath $archive", script)
        self.assertIn("Start-Process -FilePath (Join-Path $installDir $exeName)", script)
        self.assertIn("Relaunched the existing installation", script)
        self.assertIn("$processExitConfirmed -and -not $relaunched", script)
        self.assertIn("Remove-Item -LiteralPath $archive", script)

    def test_powershell_single_quotes_are_escaped(self):
        script = auto_updater._windows_update_script(
            7,
            Path(r"C:\O'Brien\rta.zip"),
            Path(r"C:\Work"),
            Path(r"C:\O'Brien\Install"),
        )
        self.assertIn(r"$archive = 'C:\O''Brien\rta.zip'", script)
        self.assertIn(r"$installDir = 'C:\O''Brien\Install'", script)

    def test_win32_schedule_runs_script_from_work_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            install_dir = root / "Radiant Task Assistant"
            install_dir.mkdir()
            exe = install_dir / "Radiant Task Assistant.exe"
            exe.write_bytes(b"")
            archive = root / "rta-update-1.0.10.zip"
            archive.write_bytes(b"")
            work = root / "work"
            work.mkdir()
            fake_sys = SimpleNamespace(
                platform="win32", executable=str(exe), frozen=True,
            )
            with patch.object(auto_updater, "sys", fake_sys), patch.object(
                auto_updater.tempfile, "mkdtemp", return_value=str(work)
            ), patch.object(
                auto_updater,
                "_windows_powershell_executable",
                return_value=(
                    r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
                ),
            ), patch.object(auto_updater.subprocess, "Popen") as popen:
                self.assertTrue(
                    auto_updater.schedule_install_and_restart(archive)
                )
            script = work / "install-update.ps1"
            self.assertTrue(script.is_file())
            self.assertTrue(script.read_bytes().startswith(b"\xef\xbb\xbf"))
            text = script.read_text(encoding="utf-8-sig")
            self.assertIn(
                auto_updater._ps_quote(install_dir.resolve()), text
            )
            self.assertIn(auto_updater._ps_quote(work), text)
            self.assertIn(auto_updater._ps_quote(archive.resolve()), text)
            args, kwargs = popen.call_args
            command = args[0]
            self.assertEqual(
                command[0],
                r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
            )
            self.assertIn("-ExecutionPolicy", command)
            self.assertIn("-File", command)
            self.assertEqual(command[-1], str(script))
            self.assertEqual(kwargs["cwd"], str(work))
            self.assertNotEqual(kwargs["cwd"], str(install_dir.resolve()))

    def test_non_windows_platform_is_not_scheduled(self):
        fake_sys = SimpleNamespace(platform="linux", executable=sys.executable)
        with patch.object(auto_updater, "sys", fake_sys):
            self.assertFalse(
                auto_updater.schedule_install_and_restart("/tmp/rta.zip")
            )

    @unittest.skipUnless(
        sys.platform == "win32", "Windows PowerShell is only available on Windows"
    )
    def test_generated_script_parses_in_windows_powershell(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "install-update.ps1"
            path.write_text(
                auto_updater._windows_update_script(
                    1, r"C:\a.zip", r"C:\work", r"C:\install"
                ),
                encoding="utf-8-sig",
            )
            quoted = str(path).replace("'", "''")
            command = (
                "$errors = $null; "
                "[System.Management.Automation.Language.Parser]::ParseFile("
                f"'{quoted}', [ref]$null, [ref]$errors) > $null; "
                "if ($errors.Count -gt 0) { "
                "$errors | ForEach-Object { Write-Output $_.Message }; exit 1 }"
            )
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command", command],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(
                result.returncode, 0, result.stdout + result.stderr
            )


if __name__ == "__main__":
    unittest.main()
