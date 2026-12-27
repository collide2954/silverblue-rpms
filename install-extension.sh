#!/usr/bin/env bash
# Install an extension of this repository for this user and turn it on. GNOME loads it at
# the next login. Usage: ./install-extension.sh FOLDER
set -euo pipefail
cd "$(dirname "$0")"

folder=${1:-}
folder=${folder%/}
if [ ! -f "./$folder/metadata.json" ]; then
  echo "usage: ./install-extension.sh background-apps|clear-button" >&2
  exit 2
fi
uuid=$folder@silverblue-rpms
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
gnome-extensions pack --out-dir="$work" "./$folder"
gnome-extensions install --force "$work/$uuid.shell-extension.zip"

# "gnome-extensions enable" refuses an extension that GNOME has not loaded yet.
enabled=$(gsettings get org.gnome.shell enabled-extensions)
case $enabled in
  *"'$uuid'"*) ;;
  *"'"*) gsettings set org.gnome.shell enabled-extensions "${enabled%]}, '$uuid']" ;;
  *) gsettings set org.gnome.shell enabled-extensions "['$uuid']" ;;
esac
echo "Installed. Log out and in again to load it."
