# Repack of the official GitHub CLI .deb for Fedora 45, including the ostree
# variants. The program files are copied unmodified; only the packaging is new.
#
# pinned_version is passed in by build.sh, which has already verified Source0.
%{!?pinned_version: %{error:run build.sh instead of calling rpmbuild directly}}

Name:           gh
Version:        %{pinned_version}
# Release starts at 0 so that a "-1" build of Fedora would replace it.
Release:        0.1.repack%{?dist}
Summary:        GitHub command line tool (repack of the official .deb)
License:        MIT
URL:            https://cli.github.com
Source0:        gh_%{version}_amd64.deb
ExclusiveArch:  x86_64
BuildRequires:  binutils
BuildRequires:  tar

# The program is linked statically. It runs git, and opens pages in the browser.
Requires:       git-core
Recommends:     xdg-utils

%description
The GitHub CLI, repackaged from the .deb that GitHub publishes for Debian and Ubuntu.
This is not a GitHub package.

%prep
%setup -q -c -T
ar x %{SOURCE0}
mkdir root
tar -xf data.tar.* -C root --no-same-owner -p
# The .deb has no install script. A release that adds one stops here.
test "$(echo $(tar -tf control.tar.* | sed 's|^\./||' | sort))" = "control md5sums"

%install
install -Dpm0755 root/usr/bin/gh %{buildroot}%{_bindir}/gh
install -Dpm0644 root/usr/share/bash-completion/completions/gh %{buildroot}%{_datadir}/bash-completion/completions/gh
install -Dpm0644 root/usr/share/fish/vendor_completions.d/gh.fish %{buildroot}%{_datadir}/fish/vendor_completions.d/gh.fish
install -Dpm0644 root/usr/share/zsh/site-functions/_gh %{buildroot}%{_datadir}/zsh/site-functions/_gh
install -d %{buildroot}%{_mandir}/man1
install -pm0644 root/usr/share/man/man1/gh*.1* %{buildroot}%{_mandir}/man1/

%check
%{buildroot}%{_bindir}/gh --version | grep -q '^gh version %{version} '
# Fail if a release adds a file that this spec would miss.
test -z "$(find root ! -type d | grep -vE \
  '^root/usr/(bin/gh|share/(man/man1/gh[^/]*|bash-completion/completions/gh|fish/vendor_completions.d/gh.fish|zsh/(site-functions|vendor-completions)/_gh))$')"
# No file runs as root, and only the owner can write.
test -z "$(find %{buildroot} -perm /7000)"
test -z "$(find %{buildroot} ! -type l -perm /022)"

%files
%{_bindir}/gh
%{_datadir}/bash-completion/completions/gh
%{_datadir}/fish/vendor_completions.d/gh.fish
%{_datadir}/zsh/site-functions/_gh
%{_mandir}/man1/gh*.1*
