# Repack of the official VirtualBox RPM for Fedora 45, for the ostree variants. The program
# files are copied unmodified, except for one message. The kernel modules are compiled on the
# computer that installs the package.
#
# pinned_version is passed in by build.sh, which has already verified the sources.
%{!?pinned_version: %{error:run build.sh instead of calling rpmbuild directly}}

%global scripts_sha256 06be626125526be55664fe514a05353b200f55f851640de93c7ab771d6950bb1

# VirtualBox looks for its files here and nowhere else.
%global appdir %{_prefix}/lib/virtualbox
# These programs open the driver, which belongs to root.
%global setuid VirtualBoxVM VBoxHeadless VBoxNetDHCP VBoxNetNAT VBoxNetAdpCtl

# The libraries of the app are private, and it brings its own copy of Qt.
%global __provides_exclude_from ^%{appdir}/.*$
%global __requires_exclude ^((VBox|UICommon|VirtualBox|libQt6[A-Za-z]*VBox).*|libvpx)\\.so.*$

Name:           virtualbox-7.2
Version:        %{pinned_version}
# Release starts at 0 so that an official "-1" build would replace it.
Release:        0.1.repack%{?dist}
Summary:        Virtual machines (repack of the official RPM)
License:        GPL-3.0-only
URL:            https://www.virtualbox.org
Source0:        virtualbox-7.2-%{version}.x86_64.rpm
Source1:        libvpx9_1.15.0-2.1+deb13u1_amd64.deb
ExclusiveArch:  x86_64
BuildRequires:  binutils
BuildRequires:  cpio
BuildRequires:  desktop-file-utils
BuildRequires:  tar
BuildRequires:  xz

# For the kernel modules. This package has the same version as the kernel that is installed.
Requires:       kernel-devel-matched
Requires:       binutils
Requires:       gcc
Requires:       kmod
Requires:       make
Requires:       elfutils-libelf-devel
# Linked libraries are detected automatically. These are loaded at run time.
Requires:       hicolor-icon-theme
Requires:       iproute
Requires:       libXcursor%{?_isa}
Requires:       procps-ng
Requires:       vulkan-loader%{?_isa}
Recommends:     alsa-lib%{?_isa}
Recommends:     pulseaudio-libs%{?_isa}
# The packages of RPM Fusion and Oracle have the same commands and modules.
Conflicts:      VirtualBox
Conflicts:      VirtualBox-7.2

%description
Oracle VirtualBox, repackaged from the RPM that Oracle publishes for Fedora. This is not an
Oracle package. It has the additions for guests and lacks the Extension Pack.

%prep
%setup -q -c -T
mkdir root vpx
(cd root && rpm2cpio %{SOURCE0} | cpio --quiet -idm)
# This spec does by hand what the install scripts of the RPM do on Fedora. A release
# with different scripts stops here. Read them, then change the checksum.
rpm -qp --nosignature --scripts %{SOURCE0} | sha256sum | grep -q '^%{scripts_sha256} '
cd vpx
ar x %{SOURCE1}
tar -xf data.tar.* --no-same-owner

%install
install -d %{buildroot}%{_bindir} %{buildroot}%{_prefix}/lib %{buildroot}%{_datadir}/mime/packages
cp -a root/usr/lib/virtualbox %{buildroot}%{appdir}
# These scripts write to /usr and /etc, which only the package manager does here.
rm %{buildroot}%{appdir}/{check_module_dependencies,postinst-common,prerm-common,routines,vboxdrv}.sh
rm %{buildroot}%{appdir}/{vboxautostart,vboxballoonctrl,vboxweb}-service.sh
# These two styles need GTK 2, which Fedora has only for old programs. The one for GTK 3 stays.
rm %{buildroot}%{appdir}/plugins/platformthemes/libqgtk2VBox.so
rm -r %{buildroot}%{appdir}/plugins/styles
# rpmbuild detects the libraries only of files that can run.
find %{buildroot}%{appdir} -name '*.so*' -type f -exec chmod 0755 {} +
# Fedora 45 has a newer version of this library. VirtualBox records the screen with it.
install -pm0755 vpx/usr/lib/x86_64-linux-gnu/libvpx.so.9.1.0 %{buildroot}%{appdir}/libvpx.so.9

