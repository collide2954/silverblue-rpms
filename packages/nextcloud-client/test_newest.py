"""Prove that newest.py refuses altered AppImages. test.sh runs this file.

The test signs a small file with throwaway keys and changes one thing in each case.
"""

import contextlib
import hashlib
import importlib.util
import io
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("newest", Path(__file__).with_name("newest.py"))
newest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(newest)

TAG = f"{newest.SITE}/{newest.RELEASES}/tag/v"


def main() -> None:
    failed = False
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        home, work = folder / "gpg", folder / "work"
        home.mkdir(mode=0o700)
        work.mkdir(mode=0o700)

        def gpg(*arguments: str) -> bytes:
            command = ["gpg", "--homedir", str(home), "--batch", "--quiet", "--pinentry-mode", "loopback"]
            return subprocess.run([*command, "--passphrase", "", *arguments], check=True, capture_output=True).stdout

        def make(user: str, *options: str, life: str = "never") -> str:
            gpg(*options, "--quick-generate-key", user, "ed25519", "sign", life)
            listed = gpg("--with-colons", "--list-keys", f"={user}").decode()
            return next(line.split(":")[9] for line in listed.splitlines() if line.startswith("fpr"))

        vendor = make("vendor")
        make("attacker")
        expired = make("expired", "--faked-system-time", "20200101T000000", life="2d")
        newest.KEY = folder / "key.asc"
        day = 86400

        def run(*, signers=("vendor",), options=(), change=b"", trusted=("vendor",), want=vendor, tag=f"{TAG}35.0.7", pinned="") -> str:
            """Return what newest.py prints, or its error."""
            file, signature = folder / "app", folder / "app.asc"
            file.write_bytes(b"app")
            signature.unlink(missing_ok=True)
            users = [word for user in signers for word in ("--local-user", f"={user}")]
            gpg(*options, *users, "--armor", "--output", str(signature), "--detach-sign", str(file))
            newest.KEY.write_bytes(gpg("--armor", "--export", *(f"={user}" for user in trusted)))
            newest.FINGERPRINT = want
            newest.latest = lambda: tag
            newest.fetch = lambda url, target: target.write_bytes(
                signature.read_bytes() if url.endswith(".asc") else file.read_bytes() + change
            )
            sys.argv = ["newest.py", str(work), pinned]
            output = io.StringIO()
            try:
                with contextlib.redirect_stdout(output):
                    newest.main()
            except SystemExit as error:
                return str(error)
            return output.getvalue().strip()

        future = time.strftime("%Y%m%dT%H%M%S", time.gmtime(time.time() + 3 * day))
        invalid = "signature on the AppImage is not valid"
        path = f"{newest.RELEASES}/download/v35.0.7/Nextcloud-35.0.7-x86_64.AppImage"
        good = f"35.0.7 {path} {hashlib.sha256(b'app').hexdigest()} "
        cases = [
            ("a signed AppImage is accepted", {}, good),
            ("the pinned version is not fetched again", {"pinned": "35.0.7"}, "35.0.7"),
            ("altered AppImage", {"change": b"x"}, invalid),
            ("signature by another key", {"signers": ("attacker",)}, invalid),
            ("key file replaced", {"signers": ("attacker",), "trusted": ("attacker",)}, "is not signed by"),
            ("two signatures", {"signers": ("vendor", "attacker"), "trusted": ("vendor", "attacker")}, "expected exactly one signature"),
            ("weak digest", {"options": ("--digest-algo", "SHA224")}, "is not signed by"),
            ("expired key", {"signers": ("expired",), "trusted": ("expired",), "want": expired, "options": ("--faked-system-time", "20200101T120000")}, "expired or was revoked"),
            ("signature from the future", {"options": ("--faked-system-time", future)}, "dated in the future"),
            ("preview version", {"tag": f"{TAG}35.1.0-rc3"}, "found no stable version"),
            ("release of another project", {"tag": "https://github.com/vendor/desktop/releases/tag/v35.0.8"}, "found no stable version"),
        ]
        for title, options, wanted in cases:
            result = run(**options)
            passed = result.startswith(wanted) if title.startswith(("a signed", "the pinned")) else (
                result.startswith("error: ") and wanted in result
            )
            print(f"ok    nextcloud: {title}" if passed else f"FAIL  nextcloud: {title}: {result}")
            failed = failed or not passed
        subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"], check=False)
    sys.exit(failed)


main()
