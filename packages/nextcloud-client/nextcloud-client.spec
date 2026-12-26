# Repack of the official Nextcloud AppImage for Fedora 45, including the ostree
# variants. The program files are copied unmodified; only the packaging is new.
#
# pinned_version is passed in by build.sh, which has already verified Source0.
%{!?pinned_version: %{error:run build.sh instead of calling rpmbuild directly}}

%global appdir %{_prefix}/lib/nextcloud-client

# The app brings its own Qt and OpenSSL. RPM would list them as if the system had to have them, or
# as if this package had them for all programs. The check at the end keeps the list below complete.
%global __provides_exclude_from ^%{appdir}/.*$
%global __requires_exclude_from ^%{appdir}/.*$

Name:           nextcloud-client
Version:        %{pinned_version}
# Release starts at 0 so that a "-1" build of Fedora would replace it.
Release:        0.3.repack%{?dist}
Summary:        Nextcloud desktop sync client (repack of the official AppImage)
License:        GPL-2.0-or-later
URL:            https://nextcloud.com
Source0:        nextcloud-client-%{version}.AppImage
# The AppImage lacks the add-on for Files, the file manager of GNOME. The folder files/ has its
# script and icons from the source of the client at v35.0.7.
ExclusiveArch:  x86_64
BuildRequires:  binutils
BuildRequires:  desktop-file-utils
BuildRequires:  squashfs-tools

Requires:       ca-certificates
Requires:       hicolor-icon-theme
# The libraries that the app takes from the system.
Requires:       fontconfig%{?_isa}
# Virtual files are a FUSE file system.
Requires:       fuse3
Requires:       glibc%{?_isa}
Requires:       libX11%{?_isa}
Requires:       libX11-xcb%{?_isa}
Requires:       libgcc%{?_isa}
Requires:       libstdc++%{?_isa}
Requires:       libxcb%{?_isa}
# Files loads the add-on through this package.
Requires:       (nautilus-python if nautilus)
# The login is stored in the keyring. Without one, the app asks for it at each start.
Recommends:     (oo7-daemon or gnome-keyring or kf6-kwallet)
# Virtual files are a FUSE file system.
Recommends:     fuse3
Recommends:     xdg-utils

%description
The Nextcloud desktop client, repackaged from the AppImage that Nextcloud publishes for
Linux. This is not a Nextcloud package. It includes the add-on that shows the sync state
in Files, the file manager of GNOME.

%prep
%setup -q -c -T
# An AppImage is a small program with a squashfs image after its last section.
offset=$(LC_ALL=C readelf -h %{SOURCE0} | awk -F: \
  '/Start of section headers/ {a=$2} /Size of section headers/ {b=$2} /Number of section headers/ {c=$2} END {print a + b * c}')
unsquashfs -quiet -no-progress -no-xattrs -offset "$offset" -dest root %{SOURCE0}
# A release with another folder stops here, so that a person can look at it first.
test "$(echo $(LC_ALL=C ls root root/usr root/usr/share root/usr/bin))" = "root: AppRun\
 com.nextcloud.desktopclient.nextcloud.desktop com.nextcloud.desktopclient.nextcloud.png usr\
 root/usr: bin etc lib plugins qml share translations\
 root/usr/bin: nextcloud openvfs openvfs_stat qt.conf sync-exclude.lst\
 root/usr/share: applications icons nextcloud pixmaps"
# This folder is empty. rmdir fails when a release puts something in it.
rmdir root/usr/share/pixmaps

%install
install -d %{buildroot}%{appdir} %{buildroot}%{_bindir} %{buildroot}%{_datadir}
cp -a root/usr/{bin,lib,plugins,qml,translations} %{buildroot}%{appdir}/
# The client reads the settings of its virtual files from its own folder only when it runs as an
# AppImage. Without them, it crashes as soon as a folder uses virtual files.
install -Dpm0644 root/usr/etc/xdg/openvfs/config.json %{buildroot}%{_sysconfdir}/xdg/openvfs/config.json
cp -a root/usr/share/{applications,icons,nextcloud} %{buildroot}%{_datadir}/
chmod -R u=rwX,go=rX %{buildroot}%{appdir} %{buildroot}%{_datadir}
ln -s ../lib/nextcloud-client/bin/nextcloud %{buildroot}%{_bindir}/nextcloud

files=%{_sourcedir}/files
install -Dpm0644 $files/syncstate.py %{buildroot}%{_datadir}/nautilus-python/extensions/syncstate-Nextcloud.py
for icon in $files/icons/*/*.png; do
  size=$(basename "$(dirname "$icon")")
  install -Dpm0644 "$icon" \
    "%{buildroot}%{_datadir}/icons/hicolor/${size}x$size/apps/Nextcloud_$(basename "$icon")"
done

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/com.nextcloud.desktopclient.nextcloud.desktop
# The signature does not name the version, so an old AppImage could come under a new name.
strings %{buildroot}%{appdir}/bin/nextcloud | grep -q '^%{version} (build [0-9]*)$'
# Fail if a release needs a library that it does not bring and that is not required above.
cd %{buildroot}%{appdir}
find . -type f | while read -r file; do
  LC_ALL=C readelf -d "$file" 2>/dev/null | sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p'
done | LC_ALL=C sort -u >$OLDPWD/needed
find . -name '*.so*' -printf '%%f\n' | LC_ALL=C sort -u >$OLDPWD/bundled
cd - >/dev/null
test "$(echo $(LC_ALL=C comm -23 needed bundled))" = "ld-linux-x86-64.so.2 libX11-xcb.so.1 libX11.so.6\
 libc.so.6 libfontconfig.so.1 libgcc_s.so.1 libm.so.6 libresolv.so.2 libstdc++.so.6 libxcb.so.1"
# Fail if a release brings other settings than the ones that %%install copies.
test "$(cd root/usr/etc && find . -type f)" = "./xdg/openvfs/config.json"
# No file runs as root, and only the owner can write.
test -z "$(find %{buildroot} -perm /7000)"
test -z "$(find %{buildroot} ! -type l -perm /022)"

%files
%dir %{_sysconfdir}/xdg/openvfs
%config(noreplace) %{_sysconfdir}/xdg/openvfs/config.json
%{_bindir}/nextcloud
%{appdir}
%{_datadir}/applications/com.nextcloud.desktopclient.nextcloud.desktop
%{_datadir}/icons/hicolor/512x512/apps/com.nextcloud.desktopclient.nextcloud.png
%{_datadir}/icons/hicolor/*/apps/Nextcloud_*.png
%{_datadir}/nautilus-python
%{_datadir}/nextcloud
