"""Prove that newest.py refuses altered packages. test.sh runs this file.

The test signs a small package with throwaway keys and changes one thing in each case.
"""

import base64
import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import lzma
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

spec = importlib.util.spec_from_file_location("newest", Path(__file__).with_name("newest.py"))
newest = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True
spec.loader.exec_module(newest)

NOW = int(time.time())
DAY = 86400
FILES = {"Telegram": (b"program", 1), "TelegramHelpers/Helper": (b"helper", 0)}


class Key:
    """A throwaway key pair. ES256 signatures are the raw numbers r and s."""

    def __init__(self, folder: Path, name: str, algorithm: str) -> None:
        self.name, self.algorithm, self.path = name, algorithm, folder / f"{name}.pem"
        options = ["ED25519"] if algorithm == "Ed25519" else ["EC", "-pkeyopt", "ec_paramgen_curve:P-256"]
        self.run("genpkey", "-algorithm", *options, "-out", str(self.path))
        self.pem = self.run("pkey", "-in", str(self.path), "-pubout")
        self.der = self.run("pkey", "-in", str(self.path), "-pubout", "-outform", "DER")

    @staticmethod
    def run(*arguments: str) -> bytes:
        return subprocess.run(["openssl", *arguments], check=True, capture_output=True).stdout

    def entry(self) -> dict:
        def text(raw: bytes) -> str:
            return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

        if self.algorithm == "Ed25519":
            return {"id": self.name, "alg": "Ed25519", "x": text(self.der[-32:])}
        point = {"x": text(self.der[-64:-32]), "y": text(self.der[-32:])}
        return {"id": self.name, "alg": "ES256", "crv": "P-256", **point}

    def sign(self, message: bytes) -> bytes:
        file = self.path.with_suffix(".message")
        file.write_bytes(message)
        if self.algorithm == "Ed25519":
            return self.run("pkeyutl", "-sign", "-inkey", str(self.path), "-rawin", "-in", str(file))
        der = self.run("dgst", "-sha256", "-sign", str(self.path), str(file))
        first = der[4 : 4 + der[3]]
        second = der[6 + der[3] :]
        return b"".join(n.lstrip(b"\0").rjust(32, b"\0") for n in (first, second))


def block(data: bytes) -> bytes:
    return struct.pack("<I", len(data)) + data


def payload(files: dict, number: int) -> bytes:
    data = struct.pack(">II", number, len(files))
    for name, (content, executable) in files.items():
        encoded = name.encode("utf-16-be")
        data += struct.pack(">I", len(encoded)) + encoded
        data += struct.pack(">II", len(content), len(content)) + content + bytes([executable])
    return struct.pack("<i", len(data)) + lzma.compress(data)


def archive(files: dict) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:xz") as tar:
        for name, (content, executable) in files.items():
            member = tarfile.TarInfo(f"Telegram/{name}")
            member.size, member.mode = len(content), 0o755 if executable else 0o644
            tar.addfile(member, io.BytesIO(content))
    return buffer.getvalue()


