#!/usr/bin/env bash
# Pin the newest version that the vendor has signed, or the newest commit: ./update.sh [PACKAGE...]
# Without a name, all packages are checked. The pin is packages/PACKAGE/lock.
set -euo pipefail
. "$(dirname "$0")/lib.sh"

update() {
  load_package "$1"
  local work=$tmp/$package found signed new
  mkdir "$work"
  if [ -n "$git_url" ]; then update_git "$work"; return; fi
  if [ -e "$package_dir/lock" ]; then read_lock "$package_dir/lock"; fi

  if [ -e "$package_dir/newest.py" ]; then
    # This vendor has no signed Debian repository. The script does the checks. It prints only
    # the version when that is the pinned one.
    found=$(python3 -I "$package_dir/newest.py" "$work" "$version")
    read -r -a new <<<"$found"
    if [ "${new[*]}" = "$version" ]; then
      echo "$package $version is the newest version"
      return
    fi
  else
    fetch "$repo_url/dists/$suite/Release" "$work/Release"
    fetch "$repo_url/dists/$suite/Release.gpg" "$work/Release.gpg"
    verify_signature "$work/Release" "$work/Release.gpg" "$package_dir/signing-key.asc" "$key_fingerprint"
    signed=$(release_epoch "$work/Release")
    fetch "$repo_url/dists/$suite/$component/binary-amd64/Packages" "$work/Packages"
    verify_index "$work/Release" "$work/Packages"
    read -r -a new <<<"$(newest_entry "$work/Packages" "$package") $signed"
  fi
  [ "${#new[@]}" = 4 ] || die "found no complete entry for $package"
  check_entry "${new[@]:0:3}"
  signed=${new[3]}
  [[ $signed =~ ^[0-9]+$ ]] || die "$package has no valid day of signing"

  if [ -n "$version" ]; then
    [ "$signed" -ge "$epoch" ] || die "$package: the repository metadata is older than the pinned version"
    if [ "${new[0]}" = "$version" ]; then
      [ "${new[2]}" = "$sha256" ] || die "$package $version has a different checksum than the one pinned"
      echo "$package $version is the newest version"
      return
    fi
    [ "$(printf '%s\n' "$version" "${new[0]}" | sort_versions | tail -n1)" = "${new[0]}" ] ||
      die "$package: the repository offers ${new[0]}, which is older than $version"
  fi
  printf 'version=%s\npath=%s\nsha256=%s\nepoch=%s\n' "${new[@]}" >"$package_dir/lock"
  rm -f "$package_dir/rpm.sha256"
  echo "$package ${version:-(none)} -> ${new[0]}. Next: ./build.sh $package"
}

# Pin the last commit of the branch of a package that is built from a Git repository.
update_git() {
  local new signed files paths file
  commit='' epoch=0 content=''
  if [ -e "$package_dir/lock" ]; then read_git_lock "$package_dir/lock"; fi
  git init --quiet --bare "$1/git"
  git -C "$1/git" fetch --quiet --depth=1 "$git_url" "refs/heads/$git_branch" ||
    die "could not read the branch $git_branch of $git_url"
  read -r new signed <<<"$(git -C "$1/git" log -1 --format='%H %ct' FETCH_HEAD)"
  read -r -a paths <<<"$git_paths"
  for file in "${paths[@]}"; do
    git -C "$1/git" cat-file -e "FETCH_HEAD:$file" 2>/dev/null || die "$package: the branch $git_branch lacks $file"
  done
  files=$(git -C "$1/git" ls-tree FETCH_HEAD -- "${paths[@]}" | sha256sum | cut -d' ' -f1)
  if [ "$new" = "$commit" ]; then
    echo "$package ${commit:0:9} is the newest commit"
  elif [ "$files" = "$content" ]; then
    echo "$package ${commit:0:9} is up to date: ${new:0:9} does not change the package"
  else
    [ "$signed" -ge "$epoch" ] || die "$package: the branch $git_branch is older than the pinned commit"
    printf 'commit=%s\nepoch=%s\ncontent=%s\n' "$new" "$signed" "$files" >"$package_dir/lock"
    rm -f "$package_dir/rpm.sha256"
    commit=${commit:0:9}
    echo "$package ${commit:-(none)} -> ${new:0:9}. Next: ./build.sh $package"
  fi
  if [ -n "$upstream_url" ]; then check_upstream "$1/git"; fi
}

# The file "release" of a series of patches starts with the tag that the series belongs to. Say so
# when the upstream project has a newer tag of the same form, so emacs-31.2 but not emacs-31.1.90.
check_upstream() {
  local tag form newest
  read -r tag _ <<<"$(git -C "$1" show FETCH_HEAD:release)"
  [ -n "$tag" ] || die "$package: the branch $git_branch has no file named release"
  form=$(sed -E 's/\./\\./g; s/[0-9]+/[0-9]+/g' <<<"$tag")
  newest=$(git ls-remote --tags --refs "$upstream_url") || die "could not read the tags of $upstream_url"
  newest=$(sed -n 's|.*refs/tags/||p' <<<"$newest" | grep -xE "$form" | sort -V | tail -n1) ||
    die "$upstream_url has no tag like $tag"
  if [ "$(printf '%s\n' "$tag" "$newest" | sort -V | tail -n1)" != "$tag" ]; then
    echo "$package: $newest is out, and the series is for $tag"
  fi
}

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
if [ $# = 0 ]; then
  for conf in "$root"/packages/*/repo.conf; do set -- "$@" "$(basename "$(dirname "$conf")")"; done
fi
if [ $# = 1 ]; then
  version=''
  update "$1"
  exit
fi
# One process for each package, so that a refusal does not stop the others.
failed=0
for name in "$@"; do "$root/update.sh" "$name" || failed=1; done
exit "$failed"
