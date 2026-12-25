"""Prove that newest.py refuses altered builds. test.sh runs this file.

The test signs a small Flatpak repository with throwaway keys, changes one thing in each case and
lets the real flatpak read it. A web server on this computer offers the repository, because flatpak
does not compare checksums when it reads a repository from the disk.
"""

import contextlib
import functools
import http.server
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from pathlib import Path

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("newest", Path(__file__).with_name("newest.py"))
newest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(newest)

NOW = int(time.time())
DAY = 86400
SUM = "ab" * 32
FILE = "bitwarden/clients/releases/download/desktop-v2026.11.2/bit-bitwarden_2026.11.2_x64.tar.gz"
SOURCE = {"type": "file", "only-arches": ["x86_64"], "url": f"https://github.com/{FILE}", "sha256": SUM}
OTHER = {**SOURCE, "only-arches": ["aarch64"], "url": SOURCE["url"].replace("x64", "arm64")}


class Vendor:
    """A Flatpak repository with throwaway keys."""

    def __init__(self, folder: Path) -> None:
        self.folder, self.home, self.repo = folder, folder / "gpg", folder / "repo"
        self.home.mkdir(mode=0o700)
        self.gpg = ["gpg", "--homedir", str(self.home), "--batch", "--quiet", "--pinentry-mode", "loopback"]
        self.gpg += ["--passphrase", ""]
        self.keys = {}
        for name in ("vendor", "attacker", "expired"):
            self.run(*self.gpg, "--quick-generate-key", name, "rsa2048", "sign", "never")
            listed = self.run(*self.gpg, "--with-colons", "--list-keys", name).decode()
            self.keys[name] = next(line for line in listed.splitlines() if line.startswith("fpr")).split(":")[9]

    def run(self, *command: str) -> bytes:
        return subprocess.run(command, check=True, capture_output=True).stdout

    def publish(self, sources: list, commit_key: str, summary_key: str, when: int) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)
        app = self.folder / "app"
        shutil.rmtree(app, ignore_errors=True)
        (app / "files").mkdir(parents=True)
        (app / "export").mkdir()
        runtime = "org.freedesktop.Platform/x86_64/26.08"
        (app / "metadata").write_text(f"[Application]\nname=com.bitwarden.desktop\nruntime={runtime}\n")
        modules = ["shared.json", {"name": "bitwarden-desktop", "sources": sources}]
        (app / "files/manifest.json").write_text(json.dumps({"modules": modules}))
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(when))
        home = f"--gpg-homedir={self.home}"
        sign = [home, f"--gpg-sign={self.keys[commit_key]}"] if commit_key else []
        export = ["flatpak", "build-export", "--disable-sandbox", "--arch=x86_64", f"--timestamp={stamp}"]
        self.run(*export, *sign, str(self.repo), str(app), "stable")
        self.run("flatpak", "build-update-repo", home, f"--gpg-sign={self.keys[summary_key]}", str(self.repo))

    def key(self, name: str) -> bytes:
        """Return a public key. The one named "expired" ends now, after it has signed."""
        if name == "expired":
            self.run(*self.gpg, "--quick-set-expire", self.keys[name], "seconds=1")
            time.sleep(2)
        return self.run(*self.gpg, "--armor", "--export", self.keys[name])

    def alter(self) -> None:
        """Change the checksum inside the signed manifest, and leave the rest as it was."""
        changed = 0
        for file in self.repo.glob("objects/*/*.filez"):
            # A header with its size in front, and then the compressed content.
            data = file.read_bytes()
            start = 8 + int.from_bytes(data[:4])
            content = zlib.decompressobj(-15).decompress(data[start:])
            if SUM.encode() in content:
                packer = zlib.compressobj(wbits=-15)
                new = packer.compress(content.replace(SUM.encode(), b"cd" * 32)) + packer.flush()
                file.write_bytes(data[:start] + new)
                changed += 1
        assert changed == 1


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_: object) -> None:
        pass


def main() -> None:
    failed = False
    with tempfile.TemporaryDirectory(dir="/var/tmp") as name:
        folder = Path(name)
        vendor = Vendor(folder)
        handler = functools.partial(Quiet, directory=str(vendor.repo))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        newest.REMOTE = f"http://127.0.0.1:{server.server_port}/"
        newest.KEY = folder / "key.asc"
        work = folder / "work"
        work.mkdir()

        def run(*, sources=(SOURCE, OTHER), commit="vendor", summary="vendor", trust="vendor",
                when=NOW - DAY, alter=False, pinned="", site="2026.11.2") -> tuple[str, str]:  # fmt: skip
            """Return what newest.py prints or its error, and its notes."""
            vendor.publish(list(sources), commit, summary, when)
            newest.KEY.write_bytes(vendor.key(trust))
            if alter:
                vendor.alter()
            newest.offered = lambda: site
            sys.argv = ["newest.py", str(work), pinned]
            output, notes = io.StringIO(), io.StringIO()
            try:
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(notes):
                    newest.main()
            except SystemExit as error:
                return str(error), notes.getvalue()
            return output.getvalue().strip(), notes.getvalue()

        def source(**change: str) -> dict:
            return {"sources": ({**SOURCE, **change}, OTHER)}

        site = "https://github.com/"
        refused, archive = "flatpak refused the build", "uses another archive"
        cases = [
            ("a build signed by another key", {"commit": "attacker"}, refused),
            ("a build without a signature", {"commit": ""}, refused),
            ("a list of builds signed by another key", {"summary": "attacker"}, refused),
            ("a key that has expired", {"commit": "expired", "summary": "expired", "trust": "expired"}, refused),
            ("a manifest changed after signing", {"alter": True}, "Corrupted file object"),
            ("a build from the future", {"when": NOW + 3 * DAY}, "dated in the future"),
            ("an archive on another site", source(url=f"https://vendor.test/{FILE}"), archive),
            ("an archive of another project", source(url=site + FILE.replace("bitwarden/", "bitwarder/", 1)), archive),
            ("an archive of another version", source(url=site + FILE.replace("_2026.11.2", "_2026.10.0")), archive),
            ("the edition without Bitwarden's own parts", source(url=site + FILE.replace("bit-", "oss-")), archive),
            ("a manifest without an archive", {"sources": (OTHER,)}, "does not name one archive"),
            ("a manifest with two archives", {"sources": (SOURCE, SOURCE)}, "does not name one archive"),
        ]
        when = NOW - DAY
        good, quiet = run(when=when)
        same, _ = run(pinned="2026.11.2")
        _, behind = run(site="2026.12.0")
        checks = [
            ("a signed build is accepted", (good, quiet) == (f"2026.11.2 {FILE} {SUM} {when}", ""), good + quiet),
            ("the pinned version is recognised", same == "2026.11.2", same),
            ("a version that Flathub lacks is reported", "Bitwarden offers 2026.12.0" in behind, behind),
        ]
        for title, options, wanted in cases:
            result, _ = run(**options)
            checks.append((title, result.startswith("error: ") and wanted in result, result))
        vendor.run("gpgconf", "--homedir", str(vendor.home), "--kill", "all")
        for title, passed, result in checks:
            print(f"ok    bitwarden: {title}" if passed else f"FAIL  bitwarden: {title}: {result}")
            failed = failed or not passed
    sys.exit(failed)


main()
