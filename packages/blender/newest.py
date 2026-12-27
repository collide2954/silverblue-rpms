"""Find the newest stable Blender of the Blender Foundation and prove that the Snap store signed it.

blender.org lists a checksum for each download and does not sign it. The Blender Foundation also
publishes its program files on the Snap store, as a verified publisher. The store signs a statement
with the checksum of each snap and the account that uploaded it. A key of the store signs that
statement, and the root key in root-key.txt signs the key of the store.

Usage: newest.py FOLDER PINNED-VERSION. It prints "version path sha256 signed-epoch", or only the
version when it is the pinned one. The snap stays in cache/, where build.sh looks for it.

The format is the one in asserts/ of github.com/canonical/snapd: a statement has headers, sometimes
a body, and an OpenPGP signature.
"""

import base64
import binascii
import calendar
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import NamedTuple

SITE = "https://api.snapcraft.io"
# The statement "account" of the store names this account "Blender Foundation", with the
# username "blenderfoundation" and the validation "verified".
PUBLISHER = "IEzHQPsJJcDJXVbfCdg5mh4cfFs7Xmhq"
SNAP = "ZWyHJJiPBBfMKpaaKKrpSgAcupWkHWPz"
ROOT_KEY = Path(__file__).with_name("root-key.txt")
# The name of a key is its SHA3-384 checksum, so another key cannot have this name.
ROOT_NAME = "-CvQKAwRQ5h3Ffn10FILJoEZUXOv6km9FwA80-Rcj-f-6jadQ89VRswHNiEB9Lxk"
CACHE = Path(__file__).resolve().parents[2] / "cache"
RSA, SHA512 = 1, 10


def die(message: str) -> None:
    sys.exit(f"error: blender: {message}")


def fetch(url: str, target: Path, *headers: str) -> None:
    command = ["curl", "--fail", "--silent", "--show-error", "--location", "--proto", "=https", "--tlsv1.2"]
    for header in headers:
        command += ["--header", header]
    if subprocess.run([*command, "--output", str(target), url], check=False).returncode:
        die(f"could not download {url}")


class Statement(NamedTuple):
    headers: dict
    body: bytes
    content: bytes
    signature: bytes


def read_statement(raw: bytes) -> Statement:
    content, _, signature = raw.rstrip(b"\n").rpartition(b"\n\n")
    head, _, body = content.partition(b"\n\n")
    headers: dict = {}
    for line in head.decode().split("\n"):
        name, colon, value = line.partition(": ")
        if not colon or name in headers:
            die("a statement of the store has an unknown form")
        headers[name] = value
    if int(headers.get("body-length", "0")) != len(body):
        die("a statement of the store has a wrong length")
    return Statement(headers, body, content, signature)


