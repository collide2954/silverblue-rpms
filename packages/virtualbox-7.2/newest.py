"""Find the newest VirtualBox 7.2 for Fedora and prove that Oracle published it.

Oracle signs the index of its RPM repository. The index has the checksum of the list of packages,
and that list has the checksum of each package.

Usage: newest.py FOLDER PINNED-VERSION. It prints "version path sha256 signed-epoch".
"""

import gzip
import hashlib
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

SITE = "https://download.virtualbox.org/virtualbox"
# Oracle has one build for Fedora 40 and later, and no folder for Fedora 45 yet.
FOLDER = "rpm/fedora/44/x86_64"
NAME = "VirtualBox-7.2"
KEY = Path(__file__).with_name("signing-key.asc")
# https://www.virtualbox.org/wiki/Linux_Downloads shows the same fingerprint, and the package
# distribution-gpg-keys of Fedora has the same key.
FINGERPRINT = "B9F8D658297AF3EFC18D5CDFA2F683C52980AECF"
# Oracle signs the index again only when it publishes a version, every two or three months.
MAX_AGE_DAYS = 150
LIB = Path(__file__).parents[2] / "lib.sh"
REPO = "{http://linux.duke.edu/metadata/repo}"
COMMON = "{http://linux.duke.edu/metadata/common}"


def die(message: str) -> None:
    sys.exit(f"error: virtualbox-7.2: {message}")


def fetch(url: str, target: Path) -> None:
    command = ["curl", "--fail", "--silent", "--show-error", "--location", "--proto", "=https"]
    if subprocess.run([*command, "--tlsv1.2", "--output", str(target), url], check=False).returncode:
        die(f"could not download {url}")


def verify(index: Path, signature: Path) -> None:
    command = ["bash", "-c", '. "$0"; verify_signature "$@"', str(LIB)]
    command += [str(index), str(signature), str(KEY), FINGERPRINT]
    done = subprocess.run(command, capture_output=True, check=False, text=True)
    if done.returncode:
        die(done.stderr.strip().removeprefix("error: "))


def main() -> None:
    work = Path(sys.argv[1])
    index, packages = work / "repomd.xml", work / "primary.xml.gz"
    fetch(f"{SITE}/{FOLDER}/repodata/repomd.xml", index)
    fetch(f"{SITE}/{FOLDER}/repodata/repomd.xml.asc", work / "repomd.xml.asc")
    verify(index, work / "repomd.xml.asc")

    root = ET.fromstring(index.read_bytes())
    signed, now = int(root.findtext(f"{REPO}revision", "0")), time.time()
    if signed > now + 86400:
        die("the repository metadata is dated in the future")
    if signed < now - MAX_AGE_DAYS * 86400:
        die("the repository metadata is out of date")
    entry = root.find(f"{REPO}data[@type='primary']")
    if entry is None:
        die("the repository metadata names no list of packages")
    fetch(f"{SITE}/{FOLDER}/{entry.find(f'{REPO}location').get('href')}", packages)
    want = entry.findtext(f"{REPO}checksum[@type='sha256']")
    if hashlib.sha256(packages.read_bytes()).hexdigest() != want:
        die("the list of packages does not match the signed metadata")

    found = []
    for package in ET.fromstring(gzip.decompress(packages.read_bytes())):
        if package.findtext(f"{COMMON}name") != NAME or package.findtext(f"{COMMON}arch") != "x86_64":
            continue
        # Such as 7.2.24_175303_fedora40. A preview has letters after the third number.
        version = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)_(\d+)_fedora\d+", package.find(f"{COMMON}version").get("ver"))
        checksum = package.findtext(f"{COMMON}checksum[@type='sha256']")
        if version and checksum:
            path = f"{FOLDER}/{package.find(f'{COMMON}location').get('href')}"
            found.append(([int(number) for number in version.groups()], path, checksum))
    if not found:
        die("the repository has no stable version")
    numbers, path, checksum = max(found)
    print(".".join(map(str, numbers[:3])), path, checksum, signed)


if __name__ == "__main__":
    main()
