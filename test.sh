#!/usr/bin/env bash
# Check the scripts, and prove that update.sh and build.sh refuse altered downloads.
# A throwaway key signs a small copy of a vendor repository. No network is used after
# the build image exists.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'gpgconf --homedir "$tmp/gpg" --kill all; rm -rf "$tmp"' EXIT
failed=0
ok() { echo "ok    $1"; }
bad() { echo "FAIL  $1"; failed=1; }

# A copy of the scripts with one package, and a curl that reads a folder.
mkdir -p "$tmp/gpg" "$tmp/bin" "$tmp/repo/packages/demo" "$tmp/repo/cache"
chmod 700 "$tmp/gpg"
cp "$here"/{lib.sh,update.sh,build.sh} "$tmp/repo/"
cat >"$tmp/bin/curl" <<'CURL'
#!/usr/bin/env bash
while [ $# -gt 1 ]; do [ "$1" = --output ] && out=$2; shift; done
cp "$SITE/${1#https://vendor.test/}" "$out"
CURL
chmod +x "$tmp/bin/curl"
export PATH="$tmp/bin:$PATH" SITE=$tmp/site

gpg=(gpg --homedir "$tmp/gpg" --batch --quiet --pinentry-mode loopback --passphrase '')
"${gpg[@]}" --quick-generate-key vendor ed25519 sign never 2>/dev/null
"${gpg[@]}" --quick-generate-key attacker ed25519 sign never 2>/dev/null
"${gpg[@]}" --faked-system-time 20200101T000000 --quick-generate-key expired ed25519 sign 2d 2>/dev/null
fingerprint() { "${gpg[@]}" --with-colons --list-keys "=$1" | awk -F: '/^fpr/ {print $10; exit}'; }

# site VERSION CONTENT [DATE [UNTIL [PATH]]]: write the unsigned repository.
site() {
  rm -rf "$SITE"; mkdir -p "$SITE/dists/stable/main/binary-amd64"
  local path=${5:-pool/demo_$1_amd64.deb} dist=$SITE/dists/stable
  printf 'Package: demo\nVersion: 0.9\nFilename: pool/demo_0.9_amd64.deb\nSHA256: %064d\n\nPackage: demo\nVersion: %s\nFilename: %s\nSHA256: %s\n' \
    0 "$1" "$path" "$(sha256sum <<<"$2" | cut -d' ' -f1)" >"$dist/main/binary-amd64/Packages"
  {
    echo "Date: $(date -uR -d "${3:-now}")"
    [ -z "${4:-}" ] || echo "Valid-Until: $(date -uR -d "$4")"
    echo "SHA256:"
    echo " $(sha256sum <"$dist/main/binary-amd64/Packages" | cut -d' ' -f1) 1 main/binary-amd64/Packages"
  } >"$dist/Release"
}
sign() {
  rm -f "$SITE/dists/stable/Release.gpg"
  "${gpg[@]}" "${@:2}" --local-user "=$1" --armor --output "$SITE/dists/stable/Release.gpg" \
    --detach-sign "$SITE/dists/stable/Release" 2>/dev/null
}
trust() {
  "${gpg[@]}" --armor --export "=$1" >"$tmp/repo/packages/demo/signing-key.asc"
  printf 'repo_url=https://vendor.test\nsuite=stable\nkey_fingerprint=%s\nmax_age_days=30\n' \
    "$(fingerprint "${2:-$1}")" >"$tmp/repo/packages/demo/repo.conf"
}
lock=$tmp/repo/packages/demo/lock
pin() { rm -f "$lock"; trust vendor; site "$1" "$2"; sign vendor; "$tmp/repo/update.sh" demo >/dev/null; }

accepts() {
  if out=$("$tmp/repo/$2" demo 2>&1) && [[ $out == *"$3"* ]]; then ok "$1"; else bad "$1: $out"; fi
}
# The message has to match, so that a refusal for another reason is not counted.
# The pinned version has to stay as it was.
refuses() {
  local before after
  before=$(cat "$lock" 2>/dev/null || true)
  if out=$("$tmp/repo/$2" demo 2>&1); then bad "$1: accepted"
  elif [[ $out != *"$3"* ]]; then bad "$1: $out"
  else
    after=$(cat "$lock" 2>/dev/null || true)
    if [ "$before" = "$after" ]; then ok "$1"; else bad "$1: the lock file changed"; fi
  fi
}

trust vendor; site 1.10 x; sign vendor
accepts "a signed repository is accepted" update.sh "-> 1.10"
accepts "the same version stays pinned" update.sh "is the newest version"
site 1.11 x now "+1 day"; sign vendor
accepts "a newer version is accepted" update.sh "1.10 -> 1.11"

pin 1.10 x
site 1.11 x; sign vendor; echo "Suite: other" >>"$SITE/dists/stable/Release"
refuses "metadata changed after signing" update.sh "signature on the repository metadata is not valid"
site 1.11 x; sign vendor; sed -i 's/^Version: 1.11/Version: 1.12/' "$SITE/dists/stable/main/binary-amd64/Packages"
refuses "index changed after signing" update.sh "does not match the signed metadata"
site 1.11 x; sign attacker
refuses "signature by another key" update.sh "signature on the repository metadata is not valid"
trust attacker vendor
refuses "key file replaced" update.sh "is not signed by"
trust expired; site 1.11 x; sign expired --faked-system-time 20200101T120000
refuses "expired key" update.sh "expired or was revoked"
trust vendor; site 1.11 x; sign vendor --digest-algo SHA224
refuses "weak digest" update.sh "is not signed by"

site 1.11 x "-3 days" "-1 day"; sign vendor
refuses "metadata after its end date" update.sh "out of date"
site 1.11 x "-31 days"; sign vendor
refuses "old metadata without an end date" update.sh "out of date"
site 1.11 x "+3 days"; sign vendor
refuses "metadata from the future" update.sh "dated in the future"
site 1.11 x "-1 day"; sign vendor
refuses "metadata older than the pin" update.sh "older than the pinned version"
site 1.9 x; sign vendor
refuses "older version" update.sh "which is older than 1.10"
site 1.10 y; sign vendor
refuses "same version with other content" update.sh "different checksum"
site 1.11 x now "" "pool/../../x_amd64.deb"; sign vendor
refuses "path that leaves the repository" update.sh "not a package path"
site '1.11;id' x; sign vendor
refuses "version that holds a command" update.sh "not a version"
site 1:1.2.gabc x now "" pool/demo_1.2.gabc_amd64.deb; sign vendor
accepts "a Debian epoch and letters are accepted" update.sh "1.10 -> 1:1.2.gabc"
site 2.0 x; sign vendor
refuses "newer number with a lower epoch" update.sh "which is older than 1:1.2.gabc"

# A package with its own newest.py. The lock file changes only when that script succeeds.
pin 1.10 x
own=$tmp/repo/packages/demo/newest.py
sum=$(printf '%064d' 0)
echo 'import sys; sys.exit("error: a signature is wrong")' >"$own"
refuses "refusal by newest.py" update.sh "a signature is wrong"
echo 'print("1.11 linux/demo.tar.xz")' >"$own"
refuses "incomplete answer of newest.py" update.sh "found no complete entry"
echo "print('1.11 linux/demo.tar.xz $sum 1')" >"$own"
refuses "older signature from newest.py" update.sh "older than the pinned version"
echo "print('1.11 linux/demo.tar.xz $sum 9999999999')" >"$own"
accepts "an answer of newest.py is accepted" update.sh "1.10 -> 1.11"
rm "$own"

pin 1.10 x
mkdir -p "$SITE/pool"; echo altered >"$SITE/pool/demo_1.10_amd64.deb"
refuses "altered .deb" build.sh "does not match the pinned checksum"

echo x >"$SITE/pool/demo_1.10_amd64.deb"; echo altered >"$SITE/pool/second_amd64.deb"; rm -f "$tmp/repo/cache/"*
echo "$(sha256sum <<<x | cut -d' ' -f1) https://vendor.test/pool/second_amd64.deb" >"$tmp/repo/packages/demo/extra"
refuses "altered second file" build.sh "second_amd64.deb does not match the pinned checksum"
rm "$tmp/repo/packages/demo/extra"

# The checks that belong to one package.
for file in "$here"/packages/*/test_*.py; do python3 -I "$file" || failed=1; done

# The extension for GNOME lists every app that has a menu entry. VirtualBox is left out: it ends
# with its window, and to quit a running machine from a menu would cut its power.
while read -r entry; do
  if [ "$entry" = virtualbox ]; then continue; fi
  if grep -qF "'$entry': {" "$here/background-apps/extension.js"; then ok "background-apps: $entry"
  else bad "background-apps/extension.js does not list $entry"; fi
done < <(sed -n 's|^%{_datadir}/applications/\(.*\)\.desktop$|\1|p' "$here"/packages/*/*.spec)

# The README names every file and folder at the top level.
for entry in $(git -C "$here" ls-files --cached --others --exclude-standard | cut -d/ -f1 | sort -u); do
  case $entry in README.md | .gitignore) continue ;; esac
  if ! grep -qF "\`$entry" "$here/README.md"; then bad "README.md does not name $entry"; fi
done

image=$(podman build --quiet - <"$here/Containerfile")
if podman run --rm -i --network=none "$image" bash -c 'mkdir /src && cd /src && tar -x && shellcheck -x *.sh */*.sh packages/*/*.sh packages/*/files/build-modules' \
  < <(cd "$here" && tar -c ./*.sh background-apps/*.sh packages/*/*.sh packages/*/files/build-modules); then ok "shellcheck"; else bad "shellcheck"; fi

[ "$failed" = 0 ] || exit 1
