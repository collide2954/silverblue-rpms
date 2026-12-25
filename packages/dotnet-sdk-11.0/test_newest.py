"""Prove that newest.py refuses altered lists of releases. test.sh runs this file.

The test signs a small list with throwaway certificates and changes one thing in each case.
"""

import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("newest", Path(__file__).with_name("newest.py"))
newest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(newest)

NOW = time.time()
DAY = 86400
MICROSOFT = "/C=US/O=Microsoft Corporation/OU=.NET Release/CN=Microsoft Corporation"
FILE = "dotnet/Sdk/11.0.101/dotnet-sdk-11.0.101-linux-x64.tar.gz"


def openssl(*arguments: str) -> None:
    subprocess.run(["openssl", *arguments], check=True, capture_output=True)


def moment(offset: float, form: str) -> str:
    return time.strftime(form, time.gmtime(NOW + offset))


class Signer:
    """A throwaway certificate, signed by a root, or by itself when there is no root."""

    def __init__(self, folder: Path, name: str, subject: str, root=None, usage="codeSigning") -> None:
        self.key, self.certificate = str(folder / f"{name}.key"), str(folder / f"{name}.pem")
        command = ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "9", "-subj", subject]
        command += ["-keyout", self.key, "-out", self.certificate]
        if root:
            command += ["-CA", root.certificate, "-CAkey", root.key]
            command += ["-addext", "basicConstraints=CA:FALSE", "-addext", f"extendedKeyUsage={usage}"]
            command += ["-addext", "keyUsage=critical,digitalSignature"]
        openssl(*command)

    def sign(self, content: Path, target: Path) -> None:
        command = ["cms", "-sign", "-binary", "-in", str(content), "-outform", "DER"]
        openssl(*command, "-signer", self.certificate, "-inkey", self.key, "-out", str(target))


def main() -> None:
    failed = False
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        root = Signer(folder, "root", "/CN=root")
        other_root = Signer(folder, "other-root", "/CN=root")
        microsoft = Signer(folder, "microsoft", MICROSOFT, root)
        company = Signer(folder, "company", "/C=US/O=Company/OU=.NET Release/CN=Microsoft Corporation", root)
        team = Signer(folder, "team", MICROSOFT.replace(".NET Release", "Games"), root)
        attacker = Signer(folder, "attacker", MICROSOFT, other_root)
        web = Signer(folder, "web", MICROSOFT, root, "serverAuth")
        newest.ROOT = Path(root.certificate)
        good = {
            "channel-version": "11.0",
            "latest-sdk": "11.0.101",
            "signature": {
                "expiration": moment(90 * DAY, "%Y-%m-%dT%H:%M:%S.1234567+00:00"),
                "file": moment(-DAY, "releases.json.%Y%m%d%H%M%S.p7s"),
            },
            "releases": [
                {
                    "sdks": [
                        {
                            "version": "11.0.101",
                            "files": [
                                {"url": f"{newest.SITE}/{FILE}", "hash": hashlib.sha512(b"sdk").hexdigest().upper()}
                            ],
                        }
                    ]
                }
            ],
        }

        def run(*, signer=microsoft, edit=None, change=lambda data: data, sdk=b"sdk", pinned="") -> str:
            """Return what newest.py prints, or its error."""
            data = copy.deepcopy(good)
            if edit:
                edit(data)
            listed, signature = folder / "list", folder / "list.p7s"
            listed.write_text(json.dumps(data))
            signer.sign(listed, signature)
            site = {"releases.json": change(listed.read_bytes()), ".p7s": signature.read_bytes(), ".gz": sdk}

            def fetch(url: str, target: Path) -> None:
                target.write_bytes(next(site[end] for end in site if url.endswith(end)))

            newest.fetch = fetch
            sys.argv = ["newest.py", str(folder), pinned]
            output = io.StringIO()
            try:
                with contextlib.redirect_stdout(output):
                    newest.main()
            except SystemExit as error:
                return str(error)
            return output.getvalue().strip()

        def put(value: object, *path: object):
            """Return an edit that sets one value of the list."""

            def edit(data: dict) -> None:
                for step in path[:-1]:
                    data = data[step]
                data[path[-1]] = value

            return edit

        file = ("releases", 0, "sdks", 0, "files", 0)
        invalid, name_error = "signature on the list of releases is not valid", "not signed by the .NET release team"
        cases = [
            ("a changed list", {"change": lambda d: d.replace(b"11.0.101", b"11.0.109")}, invalid),
            ("signature under another root", {"signer": attacker}, invalid),
            ("certificate for a web server", {"signer": web}, invalid),
            ("certificate of another company", {"signer": company}, name_error),
            ("certificate of another team", {"signer": team}, name_error),
            ("list past its end date", {"edit": put(moment(-DAY, "%Y-%m-%dT%H:%M:%S.1234567+00:00"), "signature", "expiration")}, "out of date"),
            ("list from the future", {"edit": put(moment(3 * DAY, "releases.json.%Y%m%d%H%M%S.p7s"), "signature", "file")}, "dated in the future"),
            ("signature in another folder", {"edit": put("../releases.json.20261208201649.p7s", "signature", "file")}, "names no signature"),
            ("list of another version", {"edit": put("10.0", "channel-version")}, "not a stable one"),
            ("preview version", {"edit": put("11.0.200-rc.1", "latest-sdk")}, "not a stable one"),
            ("version without a download", {"edit": put("11.0.102", "latest-sdk")}, "no single checksum"),
            ("download from another site", {"edit": put(f"https://vendor.test/{FILE}", *file, "url")}, "no single checksum"),
            ("altered download", {"sdk": b"altered"}, "differs from the signed list"),
        ]
        checks = [
            ("a signed list is accepted", run().startswith(f"11.0.101 {FILE} {hashlib.sha256(b'sdk').hexdigest()} "), run),
            ("the pinned version is not fetched again", run(pinned="11.0.101") == "11.0.101", run),
        ]
        for title, options, wanted in cases:
            result = run(**options)
            checks.append((title, result.startswith("error: ") and wanted in result, lambda result=result: result))
        for title, passed, result in checks:
            print(f"ok    dotnet: {title}" if passed else f"FAIL  dotnet: {title}: {result()}")
            failed = failed or not passed
    sys.exit(failed)


main()
