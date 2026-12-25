# Repack of the official spotify-client .deb for Fedora 45, including the ostree
# variants. The program files are copied unmodified; only the packaging is new.
#
# pinned_version is passed in by build.sh, which has already verified Source0.
%{!?pinned_version: %{error:run build.sh instead of calling rpmbuild directly}}

%global postinst_sha256 9f5b7621832fc63d3b73672524c064de97e2e0e4786b49c5e3d64ce40ed04f5e

%global appdir %{_prefix}/lib/spotify-client

# The app bundles private copies of CEF, ANGLE and libvulkan. Without these filters
# the package would claim to provide libvulkan.so.1 to the whole system.
%global __provides_exclude_from ^%{appdir}/.*$
%global __requires_exclude ^libcef\\.so.*$

Name:           spotify-client
Version:        %{pinned_version}
# Release starts at 0 so that an official "-1" build would replace it.
Release:        0.1.repack%{?dist}
Summary:        Spotify music player (repack of the official .deb)
License:        LicenseRef-Proprietary
URL:            https://www.spotify.com
Source0:        spotify-client_%{version}_amd64.deb
ExclusiveArch:  x86_64
BuildRequires:  binutils
BuildRequires:  desktop-file-utils
BuildRequires:  tar

# Linked libraries are detected automatically. These are loaded at run time.
Requires:       ca-certificates
Requires:       hicolor-icon-theme
Requires:       libcurl%{?_isa}
Requires:       pulseaudio-libs%{?_isa}
Requires:       xdg-utils

%description
Spotify, repackaged from the .deb that Spotify publishes for Debian and Ubuntu.
This is not a Spotify package, and Spotify does not support the app on Fedora.

%prep
%setup -q -c -T
ar x %{SOURCE0}
mkdir root
tar -xf data.tar.* -C root --no-same-owner -p
# This spec does by hand what the install script of the .deb does on Fedora. A release
# with a different script stops here. Read the script, then change the checksum.
tar -xOf control.tar.* ./postinst | sha256sum | grep -q '^%{postinst_sha256} '

%install
install -d %{buildroot}%{_bindir} %{buildroot}%{_prefix}/lib
cp -a root/usr/share/spotify %{buildroot}%{appdir}
ln -s ../lib/spotify-client/spotify %{buildroot}%{_bindir}/spotify
# RPM finds the dependencies of a library only when the file is executable.
chmod 0755 %{buildroot}%{appdir}/*.so*
# Some files in the .deb are writable for their group.
chmod -R go-w %{buildroot}%{appdir}
# The keys are for apt.
rm -r %{buildroot}%{appdir}/apt-keys
install -Dpm0644 root/usr/share/spotify/spotify.desktop %{buildroot}%{_datadir}/applications/spotify.desktop
for size in 16 22 24 32 48 64 128 256 512; do
  install -Dpm0644 root/usr/share/spotify/icons/spotify-linux-$size.png \
    %{buildroot}%{_datadir}/icons/hicolor/${size}x$size/apps/spotify-client.png
done

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/spotify.desktop
grep -qx 'Exec=spotify %%U' %{buildroot}%{_datadir}/applications/spotify.desktop
test -x %{buildroot}%{appdir}/spotify
# No file runs as root, and only the owner can write.
test -z "$(find %{buildroot} -perm /7000)"
test -z "$(find %{buildroot} ! -type l -perm /022)"
# Fail if a release adds a folder that this spec would miss.
test "$(echo $(ls root root/usr root/usr/bin root/usr/share))" = \
  "root: usr root/usr: bin share root/usr/bin: spotify root/usr/share: spotify"

%files
%{_bindir}/spotify
%{appdir}
%{_datadir}/applications/spotify.desktop
%{_datadir}/icons/hicolor/*/apps/spotify-client.png
