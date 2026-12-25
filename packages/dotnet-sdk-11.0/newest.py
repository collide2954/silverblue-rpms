"""Find the newest .NET 11 SDK for Linux and prove that Microsoft published it.

Microsoft signs the list of releases, and the list has the SHA-512 checksum of each file. This
script verifies the signature with one root certificate, and accepts only the certificate of the
.NET release team below it. Then it compares the download with the list.

Usage: newest.py FOLDER PINNED-VERSION. It prints "version path sha256 signed-epoch", or only the
version when it is the pinned one.
"""

import calendar
import hashlib
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

SITE = "https://builds.dotnet.microsoft.com"
CHANNEL = "11.0"
LIST = f"{SITE}/dotnet/release-metadata/{CHANNEL}"
ROOT = Path(__file__).with_name("root-g4.pem")
# The same root also signs for other companies, so the name in the certificate has to match.
SIGNER = {"CN=Microsoft Corporation", "OU=.NET Release", "O=Microsoft Corporation", "C=US"}


def die(message: str) -> None:
    sys.exit(f"error: dotnet-sdk-{CHANNEL}: {message}")


def fetch(url: str, target: Path) -> None:
    command = ["curl", "--fail", "--silent", "--show-error", "--location", "--proto", "=https"]
    if subprocess.run([*command, "--tlsv1.2", "--output", str(target), url], check=False).returncode:
        die(f"could not download {url}")


def verify(content: Path, signature: Path, certificate: Path) -> None:
    """Check the signature, the chain up to ROOT and the name of the signer."""
    command = ["openssl", "cms", "-verify", "-inform", "DER", "-in", str(signature), "-binary"]
    command += ["-content", str(content), "-purpose", "codesign", "-CAfile", str(ROOT)]
    command += ["-no-CApath", "-no-CAstore", "-signer", str(certificate), "-out", "/dev/null"]
    if subprocess.run(command, capture_output=True, check=False).returncode:
        die("the signature on the list of releases is not valid")
    command = ["openssl", "x509", "-in", str(certificate), "-noout", "-subject"]
    command += ["-nameopt", "sep_multiline,utf8"]
    subject = subprocess.run(command, capture_output=True, check=True, text=True).stdout
    if not {line.strip() for line in subject.splitlines()} >= SIGNER:
        die("the list of releases is not signed by the .NET release team")


def main() -> None:
    work, pinned = Path(sys.argv[1]), sys.argv[2]
    listed = work / "releases.json"
    fetch(f"{LIST}/releases.json", listed)
    releases = json.loads(listed.read_bytes())
    name = releases.get("signature", {}).get("file", "")
    stamp = re.fullmatch(r"releases\.json\.(\d{14})\.p7s", name)
    if not stamp:
        die("the list of releases names no signature")
    fetch(f"{LIST}/{name}", work / "signature")
    verify(listed, work / "signature", work / "certificate")

    now = time.time()
    signed = calendar.timegm(time.strptime(stamp[1], "%Y%m%d%H%M%S"))
    # Python reads at most six digits of a second, and the list has seven.
    end = re.sub(r"\.\d+", "", releases["signature"]["expiration"])
    if datetime.fromisoformat(end).astimezone(timezone.utc).timestamp() <= now:
        die("the list of releases is out of date")
    if signed > now + 86400:
        die("the list of releases is dated in the future")
    version = releases["latest-sdk"]
    if releases["channel-version"] != CHANNEL or not re.fullmatch(r"11\.0\.\d{3}", version):
        die(f"the newest version is not a stable one of .NET {CHANNEL}: {version}")
    if version == pinned:
        print(version)
        return

    path = f"dotnet/Sdk/{version}/dotnet-sdk-{version}-linux-x64.tar.gz"
    checksums = {
        file["hash"].lower()
        for release in releases["releases"]
        for sdk in release["sdks"]
        if sdk["version"] == version
        for file in sdk["files"]
        if file["url"] == f"{SITE}/{path}"
    }
    if len(checksums) != 1:
        die(f"the list has no single checksum for {path}")
    archive = work / "archive"
    fetch(f"{SITE}/{path}", archive)
    with archive.open("rb") as file:
        if hashlib.file_digest(file, "sha512").hexdigest() not in checksums:
            die("the download differs from the signed list")
        file.seek(0)
        print(version, path, hashlib.file_digest(file, "sha256").hexdigest(), signed)


if __name__ == "__main__":
    main()
