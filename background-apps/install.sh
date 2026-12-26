#!/usr/bin/env bash
# Install the extension for this user and turn it on. GNOME loads it at the next login.
set -euo pipefail
cd "$(dirname "$0")"

uuid=background-apps@silverblue-rpms
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
gnome-extensions pack --out-dir="$work" .
gnome-extensions install --force "$work/$uuid.shell-extension.zip"

# "gnome-extensions enable" refuses an extension that GNOME has not loaded yet.
enabled=$(gsettings get org.gnome.shell enabled-extensions)
case $enabled in
  *"'$uuid'"*) ;;
  *"'"*) gsettings set org.gnome.shell enabled-extensions "${enabled%]}, '$uuid']" ;;
  *) gsettings set org.gnome.shell enabled-extensions "['$uuid']" ;;
esac
echo "Installed. Log out and in again to load it."
