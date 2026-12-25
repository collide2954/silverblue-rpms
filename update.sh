#!/usr/bin/env bash
# Pin the newest version that the vendor has signed: ./update.sh [PACKAGE...]
# Without a name, all packages are checked. The pin is packages/PACKAGE/lock.
set -euo pipefail
. "$(dirname "$0")/lib.sh"

update() {
  load_package "$1"
  local work=$tmp/$package found signed new
  mkdir "$work"
  if [ -e "$package_dir/lock" ]; then read_lock "$package_dir/lock"; fi

  if [ -e "$package_dir/newest.py" ]; then
    # This vendor has no signed Debian repository. The script does the checks. It prints only
    # the version when that is the pinned one.
    found=$(python3 -I "$package_dir/newest.py" "$work" "$version")
    read -r -a new <<<"$found"
    if [ "${new[*]}" = "$version" ]; then
      echo "$package $version is the newest version"
      return
    fi
  else
    fetch "$repo_url/dists/$suite/Release" "$work/Release"
    fetch "$repo_url/dists/$suite/Release.gpg" "$work/Release.gpg"
    verify_signature "$work/Release" "$work/Release.gpg" "$package_dir/signing-key.asc" "$key_fingerprint"
    signed=$(release_epoch "$work/Release")
    fetch "$repo_url/dists/$suite/$component/binary-amd64/Packages" "$work/Packages"
    verify_index "$work/Release" "$work/Packages"
    read -r -a new <<<"$(newest_entry "$work/Packages" "$package") $signed"
  fi
  [ "${#new[@]}" = 4 ] || die "found no complete entry for $package"
  check_entry "${new[@]:0:3}"
  signed=${new[3]}
  [[ $signed =~ ^[0-9]+$ ]] || die "$package has no valid day of signing"

  if [ -n "$version" ]; then
    [ "$signed" -ge "$epoch" ] || die "$package: the repository metadata is older than the pinned version"
    if [ "${new[0]}" = "$version" ]; then
      [ "${new[2]}" = "$sha256" ] || die "$package $version has a different checksum than the one pinned"
      echo "$package $version is the newest version"
      return
    fi
    [ "$(printf '%s\n' "$version" "${new[0]}" | sort_versions | tail -n1)" = "${new[0]}" ] ||
      die "$package: the repository offers ${new[0]}, which is older than $version"
  fi
  printf 'version=%s\npath=%s\nsha256=%s\nepoch=%s\n' "${new[@]}" >"$package_dir/lock"
  rm -f "$package_dir/rpm.sha256"
  echo "$package ${version:-(none)} -> ${new[0]}. Next: ./build.sh $package"
}

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
if [ $# = 0 ]; then
  for conf in "$root"/packages/*/repo.conf; do set -- "$@" "$(basename "$(dirname "$conf")")"; done
fi
if [ $# = 1 ]; then
  version=''
  update "$1"
  exit
fi
# One process for each package, so that a refusal does not stop the others.
failed=0
for name in "$@"; do "$root/update.sh" "$name" || failed=1; done
exit "$failed"
