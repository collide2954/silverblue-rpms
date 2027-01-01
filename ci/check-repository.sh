#!/usr/bin/env bash
# Install packages with rpm-ostree in the container image of Silverblue: ci/check-repository.sh [RPMS [PACKAGE...]]
# Without a folder, they come from the website. With one, a throwaway key signs copies of the RPMs
# in it, and a server on this computer stands in for the website.
set -euo pipefail
# shellcheck source=lib.sh
. "$(dirname "$0")/../lib.sh"

address=https://collide2954.github.io/silverblue-rpms
work=$(mktemp -d -p /var/tmp)
server=
trap '[ -z "$server" ] || kill "$server"; rm -rf "$work"' EXIT
if [ $# -gt 0 ]; then
  rpms=$(cd "$1" && pwd)
  shift
  address=http://127.0.0.1:${PORT:-8765}
  mkdir -m 700 "$work/gnupg"
  mkdir "$work/site" "$work/site/rpms"
  cp --reflink=auto "$rpms"/*.rpm "$work/site/rpms/"
  gpg=(gpg --homedir "$work/gnupg" --batch --quiet --pinentry-mode loopback --passphrase '')
  "${gpg[@]}" --quick-generate-key 'Check of the repository' rsa4096 sign never 2>/dev/null
  "${gpg[@]}" --armor --export-secret-keys |
    "$root/ci/repository.sh" "$work/site/rpms" "$address/rpms" "$work/site" "$address"
  gpgconf --homedir "$work/gnupg" --kill all
  python3 -m http.server --bind 127.0.0.1 --directory "$work/site" "${address##*:}" >"$work/server.log" 2>&1 &
  server=$!
fi

cat >"$work/check.sh" <<'CHECK'
set -euo pipefail
address=$1; shift
repo=/etc/yum.repos.d/silverblue-rpms.repo
curl -fsS "$address/silverblue-rpms.repo" -o "$repo"
if [[ $address == http://* ]]; then
  # rpm-ostree does not take a key from an address without TLS.
  curl -fsS "$address/silverblue-rpms.asc" -o /etc/pki/rpm-gpg/silverblue-rpms
  sed -i 's|^gpgkey=.*|gpgkey=file:///etc/pki/rpm-gpg/silverblue-rpms|' "$repo"
fi
curl -fsS "$address/packages.tsv" >/tmp/packages
[ $# -gt 0 ] || mapfile -t < <(cut -f1 /tmp/packages | sort -u)
[ $# -gt 0 ] || set -- "${MAPFILE[@]}"
# "install" leaves a package of the base image as it is, so that one needs an override.
install=() replace=()
for name; do
  if rpm -q "$name" >/dev/null; then replace+=("$name"); else install+=("$name"); fi
done
# A mirror of Fedora can be too slow. Without the list of mirrors from the first try, the next one gets another.
run() {
  for _ in 1 2 3; do
    if timeout 600 rpm-ostree "$@"; then return; fi
    rpm-ostree cleanup --repomd
  done
  return 1
}
[ ${#install[@]} = 0 ] || run install "${install[@]}"
[ ${#replace[@]} = 0 ] || run override replace --experimental --from repo=silverblue-rpms "${replace[@]}"
for name; do
  got=$(rpm -q --qf '%{VERSION}\t%{RELEASE}' "$name")
  want=$(awk -F'\t' -v name="$name" '$1 == name {print $2 "\t" $3}' /tmp/packages | sort -V | tail -n1)
  [ "$got" = "$want" ] || { echo "error: $name is $got and not $want" >&2; exit 1; }
  echo "ok    $name $got"
done
CHECK
podman run --rm --network=host --security-opt=label=disable --volume "$work/check.sh:/check.sh:ro" \
  "${SILVERBLUE:-quay.io/fedora/fedora-silverblue:45}" bash /check.sh "$address" "$@"
