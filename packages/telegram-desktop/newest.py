"""Find the newest stable Telegram for Linux and prove that Telegram signed it.

Telegram does not sign the archive that it offers for download. It signs the package that
the app downloads to update itself. This script verifies that package, and then compares each
file in the archive with the signed one.

Usage: newest.py FOLDER PINNED-VERSION. It prints "version path sha256 signed-epoch", or only the
version when it is the pinned one.

The format is the one in core/update_verify.cpp of github.com/telegramdesktop/tdesktop: a root
key signs a list of keys, and a stable package needs a signature by one key of each group.
"""

import base64
import hashlib
import json
import lzma
import struct
import subprocess
import sys
import tarfile
import time
from pathlib import Path

SITE = "https://td.telegram.org"
# The feed number is AutoUpdateVersion() in platform/linux/update_install_linux.h.
FEED = f"{SITE}/current6"
# An older key list can hold a key that was revoked later. Raise this with each new list.
OLDEST_KEY_LIST = 2
MAX_AGE_DAYS = 45
STABLE, LINUX, X64 = 0, 2, 1
MAX_UNPACKED = 1 << 30
ROOT_KEY = Path(__file__).with_name("root-public.pem")


def die(message: str) -> None:
    sys.exit(f"error: telegram-desktop: {message}")


def fetch(url: str, target: Path) -> bytes:
    command = ["curl", "--fail", "--silent", "--show-error", "--location", "--proto", "=https"]
    if subprocess.run([*command, "--tlsv1.2", "--output", str(target), url], check=False).returncode:
        die(f"could not download {url}")
    return target.read_bytes()


def openssl(work: Path, arguments: list[str], key: bytes, message: bytes, signature: bytes) -> bool:
    """Run one signature check of openssl over files in `work`."""
    for name, data in (("key", key), ("message", message), ("signature", signature)):
        (work / name).write_bytes(data)
    done = subprocess.run(["openssl", *arguments], cwd=work, capture_output=True, check=False)
    return done.returncode == 0


def verify_ed25519(work: Path, pem: bytes, message: bytes, signature: bytes) -> bool:
    if len(signature) != 64:
        return False
    arguments = ["pkeyutl", "-verify", "-pubin", "-inkey", "key", "-rawin", "-in", "message"]
    return openssl(work, [*arguments, "-sigfile", "signature"], pem, message, signature)


def verify_es256(work: Path, pem: bytes, message: bytes, signature: bytes) -> bool:
    if len(signature) != 64:
        return False

    def integer(raw: bytes) -> bytes:
        raw = raw.lstrip(b"\0") or b"\0"
        raw = b"\0" + raw if raw[0] & 0x80 else raw
        return b"\x02" + bytes([len(raw)]) + raw

    body = integer(signature[:32]) + integer(signature[32:])
    der = b"\x30" + bytes([len(body)]) + body
    arguments = ["dgst", "-sha256", "-verify", "key", "-signature", "signature", "message"]
    return openssl(work, arguments, pem, message, der)


def verify_with(work: Path, key: dict, message: bytes, signature: bytes) -> bool:
    """Check a signature with a key of the signed list."""

    def number(name: str) -> bytes:
        raw = base64.urlsafe_b64decode(key[name] + "=" * (-len(key[name]) % 4))
        if len(raw) != 32:
            die(f"the key {key['id']} has a wrong size")
        return raw

    def pem(der: bytes) -> bytes:
        text = base64.encodebytes(der)
        return b"-----BEGIN PUBLIC KEY-----\n" + text + b"-----END PUBLIC KEY-----\n"

    if key["alg"] == "Ed25519":
        prefix = bytes.fromhex("302a300506032b6570032100")
        return verify_ed25519(work, pem(prefix + number("x")), message, signature)
    if key["alg"] == "ES256" and key["crv"] == "P-256":
        prefix = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d03010703420004")
        return verify_es256(work, pem(prefix + number("x") + number("y")), message, signature)
    return False


class Reader:
    """Read little-endian fields and refuse to read past the end."""

    def __init__(self, data: bytes, order: str = "<") -> None:
        self.data, self.order, self.offset = data, order, 0

    def take(self, size: int) -> bytes:
        if size < 0 or self.offset + size > len(self.data):
            die("the package is cut short")
        self.offset += size
        return self.data[self.offset - size : self.offset]

    def number(self, code: str) -> int:
        return struct.unpack(self.order + code, self.take(struct.calcsize(code)))[0]

    def block(self, limit: int) -> bytes:
        size = self.number("I")
        if not 0 < size <= limit:
            die("a field of the package has a wrong size")
        return self.take(size)


