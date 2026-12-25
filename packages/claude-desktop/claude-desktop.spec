# Repack of Anthropic's official claude-desktop .deb for Fedora 45, including
# the ostree variants. The payload is copied unmodified; only the packaging is new.
#
# pinned_version is passed in by build.sh, which has already verified Source0.
%{!?pinned_version: %{error:run build.sh instead of calling rpmbuild directly}}

%global postinst_sha256 24b3ed401450bd32c39383357e69ef4ca32d7ff0aabc52bdb887622ac8b0cc38

%global appdir %{_prefix}/lib/claude-desktop

# The app bundles private copies of libffmpeg and libvulkan. Without these
# filters the package would claim to provide libvulkan.so.1 to the whole system.
%global __provides_exclude_from ^%{appdir}/.*$
%global __requires_exclude ^libffmpeg\\.so.*$

Name:           claude-desktop
Version:        %{pinned_version}
# Release starts at 0 so that an official Anthropic "-1" build would replace it.
Release:        0.2.repack%{?dist}
Summary:        Desktop application for Claude.ai (repack of the official .deb)
License:        LicenseRef-Proprietary
URL:            https://claude.ai
Source0:        claude-desktop_%{version}_amd64.deb
ExclusiveArch:  x86_64
BuildRequires:  binutils
BuildRequires:  desktop-file-utils
BuildRequires:  tar
BuildRequires:  xz
BuildRequires:  zstd

# Linked libraries are detected automatically. These are loaded at run time.
Requires:       ca-certificates
Requires:       glib2
Requires:       hicolor-icon-theme
Requires:       libXtst%{?_isa}
Requires:       libnotify%{?_isa}
Requires:       libsecret%{?_isa}
Requires:       xdg-desktop-portal
Requires:       (xdg-desktop-portal-gnome or xdg-desktop-portal-kde or xdg-desktop-portal-gtk)
Requires:       xdg-utils

# Keeps you signed in. Fedora 45 Workstation uses oo7 in place of gnome-keyring.
Recommends:     (oo7-daemon or gnome-keyring or kf6-kwallet)
# Claude Code: command sandboxing and SSH sessions.
Recommends:     bubblewrap
Recommends:     openssh-clients
Recommends:     socat
# GNOME Shell search provider.
Recommends:     (gjs if gnome-shell)

%description
Claude Desktop (chat and Claude Code), repackaged from the .deb that
Anthropic publishes for Debian and Ubuntu. This is not an Anthropic package,
and Anthropic does not support the app on Fedora.

%prep
%setup -q -c -T
ar x %{SOURCE0}
mkdir root
tar -xf data.tar.* -C root --no-same-owner -p
# This spec does by hand what the install script of the .deb does on Fedora. A release
# with a different script stops here. Read the script, then change the checksum.
tar -xOf control.tar.* ./postinst | sha256sum | grep -q '^%{postinst_sha256} '

%install
cp -a root/usr %{buildroot}/
rm -r %{buildroot}%{_datadir}/lintian %{buildroot}%{_datadir}/doc

# The .deb creates these in its postinst. Shipping them as ordinary files means
# no scriptlets, which is what rpm-ostree wants. The AppArmor profile and apt
# repository setup from that script do not apply to Fedora.
res=%{buildroot}%{appdir}/resources
install -Dpm0644 $res/gnome-search-provider/com.anthropic.Claude.search-provider.ini \
  %{buildroot}%{_datadir}/gnome-shell/search-providers/com.anthropic.Claude.search-provider.ini
install -Dpm0644 $res/gnome-search-provider/com.anthropic.Claude.SearchProvider.service \
  %{buildroot}%{_datadir}/dbus-1/services/com.anthropic.Claude.SearchProvider.service
install -Dpm0644 $res/linux-mime/com.anthropic.Claude.xml \
  %{buildroot}%{_datadir}/mime/packages/com.anthropic.Claude.xml
# Chromium's fallback sandbox helper has to be setuid root.
chmod 4755 %{buildroot}%{appdir}/chrome-sandbox
# Terminal launcher that only some builds include.
if [ -x $res/bin/ccd ]; then
  ln -s ../lib/claude-desktop/resources/bin/ccd %{buildroot}%{_bindir}/ccd
fi

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/com.anthropic.Claude.desktop
# Paths the app hardcodes. Fail the build if a new release moves them.
test -x %{buildroot}%{appdir}/claude-desktop
test -x %{buildroot}%{appdir}/resources/cowork-linux-helper
grep -q ' %{appdir}/resources/gnome-search-provider/searchProvider.js$' \
  %{buildroot}%{_datadir}/dbus-1/services/com.anthropic.Claude.SearchProvider.service
# No other file may run as root.
test "$(find %{buildroot} -perm /7000)" = %{buildroot}%{appdir}/chrome-sandbox
# Fail if the .deb starts installing outside /usr, which this spec would miss.
test "$(ls root)" = usr

%files
%license root/usr/share/doc/claude-desktop/copyright
%{_bindir}/*
%dir %{appdir}
%{appdir}/*
%{_datadir}/applications/com.anthropic.Claude.desktop
%{_datadir}/dbus-1/services/com.anthropic.Claude.SearchProvider.service
%dir %{_datadir}/gnome-shell
%dir %{_datadir}/gnome-shell/search-providers
%{_datadir}/gnome-shell/search-providers/com.anthropic.Claude.search-provider.ini
%{_datadir}/icons/hicolor/*/apps/claude-desktop.png
%{_datadir}/mime/packages/com.anthropic.Claude.xml
%{_datadir}/pixmaps/claude-desktop.png
