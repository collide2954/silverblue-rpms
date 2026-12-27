"""Prove that newest.py refuses altered statements and snaps. test.sh runs this file.

The test signs small statements with throwaway keys and changes one thing in each case.
"""

import base64
import contextlib
import hashlib
import importlib.util
import io
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

spec = importlib.util.spec_from_file_location("newest", Path(__file__).with_name("newest.py"))
newest = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True
spec.loader.exec_module(newest)

NOW = int(time.time())
DAY = 86400
SNAP = b"a small snap"


def moment(seconds: int) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S.123456Z", time.gmtime(seconds))


def wrap(tag: int, content: bytes) -> bytes:
    size = len(content)
    length = bytes([size]) if size < 192 else bytes([((size - 192) >> 8) + 192, (size - 192) & 0xFF])
    return b"\x01" + bytes([0xC0 | tag]) + length + content


def big_number(value: int) -> bytes:
    return value.bit_length().to_bytes(2, "big") + value.to_bytes((value.bit_length() + 7) // 8, "big")


class Key:
    """A throwaway RSA key in the format of the store."""

    def __init__(self, folder: Path, name: str) -> None:
        self.path = folder / f"{name}.pem"
        self.run("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(self.path))
        text = self.run("rsa", "-in", str(self.path), "-noout", "-modulus").decode()
        modulus = int(re.search(r"Modulus=([0-9A-F]+)", text)[1], 16)
        data = wrap(6, b"\x04" + bytes(4) + b"\x01" + big_number(modulus) + big_number(65537))
        self.body = base64.encodebytes(data).strip()
        self.name = base64.urlsafe_b64encode(hashlib.sha3_384(data).digest()).decode()

    @staticmethod
    def run(*arguments: str) -> bytes:
        return subprocess.run(["openssl", *arguments], check=True, capture_output=True).stdout

    def sign(self, content: bytes, algorithm: str = "sha512") -> bytes:
        number = {"sha512": 10, "sha256": 8}[algorithm]
        hashed = b"\x04\x00\x01" + bytes([number]) + b"\x00\x06\x05\x02" + NOW.to_bytes(4, "big")
        file = self.path.with_suffix(".message")
        file.write_bytes(content + hashed + b"\x04\xff" + len(hashed).to_bytes(4, "big"))
        value = int.from_bytes(self.run("dgst", f"-{algorithm}", "-sign", str(self.path), str(file)), "big")
        return base64.encodebytes(wrap(2, hashed + b"\x00\x00\x00\x00" + big_number(value))).strip()


def statement(key: Key, headers: dict, body: bytes = b"", algorithm: str = "sha512") -> bytes:
    content = "\n".join(f"{name}: {value}" for name, value in headers.items()).encode()
    if body:
        content += b"\n\n" + body
    return content + b"\n\n" + key.sign(content, algorithm) + b"\n"


def key_headers(key: Key, signer: Key, name: str) -> dict:
    return {
        "type": "account-key",
        "authority-id": "canonical",
        "public-key-sha3-384": key.name,
        "account-id": "canonical",
        "name": name,
        "since": moment(NOW - 900 * DAY),
        "body-length": len(key.body),
        "sign-key-sha3-384": signer.name,
    }


def main() -> None:
    failed = False
    with tempfile.TemporaryDirectory() as folder_name:
        folder = Path(folder_name)
        root, store, attacker = (Key(folder, name) for name in ("root", "store", "attacker"))
        root_file = statement(root, key_headers(root, root, "root"), root.body)
        newest.ROOT_KEY, newest.ROOT_NAME = folder / "root-key.txt", root.name
        newest.CACHE = folder / "cache"
        checksum = hashlib.sha3_384(SNAP).hexdigest()

        def run(
            *,
            signer: Key = store,
            store_signer: Key = root,
            sent_key: Key = store,
            root_text: bytes = root_file,
            store_change: dict | None = None,
            change: dict | None = None,
            algorithm: str = "sha512",
            edit=lambda raw: raw,
            snap: bytes = SNAP,
            offers: int = 1,
            version: str = "5.3.1",
            pinned: str = "",
        ) -> str:
            newest.ROOT_KEY.write_bytes(root_text)
            for file in newest.CACHE.glob("*"):
                file.unlink()
            revision = {
                "type": "snap-revision",
                "authority-id": "canonical",
                "snap-sha3-384": base64.urlsafe_b64encode(bytes.fromhex(checksum)).decode(),
                "developer-id": newest.PUBLISHER,
                "snap-id": newest.SNAP,
                "snap-revision": 7,
                "snap-size": len(SNAP),
                "timestamp": moment(NOW - DAY),
                "sign-key-sha3-384": store.name,
            }
            offer = {
                "channel": {"architecture": "amd64", "track": "latest", "risk": "stable"},
                "download": {"sha3-384": checksum},
                "revision": 7,
                "version": version,
            }
            edge = {**offer, "channel": {**offer["channel"], "risk": "edge"}, "version": "9.9.9"}
            store_headers = {**key_headers(sent_key, root, "store"), **(store_change or {})}
            answers = {
                "/snaps/info/": json.dumps({"channel-map": [edge, *[offer] * offers]}).encode(),
                "/assertions/snap-revision/": edit(
                    statement(signer, {**revision, **(change or {})}, algorithm=algorithm)
                ),
                "/assertions/account-key/": statement(store_signer, store_headers, sent_key.body),
                "/snaps/download/": snap,
            }

            def fetch(url: str, target: Path, *_: str) -> None:
                target.write_bytes(next(data for part, data in answers.items() if part in url))

            newest.fetch = fetch
            work = folder / "work"
            work.mkdir(exist_ok=True)
            sys.argv = ["newest.py", str(work), pinned]
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                newest.main()
            return output.getvalue().strip()

        def accepts(name: str, want: str, **case: object) -> None:
            nonlocal failed
            try:
                got = run(**case)
            except SystemExit as error:
                got = str(error)
            good = got == want
            failed |= not good
            print(f"ok    blender: {name}" if good else f"FAIL  blender: {name}: {got}")

        def refuses(name: str, message: str, **case: object) -> None:
            nonlocal failed
            try:
                got = "accepted " + run(**case)
            except SystemExit as error:
                got = str(error)
            good = message in got and not got.startswith("accepted") and not list(newest.CACHE.glob("*.snap"))
            failed |= not good
            print(f"ok    blender: {name}" if good else f"FAIL  blender: {name}: {got}")

        path = f"api/v1/snaps/download/{newest.SNAP}_7.snap"
        accepts("a signed snap", f"5.3.1 {path} {hashlib.sha256(SNAP).hexdigest()} {NOW - DAY}")
        accepts("the pinned version", "5.3.1", pinned="5.3.1", signer=attacker)
        refuses("altered snap", "does not match the signed checksum", snap=b"a small trap")
        refuses("snap with another size", "does not match the signed checksum", change={"snap-size": 5})
        refuses(
            "statement changed after signing",
            "a signature of the store is not valid",
            edit=lambda raw: raw.replace(b"snap-revision: 7", b"snap-revision: 8"),
        )
        refuses("statement signed by another key", "a signature of the store is not valid", signer=attacker)
        refuses("key of the store signed by another key", "signature of the store is not valid", store_signer=attacker)
        refuses("another key under the name of the store", "another key than", sent_key=attacker, signer=attacker,
                store_change={"public-key-sha3-384": store.name})
        refuses("key of another account", "another account-id", store_change={"account-id": "somebody"})
        refuses("expired key of the store", "has expired", store_change={"until": moment(NOW - DAY)})
        own_root = statement(attacker, key_headers(attacker, attacker, "root"), attacker.body)
        refuses("root key replaced", "holds another key", root_text=own_root, store_signer=attacker)
        refuses("snap of another publisher", "another developer-id", change={"developer-id": "somebody"})
        refuses("another app", "another snap-id", change={"snap-id": "something"})
        refuses("statement about another file", "another snap-sha3-384", change={"snap-sha3-384": "x"})
        refuses("statement of another kind", "another type", change={"type": "snap-build"})
        refuses("statement from the future", "dated in the future", change={"timestamp": moment(NOW + 3 * DAY)})
        refuses("weak digest", "does not use RSA with SHA-512", algorithm="sha256")
        refuses("statement with a header twice", "unknown form", edit=lambda raw: b"type: x\n" + raw)
        refuses("signature that is cut short", "of the store", edit=lambda raw: raw[:-40])
        refuses("no stable version", "does not name one stable version", offers=0)
        refuses("version that holds a path", "unknown form", version="../5.3.1")
    sys.exit(failed)


if __name__ == "__main__":
    main()