def main() -> None:
    failed = False
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        root = Key(folder, "root", "Ed25519")
        local = Key(folder, "local", "Ed25519")
        cloud = Key(folder, "cloud", "ES256")
        attacker = Key(folder, "attacker", "Ed25519")
        other = Key(folder, "other", "ES256")
        newest.ROOT_KEY = folder / "root-public.pem"
        newest.ROOT_KEY.write_bytes(root.pem)
        listed = {
            "format": 1,
            "manifest_version": newest.OLDEST_KEY_LIST,
            "expires": NOW + 100 * DAY,
            "keys": [local.entry(), cloud.entry()],
            "channels": {"stable": [["local"], ["cloud"]]},
            "revoked": [],
        }

        def run(
            *,
            keys: dict = listed,
            root_key: Key = root,
            signers: tuple = (("local", local), ("cloud", cloud)),
            target: tuple = (0, 2, 1),
            created: int = NOW - DAY,
            number: int = 7005004,
            offered: int = 7005004,
            public: dict = FILES,
            change=lambda data: data,
            pinned: str = "",
        ) -> str:
            """Return what newest.py prints, or its error."""
            text = json.dumps(keys).encode()
            head = b"TDUP" + struct.pack("<IBBBQQ", 2, *target, number << 32, created) + block(text)
            body = payload(FILES, number)
            message = head + hashlib.sha256(body).digest()
            data = head + block(root_key.sign(text)) + struct.pack("<I", len(signers))
            for label, key in signers:
                data += block(label.encode()) + block(key.sign(message))
            data = change(data + block(body))
            site = {
                "current6": json.dumps({"linux": {"stable": {"released": str(offered)}}}).encode(),
                f"td-update-linux-x64-{offered}": data,
                "td-setup-linux-x64-7.5.4.tar.xz": archive(public),
            }

            def fetch(url: str, target: Path) -> bytes:
                target.write_bytes(site[url.rsplit("/", 1)[1]])
                return target.read_bytes()

            newest.fetch = fetch
            sys.argv = ["newest.py", str(folder), pinned]
            output = io.StringIO()
            try:
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
                    newest.main()
            except SystemExit as error:
                return str(error)
            return output.getvalue().strip()

        def keys(**changes: object) -> dict:
            return {**copy.deepcopy(listed), **changes}

        old_cloud = {**cloud.entry(), "expires": NOW - DAY}
        both = {**FILES, "Extra": (b"extra", 0)}
        changed = {**FILES, "Telegram": (b"altered", 1)}
        plain = {**FILES, "Telegram": (b"program", 0)}
        cases = [
            ("a signed package is accepted", {}, "7.5.4 linux-x64/td-setup-linux-x64-7.5.4.tar.xz "),
            ("the pinned version is not fetched again", {"pinned": "7.5.4"}, "7.5.4"),
            ("changed content", {"change": lambda d: d[:-9] + bytes([d[-9] ^ 1]) + d[-8:]}, "signature is missing or wrong"),
            ("changed version", {"change": lambda d: d[:15] + b"\x09" + d[16:]}, "signature is missing or wrong"),
            ("changed key list", {"change": lambda d: d.replace(b'"revoked"', b'"rewoked"')}, "not signed by the root key"),
            ("package cut short", {"change": lambda d: d[:-1]}, "cut short"),
            ("data after the package", {"change": lambda d: d + b"x"}, "extra data"),
            ("one of two signatures", {"signers": (("local", local),)}, "signature is missing or wrong"),
            ("no signature", {"signers": ()}, "signature is missing or wrong"),
            ("signature by another key", {"signers": (("local", attacker), ("cloud", cloud))}, "signature is missing or wrong"),
            ("ES256 signature by another key", {"signers": (("local", local), ("cloud", other))}, "signature is missing or wrong"),
            ("key list by another root", {"root_key": attacker}, "not signed by the root key"),
            ("revoked key", {"keys": keys(revoked=["local"])}, "signature is missing or wrong"),
            ("expired key", {"keys": keys(keys=[local.entry(), old_cloud])}, "signature is missing or wrong"),
            ("old key list", {"keys": keys(manifest_version=newest.OLDEST_KEY_LIST - 1)}, "older than the known one"),
            ("expired key list", {"keys": keys(expires=NOW - DAY)}, "key list has expired"),
            ("no group of keys", {"keys": keys(channels={"stable": []})}, "names no key"),
            ("beta package", {"target": (1, 2, 1)}, "not the stable one for Linux"),
            ("package for another system", {"target": (0, 0, 1)}, "not the stable one for Linux"),
            ("old package under a new number", {"number": 7005003}, "the feed offers 7005004"),
            ("old signature", {"created": NOW - 46 * DAY}, "out of date"),
            ("signature from the future", {"created": NOW + 3 * DAY}, "dated in the future"),
            ("archive with a changed file", {"public": changed}, "differ from the signed ones"),
            ("archive with an extra file", {"public": both}, "differ from the signed ones"),
            ("archive with another mode", {"public": plain}, "differ from the signed ones"),
        ]
        for title, options, wanted in cases:
            result = run(**options)
            good = result.startswith(wanted) if title.startswith(("a signed", "the pinned")) else (
                result.startswith("error: ") and wanted in result
            )
            print(f"ok    telegram: {title}" if good else f"FAIL  telegram: {title}: {result}")
            failed = failed or not good
    sys.exit(failed)


main()
