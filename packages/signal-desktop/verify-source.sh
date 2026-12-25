#!/usr/bin/env bash
# Build the pinned version of Signal from its public source and compare the result with
# the .deb that Signal signed. Takes about 6 minutes and 6 GB in /var/tmp.
#
# The steps are those of reproducible-builds/build.sh in the Signal repository, for
# rootless podman. The build downloads Electron and the Signal libraries (libsignal,
# RingRTC, SQLCipher) as binaries, so it does not check those against their source.
set -euo pipefail
# shellcheck source=SCRIPTDIR/../../lib.sh
. "$(dirname "$0")/../../lib.sh"
load_package signal-desktop
read_lock "$package_dir/lock"

src=$(mktemp -d -p /var/tmp)
trap 'rm -rf "$src"' EXIT
git clone --quiet --depth 1 --branch "v$version" -c advice.detachedHead=false \
  https://github.com/signalapp/Signal-Desktop.git "$src"
echo "==> Building v$version from commit $(git -C "$src" rev-parse HEAD)"
image=$(podman build --quiet --format docker --build-arg SOURCE_DATE_EPOCH=1 \
  --build-arg NODE_VERSION="$(cat "$src/.nvmrc")" \
  --build-arg PNPM_VERSION="$(grep -A 2 '^\s*pnpm:' "$src/pnpm-lock.yaml" | awk '/version:/ {print $2}')" \
  "$src/reproducible-builds" 2>"$src/image.log") || { tail -n 40 "$src/image.log" >&2; die "the image build failed"; }
podman run --rm --cap-drop=all --security-opt=no-new-privileges --userns=keep-id \
  --user "$(id -u):$(id -g)" --volume "$src:/project:Z" --workdir /project \
  --env NPM_CONFIG_CACHE=/tmp/.npm-cache --env PNPM_HOME=/tmp/.pnpm-home \
  --env SOURCE_DATE_EPOCH="$(git -C "$src" log -1 --pretty=%ct)" \
  "$image" public >"$src/build.log" 2>&1 || { tail -n 40 "$src/build.log" >&2; die "the build failed"; }

built=$(sha256sum <"$src/release/signal-desktop_${version}_amd64.deb" | cut -d' ' -f1)
echo "signed: $sha256"
echo "built:  $built"
[ "$built" = "$sha256" ] || die "the build from source differs from the signed .deb"
echo "==> The build from source is identical to the signed .deb"
