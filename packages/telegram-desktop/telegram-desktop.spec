# Repack of the official Telegram Desktop archive for Fedora 45, including the ostree
# variants. The program files are copied unmodified; only the packaging is new.
#
# pinned_version is passed in by build.sh, which has already verified Source0.
%{!?pinned_version: %{error:run build.sh instead of calling rpmbuild directly}}

%global appdir %{_prefix}/lib/telegram-desktop

Name:           telegram-desktop
Version:        %{pinned_version}
Release:        0.1.repack%{?dist}
Summary:        Telegram messaging app (repack of the official archive)
# With an exception for OpenSSL, see LEGAL.
License:        GPL-3.0-or-later
URL:            https://desktop.telegram.org
Source0:        telegram-desktop-%{version}.tar.xz
# The archive holds only programs. The folder files/ has the desktop file, the D-Bus service,
# the icons and the license from the source of Telegram at v7.5.4.
ExclusiveArch:  x86_64
BuildRequires:  binutils
BuildRequires:  desktop-file-utils
BuildRequires:  tar
BuildRequires:  xz

# Linked libraries are detected automatically. These are loaded at run time.
Requires:       ca-certificates
Requires:       gtk3%{?_isa}
Requires:       hicolor-icon-theme
Requires:       libglvnd-egl%{?_isa}
Requires:       libglvnd-glx%{?_isa}
Requires:       libwayland-client%{?_isa}
Requires:       libwayland-cursor%{?_isa}
Requires:       libwayland-egl%{?_isa}
Requires:       pulseaudio-libs%{?_isa}
Requires:       xdg-desktop-portal
Requires:       xdg-utils
# Mini apps and payment forms open in WebKit.
Recommends:     (webkitgtk6.0 or webkit2gtk4.1)

%description
Telegram Desktop, repackaged from the archive that Telegram publishes for Linux.
This is not a Telegram package. The updater of the app is turned off, because
the package manager replaces the app.

%prep
%setup -q -c
# A release with other files stops here, so that a person can look at them first.
test "$(find Telegram -type f | sort | tr '\n' ' ')" = \
  "Telegram/Telegram Telegram/TelegramHelpers/TelegramWidgetHelper Telegram/Updater "

%install
install -Dpm0755 Telegram/Telegram %{buildroot}%{appdir}/Telegram
install -Dpm0755 Telegram/TelegramHelpers/TelegramWidgetHelper \
  %{buildroot}%{appdir}/TelegramHelpers/TelegramWidgetHelper
install -d %{buildroot}%{_bindir}
ln -s ../lib/telegram-desktop/Telegram %{buildroot}%{_bindir}/Telegram

# Telegram turns its updater off when a file in this folder names the program. The updater
# would ask for the root password to replace the files. The program Updater is left out.
install -d %{buildroot}%{appdir}/externalupdater.d
echo %{appdir}/Telegram >%{buildroot}%{appdir}/externalupdater.d/rpm.conf

files=%{_sourcedir}/files
install -Dpm0644 $files/org.telegram.desktop.desktop \
  %{buildroot}%{_datadir}/applications/org.telegram.desktop.desktop
install -d %{buildroot}%{_datadir}/dbus-1/services
sed 's|@CMAKE_INSTALL_FULL_BINDIR@|%{_bindir}|' $files/org.telegram.desktop.service \
  >%{buildroot}%{_datadir}/dbus-1/services/org.telegram.desktop.service
for size in 16 32 48 64 128 256 512; do
  install -Dpm0644 $files/icon$size.png \
    %{buildroot}%{_datadir}/icons/hicolor/${size}x$size/apps/org.telegram.desktop.png
done
symbolic=%{buildroot}%{_datadir}/icons/hicolor/symbolic/apps
install -Dpm0644 $files/tray_monochrome.svg $symbolic/org.telegram.desktop-symbolic.svg
install -Dpm0644 $files/tray_monochrome_attention.svg $symbolic/org.telegram.desktop-attention-symbolic.svg
install -Dpm0644 $files/tray_monochrome_mute.svg $symbolic/org.telegram.desktop-mute-symbolic.svg
cp -p $files/LEGAL $files/LICENSE .

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/org.telegram.desktop.desktop
grep -qx 'Exec=%{_bindir}/Telegram' %{buildroot}%{_datadir}/dbus-1/services/org.telegram.desktop.service
# Fail if a release stops reading the file that turns the updater off.
strings -el %{buildroot}%{appdir}/Telegram | grep -qx '/externalupdater\.d'
# No file runs as root, and only the owner can write.
test -z "$(find %{buildroot} -perm /7000)"
test -z "$(find %{buildroot} ! -type l -perm /022)"

%files
%license LEGAL LICENSE
%{_bindir}/Telegram
%{appdir}
%{_datadir}/applications/org.telegram.desktop.desktop
%{_datadir}/dbus-1/services/org.telegram.desktop.service
%{_datadir}/icons/hicolor/*/apps/org.telegram.desktop.png
%{_datadir}/icons/hicolor/symbolic/apps/org.telegram.desktop*.svg
