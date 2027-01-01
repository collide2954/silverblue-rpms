#!/usr/bin/env bash
# Print the packages that CI has to build, as JSON: ci/plan.sh PUBLISHED.JSON
# PUBLISHED.JSON has the content key of each package at its last successful run.
set -euo pipefail
# shellcheck source=lib.sh
. "$(dirname "$0")/../lib.sh"

[ $# = 1 ] || die "usage: ci/plan.sh PUBLISHED.JSON"
packages=()
for conf in "$root"/packages/*/repo.conf; do
  load_package "$(basename "$(dirname "$conf")")"
  # Two builds of one version have the same bytes, so their checksum names the content. The
  # exceptions are pinned by a commit, and there the lock file has a checksum of the files.
  if [ "$repeatable" = no ]; then
    read_git_lock "$package_dir/lock"
    key=$content
  else
    [ -e "$package_dir/rpm.sha256" ] || die "$package has no rpm.sha256. Run ./build.sh $package and commit that file"
    read -r key _ <"$package_dir/rpm.sha256"
  fi
  [[ $key =~ ^[0-9a-f]{64}$ ]] || die "$package has no valid checksum"
  [ "$(jq -r --arg name "$package" '.[$name].key // ""' "$1")" != "$key" ] || continue
  packages+=("$(jq -cn --arg name "$package" --arg key "$key" --arg publish "$publish" \
    '{name: $name, key: $key, publish: ($publish == "yes")}')")
done
if [ ${#packages[@]} = 0 ]; then echo '[]'; else printf '%s\n' "${packages[@]}" | jq -cs .; fi
