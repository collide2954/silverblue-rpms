"""Prove that newest.py refuses altered repositories. test.sh runs this file.

The test signs a small RPM repository with throwaway keys and changes one thing in each case.
"""

import contextlib
import gzip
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

DAY = 86400
NOW = int(time.time())


def listing(*versions: str, name: str = "VirtualBox-7.2") -> bytes:
    entries = "".join(
        f"<package><name>{name}</name><arch>x86_64</arch><version ver='{version}'/>"
        f"<checksum type='sha256'>{hashlib.sha256(version.encode()).hexdigest()}</checksum>"
        f"<location href='{name}-{version}-1.x86_64.rpm'/></package>"
        for version in versions
    )
    return gzip.compress(f"<metadata xmlns='http://linux.duke.edu/metadata/common'>{entries}</metadata>".encode())


def main() -> None:
    failed = False
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        home, work = folder / "gpg", folder / "work"
        home.mkdir(mode=0o700)
        work.mkdir()

        def gpg(*arguments: str) -> bytes:
            command = ["gpg", "--homedir", str(home), "--batch", "--quiet", "--pinentry-mode", "loopback"]
            return subprocess.run([*command, "--passphrase", "", *arguments], check=True, capture_output=True).stdout

        for user in ("vendor", "attacker"):
            gpg("--quick-generate-key", user, "ed25519", "sign", "never")
        listed = gpg("--with-colons", "--list-keys", "=vendor").decode()
        newest.FINGERPRINT = next(line.split(":")[9] for line in listed.splitlines() if line.startswith("fpr"))
        newest.KEY = folder / "key.asc"

        def run(*, signer="vendor", trusted="vendor", signed=NOW, packages=None, served=None, change=b"") -> str:
            """Return what newest.py prints, or its error."""
            packages = packages or listing("7.2.8_1_fedora40", "7.2.24_2_fedora40", "7.2.22_3_fedora40")
            index = (
                f"<repomd xmlns='http://linux.duke.edu/metadata/repo'><revision>{signed}</revision>"
                f"<data type='primary'><checksum type='sha256'>{hashlib.sha256(packages).hexdigest()}</checksum>"
                "<location href='repodata/primary.xml.gz'/></data></repomd>"
            ).encode()
            file, signature = folder / "index", folder / "index.asc"
            file.write_bytes(index)
            signature.unlink(missing_ok=True)
            gpg("--local-user", f"={signer}", "--armor", "--output", str(signature), "--detach-sign", str(file))
            newest.KEY.write_bytes(gpg("--armor", "--export", f"={trusted}"))
            site = {
                "repomd.xml": index + change,
                "repomd.xml.asc": signature.read_bytes(),
                "primary.xml.gz": served or packages,
            }
            newest.fetch = lambda url, target: target.write_bytes(site[url.rsplit("/", 1)[1]])
            sys.argv = ["newest.py", str(work), ""]
            output = io.StringIO()
            try:
                with contextlib.redirect_stdout(output):
                    newest.main()
            except SystemExit as error:
                return str(error)
            return output.getvalue().strip()

        build = "7.2.24_2_fedora40"
        good = (
            f"7.2.24 {newest.FOLDER}/VirtualBox-7.2-{build}-1.x86_64.rpm "
            f"{hashlib.sha256(build.encode()).hexdigest()} {NOW}"
        )
        cases = [
            ("the newest signed version is accepted", {}, good),
            ("a preview is passed over", {"packages": listing(build, "7.2.26_BETA1_4_fedora40")}, good),
            ("index changed after signing", {"change": b"<!-- -->"}, "signature on the repository metadata is not valid"),
            ("signature by another key", {"signer": "attacker"}, "signature on the repository metadata is not valid"),
            ("key file replaced", {"signer": "attacker", "trusted": "attacker"}, "is not signed by"),
            ("list of packages replaced", {"served": listing("7.2.99_9_fedora40")}, "does not match the signed metadata"),
            ("old index", {"signed": NOW - 151 * DAY}, "out of date"),
            ("index from the future", {"signed": NOW + 3 * DAY}, "dated in the future"),
            ("only another package", {"packages": listing(build, name="VirtualBox-7.1")}, "no stable version"),
        ]
        for title, options, wanted in cases:
            result = run(**options)
            passed = result == wanted if wanted == good else result.startswith("error: ") and wanted in result
            print(f"ok    virtualbox: {title}" if passed else f"FAIL  virtualbox: {title}: {result}")
            failed = failed or not passed
        subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"], check=False)
    sys.exit(failed)


main()
