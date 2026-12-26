# Repack of the official Bitwarden archive for Fedora 45, including the ostree
# variants. The program files are copied unmodified, except for two format names in
# the clipboard library. %%install explains that change, and %%check limits it.
#
# pinned_version is passed in by build.sh, which has already verified Source0.
%{!?pinned_version: %{error:run build.sh instead of calling rpmbuild directly}}

%global appdir %{_prefix}/lib/bitwarden
%global napi resources/app.asar.unpacked/node_modules/@bitwarden/desktop-napi/desktop_napi.linux-x64-gnu.node
# The names that the library offers for a copied text, and what they become.
%global names_old UTF8_STRINGtext/plain;charset=utf-8text/plain;charset=UTF-8STRING
%global names_new UTF8_STRINGx-bitwarden/not-served-1x-bitwarden/not-served-2STRING

# The app bundles private copies of libffmpeg and libvulkan. Without these
# filters the package would claim to provide libvulkan.so.1 to the whole system.
%global __provides_exclude_from ^%{appdir}/.*$
%global __requires_exclude ^libffmpeg\\.so.*$

Name:           bitwarden
Version:        %{pinned_version}
# Release starts at 0 so that an official "-1" build would replace it.
Release:        0.2.repack%{?dist}
Summary:        Password manager (repack of the official archive)
# The official build adds a few parts under Bitwarden's own license.
License:        GPL-3.0-only AND LicenseRef-Bitwarden
URL:            https://bitwarden.com
Source0:        bitwarden-%{version}.tar.gz
ExclusiveArch:  x86_64
BuildRequires:  desktop-file-utils
BuildRequires:  tar

# Linked libraries are detected automatically. These are loaded at run time.
Requires:       ca-certificates
Requires:       hicolor-icon-theme
Requires:       libnotify%{?_isa}
Requires:       xdg-desktop-portal
Requires:       xdg-utils
# The access token is encrypted with a key from the login keyring. Without a
# keyring, the app writes the token to its settings as plain text.
Requires:       (oo7-daemon or gnome-keyring or kf6-kwallet)
# "Unlock with system authentication" asks polkit for the password of the user.
Requires:       polkit

%description
Bitwarden for the desktop, repackaged from the archive that Bitwarden publishes
for Linux. This is not a Bitwarden package.

%prep
%setup -q -c -T
mkdir root
tar -xf %{SOURCE0} -C root --no-same-owner -p

%build
# The app writes this polkit file itself, as root, when system authentication is
# turned on. That fails on Silverblue, where /usr is read-only, so the package
# has the same text, taken out of the app.
LC_ALL=C sed -n '/^const polkitPolicy = `<?xml/,/^<\/policyconfig>`;$/p' root/resources/app.asar |
  sed -e '1s/^const polkitPolicy = `//' -e '$s/`;$//' >com.bitwarden.Bitwarden.policy
# The archive has the menu entry of the Flatpak. The app calls its window "bitwarden".
sed -e 's|^Exec=bitwarden |Exec=%{_bindir}/bitwarden |' -e 's|^Icon=.*|Icon=bitwarden|' \
  -e 's|^StartupWMClass=.*|StartupWMClass=bitwarden|' \
  root/resources/com.bitwarden.desktop.desktop >bitwarden.desktop

%install
install -d %{buildroot}%{_bindir} %{buildroot}%{_prefix}/lib
cp -a root %{buildroot}%{appdir}
# These are for the Flatpak and AppArmor.
rm -r %{buildroot}%{appdir}/resources/{icons,com.bitwarden.desktop.desktop,apparmor-profile}
# The library arboard 3.6.1 offers a copied text under three names and delivers it only
# as UTF8_STRING. An app that picks one of the other two, such as a browser on GNOME,
# pastes nothing. With other names in their place, GNOME offers UTF8_STRING under the
# usual name. Remove this when Bitwarden has the fix of
# https://github.com/1Password/arboard/pull/261.
LC_ALL=C sed -i 's#%{names_old}#%{names_new}#' %{buildroot}%{appdir}/%{napi}
ln -s ../lib/bitwarden/bitwarden %{buildroot}%{_bindir}/bitwarden
install -Dpm0644 bitwarden.desktop %{buildroot}%{_datadir}/applications/bitwarden.desktop
install -Dpm0644 com.bitwarden.Bitwarden.policy \
  %{buildroot}%{_datadir}/polkit-1/actions/com.bitwarden.Bitwarden.policy
