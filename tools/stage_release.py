#!/usr/bin/env python3
"""Check approved release files and optionally create a dyTools draft."""

import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


REPO = "mrdylee/dyTools"
PRODUCTS = {"dynote": "Dynote", "dyats": "Dy ATS", "dynsight": "Dynsight"}
VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}(?:-[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*)?")
ATS_PREVIEW = re.compile(r"0\.1\.0-preview\.([1-9][0-9]*\.[1-9][0-9]*)")


def asset_pattern(product, version):
    escaped = re.escape(version)
    if product == "dynote":
        return rf"Dynote-{escaped}-(?:windows-x64-Setup\.exe|windows-x64\.zip|macos-(?:arm64|x64)\.(?:dmg|zip))"
    if product == "dyats":
        preview = ATS_PREVIEW.fullmatch(version)
        suffix = re.escape(preview[1]) if preview else escaped
        return rf"ATS-amd64-Setup-{suffix}\.exe"
    return rf"(?:dynsight-{escaped}(?:-(?:macos|windows|wsl))?|c-relation-explorer-{escaped})\.vsix"


def stage(args, directory):
    if not VERSION.fullmatch(args.version):
        raise ValueError("Use a version such as 1.2.3 or 1.2.3-beta.1 without a leading v.")
    expected = {}
    for line in args.checksums.read_text(encoding="utf-8-sig").splitlines():
        match = re.fullmatch(r"([0-9a-fA-F]{64}) [ *]([A-Za-z0-9_.-]+)", line)
        if not match or match[2] in expected:
            raise ValueError("Use SHA-256 checksum lines with one unique file name per line.")
        expected[match[2]] = match[1].lower()

    names = [asset.name for asset in args.assets]
    if len(set(names)) != len(names) or set(names) != expected.keys():
        raise ValueError("List the same files exactly once in the checksum file and on the command line.")

    pattern = asset_pattern(args.product, args.version)
    for asset in args.assets:
        if not re.fullmatch(pattern, asset.name):
            raise ValueError(f"Unexpected file name for this product and version: {asset.name}")
        if asset.is_symlink() or not asset.is_file() or not 0 < asset.stat().st_size < 2**31:
            raise ValueError(f"Expected a regular nonempty file under 2 GiB: {asset.name}")
        staged = directory / asset.name
        shutil.copyfile(asset, staged)
        with staged.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != expected[asset.name] or not 0 < staged.stat().st_size < 2**31:
            raise ValueError(f"SHA-256 mismatch or invalid size: {asset.name}")

    notes = args.notes.read_text(encoding="utf-8-sig")
    if not notes.strip():
        raise ValueError("Provide reviewed public release notes.")
    (directory / "notes.md").write_text(notes, encoding="utf-8")
    (directory / "SHA256SUMS.txt").write_text(
        "".join(f"{expected[name]}  {name}\n" for name in sorted(names)), encoding="ascii"
    )
    return sorted(names) + ["SHA256SUMS.txt"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=PRODUCTS)
    parser.add_argument("version")
    parser.add_argument("assets", nargs="+", type=Path)
    parser.add_argument("--checksums", required=True, type=Path, help="Approved SHA-256 manifest")
    parser.add_argument("--notes", required=True, type=Path, help="Reviewed public release notes")
    parser.add_argument("--test-release", action="store_true", help="Use the public prelease channel")
    parser.add_argument("--create-draft", action="store_true", help="Create an unpublished GitHub release")
    args = parser.parse_intermixed_args()

    try:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            names = stage(args, directory)
            tag = f"{args.product}-v{args.version}"
            title = f"{PRODUCTS[args.product]} v{args.version}"
            if args.test_release:
                tag = f"prelease-{tag}"
                title += " (테스트)"
            print(f"{REPO} {tag}: {', '.join(names)}", flush=True)
            if args.create_draft:
                command = [
                    "gh", "release", "create", tag, *(str(directory / name) for name in names),
                    "--repo", REPO, "--target", "main", "--draft", "--latest=false",
                    "--title", title,
                    "--notes-file", str(directory / "notes.md"),
                ]
                if args.test_release or "-" in args.version:
                    command.append("--prerelease")
                subprocess.run(command, check=True)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
