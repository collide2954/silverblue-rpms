"""Find the newest Bitwarden that Flathub has signed, and the checksum of Bitwarden's own archive.

Bitwarden does not sign its files for Linux. It also publishes the app on Flathub, as the verified
owner of bitwarden.com. Flathub builds that app from the archive on Bitwarden's release page, writes
the address and the checksum of the archive into manifest.json, and signs the result. This script
lets flatpak verify the signature and reads that one file.

Usage: newest.py FOLDER PINNED-VERSION. It prints "version path sha256 signed-epoch", or only the
version when it is the pinned one.
"""

import calendar
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SITE = "https://github.com"
REMOTE = "https://dl.flathub.org/repo/"
REF = "app/com.bitwarden.desktop/x86_64/stable"
KEY = Path(__file__).with_name("signing-key.asc")
# This link leads to the newest version on the release page.
LATEST = "https://bitwarden.com/download/?app=desktop&platform=linux&variant=deb"


def die(message: str) -> None:
    sys.exit(f"error: bitwarden: {message}")


def signed_manifest(folder: Path) -> tuple[dict, int]:
    """Return the manifest of the newest build and the second of its commit.

    flatpak gets a folder of its own, so it does not touch the apps that are installed.
    """
    ring, store = folder / "key.gpg", folder / "flatpak"
    store.mkdir()
    command = ["gpg", "--homedir", str(folder), "--batch", "--quiet", "--dearmor", "--output", str(ring), str(KEY)]
    if subprocess.run(command, capture_output=True, check=False).returncode:
        die("cannot read the key")
    environment = {**os.environ, "FLATPAK_USER_DIR": str(store), "LC_ALL": "C.UTF-8"}
    flatpak = ["flatpak", "--user"]
    install = ["install", "--noninteractive", "--no-deploy", "--no-deps", "--no-related"]
    for command in (
        [*flatpak, "remote-add", f"--gpg-import={ring}", "flathub", REMOTE],
        [*flatpak, *install, "--subpath=/manifest.json", "flathub", REF],
    ):
        done = subprocess.run(command, capture_output=True, check=False, env=environment, text=True)
        if done.returncode:
            die(f"flatpak refused the build of Flathub: {done.stderr.strip()}")

    def ostree(*arguments: str) -> str:
        command = ["ostree", f"--repo={store}/repo", *arguments]
        done = subprocess.run(command, capture_output=True, check=False, env=environment, text=True)
        if done.returncode:
            die(f"cannot read the build of Flathub: {done.stderr.strip()}")
        return done.stdout

    commit = ostree("rev-parse", f"flathub:{REF}").strip()
    date = re.search(r"^Date: +(\S+ \S+) \+0000$", ostree("show", commit), re.MULTILINE)
    if not date:
        die("the build of Flathub has no date")
    signed = calendar.timegm(time.strptime(date[1], "%Y-%m-%d %H:%M:%S"))
    return json.loads(ostree("cat", commit, "/files/manifest.json")), signed


def archive(manifest: dict) -> tuple[str, str, str]:
    """Return the version, path and checksum of the archive for this kind of computer."""
    found = [
        source
        for module in manifest["modules"]
        if isinstance(module, dict) and module["name"] == "bitwarden-desktop"
        for source in module["sources"]
        if source.get("only-arches") == ["x86_64"]
    ]
    if len(found) != 1:
        die("the build of Flathub does not name one archive")
    name = r"/(bitwarden/clients/releases/download/desktop-v(\d+\.\d+\.\d+)/bit-bitwarden_\2_x64\.tar\.gz)"
    address = re.fullmatch(re.escape(SITE) + name, found[0].get("url", ""))
    if not address:
        die("the build of Flathub uses another archive than the one on Bitwarden's release page")
    return address[2], address[1], found[0].get("sha256", "")


def offered() -> str:
    """Return the version that Bitwarden's site offers, or nothing. This answer is not signed."""
    command = ["curl", "--silent", "--proto", "=https", "--tlsv1.2", "--output", "/dev/null"]
    command += ["--write-out", "%{redirect_url}", LATEST]
    target = subprocess.run(command, capture_output=True, check=False, text=True).stdout
    found = re.search(r"/desktop-v(\d+\.\d+\.\d+)/", target)
    return found[1] if found else ""


def main() -> None:
    pinned = sys.argv[2]
    with tempfile.TemporaryDirectory(dir=sys.argv[1]) as folder:
        manifest, signed = signed_manifest(Path(folder))
    version, path, checksum = archive(manifest)
    if signed > time.time() + 86400:
        die("the build of Flathub is dated in the future")
    site = offered()
    if site != version:
        print(f"note: Bitwarden offers {site or 'an unknown version'}, and Flathub has signed {version}", file=sys.stderr)
    if version == pinned:
        print(version)
        return
    print(version, path, checksum, signed)


if __name__ == "__main__":
    main()
