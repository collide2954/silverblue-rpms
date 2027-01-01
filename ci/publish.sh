#!/usr/bin/env bash
# Add the packages that CI built to the release on GitHub, and write the website:
#   ci/publish.sh BUILT SITE <PRIVATE_KEY
# BUILT has a folder for each package. The file "key" in it names the content, and the RPM is there
# if the license of the app allows copies. The release keeps two versions of each package.
set -euo pipefail
# shellcheck source=lib.sh
. "$(dirname "$0")/../lib.sh"

[ $# = 2 ] || die "usage: ci/publish.sh BUILT SITE <PRIVATE_KEY"
[[ ${GITHUB_REPOSITORY:-} == */* ]] || die "GITHUB_REPOSITORY does not name a repository"
url=https://github.com/$GITHUB_REPOSITORY/releases/download/packages
address=https://${GITHUB_REPOSITORY%/*}.github.io/${GITHUB_REPOSITORY#*/}
work=$(mktemp -d -p /var/tmp)
trap 'rm -rf "$work"' EXIT
mkdir "$work/rpms"
list=$work/rpms/published.json

gh release view packages >/dev/null 2>&1 ||
  gh release create packages --title Packages --notes "The files of the RPM repository." --target "$(git -C "$root" rev-parse HEAD)"
gh release view packages --json assets --jq '.assets[].name' | sort >"$work/old"
if [ -s "$work/old" ]; then gh release download packages --dir "$work/rpms"; fi
if [ ! -e "$list" ]; then echo '{}' >"$list"; fi

new=()
for folder in "$1"/*/; do
  [ -e "$folder/key" ] || continue # nothing was built
  load_package "$(basename "$folder")"
  for rpm in "$folder"/*.rpm; do
    [ -e "$rpm" ] || continue
    [ "$publish" = yes ] || die "the license of $package does not allow copies"
    cp "$rpm" "$work/rpms/"
    new+=("$work/rpms/${rpm##*/}")
  done
  jq --arg name "$package" --arg key "$(cat "$folder/key")" '.[$name] = {key: $key}' "$list" >"$work/list"
  mv "$work/list" "$list"
done
mv "$list" "$work/published.json"

# A computer can have a list of packages that is some hours old, so the version before the newest stays.
(cd "$work/rpms" && printf '%s\n' *.rpm) | sed -E 's/^(.*)-([^-]+-[^-]+)$/\1 \2/' | sort -k1,1 -k2,2Vr |
  awk 'seen[$1]++ >= 2 {print $1 "-" $2}' >"$work/expired"
while read -r file; do rm "$work/rpms/$file"; done <"$work/expired"

"$root/ci/repository.sh" "$work/rpms" "$url" "$2" "$address"
python3 -I "$root/ci/page.py" "$2" "$address" "$url" "$work/notes.md"

if [ ${#new[@]} -gt 0 ]; then gh release upload packages --clobber "${new[@]}"; fi
gh release upload packages --clobber "$work/published.json"
gh release edit packages --notes-file "$work/notes.md" >/dev/null
while read -r file; do
  if grep -qxF "$file" "$work/old"; then gh release delete-asset packages "$file" --yes; fi
done <"$work/expired"
echo "==> Published ${#new[@]} new packages"
