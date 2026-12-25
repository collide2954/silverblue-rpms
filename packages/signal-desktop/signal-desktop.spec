# Repack of the official signal-desktop .deb for Fedora 45, including the ostree
# variants. The program files are copied unmodified; only the packaging is new.
#
# pinned_version is passed in by build.sh, which has already verified Source0.
%{!?pinned_version: %{error:run build.sh instead of calling rpmbuild directly}}

%global postinst_sha256 2d6e907abbf43a38cb3436d269f33c8c5a81f16d2aec127c414c72749c4aa0a5

%global appdir %{_prefix}/lib/signal-desktop

# The app bundles private copies of libffmpeg and libvulkan. Without these
# filters the package would claim to provide libvulkan.so.1 to the whole system.
%global __provides_exclude_from ^%{appdir}/.*$
%global __requires_exclude ^libffmpeg\\.so.*$

Name:           signal-desktop
Version:        %{pinned_version}
# Release starts at 0 so that an official "-1" build would replace it.
Release:        0.1.repack%{?dist}
Summary:        Private messaging from your desktop (repack of the official .deb)
License:        AGPL-3.0-only
URL:            https://signal.org
Source0:        signal-desktop_%{version}_amd64.deb
ExclusiveArch:  x86_64
BuildRequires:  binutils
BuildRequires:  desktop-file-utils
BuildRequires:  tar
BuildRequires:  xz

# Linked libraries are detected automatically. These are loaded at run time.
Requires:       ca-certificates
Requires:       hicolor-icon-theme
Requires:       libnotify%{?_isa}
Requires:       pulseaudio-libs%{?_isa}
Requires:       xdg-desktop-portal
Requires:       xdg-utils
# The key of the message database is encrypted with a key from the login keyring.
# Without a keyring, Signal writes the database key to its settings as plain text.
Requires:       libsecret%{?_isa}
Requires:       (oo7-daemon or gnome-keyring or kf6-kwallet)
# Signal asks for the password before it exports messages or shows the recovery key.
Requires:       polkit

%description
Signal Desktop, repackaged from the .deb that Signal publishes for Debian and
Ubuntu. This is not a Signal package, and Signal does not support the app on
Fedora.

%prep
%setup -q -c -T
ar x %{SOURCE0}
mkdir root
tar -xf data.tar.* -C root --no-same-owner -p
# This spec does by hand what the install script of the .deb does on Fedora. A release
# with a different script stops here. Read the script, then change the checksum.
tar -xOf control.tar.* ./postinst | sha256sum | grep -q '^%{postinst_sha256} '

%install
install -d %{buildroot}%{_bindir} %{buildroot}%{_prefix}/lib %{buildroot}%{_datadir}
# On Silverblue, /opt is a link to /var/opt, so the app goes to /usr/lib.
cp -a root/opt/Signal %{buildroot}%{appdir}
cp -a root/usr/share/icons %{buildroot}%{_datadir}/
ln -s ../lib/signal-desktop/signal-desktop %{buildroot}%{_bindir}/signal-desktop
sed 's|^Exec=/opt/Signal/signal-desktop |Exec=%{_bindir}/signal-desktop |' \
  root/usr/share/applications/signal-desktop.desktop >signal-desktop.desktop
install -Dpm0644 signal-desktop.desktop %{buildroot}%{_datadir}/applications/signal-desktop.desktop
# The names are the ones that the install script uses. It leaves out link-device, and
# Signal then refuses that action because it cannot ask for the password.
for policy in enable-backups link-device plaintext-export view-aep; do
  install -Dpm0644 root/opt/Signal/resources/org.signalapp.$policy.policy \
    %{buildroot}%{_datadir}/polkit-1/actions/org.signalapp.signal-desktop.$policy.policy
done
# Signal watches this file for updates and reports an error when it is missing.
touch %{buildroot}%{appdir}/.signal-postinst
# Fedora allows user namespaces, so Chromium does not need a setuid sandbox helper.
# Without the setuid bit, Signal refuses to start when it cannot make a sandbox.
chmod 0755 %{buildroot}%{appdir}/chrome-sandbox

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/signal-desktop.desktop
grep -qx 'Exec=%{_bindir}/signal-desktop %%U' %{buildroot}%{_datadir}/applications/signal-desktop.desktop
test -x %{buildroot}%{appdir}/signal-desktop
# No file runs as root, and only the owner can write.
test -z "$(find %{buildroot} -perm /7000)"
test -z "$(find %{buildroot} ! -type l -perm /022)"
# Fail if a release adds a policy or a folder that this spec would miss.
test "$(ls root/opt/Signal/resources/*.policy | wc -l)" = 4
test "$(echo $(ls root root/opt root/usr root/usr/share))" = \
  "root: opt usr root/opt: Signal root/usr: share root/usr/share: applications doc icons"

%files
%license root/opt/Signal/LICENSE.electron.txt
%{_bindir}/signal-desktop
%{appdir}
%{_datadir}/applications/signal-desktop.desktop
%dir %{_datadir}/icons/hicolor/1024x1024
%dir %{_datadir}/icons/hicolor/1024x1024/apps
%{_datadir}/icons/hicolor/*/apps/signal-desktop.png
%{_datadir}/polkit-1/actions/org.signalapp.signal-desktop.*.policy
