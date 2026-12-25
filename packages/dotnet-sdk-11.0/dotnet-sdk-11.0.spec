# Repack of the official .NET SDK archive for Fedora 45, including the ostree
# variants. The program files are copied unmodified; only the packaging is new.
#
# pinned_version is passed in by build.sh, which has already verified Source0.
%{!?pinned_version: %{error:run build.sh instead of calling rpmbuild directly}}

%global appdir %{_prefix}/lib/dotnet
# The SDK 11.0.101 belongs to the feature band 11.0.100.
%global band %(echo %{pinned_version} | sed 's/..$/00/')

# The libraries are private to .NET. The tracing library wants an old lttng-ust that Fedora
# does not have, and .NET runs without it.
%global __provides_exclude_from ^%{appdir}/.*$
%global __requires_exclude ^(liblttng-ust|libmscordaccore|libaspnetcoretools)\\.so.*$

Name:           dotnet-sdk-11.0
Version:        %{pinned_version}
# Release starts at 0 so that a "-1" build of Fedora would replace it.
Release:        0.1.repack%{?dist}
Summary:        .NET 11 SDK with its runtimes (repack of the official archive)
# See ThirdPartyNotices.txt for the parts from other projects.
License:        MIT
URL:            https://dotnet.microsoft.com
Source0:        dotnet-sdk-11.0-%{version}.tar.gz
ExclusiveArch:  x86_64
BuildRequires:  tar

# Linked libraries are detected automatically. These are loaded at run time.
Requires:       ca-certificates
Requires:       krb5-libs%{?_isa}
Requires:       libicu%{?_isa}
Requires:       openssl-libs%{?_isa}
Requires:       tzdata
# The packages of Fedora also own /usr/bin/dotnet.
Conflicts:      dotnet-host

%description
The .NET 11 SDK with the .NET and ASP.NET Core runtimes, repackaged from the archive that
Microsoft publishes for Linux. This is not a Microsoft package.

%prep
%setup -q -c
# A release with another folder stops here, so that a person can look at it first.
test "$(echo $(LC_ALL=C ls))" = \
  "LICENSE.txt ThirdPartyNotices.txt dnx dotnet host packs sdk sdk-manifests shared templates"

%install
install -d %{buildroot}%{appdir} %{buildroot}%{_bindir} %{buildroot}%{_sysconfdir}/dotnet
cp -a dnx dotnet host packs sdk sdk-manifests shared templates %{buildroot}%{appdir}/
chmod -R u=rwX,go=rX %{buildroot}%{appdir}
ln -s ../lib/dotnet/dotnet ../lib/dotnet/dnx %{buildroot}%{_bindir}/

# Apps that are built with the SDK read this file to find the runtime.
echo %{appdir} >%{buildroot}%{_sysconfdir}/dotnet/install_location

# /usr is read-only on Silverblue. This empty file makes "dotnet workload install" write to the
# home folder.
install -d %{buildroot}%{appdir}/metadata/workloads/%{band}
touch %{buildroot}%{appdir}/metadata/workloads/%{band}/userlocal

%check
export HOME=$PWD/home DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1
test "$(%{buildroot}%{appdir}/dotnet --version)" = "%{version}"
# No file runs as root, and only the owner can write.
test -z "$(find %{buildroot} -perm /7000)"
test -z "$(find %{buildroot} ! -type l -perm /022)"

%files
%license LICENSE.txt ThirdPartyNotices.txt
%{_bindir}/dnx
%{_bindir}/dotnet
%{appdir}
%dir %{_sysconfdir}/dotnet
%{_sysconfdir}/dotnet/install_location
