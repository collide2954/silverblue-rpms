#!/usr/bin/env bash
# Build the pinned version of a package as an RPM in out/: ./build.sh PACKAGE
set -euo pipefail
. "$(dirname "$0")/lib.sh"

[ $# = 1 ] || die "usage: ./build.sh PACKAGE"
load_package "$1"
[ -e "$package_dir/lock" ] || die "$package has no pinned version. Run: ./update.sh $package"
read_lock "$package_dir/lock"

# An RPM version cannot hold the epoch of Debian, such as "1:" in 1:1.3.4.
version=${version#*:}
case $path in
  *.deb) source=$root/cache/${package}_${version}_amd64.deb ;;
  *.rpm) source=$root/cache/$package-$version.x86_64.rpm ;;
  *.AppImage) source=$root/cache/$package-$version.AppImage ;;
  *.snap) source=$root/cache/$package-$version.snap ;;
  *) source=$root/cache/$package-$version.tar.${path##*.} ;;
esac
# download URL SHA256 FILE
download() {
  if [ ! -e "$3" ]; then
    echo "==> Downloading $(basename "$3")"
    mkdir -p "$root/cache"
    fetch "$1" "$3.part"
    mv "$3.part" "$3"
  fi
  echo "$2  $3" | sha256sum --check --status ||
    die "$3 does not match the pinned checksum. Delete it and try again."
}
download "$repo_url/$path" "$sha256" "$source"
sources=("$source")
# A package can need a second file. Its line in "extra" is a checksum and an address.
if [ -e "$package_dir/extra" ]; then
  read -r extra_sha256 extra_url <"$package_dir/extra"
  sources+=("$root/cache/${extra_url##*/}")
  download "$extra_url" "$extra_sha256" "${sources[1]}"
fi

echo "==> Preparing the build image"
image=$(podman build --quiet - <"$root/Containerfile")

# About 2 GB, and /tmp is held in RAM.
work=$(mktemp -d -p /var/tmp)
trap 'rm -rf "$work"' EXIT
mkdir "$work/in" "$work/out"
cp --reflink=auto "${sources[@]}" "$root/repack.macros" "$package_dir/$package.spec" "$work/in/"
if [ -d "$package_dir/files" ]; then cp -r "$package_dir/files" "$work/in/"; fi

# The container has no network, no capabilities and no view of the home folder.
echo "==> Building"
podman run --rm --network=none --cap-drop=all --security-opt=no-new-privileges \
  --volume "$work/in:/in:ro,Z" --volume "$work/out:/out:Z" --env SOURCE_DATE_EPOCH="$epoch" \
  "$image" rpmbuild -bb --quiet --load=/in/repack.macros \
  --define "pinned_version $version" --define "_sourcedir /in" \
  --define "_topdir /var/tmp/rpmbuild" --define "_rpmdir /out" "/in/$package.spec"

rpm=$(cd "$work/out/x86_64" && echo "$package"-*.rpm)
[ -f "$work/out/x86_64/$rpm" ] || die "expected one RPM and got: $rpm"

# Git keeps the checksum of the result, so another computer can prove that it built the same file.
if [ -e "$package_dir/rpm.sha256" ]; then
  (cd "$work/out/x86_64" && sha256sum --check --status "$package_dir/rpm.sha256") ||
    die "the RPM differs from $package_dir/rpm.sha256. If you changed the spec, the macros or the
Containerfile, delete that file and build again."
  echo "==> The RPM is identical to the recorded one"
else
  (cd "$work/out/x86_64" && sha256sum "$rpm") >"$package_dir/rpm.sha256"
  echo "==> Recorded the checksum in $package_dir/rpm.sha256. Commit it with the lock file."
fi

mkdir -p "$root/out"
rm -f "$root/out/$package"-[0-9]*.rpm # the previous build
mv "$work/out/x86_64/$rpm" "$root/out/"
echo "==> Built out/$rpm"
