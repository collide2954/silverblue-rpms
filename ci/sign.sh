#!/usr/bin/env bash
# The part of repository.sh that runs in the container: sign.sh URL <PRIVATE_KEY
set -euo pipefail
GNUPGHOME=$(mktemp -d)
export GNUPGHOME GPG_TTY=none
gpg --batch --quiet --import
key=$(gpg --batch --list-secret-keys --with-colons | awk -F: '$1 == "fpr" {print $10; exit}')
[ -n "$key" ] || { echo "error: this is not a private key" >&2; exit 1; }
gpg --batch --armor --export "$key" >/site/silverblue-rpms.asc
rpmkeys --import /site/silverblue-rpms.asc

signed() { rpmkeys --checksig "$1" 2>/dev/null | grep -q 'signatures OK$'; }
for rpm in /rpms/*.rpm; do
  signed "$rpm" && continue
  rpmsign --addsign --define "_openpgp_sign_id $key" "$rpm" >/dev/null
  signed "$rpm" || { echo "error: the signature on ${rpm##*/} is not valid" >&2; exit 1; }
  echo "==> Signed ${rpm##*/}"
done

rm -rf /site/repodata
createrepo_c --quiet --baseurl "$1" --outputdir /site /rpms
gpg --batch --local-user "$key" --armor --detach-sign --output /site/repodata/repomd.xml.asc \
  /site/repodata/repomd.xml

# For the page of the website: one line for each file.
rpm -qp --qf '%{NAME}\t%{VERSION}\t%{RELEASE}\t%{LICENSE}\t%{SUMMARY}\t%{LONGSIGSIZE}\n' /rpms/*.rpm >/site/packages.tsv
