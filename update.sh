#!/usr/bin/env bash
# Pin the newest version that the vendor has signed: ./update.sh [PACKAGE...]
# Without a name, all packages are checked. The pin is packages/PACKAGE/lock.
set -euo pipefail
. "$(dirname "$0")/lib.sh"

update() {
  load_package "$1"
  local work=$tmp/$package new signed
  mkdir "$work"
  fetch "$repo_url/dists/$suite/Release" "$work/Release"
  fetch "$repo_url/dists/$suite/Release.gpg" "$work/Release.gpg"
  verify_signature "$work/Release" "$work/Release.gpg" "$package_dir/signing-key.asc" "$key_fingerprint"
  signed=$(release_epoch "$work/Release")
  fetch "$repo_url/dists/$suite/main/binary-amd64/Packages" "$work/Packages"
  verify_index "$work/Release" "$work/Packages"
  read -r -a new <<<"$(newest_entry "$work/Packages" "$package")"
  [ "${#new[@]}" = 3 ] || die "the package index has no complete entry for $package"
  check_entry "${new[@]}"

  if [ -e "$package_dir/lock" ]; then
    read_lock "$package_dir/lock"
    [ "$signed" -ge "$epoch" ] || die "$package: the repository metadata is older than the pinned version"
    if [ "${new[0]}" = "$version" ]; then
      [ "${new[2]}" = "$sha256" ] || die "$package $version has a different checksum than the one pinned"
      echo "$package $version is the newest version"
      return
    fi
    [ "$(printf '%s\n' "$version" "${new[0]}" | sort -V | tail -n1)" = "${new[0]}" ] ||
      die "$package: the repository offers ${new[0]}, which is older than $version"
  fi
  printf 'version=%s\npath=%s\nsha256=%s\nepoch=%s\n' "${new[@]}" "$signed" >"$package_dir/lock"
  rm -f "$package_dir/rpm.sha256"
  echo "$package ${version:-(none)} -> ${new[0]}. Next: ./build.sh $package"
}

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
if [ $# = 0 ]; then
  for conf in "$root"/packages/*/repo.conf; do set -- "$@" "$(basename "$(dirname "$conf")")"; done
fi
for name in "$@"; do
  version=''
  update "$name"
done