for size in 16 32 64 128 256 512; do
  install -Dpm0644 root/resources/icons/${size}x$size.png \
    %{buildroot}%{_datadir}/icons/hicolor/${size}x$size/apps/bitwarden.png
done

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/bitwarden.desktop
grep -qx 'Exec=%{_bindir}/bitwarden %%u' %{buildroot}%{_datadir}/applications/bitwarden.desktop
test "$(grep -cE '^(Icon|StartupWMClass)=bitwarden$' %{buildroot}%{_datadir}/applications/bitwarden.desktop)" = 2
grep -q 'desktopName": "bitwarden.desktop"' root/resources/app.asar
# The policy has one action, and it asks for the password of the user each time.
policy=%{buildroot}%{_datadir}/polkit-1/actions/com.bitwarden.Bitwarden.policy
test "$(grep -c '<action ' $policy)" = 1
grep -q '<action id="com.bitwarden.Bitwarden.unlock">' $policy
grep -q '<allow_active>auth_self</allow_active>' $policy
test "$(tail -n1 $policy)" = '</policyconfig>'
# The updater is off on Linux. If a release turns it on, stop here: it would ask
# for the root password to replace files that belong to this package.
grep -q '^        const linuxCanUpdate = false;$' root/resources/app.asar
grep -q '!this.userDisabledUpdates() && (linuxCanUpdate || windowsCanUpdate || macCanUpdate);' root/resources/app.asar
# The change of the format names happened once, and changing them back gives the original
# file. A release with another arboard stops here: find out if it still needs the change.
grep -qa '/arboard-3\.6\.1/' root/%{napi}
test "$(grep -oaF '%{names_old}' root/%{napi} | wc -l)" = 1
test "$(grep -oaF '%{names_new}' %{buildroot}%{appdir}/%{napi} | wc -l)" = 1
test "$(LC_ALL=C sed 's#%{names_new}#%{names_old}#' %{buildroot}%{appdir}/%{napi} | sha256sum)" = "$(sha256sum <root/%{napi})"
# No other file of the app is different.
test "$(diff -rq --no-dereference root %{buildroot}%{appdir} | grep -c '^Files ')" = 1
# No file runs as root, and only the owner can write.
test -z "$(find %{buildroot} -perm /7000)"
test -z "$(find %{buildroot} ! -type l -perm /022)"
# Fail if a release adds a folder or a program that this spec would miss.
test "$(echo $(cd root && find . -mindepth 1 -type d | LC_ALL=C sort))" = "./locales ./resources ./resources/app.asar.unpacked \
./resources/app.asar.unpacked/node_modules ./resources/app.asar.unpacked/node_modules/@bitwarden \
./resources/app.asar.unpacked/node_modules/@bitwarden/desktop-napi ./resources/icons"
test "$(echo $(cd root && find . -maxdepth 1 -type f -perm /111 ! -name '*.so*' | LC_ALL=C sort))" = \
  "./bitwarden ./bitwarden-app ./chrome-sandbox ./chrome_crashpad_handler ./desktop_proxy"

%files
%license root/LICENSE.electron.txt
%{_bindir}/bitwarden
%{appdir}
%{_datadir}/applications/bitwarden.desktop
%{_datadir}/icons/hicolor/*/apps/bitwarden.png
%{_datadir}/polkit-1/actions/com.bitwarden.Bitwarden.policy
