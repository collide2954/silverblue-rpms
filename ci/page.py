"""Write the page of the website and the text of the release.

Usage: page.py SITE ADDRESS URL NOTES

SITE has packages.tsv and the public key, which repository.sh wrote there. URL is the address of the
packages. Some licenses ask for the address of the source next to each program, so both texts have it.
"""

import html
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]


class Package(NamedTuple):
    """The newest version of a package."""

    name: str
    version: str
    release: str
    license: str
    summary: str
    size: int

    @property
    def file(self) -> str:
        """Return the name of the RPM."""
        return f"{self.name}-{self.version}-{self.release}.x86_64.rpm"


def main() -> None:
    """Write both texts."""
    site, address, url, notes = Path(sys.argv[1]), sys.argv[2], sys.argv[3], Path(sys.argv[4])
    packages = newest((site / "packages.tsv").read_text(encoding="utf-8"))
    rows = "\n".join(
        f'<tr><td><a href="{html.escape(f"{url}/{p.file}")}"><code>{p.name}</code></a>'
        f"<td>{html.escape(p.version)}<td>{max(p.size / 1e6, 0.1):,.{0 if p.size > 1e6 else 1}f} MB"
        f"<td>{html.escape(readable(p.license))}"
        f'<td><a href="{html.escape(source(p))}">Source</a>'
        for p in packages
    )
    page = (ROOT / "ci" / "page.html").read_text(encoding="utf-8")
    for name, value in {
        "ADDRESS": html.escape(address),
        "ROWS": rows,
        "FINGERPRINT": fingerprint(site / "silverblue-rpms.asc"),
    }.items():
        page = page.replace(f"{{{{{name}}}}}", value)
    (site / "index.html").write_text(page, encoding="utf-8")

    lines = [
        f"The files of the RPM repository at {address}/. That page shows how to install them.",
        "",
        "| Package | Version | License | Source |",
        "|:--|:--|:--|:--|",
        *(f"| `{p.name}` | {p.version} | {readable(p.license)} | <{source(p)}> |" for p in packages),
    ]
    notes.write_text("\n".join(lines) + "\n", encoding="utf-8")


def newest(table: str) -> list[Package]:
    """Return the newest version of each package, by name."""
    found: dict[str, Package] = {}
    for line in table.splitlines():
        *fields, size = line.split("\t")
        package = Package(*fields, size=int(size))
        old = found.get(package.name)
        if old is None or order(package) > order(old):
            found[package.name] = package
    return [found[name] for name in sorted(found)]


def order(package: Package) -> list[tuple[int, int, str]]:
    """Return a key that sorts numbers in a version by their value."""
    parts = re.findall(r"\d+|[a-z]+", f"{package.version}-{package.release}")
    return [(1, int(part), "") if part.isdigit() else (0, 0, part) for part in parts]


def readable(expression: str) -> str:
    """Return a license without the prefix that RPM needs for a license outside its list."""
    return expression.replace("LicenseRef-", "")


def source(package: Package) -> str:
    """Return the address of the source of a package."""
    folder = ROOT / "packages" / package.name
    settings = dict(re.findall(r"^(\w+)=(\S+)$", (folder / "repo.conf").read_text(encoding="utf-8"), re.MULTILINE))
    if "git_url" in settings:
        lock = dict(re.findall(r"^(\w+)=(\S+)$", (folder / "lock").read_text(encoding="utf-8"), re.MULTILINE))
        return f"{settings['git_url'].removesuffix('.git')}/tree/{lock['commit']}"
    return settings["source_url"].replace("VERSION", package.version)


def fingerprint(key: Path) -> str:
    """Return the fingerprint of the public key, in groups of four characters."""
    command = ["gpg", "--batch", "--show-keys", "--with-colons", str(key)]
    lines = subprocess.run(command, capture_output=True, check=True, text=True).stdout.splitlines()
    digits = next(line.split(":")[9] for line in lines if line.startswith("fpr:"))
    return " ".join(digits[i : i + 4] for i in range(0, len(digits), 4))


if __name__ == "__main__":
    main()