class Reader:
    """Read the parts of an OpenPGP packet and refuse to read past the end."""

    def __init__(self, data: bytes) -> None:
        self.data, self.offset = data, 0

    def take(self, size: int) -> bytes:
        if self.offset + size > len(self.data):
            die("a signature or key of the store is cut short")
        self.offset += size
        return self.data[self.offset - size : self.offset]

    def number(self, size: int) -> int:
        return int.from_bytes(self.take(size), "big")

    def big_number(self) -> bytes:
        return self.take((self.number(2) + 7) // 8)

    def end(self) -> None:
        if self.offset != len(self.data):
            die("a signature or key of the store has extra data")


def packet(text: bytes, tag: int) -> tuple[bytes, bytes]:
    """Return the decoded text and the content of its only packet."""
    try:
        data = base64.b64decode(text.replace(b"\n", b""), validate=True)
    except binascii.Error:
        die("a signature or key of the store is not readable")
    reader = Reader(data)
    if reader.number(1) != 1 or reader.number(1) != 0xC0 | tag:
        die("a signature or key of the store has an unknown format")
    size = reader.number(1)
    if 192 <= size < 224:
        size = ((size - 192) << 8) + reader.number(1) + 192
    elif size >= 224:
        die("a signature or key of the store has an unknown size")
    content = reader.take(size)
    reader.end()
    return data, content


def read_key(text: bytes) -> tuple[str, bytes]:
    """Return the name of an RSA key and the key in the format of openssl."""
    data, content = packet(text, 6)
    reader = Reader(content)
    version = reader.number(1)
    reader.take(4)  # the date of the key
    if version != 4 or reader.number(1) != RSA:
        die("a key of the store is not an RSA key")
    modulus, exponent = reader.big_number(), reader.big_number()
    reader.end()

    def item(tag: int, value: bytes) -> bytes:
        size = len(value)
        length = bytes([size]) if size < 128 else b"\x82" + size.to_bytes(2, "big")
        return bytes([tag]) + length + value

    numbers = b"".join(item(2, b"\0" + value if value[0] & 0x80 else value) for value in (modulus, exponent))
    algorithm = bytes.fromhex("300d06092a864886f70d0101010500")
    name = base64.urlsafe_b64encode(hashlib.sha3_384(data).digest()).decode()
    return name, item(0x30, algorithm + item(3, b"\0" + item(0x30, numbers)))


def verify(work: Path, key: bytes, statement: Statement) -> None:
    """Refuse a statement without a good signature by the key."""
    _, content = packet(statement.signature, 2)
    reader = Reader(content)
    # Version 4, a signature over plain data.
    if reader.take(2) != b"\x04\x00" or reader.number(1) != RSA or reader.number(1) != SHA512:
        die("a signature of the store does not use RSA with SHA-512")
    reader.take(reader.number(2))
    hashed = content[: reader.offset]
    reader.take(reader.number(2))
    reader.take(2)
    signature = reader.big_number()
    reader.end()
    message = statement.content + hashed + b"\x04\xff" + len(hashed).to_bytes(4, "big")
    size = int(re.search(r"\((\d+) bit", openssl(work, key, "pkey", "-pubin", "-inform", "DER", "-text", "-noout"))[1])
    (work / "message").write_bytes(message)
    (work / "signature").write_bytes(signature.rjust(size // 8, b"\0"))
    arguments = ["dgst", "-sha512", "-keyform", "DER", "-verify", "key", "-signature", "signature", "message"]
    if openssl(work, key, *arguments).strip() != "Verified OK":
        die("a signature of the store is not valid")


def openssl(work: Path, key: bytes, *arguments: str) -> str:
    (work / "key").write_bytes(key)
    if arguments[0] == "pkey":
        arguments = (*arguments, "-in", "key")
    return subprocess.run(["openssl", *arguments], cwd=work, capture_output=True, check=False, text=True).stdout


def seconds(moment: str) -> int:
    return calendar.timegm(time.strptime(moment.partition(".")[0].rstrip("Z"), "%Y-%m-%dT%H:%M:%S"))


def expect(statement: Statement, **headers: str) -> None:
    for name, value in headers.items():
        header = name.replace("_", "-")
        if statement.headers.get(header) != value:
            die(f"a statement of the store has another {header} than expected")


def store_key(work: Path, name: str) -> bytes:
    """Return the key of the store, after the root key has confirmed it."""
    root = read_statement(ROOT_KEY.read_bytes())
    root_name, root_key = read_key(root.body)
    if root_name != ROOT_NAME:
        die("root-key.txt holds another key")
    if not re.fullmatch(r"[A-Za-z0-9_-]{64}", name):
        die("the store names no key")
    fetch(f"{SITE}/v2/assertions/account-key/{name}", work / "store-key", "Accept: application/x.ubuntu.assertion")
    statement = read_statement((work / "store-key").read_bytes())
    verify(work, root_key, statement)
    expect(statement, type="account-key", authority_id="canonical", account_id="canonical")
    expect(statement, public_key_sha3_384=name, sign_key_sha3_384=ROOT_NAME)
    if "until" in statement.headers and seconds(statement.headers["until"]) < time.time():
        die("the key of the store has expired")
    found, key = read_key(statement.body)
    if found != name:
        die("the store sent another key than the one it names")
    return key


def signed_snap(work: Path, checksum: str) -> tuple[int, int]:
    """Return the size of the snap and the second of the statement, after its signature is verified."""
    name = base64.urlsafe_b64encode(bytes.fromhex(checksum)).decode()
    fetch(f"{SITE}/v2/assertions/snap-revision/{name}", work / "revision", "Accept: application/x.ubuntu.assertion")
    statement = read_statement((work / "revision").read_bytes())
    verify(work, store_key(work, statement.headers.get("sign-key-sha3-384", "")), statement)
    expect(statement, type="snap-revision", authority_id="canonical", snap_sha3_384=name)
    expect(statement, snap_id=SNAP, developer_id=PUBLISHER)
    signed = seconds(statement.headers["timestamp"])
    if signed > time.time() + 86400:
        die("the statement about the snap is dated in the future")
    return int(statement.headers["snap-size"]), signed


def digest(file: Path, algorithm: str) -> str:
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def main() -> None:
    work, pinned = Path(sys.argv[1]), sys.argv[2]
    query = f"{SITE}/v2/snaps/info/blender?architecture=amd64&fields=version,revision,download"
    fetch(query, work / "info", "Snap-Device-Series: 16")
    # This answer is not signed. The build compares the version with the one inside the snap.
    offers = [
        offer
        for offer in json.loads((work / "info").read_text())["channel-map"]
        if (offer["channel"]["track"], offer["channel"]["risk"]) == ("latest", "stable")
        and offer["channel"]["architecture"] == "amd64"
    ]
    if len(offers) != 1:
        die("the store does not name one stable version")
    version, checksum = offers[0]["version"], offers[0]["download"]["sha3-384"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version) or not re.fullmatch(r"[0-9a-f]{96}", checksum):
        die("the answer of the store has an unknown form")
    if version == pinned:
        print(version)
        return
    size, signed = signed_snap(work, checksum)
    path = f"api/v1/snaps/download/{SNAP}_{int(offers[0]['revision'])}.snap"
    snap, part = CACHE / f"blender-{version}.snap", CACHE / f"blender-{version}.snap.part"
    if not snap.exists():
        CACHE.mkdir(exist_ok=True)
        fetch(f"{SITE}/{path}", part)
        part.rename(snap)
    if snap.stat().st_size != size or digest(snap, "sha3_384") != checksum:
        snap.unlink()
        die("the snap does not match the signed checksum")
    print(version, path, digest(snap, "sha256"), signed)


if __name__ == "__main__":
    main()
