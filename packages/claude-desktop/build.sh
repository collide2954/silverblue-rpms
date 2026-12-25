#!/usr/bin/env bash
# Download Anthropic's latest claude-desktop .deb, verify it, and repack it as a
# Fedora 45 RPM in out/. On Silverblue: toolbox run ./build.sh
set -euo pipefail

REPO=https://downloads.claude.ai/claude-desktop/apt/stable
# Published at https://code.claude.com/docs/en/desktop-linux
ANTHROPIC_FPR=31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE

here=$(cd "$(dirname "$0")" && pwd)
out=$here/out
die() { echo "error: $*" >&2; exit 1; }

missing=()
for pair in rpmbuild:rpm-build gpg:gnupg2 ar:binutils zstd:zstd \
            xz:xz desktop-file-validate:desktop-file-utils curl:curl; do
  command -v "${pair%%:*}" >/dev/null || missing+=("${pair##*:}")
done
if ((${#missing[@]})); then
  [ -e /run/ostree-booted ] && [ ! -e /run/.containerenv ] &&
    die "on Silverblue, run this in a toolbox: toolbox run ./build.sh"
  prefix=""; [ -e /run/.toolboxenv ] && prefix="toolbox run "
  die "missing tools. Run: ${prefix}sudo dnf install ${missing[*]}"
fi

# Needs about 2 GB, and /tmp is usually held in RAM.
work=$(mktemp -d -p /var/tmp)
trap 'gpgconf --homedir "$work/gnupg" --kill all 2>/dev/null || true; rm -rf "$work"' EXIT
mkdir -m700 "$work/gnupg"

echo "==> Verifying Anthropic's repository signature"
gpg --homedir "$work/gnupg" -q --import "$here/anthropic-signing-key.asc" 2>/dev/null
# The detached signature is used because the inline one (InRelease) did not
# verify when this script was written. Both cover the same content.
curl -fsSL -o "$work/Release" "$REPO/dists/stable/Release"
curl -fsSL -o "$work/Release.gpg" "$REPO/dists/stable/Release.gpg"
gpg --homedir "$work/gnupg" --status-fd 1 --verify "$work/Release.gpg" "$work/Release" \
  >"$work/status" 2>/dev/null || die "bad signature on the repository metadata"
grep -q "^\[GNUPG:\] VALIDSIG .*$ANTHROPIC_FPR\$" "$work/status" ||
  die "repository metadata is not signed by $ANTHROPIC_FPR"
until=$(sed -n 's/^Valid-Until: //p' "$work/Release")
[ -z "$until" ] || [ "$(date -d "$until" +%s)" -gt "$(date +%s)" ] ||
  die "repository metadata expired on $until"

curl -fsSL -o "$work/Packages" "$REPO/dists/stable/main/binary-amd64/Packages"
want=$(awk '/^SHA256:/{f=1;next} /^[^ ]/{f=0} f&&$3=="main/binary-amd64/Packages"{print $1}' "$work/Release")
echo "$want  $work/Packages" | sha256sum -c --quiet || die "package index does not match its signature"

# Newest claude-desktop entry: version, path, checksum.
read -r version path sha < <(
  awk -v RS= '/^Package: claude-desktop\n/{
    v=p=s=""; n=split($0,l,"\n")
    for(i=1;i<=n;i++){split(l[i],w," ")
      if(w[1]=="Version:")v=w[2]; if(w[1]=="Filename:")p=w[2]; if(w[1]=="SHA256:")s=w[2]}
    print v,p,s}' "$work/Packages" | sort -V | tail -n1)
[[ $version =~ ^[0-9.]+$ && $sha =~ ^[0-9a-f]{64}$ ]] || die "could not read the package index"

echo "==> Downloading claude-desktop $version"
deb=$work/claude-desktop_${version}_amd64.deb
curl -fL --progress-bar -o "$deb" "$REPO/$path"
echo "$sha  $deb" | sha256sum -c --quiet || die "the .deb does not match its checksum"

echo "==> Building"
rpmbuild -bb --quiet \
  --define "deb_version $version" --define "_sourcedir $work" \
  --define "_topdir $work/rpmbuild" --define "_rpmdir $work/rpms" \
  "$here/claude-desktop.spec"
rpm=$(echo "$work"/rpms/x86_64/claude-desktop-*.rpm)

mkdir -p "$out"
rm -f "$out"/claude-desktop-*.rpm  # the previous build
mv "$rpm" "$out/"
echo "==> Built $out/$(basename "$rpm")"