cp -a root/usr/bin/. %{buildroot}%{_bindir}/
ln -sf ../lib/virtualbox/{vbox-img,vboximg-mount} %{buildroot}%{_bindir}/
sed -i 's|sudo /sbin/vboxconfig|sudo modprobe vboxdrv|' %{buildroot}%{_bindir}/VBox
cp -a root/usr/share/virtualbox root/usr/share/icons root/usr/share/applications %{buildroot}%{_datadir}/
install -pm0644 root/usr/share/mime/packages/virtualbox.xml %{buildroot}%{_datadir}/mime/packages/
# VirtualBox opens its manual from this folder.
install -d %{buildroot}%{_datadir}/doc/VirtualBox-7.2
install -pm0644 root/usr/share/doc/VirtualBox-7.2/{LICENSE,UserManual.*} %{buildroot}%{_datadir}/doc/VirtualBox-7.2/

install -pm0755 %{_sourcedir}/files/build-modules %{buildroot}%{appdir}/build-modules
# VBoxVolInfo reads the layout of disks for statistics, and works without the rights of root.
chmod 0755 %{buildroot}%{appdir}/VBoxVolInfo
for program in %{setuid}; do chmod 4511 %{buildroot}%{appdir}/$program; done
install -Dpm0644 %{_sourcedir}/files/60-vboxdrv.rules %{buildroot}%{_prefix}/lib/udev/rules.d/60-vboxdrv.rules
install -Dpm0644 %{_sourcedir}/files/virtualbox.sysusers %{buildroot}%{_prefix}/lib/sysusers.d/virtualbox.conf
# SELinux keeps systemd-modules-load from the list of kernel functions that the driver looks up,
# so modprobe loads the modules.
install -d %{buildroot}%{_prefix}/lib/systemd/system/sysinit.target.wants
for module in vboxdrv vboxnetflt vboxnetadp; do
  ln -s ../modprobe@.service %{buildroot}%{_prefix}/lib/systemd/system/sysinit.target.wants/modprobe@$module.service
done

%post
%{appdir}/build-modules

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/virtualbox.desktop
grep -q 'sudo modprobe vboxdrv' %{buildroot}%{_bindir}/VBox
! grep -rq vboxconfig %{buildroot}%{_bindir}
# Each setuid program of the RPM is known here.
test "$(rpm -qplv --nosignature %{SOURCE0} | sed -n 's|^-r-s--x--x .*/||p' | sort | xargs)" = \
  "$(echo %{setuid} VBoxVolInfo | xargs -n1 | sort | xargs)"
test "$(find %{buildroot} -perm /7000 -printf '%%f\n' | sort | xargs)" = "$(echo %{setuid} | xargs -n1 | sort | xargs)"
test -z "$(find %{buildroot} ! -type l -perm /022)"
# The rules for devices are the ones of this version.
sed -n '/^udev_write_vboxdrv()/,/^## Generate our udev/p' root/usr/lib/virtualbox/vboxdrv.sh |
  sha256sum | grep -q '^f19e93763f9715bb73c89f0f87379a15fd1cd1a7cc31a7a69938047e7f7ae7fe '
# Only this library is missing in Fedora, and only this file uses it.
test "$(find %{buildroot}%{appdir} -name '*.so' -exec sh -c 'readelf -d "$1" | grep -q libvpx.so.9' _ {} \; -printf '%%f')" = VBoxC.so
# Fail if a release adds a folder that this spec would miss. It leaves out the module for
# scripts in Python, because the one in the RPM is for an older version.
test "$(echo $(ls root/usr/share))" = "applications doc icons mime pixmaps virtualbox"
test -z "$(find root ! -type d | grep -vE '^root/usr/(bin|lib/(\.build-id|python3[^/]*|virtualbox)|share|src)/')"

%files
%license root/usr/share/doc/VirtualBox-7.2/LICENSE
%{_bindir}/VBox*
%{_bindir}/VirtualBox*
%{_bindir}/vbox*
%{_bindir}/virtualbox*
%{appdir}
%{_datadir}/applications/virtualbox.desktop
%{_datadir}/doc/VirtualBox-7.2
%{_datadir}/icons/hicolor/*/*/virtualbox*
%{_datadir}/mime/packages/virtualbox.xml
%{_datadir}/virtualbox
%{_prefix}/lib/systemd/system/sysinit.target.wants/modprobe@vbox*.service
%{_prefix}/lib/sysusers.d/virtualbox.conf
%{_prefix}/lib/udev/rules.d/60-vboxdrv.rules
