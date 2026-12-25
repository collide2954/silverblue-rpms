"""Find the newest Nextcloud desktop client for Linux and prove that Nextcloud signed it.

Nextcloud signs each AppImage with its PGP key. The signature does not name the version, so
nextcloud-client.spec also compares the version inside the program with the pinned one.

Usage: newest.py FOLDER PINNED-VERSION. It prints "version path sha256 signed-epoch", or only the
version when it is the pinned one.
"""

import hashlib
import re
import subprocess
import sys
import time
from pathlib import Path

SITE = "https://github.com"
RELEASES = "nextcloud-releases/desktop/releases"
KEY = Path(__file__).with_name("signing-key.asc")
FINGERPRINT = "28806A878AE423A28372792ED75899B9A724937A"
CURL = ["curl", "--fail", "--silent", "--show-error", "--proto", "=https", "--tlsv1.2"]


def die(message: str) -> None:
    sys.exit(f"error: nextcloud-client: {message}")


def latest() -> str:
    """Return the address that the link to the newest stable release leads to."""
    command = [*CURL, "--output", "/dev/null", "--write-out", "%{redirect_url}", f"{SITE}/{RELEASES}/latest"]
    return subprocess.run(command, capture_output=True, check=False, text=True).stdout


def fetch(url: str, target: Path) -> None:
    if subprocess.run([*CURL, "--location", "--output", str(target), url], check=False).returncode:
        die(f"could not download {url}")


def verify(work: Path, file: Path, signature: Path) -> int:
    """Check the signature and return the second in which it was made."""
    ring = work / "key.gpg"
    ring.unlink(missing_ok=True)
    home = ["--homedir", str(work)]
    command = ["gpg", *home, "--batch", "--quiet", "--dearmor", "--output", str(ring), str(KEY)]
    if subprocess.run(command, capture_output=True, check=False).returncode:
        die("cannot read the key")
    command = ["gpgv", *home, "--keyring", str(ring), "--status-fd", "1", str(signature), str(file)]
    done = subprocess.run(command, capture_output=True, check=False, text=True)
    if done.returncode:
        die("the signature on the AppImage is not valid")
    status = [line.removeprefix("[GNUPG:] ").split() for line in done.stdout.splitlines()]
    names = [line[0] for line in status if line]
    if {"BADSIG", "ERRSIG", "EXPSIG", "EXPKEYSIG", "REVKEYSIG"} & set(names):
        die("the signature or its key has expired or was revoked")
    valid = [line for line in status if line and line[0] == "VALIDSIG"]
    if names.count("NEWSIG") != 1 or len(valid) != 1:
        die("expected exactly one signature")
    # The fields are described under VALIDSIG in doc/DETAILS of GnuPG. 8, 9 and 10 are SHA-2.
    if valid[0][-1] != FINGERPRINT or valid[0][8] not in {"8", "9", "10"} or valid[0][9] != "00":
        die(f"the AppImage is not signed by {FINGERPRINT}")
    return int(valid[0][3])


def main() -> None:
    work, pinned = Path(sys.argv[1]), sys.argv[2]
    found = re.fullmatch(re.escape(f"{SITE}/{RELEASES}/tag/v") + r"(\d+\.\d+\.\d+)", latest())
    if not found:
        die("found no stable version")
    version = found[1]
    if version == pinned:
        print(version)
        return
    path = f"{RELEASES}/download/v{version}/Nextcloud-{version}-x86_64.AppImage"
    file, signature = work / "file", work / "file.asc"
    fetch(f"{SITE}/{path}", file)
    fetch(f"{SITE}/{path}.asc", signature)
    signed = verify(work, file, signature)
    if signed > time.time() + 86400:
        die("the signature is dated in the future")
    with file.open("rb") as stream:
        print(version, path, hashlib.file_digest(stream, "sha256").hexdigest(), signed)


if __name__ == "__main__":
    main()
