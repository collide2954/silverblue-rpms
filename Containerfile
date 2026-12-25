# The build environment. The base image is pinned by digest. The tools come from
# the release repository of Fedora 45, which does not change after the release.
FROM registry.fedoraproject.org/fedora@sha256:4de6843a213aa8533d273f1de00ab7e71bec7d33c6481b810d63fc07efd3ca83
RUN dnf --repo=fedora --setopt=install_weak_deps=False install -y \
      binutils desktop-file-utils rpm-build ShellCheck squashfs-tools xz zstd >/tmp/dnf.log 2>&1 \
      || { cat /tmp/dnf.log; exit 1; }
