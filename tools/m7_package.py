#!/usr/bin/env python3
"""Create and verify a signed M7 update archive using OpenSSL."""

import argparse
from itertools import islice
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory


PAYLOAD = "payload.tar"
SIGNATURE = "payload.tar.sig"
INFORMATION = "information.txt"
FIRMWARE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,95}\.bin")
OPENSSL_SIGN = ("openssl", "dgst", "-sha256", "-sigopt", "rsa_padding_mode:pkcs1")


def write_tar(output, entries):
    with tarfile.open(output, "w", format=tarfile.USTAR_FORMAT) as archive:
        for name, source in entries:
            with source.open("rb") as data:
                file_stat = os.fstat(data.fileno())
                if not stat.S_ISREG(file_stat.st_mode) or file_stat.st_size <= 0:
                    raise ValueError(f"Expected a nonempty regular file: {source}")
                entry = tarfile.TarInfo(name)
                entry.size = file_stat.st_size
                archive.addfile(entry, data)


def pack(firmware, information, private_key, package):
    if not FIRMWARE_NAME.fullmatch(firmware.name):
        raise ValueError("Expected an ASCII firmware filename ending in .bin (max 100 characters)")
    if private_key.samefile(firmware) or private_key.samefile(information):
        raise ValueError("The signing key file cannot be a firmware or information input")
    with TemporaryDirectory(dir=package.parent, prefix=".m7-package-") as workspace:
        staging = Path(workspace)
        payload = staging / PAYLOAD
        signature = staging / SIGNATURE
        write_tar(payload, [(firmware.name, firmware), (INFORMATION, information)])
        subprocess.run(
            [*OPENSSL_SIGN, "-sign", private_key.absolute(), "-out", signature, payload],
            check=True,
        )
        temporary_package = staging / "package.tar"
        write_tar(temporary_package, [(PAYLOAD, payload), (SIGNATURE, signature)])
        # Publish the complete file while refusing to replace an existing release.
        os.link(temporary_package, package)
    print(f"Created {package}")


def two_regular_members(archive):
    members = list(islice(archive, 3))
    if len(members) != 2 or any(
        entry.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or entry.size <= 0
        for entry in members
    ):
        raise ValueError("Expected exactly two nonempty regular files in the TAR")
    return members


def verify(package, public_key):
    with TemporaryDirectory(prefix="m7-verify-") as workspace:
        staging = Path(workspace)
        with tarfile.open(package, "r:") as archive:
            members = two_regular_members(archive)
            if {entry.name for entry in members} != {PAYLOAD, SIGNATURE}:
                raise ValueError(f"Expected {PAYLOAD} and {SIGNATURE}")
            for entry in members:
                with archive.extractfile(entry) as source, (staging / entry.name).open("wb") as output:
                    shutil.copyfileobj(source, output)

        payload = staging / PAYLOAD
        subprocess.run(
            [*OPENSSL_SIGN, "-verify", public_key.absolute(), "-signature", staging / SIGNATURE, payload],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        with tarfile.open(payload, "r:") as archive:
            names = {entry.name for entry in two_regular_members(archive)}
            firmware_names = names - {INFORMATION}
            if INFORMATION not in names or len(firmware_names) != 1:
                raise ValueError("Expected one firmware .bin and information.txt")
            firmware = firmware_names.pop()
            if not FIRMWARE_NAME.fullmatch(firmware):
                raise ValueError("Invalid firmware filename in the signed payload")
    print(f"Verified OK: {firmware}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    pack_args = commands.add_parser("pack", help="create a signed update TAR")
    for name in ("firmware", "information", "private_key", "package"):
        pack_args.add_argument(name, type=Path)
    verify_args = commands.add_parser("verify", help="verify using a trusted RSA public key")
    for name in ("package", "public_key"):
        verify_args.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "pack":
            pack(args.firmware, args.information, args.private_key, args.package)
        else:
            verify(args.package, args.public_key)
    except subprocess.CalledProcessError:
        operation = "signing" if args.command == "pack" else "signature verification"
        print(f"error: OpenSSL {operation} failed", file=sys.stderr)
        return 1
    except (OSError, tarfile.TarError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
