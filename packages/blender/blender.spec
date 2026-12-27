# Repack of the official Blender build for Fedora 45, including the ostree variants. The
# program files are copied unmodified; only the packaging and the compiled Python files are new.
#
# pinned_version is passed in by build.sh, which has already verified Source0.
%{!?pinned_version: %{error:run build.sh instead of calling rpmbuild directly}}

%global appdir %{_prefix}/lib/blender
%global series %(echo %{pinned_version} | cut -d. -f1,2)

# Blender brings most of its libraries. RPM would list them as if the system had to have them, or
# as if this package had them for all programs. The check at the end keeps the list below complete.
%global __provides_exclude_from ^%{appdir}/.*$
%global __requires_exclude_from ^%{appdir}/.*$

Name:           blender
Version:        %{pinned_version}
# Release starts at 0 so that a "-1" build of Fedora would replace it.
Release:        0.1.repack%{?dist}
Summary:        3D modeling, animation and rendering (repack of the official build)
License:        GPL-3.0-or-later
URL:            https://www.blender.org
Source0:        blender-%{version}.snap
ExclusiveArch:  x86_64
BuildRequires:  binutils
BuildRequires:  desktop-file-utils
BuildRequires:  squashfs-tools

Requires:       hicolor-icon-theme
# The libraries that the program takes from the system.
Requires:       glibc%{?_isa}
Requires:       libICE%{?_isa}
Requires:       libSM%{?_isa}
Requires:       libX11%{?_isa}
Requires:       libXext%{?_isa}
Requires:       libXfixes%{?_isa}
Requires:       libXi%{?_isa}
Requires:       libXrender%{?_isa}
Requires:       libXt%{?_isa}
Requires:       libgcc%{?_isa}
Requires:       libglvnd-glx%{?_isa}
Requires:       libglvnd-opengl%{?_isa}
Requires:       libstdc++%{?_isa}
Requires:       libuuid%{?_isa}
Requires:       libxkbcommon%{?_isa}
Requires:       ncurses-libs%{?_isa}
# These are loaded at run time, for a window on Wayland and for sound.
Requires:       libdecor%{?_isa}
Requires:       libglvnd-egl%{?_isa}
Requires:       libwayland-client%{?_isa}
Requires:       libwayland-cursor%{?_isa}
Requires:       libwayland-egl%{?_isa}
Requires:       pulseaudio-libs%{?_isa}
Requires:       vulkan-loader%{?_isa}
Recommends:     xdg-utils

%description
Blender, repackaged from the build that the Blender Foundation publishes for Linux.
This is not a package of the Blender Foundation.

%prep
%setup -q -c -T
unsquashfs -quiet -no-progress -no-xattrs -dest root %{SOURCE0}
# A release with another file here stops the build, so that a person can look at it first.
test "$(echo $(LC_ALL=C ls root))" = "%{series} blender blender-launcher blender-symbolic.svg\
 blender-system-info.sh blender-thumbnailer blender-wrapper blender.desktop blender.svg copyright.txt\
 lib license meta readme.html usr"
# The signature does not name the version or the channel.
grep -qx 'version: %{version}' root/meta/snap.yaml
grep -qx 'grade: stable' root/meta/snap.yaml
# The snap adds these to the files of blender.org: its description, a start script, and copies of
# X11 libraries that Fedora has.
test "$(echo $(LC_ALL=C ls root/usr root/usr/lib root/usr/share))" = "root/usr: lib share\
 root/usr/lib: x86_64-linux-gnu root/usr/share: X11 doc lintian man"
test -z "$(find root/usr/lib -type f ! -name 'libX*' ! -name 'libxcb*')"
rm -r root/meta root/usr root/blender-wrapper

%build
# The archive on blender.org has the menu entry with this icon name.
sed 's|^Icon=${SNAP}/blender.svg$|Icon=blender|' root/blender.desktop >blender.desktop
cat >blender.thumbnailer <<'EOF'
[Thumbnailer Entry]
TryExec=%{_bindir}/blender-thumbnailer
Exec=%{_bindir}/blender-thumbnailer %%i %%o
MimeType=application/x-blender;
EOF

