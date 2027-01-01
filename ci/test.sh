#!/usr/bin/env bash
# Test the scripts of this folder. A folder stands in for the release on GitHub, and a throwaway key signs.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
# shellcheck source=lib.sh
. "$here/../lib.sh"
tmp=$(mktemp -d -p /var/tmp)
trap 'gpgconf --homedir "$tmp/gpg" --kill all; rm -rf "$tmp"' EXIT
failed=0
ok() { echo "ok    ci: $1"; }
bad() { echo "FAIL  ci: $1"; failed=1; }
check() { if "${@:2}" >"$tmp/log" 2>&1; then ok "$1"; else bad "$1: $(tail -n 5 "$tmp/log")"; fi; }

# The plan has each package one time, and none that is published already.
echo '{}' >"$tmp/none.json"
plan=$("$here/plan.sh" "$tmp/none.json")
count=$(find "$root/packages" -name repo.conf | wc -l)
check "a first run builds all packages" [ "$(jq length <<<"$plan")" = "$count" ]
jq 'map({(.name): {key}}) | add' <<<"$plan" >"$tmp/all.json"
check "a second run builds nothing" [ "$("$here/plan.sh" "$tmp/all.json")" = '[]' ]
jq '.gh.key = "old"' "$tmp/all.json" >"$tmp/one.json"
check "a change builds one package" [ "$("$here/plan.sh" "$tmp/one.json" | jq -r '.[].name')" = gh ]

# People need the address of the source for each package that CI publishes.
for conf in "$root"/packages/*/repo.conf; do
  load_package "$(basename "$(dirname "$conf")")"
  [ "$publish" = no ] || check "$package has a source" [ -n "$source_url$git_url" ]
  # An app that is not free software needs a decision before CI publishes it.
  if grep -q 'LicenseRef' "$package_dir"/*.spec 2>/dev/null; then check "$package is not published" [ "$publish" = no ]; fi
done

# A stand-in for gh, with a folder as the release.
mkdir -p "$tmp/bin" "$tmp/gpg" "$tmp/rpms"
chmod 700 "$tmp/gpg"
cat >"$tmp/bin/gh" <<'GH'
#!/usr/bin/env bash
set -euo pipefail
[ "$1" = release ] || exit 2
action=$2; shift 3
case $action in
  view) [ -d "$RELEASE" ] && { [ $# = 0 ] || ls "$RELEASE"; } ;;
  create) mkdir "$RELEASE" ;;
  download) cp "$RELEASE"/* "$2" ;;
  upload) for file; do [ "$file" = --clobber ] || cp "$file" "$RELEASE"; done ;;
  delete-asset) rm "$RELEASE/$1" ;;
  edit) cp "$2" "$RELEASE.md" ;;
  *) exit 2 ;;
esac
GH
chmod +x "$tmp/bin/gh"
export PATH=$tmp/bin:$PATH RELEASE=$tmp/release GITHUB_REPOSITORY=someone/rpms
gpg=(gpg --homedir "$tmp/gpg" --batch --quiet --pinentry-mode loopback --passphrase '')
"${gpg[@]}" --quick-generate-key test rsa3072 sign never 2>/dev/null
"${gpg[@]}" --armor --export-secret-keys >"$tmp/key"

# Empty RPMs with the names of real packages.
image=$(podman build --quiet - <"$root/Containerfile")
podman run --rm -i --network=none --volume "$tmp/rpms:/rpms:Z" "$image" bash -s <<'RPMS' >/dev/null 2>&1
for rpm in gh-1.9 gh-1.10 gh-1.11 lamplight-1.0 claude-desktop-1.0; do
  printf 'Name: %s\nVersion: %s\nRelease: 1\nSummary: A & B\nLicense: MIT\n%%description\n%%files\n' \
    "${rpm%-*}" "${rpm##*-}" >/tmp/x.spec
  rpmbuild -bb --quiet --target x86_64 --define '_rpmdir /rpms' --define '_rpmfilename %{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}.rpm' /tmp/x.spec
done
RPMS
# built NAME VERSION: what the build job of a package leaves.
built() {
  rm -rf "$tmp/built"; mkdir -p "$tmp/built/$1"
  echo "key-of-$1-$2" >"$tmp/built/$1/key"
  cp "$tmp/rpms/$1-$2-1.x86_64.rpm" "$tmp/built/$1/"
}
publish() { "$here/publish.sh" "$tmp/built" "$tmp/site" <"$tmp/key"; }
files() { (cd "$RELEASE" && echo *.rpm); }

built gh 1.9; check "a first package is published" publish
built gh 1.10; check "a second version is published" publish
check "the version before stays" [ "$(files)" = "gh-1.10-1.x86_64.rpm gh-1.9-1.x86_64.rpm" ]
cp "$RELEASE/gh-1.10-1.x86_64.rpm" "$tmp/before"
built gh 1.11; check "a third version is published" publish
check "the oldest version goes away" [ "$(files)" = "gh-1.10-1.x86_64.rpm gh-1.11-1.x86_64.rpm" ]
check "a signed package stays as it is" cmp "$tmp/before" "$RELEASE/gh-1.10-1.x86_64.rpm"
built lamplight 1.0; check "another package is published" publish
check "the content keys are kept" [ "$(jq -r '.gh.key + " " + .lamplight.key' "$RELEASE/published.json")" = "key-of-gh-1.11 key-of-lamplight-1.0" ]
site=$tmp/site
check "the list of packages is signed" "${gpg[@]}" --verify "$site/repodata/repomd.xml.asc" "$site/repodata/repomd.xml"
check "the page has the newest version" grep -q 'gh-1.11-1.x86_64.rpm.*<td>1\.11<' "$site/index.html"
check "the page has no older version" [ "$(grep -c '<code>gh</code></a>' "$site/index.html")" = 1 ]
check "the page is complete" [ "$(grep -c '{{' "$site/index.html")" = 0 ]
check "the release names the source" grep -q 'https://github.com/cli/cli/tree/v1.11' "$RELEASE.md"
check "the private key is not on the site" [ -z "$(grep -rl 'PRIVATE KEY' "$site" "$RELEASE")" ]
rm "$tmp/built/lamplight"/*.rpm; rm -rf "$tmp/built/claude-desktop"; mkdir "$tmp/built/claude-desktop"; echo c >"$tmp/built/claude-desktop/key"
check "a package that is only built leaves its key" publish
check "its key is in the list" [ "$(jq -r '."claude-desktop".key' "$RELEASE/published.json")" = c ]
built claude-desktop 1.0
if out=$(publish 2>&1); then bad "a package without permission was published"
elif [[ $out == *"does not allow copies"* ]]; then ok "a package without permission is refused"; else bad "$out"; fi
check "and it is not in the release" [ "$(find "$RELEASE" -name 'claude*' | wc -l)" = 0 ]
exit "$failed"
