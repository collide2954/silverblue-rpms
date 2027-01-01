# shellcheck shell=bash
# shellcheck disable=SC2034  # the scripts that load this file use the variables
# Functions for the other scripts.

root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

die() { echo "error: $*" >&2; exit 1; }

# Read packages/NAME/repo.conf into $repo_url, $suite, $component, $key_fingerprint and
# $max_age_days. A package with its own newest.py needs only $repo_url. A package that is built
# from a Git repository has $git_url, $git_branch, $git_build and $git_rpms instead. It can name
# the files that go into the package in $git_paths, so that update.sh skips commits to other files.
# With repeatable=no, two builds of the same version can differ, and build.sh does not compare them.
# With publish=no, the license does not let others pass the package on, so CI only builds it. For the
# others, $source_url is the address of the source, where VERSION stands for the version.
load_package() {
  [[ $1 =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ && -f $root/packages/$1/repo.conf ]] || die "no package named '$1'"
  package=$1
  package_dir=$root/packages/$1
  repo_url='' suite='' component=main key_fingerprint='' max_age_days=''
  git_url='' git_branch='' git_build='' git_rpms='' git_paths='' upstream_url='' repeatable=yes
  publish=yes source_url=''
  # shellcheck source=/dev/null
  . "$package_dir/repo.conf"
  if [ -n "$git_url" ]; then
    [[ $git_url == https://* && -z $repo_url && -n $git_branch && -n $git_build && -n $git_rpms ]] ||
      die "$package_dir/repo.conf is not complete"
    return
  fi
  [[ $repo_url == https://* ]] &&
    [[ -e $package_dir/newest.py || (-n $suite && $key_fingerprint =~ ^[0-9A-F]{40}$) ]] ||
    die "$package_dir/repo.conf is not complete"
}

# Read a lock file into $version, $path, $sha256 and $epoch.
read_lock() {
  version=$(sed -n 's/^version=//p' "$1")
  path=$(sed -n 's/^path=//p' "$1")
  sha256=$(sed -n 's/^sha256=//p' "$1")
  epoch=$(sed -n 's/^epoch=//p' "$1")
  check_entry "$version" "$path" "$sha256"
  [[ $epoch =~ ^[0-9]+$ ]] || die "$1 has no valid epoch"
}

# Read the lock file of a package from a Git repository into $commit, $epoch and $content.
read_git_lock() {
  commit=$(sed -n 's/^commit=//p' "$1")
  epoch=$(sed -n 's/^epoch=//p' "$1")
  content=$(sed -n 's/^content=//p' "$1")
  [[ $commit =~ ^[0-9a-f]{40}$ ]] || die "$1 has no valid commit"
  [[ $epoch =~ ^[0-9]+$ ]] || die "$1 has no valid epoch"
}

# These values come from a server and end up in file names and commands.
check_entry() {
  [[ $1 =~ ^([0-9]+:)?[0-9]+(\.[0-9a-z]+)+$ ]] || die "not a version: '$1'"
  [[ $2 =~ ^[a-z][A-Za-z0-9/._-]*(_amd64\.deb|\.x86_64\.rpm|\.tar\.(gz|xz)|\.AppImage|\.snap)$ && $2 != *..* ]] || die "not a package path: '$2'"
  [[ $3 =~ ^[0-9a-f]{64}$ ]] || die "not a SHA-256 checksum: '$3'"
}

fetch() {
  curl --fail --silent --show-error --location --proto '=https' --tlsv1.2 --output "$2" "$1" ||
    die "could not download $1"
}

# verify_signature RELEASE SIGNATURE KEY FINGERPRINT
# Accept one good signature, by the expected primary key, over SHA-256 or stronger.
verify_signature() {
  local home status
  home=$(mktemp -d)
  gpg --homedir "$home" --batch --quiet --dearmor --output "$home/key.gpg" "$3" 2>/dev/null ||
    { rm -rf "$home"; die "cannot read the key $3"; }
  status=$(gpgv --homedir "$home" --keyring "$home/key.gpg" --status-fd 1 "$2" "$1" 2>/dev/null) ||
    { rm -rf "$home"; die "the signature on the repository metadata is not valid"; }
  rm -rf "$home"
  if grep -qE '^\[GNUPG:\] (BADSIG|ERRSIG|EXPSIG|EXPKEYSIG|REVKEYSIG) ' <<<"$status"; then
    die "the signature or its key has expired or was revoked"
  fi
  [ "$(grep -c '^\[GNUPG:\] NEWSIG' <<<"$status")" = 1 ] || die "expected exactly one signature"
  grep -qE "^\[GNUPG:\] VALIDSIG [0-9A-F]{40} [0-9-]+ [0-9]+ [0-9]+ [0-9]+ [0-9]+ [0-9]+ (8|9|10) 00 $4\$" \
    <<<"$status" || die "the repository metadata is not signed by $4"
}

# Print the day the metadata was signed, in seconds. Refuse metadata that is out of date,
# because an old index still has a good signature and can hide a security update.
release_epoch() {
  local signed until now
  now=$(date +%s)
  signed=$(sed -n 's/^Date: //p' "$1")
  signed=$(date -d "${signed:-missing}" +%s 2>/dev/null) || die "the repository metadata has no valid date"
  until=$(sed -n 's/^Valid-Until: //p' "$1")
  if [ -n "$until" ]; then
    until=$(date -d "$until" +%s 2>/dev/null) || die "the repository metadata has no valid end date"
  else
    [ -n "$max_age_days" ] || die "the repository metadata has no end date, and repo.conf has no max_age_days"
    until=$((signed + max_age_days * 86400))
  fi
  [ "$signed" -le $((now + 86400)) ] || die "the repository metadata is dated in the future"
  [ "$until" -gt "$now" ] || die "the repository metadata is out of date (signed $(date -d "@$signed" +%F))"
  echo "$signed"
}

# verify_index RELEASE PACKAGES
verify_index() {
  local want
  want=$(awk -v file="$component/binary-amd64/Packages" \
    '/^SHA256:/ {f=1; next} /^[^ ]/ {f=0} f && $3 == file {print $1}' "$1")
  [[ $want =~ ^[0-9a-f]{64}$ ]] || die "the repository metadata has no checksum for the package index"
  echo "$want  $2" | sha256sum --check --status || die "the package index does not match the signed metadata"
}

# newest_entry PACKAGES NAME: print the version, path and checksum of the newest version.
newest_entry() {
  awk -v RS= -v name="$2" '{
    n = v = p = s = ""
    count = split($0, line, "\n")
    for (i = 1; i <= count; i++) {
      split(line[i], w, " ")
      if (w[1] == "Package:") n = w[2]
      if (w[1] == "Version:") v = w[2]
      if (w[1] == "Filename:") p = w[2]
      if (w[1] == "SHA256:") s = w[2]
    }
    if (n == name) print v, p, s
  }' "$1" | sort_versions | tail -n1
}

# Sort lines that start with a version, the newest last. A Debian epoch, such as "1:", counts more
# than the rest of the version, and a version without one has the epoch 0.
sort_versions() { sed -E '/^[0-9]+:/!s/^/0:/' | sort -V | sed 's/^0://'; }