def verified_payload(work: Path, data: bytes, root: bytes, want: int, now: int) -> tuple[bytes, int]:
    """Return the payload and the day of signing, after all signatures are verified."""
    reader = Reader(data)
    if reader.take(4) != b"TDUP" or reader.number("I") != 2:
        die("the package has an unknown format")
    if (reader.number("B"), reader.number("B"), reader.number("B")) != (STABLE, LINUX, X64):
        die("the package is not the stable one for Linux")
    version, created = reader.number("Q"), reader.number("Q")
    listed = reader.block(256 * 1024)
    signed_region = data[: reader.offset]
    list_signature = reader.block(256)
    signatures = [(reader.block(64), reader.block(512)) for _ in range(min(reader.number("I"), 16))]
    payload = reader.block(1 << 30)
    if reader.offset != len(data):
        die("the package has extra data at its end")

    if not verify_ed25519(work, root, listed, list_signature):
        die("the key list is not signed by the root key")
    keys = json.loads(listed)
    if keys["format"] != 1 or keys["manifest_version"] < OLDEST_KEY_LIST:
        die("the key list is older than the known one")
    if keys["expires"] <= now:
        die("the key list has expired")
    if keys["manifest_version"] > OLDEST_KEY_LIST:
        print(f"note: raise OLDEST_KEY_LIST to {keys['manifest_version']} in {__file__}", file=sys.stderr)

    message = signed_region + hashlib.sha256(payload).digest()
    usable = {
        key["id"]: key
        for key in keys["keys"]
        if key["id"] not in keys["revoked"] and not 0 < key.get("expires", 0) <= now
    }
    groups = keys["channels"]["stable"]
    if not groups or not all(groups):
        die("the key list names no key for stable versions")
    for group in groups:
        if not any(
            name.decode("latin-1") == wanted and verify_with(work, usable[wanted], message, signature)
            for wanted in group
            if wanted in usable
            for name, signature in signatures
        ):
            die("a required signature is missing or wrong")
    # The lower half counts test builds and is zero in a stable version.
    if version != want << 32:
        die(f"the signed version is {version >> 32} and the feed offers {want}")
    if created > now + 86400:
        die("the package is dated in the future")
    if created < now - MAX_AGE_DAYS * 86400:
        die(f"the package is out of date (signed {time.strftime('%F', time.gmtime(created))})")
    return payload, created


def signed_files(payload: bytes, want: int) -> dict[str, str]:
    """Return the SHA-256 checksum of each file in a verified payload."""
    size = struct.unpack("<i", payload[:4])[0]
    if not 0 < size <= MAX_UNPACKED:
        die("the signed files have a wrong size")
    unpacker = lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
    unpacked = unpacker.decompress(payload[4:], max_length=size + 1)
    if len(unpacked) != size or not unpacker.eof or unpacker.unused_data:
        die("the signed files cannot be unpacked")
    reader = Reader(unpacked, ">")
    if reader.number("I") != want:
        die("the signed files belong to another version")
    files = {}
    for _ in range(reader.number("I")):
        name = reader.take(reader.number("I")).decode("utf-16-be")
        length = reader.number("I")
        stored = reader.number("I")
        content = reader.take(0 if stored == 0xFFFFFFFF else stored)
        if len(content) != length:
            die("a signed file has a wrong size")
        files[name] = hashlib.sha256(content).hexdigest() + (" x" if reader.number("B") else " -")
    if reader.offset != len(unpacked):
        die("the signed files have extra data at their end")
    return files


def archive_files(path: Path) -> dict[str, str]:
    """Return the same table for the public archive, which holds one folder, Telegram."""
    files = {}
    with tarfile.open(path) as archive:
        for member in archive:
            if member.isdir():
                continue
            if not member.isreg() or not member.name.startswith("Telegram/"):
                die(f"the archive holds an unexpected entry: {member.name}")
            source = archive.extractfile(member)
            checksum = hashlib.file_digest(source, "sha256").hexdigest()
            files[member.name.removeprefix("Telegram/")] = checksum + (" x" if member.mode & 0o100 else " -")
    return files


def main() -> None:
    work, pinned = Path(sys.argv[1]), sys.argv[2]
    now = int(time.time())
    feed = json.loads(fetch(FEED, work / "feed"))["linux"]["stable"]
    number = int(feed["released"])
    version = f"{number // 1000000}.{number // 1000 % 1000}.{number % 1000}"
    if version == pinned:
        print(version)
        return
    package = fetch(f"{SITE}/linux-x64/td-update-linux-x64-{number}", work / "update")
    payload, created = verified_payload(work, package, ROOT_KEY.read_bytes(), number, now)
    signed = signed_files(payload, number)

    path = f"linux-x64/td-setup-linux-x64-{version}.tar.xz"
    archive = work / "archive"
    checksum = hashlib.sha256(fetch(f"{SITE}/{path}", archive)).hexdigest()
    if archive_files(archive) != signed:
        die("the files in the archive differ from the signed ones")
    print(version, path, checksum, created)


if __name__ == "__main__":
    main()
