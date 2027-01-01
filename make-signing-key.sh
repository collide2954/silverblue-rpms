#!/usr/bin/env bash
# Make the key that signs the RPM repository, one time for the project: ./make-signing-key.sh [FILE]
# The private key goes to a file on this computer and to the secret RPM_SIGNING_KEY on GitHub. Keep a
# copy of the file in a safe place. After a change of the key, each computer has to accept the new one.
set -euo pipefail
. "$(dirname "$0")/lib.sh"

file=${1:-$HOME/silverblue-rpms-signing-key.asc}
PATH=$PATH:$HOME/.pixi/bin
command -v gh >/dev/null || die "install gh first"
[ ! -e "$file" ] || die "$file is already there, and the project needs only one key"
cd "$root"
secrets=$(gh secret list) || die "log in with 'gh auth login' first"
if grep -q '^RPM_SIGNING_KEY' <<<"$secrets"; then die "the repository on GitHub already has a key"; fi

home=$(mktemp -d)
trap 'gpgconf --homedir "$home" --kill all; rm -rf "$home"' EXIT
gpg=(gpg --homedir "$home" --batch --quiet --pinentry-mode loopback --passphrase '')
"${gpg[@]}" --quick-generate-key 'silverblue-rpms packages' rsa4096 sign never 2>/dev/null
(umask 077 && "${gpg[@]}" --armor --export-secret-keys >"$file")
gh secret set RPM_SIGNING_KEY <"$file"
gh workflow run build.yml
echo "The private key is in $file, and GitHub has it as the secret RPM_SIGNING_KEY."
echo "CI now builds the packages and publishes them, which takes about an hour the first time."
