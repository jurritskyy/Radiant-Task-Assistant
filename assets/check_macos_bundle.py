#!/usr/bin/env python3
"""Verify a built macOS app bundle matches the declared support floor.

The release is Apple-silicon only. This gate fails the build if the main
executable is not arm64, if any bundled Mach-O lacks an arm64 slice, if any
arm64 slice requires a newer macOS than the declared minimum, or if the
bundle's LSMinimumSystemVersion does not match that minimum. Slices for
other architectures inside fat binaries are ignored because the app only
runs on Apple silicon.

Usage:
    check_macos_bundle.py --min-macos 15.0 "dist/Radiant Task Assistant.app"
"""

import argparse
import plistlib
import re
import subprocess
import sys
from pathlib import Path

MACHO_MAGICS = {
    b"\xfe\xed\xfa\xcf",  # 64-bit Mach-O, big-endian
    b"\xcf\xfa\xed\xfe",  # 64-bit Mach-O, little-endian
    b"\xfe\xed\xfa\xce",  # 32-bit Mach-O, big-endian
    b"\xce\xfa\xed\xfe",  # 32-bit Mach-O, little-endian
    b"\xca\xfe\xba\xbe",  # fat binary
    b"\xbe\xba\xfe\xca",  # fat binary, reverse byte order
    b"\xca\xfe\xba\xbf",  # 64-bit fat binary
    b"\xbf\xba\xfe\xca",
}


def version_tuple(value):
    parts = []
    for piece in str(value).split("."):
        digits = re.match(r"\d+", piece)
        parts.append(int(digits.group(0)) if digits else 0)
    return tuple(parts) or (0,)


def is_macho(path):
    try:
        with path.open("rb") as handle:
            return handle.read(4) in MACHO_MAGICS
    except OSError:
        return False


def architectures(path):
    result = subprocess.run(
        ["/usr/bin/lipo", "-info", str(path)],
        capture_output=True, text=True, timeout=60,
    )
    if result.returncode != 0:
        raise RuntimeError(f"lipo failed for {path}: {result.stderr.strip()}")
    output = (result.stdout or "").strip()
    if "are:" in output:
        return output.rsplit("are:", 1)[1].split()
    if "is architecture:" in output:
        return output.rsplit("is architecture:", 1)[1].split()
    raise RuntimeError(f"could not parse lipo output for {path}: {output!r}")


def arm64_minos_values(path):
    """Return the minos values reported for the arm64 slice(s) of a Mach-O."""
    result = subprocess.run(
        ["/usr/bin/otool", "-l", str(path)],
        capture_output=True, text=True, timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(f"otool failed for {path}: {result.stderr.strip()}")
    values = []
    current_arch = None
    want_version = False
    for line in result.stdout.splitlines():
        header = re.match(r"^.+ \(architecture ([^)]+)\):\s*$", line)
        if header:
            current_arch = header.group(1)
            want_version = False
            continue
        if current_arch not in (None, "arm64"):
            continue
        minos = re.match(r"^\s+minos\s+(\S+)\s*$", line)
        if minos:
            values.append(minos.group(1))
            continue
        if "LC_VERSION_MIN_MACOSX" in line:
            want_version = True
            continue
        if want_version:
            version = re.match(r"^\s+version\s+(\S+)\s*$", line)
            if version:
                values.append(version.group(1))
                want_version = False
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("app", help="Path to the built .app bundle")
    parser.add_argument(
        "--min-macos", default="15.0",
        help="Declared minimum macOS version (default: 15.0)",
    )
    args = parser.parse_args()

    app = Path(args.app)
    if not app.is_dir():
        print(f"error: app bundle not found: {app}", file=sys.stderr)
        return 1
    floor = version_tuple(args.min_macos)

    errors = []
    plist_path = app / "Contents" / "Info.plist"
    try:
        with plist_path.open("rb") as handle:
            info = plistlib.load(handle)
    except Exception as exc:
        print(f"error: could not read {plist_path}: {exc}", file=sys.stderr)
        return 1

    declared = info.get("LSMinimumSystemVersion")
    if declared is None or version_tuple(declared) != floor:
        errors.append(
            f"LSMinimumSystemVersion is {declared!r}, expected {args.min_macos!r}"
        )

    executable_name = info.get("CFBundleExecutable", "")
    executable = app / "Contents" / "MacOS" / executable_name
    if not executable_name or not executable.is_file():
        errors.append(f"main executable not found: {executable}")
        executable = None

    checked = set()
    macho_count = 0
    for path in sorted(app.rglob("*")):
        if not path.is_file():
            continue
        resolved = path.resolve()
        if resolved in checked:
            continue
        checked.add(resolved)
        if not is_macho(resolved):
            continue
        macho_count += 1
        try:
            archs = architectures(resolved)
        except Exception as exc:
            errors.append(str(exc))
            continue
        if "arm64" not in archs:
            errors.append(f"{resolved} has no arm64 slice (found: {', '.join(archs)})")
            continue
        if executable is not None and resolved == executable.resolve() and archs != ["arm64"]:
            errors.append(
                f"main executable must be arm64-only (found: {', '.join(archs)})"
            )
        try:
            for minos in arm64_minos_values(resolved):
                if version_tuple(minos) > floor:
                    errors.append(
                        f"{resolved} arm64 slice requires macOS {minos} "
                        f"(declared minimum is {args.min_macos})"
                    )
                    break
        except Exception as exc:
            errors.append(str(exc))

    if errors:
        print(f"macOS bundle check FAILED for {app}:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1
    print(
        f"macOS bundle check passed: {macho_count} Mach-O file(s), "
        f"arm64 slices require macOS <= {args.min_macos}, "
        f"LSMinimumSystemVersion={declared}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