%install
install -d %{buildroot}%{_bindir} %{buildroot}%{_prefix}/lib
cp -a root %{buildroot}%{appdir}
rm %{buildroot}%{appdir}/blender.desktop
ln -s ../lib/blender/blender ../lib/blender/blender-thumbnailer %{buildroot}%{_bindir}/
install -Dpm0644 blender.desktop %{buildroot}%{_datadir}/applications/blender.desktop
install -Dpm0644 blender.thumbnailer %{buildroot}%{_datadir}/thumbnailers/blender.thumbnailer
install -Dpm0644 root/blender.svg %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/blender.svg
install -Dpm0644 root/blender-symbolic.svg \
  %{buildroot}%{_datadir}/icons/hicolor/symbolic/apps/blender-symbolic.svg
# Python cannot store its compiled files in /usr. Without them, each start takes several seconds
# more. The files name no date, because ostree sets all dates to zero. The order and the size of
# the groups are fixed, and -B stops Python from writing files of its own, so that each build
# gives the same bytes.
cd %{buildroot}%{appdir}
find %{series} -name '*.py' | LC_ALL=C sort | PYTHONHASHSEED=0 xargs -P 4 -n 100 \
  %{series}/python/bin/python3.* -B -s -P -m compileall -q --invalidation-mode unchecked-hash -p %{appdir}

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/blender.desktop
grep -qx 'Icon=blender' %{buildroot}%{_datadir}/applications/blender.desktop
grep -qx 'Exec=blender %%f' %{buildroot}%{_datadir}/applications/blender.desktop
# Nothing in the program folder is different, apart from the compiled files.
diff -r --no-dereference --exclude=__pycache__ root %{buildroot}%{appdir} >differences || :
test "$(cat differences)" = "Only in root: blender.desktop"
# Each Python file has a compiled one, and none of them depends on a date or on the build folder.
test "$(find %{buildroot}%{appdir} -name '*.pyc' | wc -l)" = "$(find root/%{series} -name '*.py' | wc -l)"
find %{buildroot}%{appdir} -name '*.pyc' -exec head -qc 8 {} + | od -An -v -tx1 -w8 | LC_ALL=C sort -u >formats
test "$(wc -l <formats)" = 1
grep -q ' 01 00 00 00$' formats
test -z "$(grep -rlaF --include='*.pyc' %{buildroot} %{buildroot}%{appdir})"
# Fail if a release needs a library that it does not bring and that is not required above. Three
# of these belong to the drivers of graphics cards: CUDA, HIP and oneAPI.
cd %{buildroot}%{appdir}
find . -type f \( -name '*.so*' -o -perm /111 \) | while read -r file; do
  LC_ALL=C readelf -d "$file" 2>/dev/null | sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p'
done | LC_ALL=C sort -u >$OLDPWD/needed
find . -name '*.so*' -printf '%%f\n' | LC_ALL=C sort -u >$OLDPWD/bundled
cd - >/dev/null
test "$(echo $(LC_ALL=C comm -23 needed bundled))" = "ld-linux-x86-64.so.2 libGL.so.1 libGLX.so.0\
 libICE.so.6 libOpenGL.so.0 libSM.so.6 libX11.so.6 libXext.so.6 libXfixes.so.3 libXi.so.6 libXrender.so.1\
 libXt.so.6 libamdhip64.so.7 libc.so.6 libcuda.so.1 libdl.so.2 libgcc_s.so.1 libm.so.6 libncursesw.so.6\
 libpanelw.so.6 libpthread.so.0 librt.so.1 libstdc++.so.6 libtinfo.so.6 libutil.so.1 libuuid.so.1\
 libxkbcommon.so.0 libze_loader.so.1"
# No file runs as root, and only the owner can write.
test -z "$(find %{buildroot} -perm /7000)"
test -z "$(find %{buildroot} ! -type l -perm /022)"

%files
%license root/copyright.txt root/license
%{_bindir}/blender
%{_bindir}/blender-thumbnailer
%{appdir}
%{_datadir}/applications/blender.desktop
%{_datadir}/icons/hicolor/scalable/apps/blender.svg
%{_datadir}/icons/hicolor/symbolic/apps/blender-symbolic.svg
%{_datadir}/thumbnailers/blender.thumbnailer
