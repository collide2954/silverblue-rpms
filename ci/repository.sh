#!/usr/bin/env bash
# Sign RPMs and write a repository for dnf and rpm-ostree that points to them:
#   ci/repository.sh RPMS URL SITE ADDRESS <PRIVATE_KEY
# RPMS is the folder with the packages, and URL the address where people download them. SITE is the
# folder of the website, and ADDRESS its address. An RPM that this key has signed stays as it is.
set -euo pipefail
# shellcheck source=lib.sh
. "$(dirname "$0")/../lib.sh"

[ $# = 4 ] || die "usage: ci/repository.sh RPMS URL SITE ADDRESS <PRIVATE_KEY"
mkdir -p "$3"
rpms=$(cd "$1" && pwd)
site=$(cd "$3" && pwd)
address=${4%/}

# The container has no network, so the key cannot leave it that way. It is deleted at the end.
image=$(podman build --quiet - <"$root/ci/Containerfile")
podman run --rm --interactive --network=none --cap-drop=all --security-opt=no-new-privileges \
  --volume "$rpms:/rpms:Z" --volume "$site:/site:Z" \
  "$image" bash -c "$(cat "$root/ci/sign.sh")" sign.sh "${2%/}/"

# Fedora has packages with some of these names, and the priority decides which one counts.
cat >"$site/silverblue-rpms.repo" <<END
[silverblue-rpms]
name=Packages for Fedora Silverblue 45
baseurl=$address/
enabled=1
priority=50
metadata_expire=6h
gpgcheck=1
repo_gpgcheck=1
gpgkey=$address/silverblue-rpms.asc
END
