# silverblue-rpms

RPM packages for Fedora Silverblue 45, and the scripts that build them. GitHub Actions builds the packages and publishes
most of them in an RPM repository, so `rpm-ostree upgrade` updates them together with the system. They are not official, and
the vendors do not support them.

## Install from the repository

1. Add the repository. Its [website](https://collide2954.github.io/silverblue-rpms/) lists the packages:

   ```bash
   sudo curl -fsSLo /etc/yum.repos.d/silverblue-rpms.repo https://collide2954.github.io/silverblue-rpms/silverblue-rpms.repo
   ```

2. Install a package by its name, then restart the computer:

   ```bash
   rpm-ostree install telegram-desktop
   ```

`toolbox` needs [another command](#toolbox).

`rpm-ostree upgrade` then brings new versions. Fedora also has packages with the names `blender`, `dotnet-sdk-11.0`,
`gh` and `nextcloud-client`. This repository has the higher priority, so its packages replace them.

To change from a package that you built yourself to the one from the repository, remove the file and add the name:

```bash
rpm-ostree install --uninstall telegram-desktop telegram-desktop
```

## Packages

There are two kinds of package.

A **repacked app** is the official Linux download of a vendor. Its files stay as they are, apart from one library of
[Bitwarden](#bitwarden):

| Package | Source | Installs to |
|:--|:--|:--|
| `bitwarden` * | Bitwarden, `github.com/bitwarden/clients` | `/usr/lib/bitwarden` |
| `blender` | Blender Foundation, `api.snapcraft.io` | `/usr/lib/blender` |
| `claude-desktop` * | Anthropic, `downloads.claude.ai` | `/usr/lib/claude-desktop` |
| `dotnet-sdk-11.0` | Microsoft, `builds.dotnet.microsoft.com` | `/usr/lib/dotnet` |
| `gh` | GitHub, `cli.github.com` | `/usr/bin/gh` |
| `nextcloud-client` | Nextcloud, `github.com/nextcloud-releases` | `/usr/lib/nextcloud-client` |
| `signal-desktop` | Signal, `updates.signal.org` | `/usr/lib/signal-desktop` |
| `spotify-client` * | Spotify, `repository.spotify.com` | `/usr/lib/spotify-client` |
| `telegram-desktop` | Telegram, `td.telegram.org` | `/usr/lib/telegram-desktop` |
| `virtualbox-7.2` | Oracle, `download.virtualbox.org` | `/usr/lib/virtualbox` |

\* The repository does not have this app, because its license does not allow copies. CI checks that it builds and keeps
no file. [Build it yourself](#build-and-install).

Anthropic, Signal and Spotify do not support their apps on Fedora.

A **package from a Git repository** is a program with a series of personal patches, or a personal project. That
repository keeps the source, the patches and the spec. This one pins a commit and runs the build script there:

| Package | Repository | Content |
|:--|:--|:--|
| `emacs-collide` | `github.com/collide2954/emacs`, branch `patches` | GNU Emacs with personal patches, see [Emacs](#emacs) |
| `lamplight` | `github.com/collide2954/lamplight`, branch `main` | An app in COBOL that keeps GNOME awake, with a toggle in Quick Settings |
| `toolbox` | `github.com/collide2954/toolbox`, branch `patches` | The toolbox of Fedora with personal patches, see [Toolbox](#toolbox) |

## Build and install

Silverblue already has the tools (`podman`, `curl`, `gpg` and `flatpak`). A toolbox is not needed. Run the scripts on
the host.

1. Build the pinned version:

   ```bash
   ./build.sh signal-desktop
   ```

2. Install it, then restart the computer:

   ```bash
   rpm-ostree install ./out/signal-desktop-*.rpm
   ```

For `toolbox`, use the command in [Toolbox](#toolbox) instead, because Silverblue already has it in its base image.

The first build also downloads the build image, which takes about a minute.

## Update

`rpm-ostree upgrade` updates only what comes from the repository, and the repository gets a new version only after someone
pins it here. Signal releases about once a week, and some of its releases fix security bugs, so look for a new version every week.

1. Look for new versions of all packages, and for new commits in the Git repositories. Each one changes
   `packages/NAME/lock`:

   ```bash
   ./update.sh
   ```

2. Build each package that changed:

   ```bash
   ./build.sh signal-desktop
   ```

3. Commit `packages/NAME/lock` and `packages/NAME/rpm.sha256`, and push. CI builds the package again, compares the checksum
   and publishes it.

4. For an app that is not in the repository, replace the installed version, then restart the computer:

   ```bash
   rpm-ostree install --uninstall claude-desktop ./out/claude-desktop-*.rpm
   ```

To go back to an earlier version, check out its commit and build again. To remove an app, run
`rpm-ostree uninstall NAME`.

## Checks on each download

This part is about the repacked apps. [Emacs](#emacs) has its own.

`update.sh` pins a version only if all of these are true:

- The repository metadata has a good signature by the key in `packages/NAME/signing-key.asc`, and the
  fingerprint of that key is the one in `repo.conf`.
- The metadata is not past its end date. Signal, GitHub, Spotify and Oracle set no end date, so the
  limit is 30 days for Signal, 45 for GitHub, 120 for Spotify and 150 for VirtualBox.
- The package index has the checksum that the metadata lists.
- The new version is not older than the pinned one, and a pinned version keeps its checksum.

Telegram, .NET, Nextcloud, Bitwarden and Blender do not offer a signed Debian repository, and this repository takes
VirtualBox from a signed RPM repository. The folders of these six have a script with other checks. See
[Telegram](#telegram), [.NET SDK](#net-sdk), [Nextcloud](#nextcloud), [Bitwarden](#bitwarden),
[VirtualBox](#virtualbox) and [Blender](#blender).

`build.sh` then downloads the pinned file and compares its SHA-256 checksum with the lock file. The build
runs in a container without a network connection, from a base image that is pinned by digest. It
stops when a new release brings a different install script, a new setuid file or a new folder, so
that you can read the change first.

Each build of one commit makes the same RPM, to the byte. `packages/NAME/rpm.sha256` holds the checksum of the
result, and `build.sh` fails when a rebuild differs. After a change to a spec, to `repack.macros` or
to the `Containerfile`, raise `Release` in the spec, delete `rpm.sha256` and build again.

## CI and the repository

`.github/workflows/build.yml` runs after each push to `main`:

1. It runs `./test.sh`.
2. It builds each package whose `rpm.sha256` changed since it was last published. Emacs is built again when the files of its
   fork changed. Because a build has the same bytes on each computer, the one on GitHub also proves the one that you made.
3. It signs the packages and adds them to the [release](https://github.com/collide2954/silverblue-rpms/releases/tag/packages),
   which keeps two versions of each.
4. It writes the list of packages, signs it and puts it on GitHub Pages.
5. It installs all packages from the website with `rpm-ostree`, in the container image of Silverblue.

A pull request gets the first two steps only. The private key goes to a container without a network, and only in the third step.

The maintainer makes the key one time. This command writes it to a file in the home folder and to a secret of the project on
GitHub, and then starts CI:

```bash
./make-signing-key.sh
```

To test a repository with your own RPMs before you push, run `ci/check-repository.sh out gh`.

## Tests

`./test.sh` proves the refusals. It makes small copies of the files that the vendors sign, signs them with
throwaway keys, alters one thing at a time and expects an error each time. It also runs ShellCheck.

## Signal

Signal can be built from its public source with the same bytes as the signed `.deb`. This command
builds the pinned version and compares the two. It takes about 6 minutes and 6 GB:

```bash
./packages/signal-desktop/verify-source.sh
```

Version 8.39.3 was identical on 25 December 2026. The build downloads Electron, `libsignal`, RingRTC and
SQLCipher as binaries, so the comparison does not cover the source of those four.

The package differs from the `.deb` in three ways:

- No file is setuid root. Chromium makes its sandbox with user namespaces, which Fedora allows. If
  they are turned off, Signal does not start.
- A keyring is a required dependency. Without one, Signal stores the key of the message database
  as plain text.
- All four polkit actions are installed. The `.deb` leaves out the one for a new linked device, and that
  step then fails.

## Telegram

Telegram does not sign the archive on its download page. It signs the package that the app downloads to
update itself. `packages/telegram-desktop/newest.py` verifies that package with the root key of Telegram, and
needs the two signatures that a stable version must have. It then compares each file in the archive with
the signed files.

The updater of the app is turned off, because it would ask for the root password to replace files that belong to
the RPM. Telegram turns it off when a file in `externalupdater.d`, next to the program, names the program. The
package has that file and leaves out the program `Updater`. The build fails if a new version stops
reading that folder.

The archive lacks a menu entry, icons and a license. Those are in `packages/telegram-desktop/files`, copied from the
source of version 7.6.0.

Telegram also publishes its app on [Flathub](https://flathub.org/apps/org.telegram.desktop). That one runs in
a sandbox and updates with your other Flatpaks.

## Spotify

The install script of the `.deb` adds the repository of Spotify to apt. The package leaves that out. The signing
key expires on 14 February 2027. After that, `update.sh` refuses the metadata until you add the new key.

Spotify needs FFmpeg 4 to 7 to play your own music files. Fedora 45 has FFmpeg 9, so expect that only streaming works.

## GitHub CLI

GitHub also publishes a proof that its own release workflow built the `.deb`. This command checks it, and needs a
`gh` that is logged in:

```bash
gh attestation verify ./cache/gh_2.108.0_amd64.deb --repo cli/cli
```

Fedora 45 has a `gh` package too. It is some versions older, and `rpm-ostree upgrade` updates it.

## .NET SDK

Microsoft signs its list of .NET releases, and the list has a checksum of each file.
`packages/dotnet-sdk-11.0/newest.py` verifies the signature with one DigiCert root certificate, accepts
only the certificate of the .NET release team, and compares the download with the list. The list has an end
date.

The package holds the SDK and the .NET and ASP.NET Core runtimes. Two small files are new:

- `/etc/dotnet/install_location` names the folder of the runtime for the apps that you build.
- `userlocal` makes `dotnet workload install` write to your home folder, because `/usr` is read-only.

Fedora 45 has its own `dotnet-sdk-11.0`, built from source. The two cannot be installed together.

## Nextcloud

Nextcloud publishes its Linux client only as an AppImage and signs that file with its PGP key.
`packages/nextcloud-client/newest.py` verifies the signature. The signature does not name the version, so the build
also compares the version inside the program with the pinned one.

The client never updates itself on Linux. It shows a notice when a new version is out.

The AppImage lacks the add-on that shows the sync state in Files, the file manager of GNOME. The package adds
it from `packages/nextcloud-client/files`, a copy of the script and icons in the source of version 35.0.7. When
Files is installed, `nautilus-python` is a required dependency, because it loads the add-on.

The client can show files that it downloads only when you open them, which it calls virtual files. Their helper reads
`/etc/xdg/openvfs/config.json`, and the package installs that file. Leave virtual files off for now. Nextcloud calls
them a beta, and [a broken download can replace the file on the server with a damaged
one](https://github.com/nextcloud/desktop/issues/11373).

To turn them off, open the settings of the client, click the three dots next to the folder and choose "Disable virtual
file support". The client then downloads everything. If it crashed while they were on, it aborts at the next start
until you detach the folder:

```bash
fusermount3 -uz ~/Nextcloud
```

Nextcloud also publishes its client on [Flathub](https://flathub.org/apps/com.nextcloud.desktopclient.nextcloud).

## Bitwarden

Bitwarden does not sign its Linux files. It also publishes the app on
[Flathub](https://flathub.org/apps/com.bitwarden.desktop), as the verified owner of `bitwarden.com`. Flathub builds that
app from the archive on Bitwarden's release page and signs the result, and the result has the checksum of the archive.
`packages/bitwarden/newest.py` lets `flatpak` verify the signature, reads the checksum and pins the same archive. The
script uses a folder of its own, so it does not touch your Flatpaks.

Flathub had version 2026.11.2 five hours after Bitwarden. Until Flathub has a new version, `update.sh` keeps the
old one and prints a note. The key of Flathub expires on 14 June 2027.

The package differs from the archive in four ways:

- Two format names in the clipboard library are different. The library offers a copied text under three names and
  delivers it under one, so a paste into another app could stay empty on GNOME. The build checks that nothing else in
  the program files changed. [The fix for the library](https://github.com/1Password/arboard/pull/261) is still open.
- It has the polkit file that lets you open the vault with your login password. The app tries to write that file to
  `/usr`, which is read-only on Silverblue.
- A keyring is a required dependency. Without one, the app writes its access token to the disk as plain text.
- The menu entry has the name and icon of the `.deb`.

The updater is off on Linux in this version. The build fails if a new version turns it on.

The Flatpak runs in a sandbox and updates with your other Flatpaks. It keeps its data in
`~/.var/app/com.bitwarden.desktop`, and this package uses `~/.config/Bitwarden`, so log in again after a change
from one to the other.

## VirtualBox

Oracle signs the index of its RPM repository. `packages/virtualbox-7.2/newest.py` verifies that signature and follows
the checksums down to the RPM for Fedora. The package has the additions for guests. It lacks the Extension Pack, which
has a license of its own and has to be installed into `/usr`.

VirtualBox needs three kernel modules that fit the running kernel. Oracle's installer compiles them once and writes them to
`/usr`, which is read-only on Silverblue. This package compiles them in its install step. `rpm-ostree` repeats that step
for each new version of the system, so each version gets modules for its own kernel. That adds one or two minutes to
every update. If the modules do not compile for a new kernel, the update stops and the running system stays as it is.

Members of the group `vboxusers` can pass USB devices to a machine. On Silverblue, the group is in `/usr/lib/group`, and
`usermod` changes only `/etc/group`, without an error. So copy the group first, join it, then log out and in again:

```bash
grep '^vboxusers:' /usr/lib/group | sudo tee -a /etc/group && sudo usermod -aG vboxusers "$USER"
```

The package differs from the RPM of Oracle in five ways:

- The kernel modules are not signed. With Secure Boot turned on, the kernel refuses them.
- Five programs are setuid root, because they open the driver. Oracle has a sixth one, `VBoxVolInfo`, which reads the
  layout of disks for statistics. It works without those rights here.
- It has a library from Debian, `libvpx` 1.15, that VirtualBox needs to record the screen of a machine. Fedora 45 has only
  a newer version. Its address and checksum are in `packages/virtualbox-7.2/extra`, and `update.sh` does not look for a new
  version of it.
- Two styles for GTK 2 and the module for scripts in Python are left out.
- If the driver is missing, the `VBox` script names `modprobe` and not the setup tool of Oracle.

[RPM Fusion](https://rpmfusion.org/Configuration) also has VirtualBox for Fedora 45. Its packages compile the modules in the
same way, and `rpm-ostree upgrade` updates them together with the system.

## Blender

`blender.org` lists a checksum for each download and does not sign it. The Blender Foundation publishes the same program
files on the [Snap store](https://snapcraft.io/blender), as a verified publisher. The store signs the checksum of each
snap together with the account of its publisher. `packages/blender/newest.py` verifies that signature, up to the root
key of the store in `packages/blender/root-key.txt`, and pins the snap. The package `snapd` of Fedora has the same root
key.

For version 5.3.1, all 5,693 files of the archive on `blender.org` were compared with the snap. Only the icon name in the
menu entry is different, and the package has the name from the archive. The snap also has a start script and copies of
X11 libraries, which the package leaves out.

- The package adds compiled copies of the Python files of Blender. `/usr` is read-only on Silverblue, so without them
  Blender would compile these files again at each start.
- It adds the thumbnails of `.blend` files to the file manager.
- It takes about 1.3 GB on the disk.
- Cycles can use graphics cards of NVIDIA, AMD and Intel Arc if their drivers are installed. On other computers it renders
  on the processor.
- Fedora has its own package with the name `blender`. Install one of the two.
- The store does not sign which version is the newest one. A wrong answer could hide an update.

## Emacs

The [fork of Emacs](https://github.com/collide2954/emacs) has the patches, the spec and the tests. Change them there and push.
Then pin the new commit here, build it and commit `packages/emacs-collide/lock`:

```bash
./update.sh emacs-collide
```

```bash
./build.sh emacs-collide
```

`update.sh` reads the branch over HTTPS, without a signature, so the pin is as safe as the GitHub account.
It skips commits that change only other files than those in `git_paths`, such as the patches for a later package.
It also says when GNU has a newer release than the one that the series is for. Moving the series is work in the fork.

The build uses three processor cores and at most 4 GB of memory. With more free memory, this is faster:

```bash
EMACS_BUILD_MEMORY=8g ./build.sh emacs-collide 6
```

With three cores, a build of 186 patches took 50 minutes on 29 December 2026.

`cache/emacs-collide` holds a copy of the fork at the pinned commit. This command installs the finished RPM in an empty container
and opens a window of Emacs there:

```bash
./cache/emacs-collide/packaging/test.sh
```

The commit pins the release of GNU, each patch and the build image, so a later build has the same content. It does not
have the same bytes. Emacs records the time and the computer of its build, and the C code is tuned from a measured run.
`repeatable=no` in `repo.conf` turns off the comparison for this reason.

The package is not the Emacs of Fedora, so it has its own name. It conflicts with the package `emacs`, and only one of them
can be installed. Emacs is not in the list of the
extension below, because it ends with its last window.

## Toolbox

The [fork of toolbox](https://github.com/collide2954/toolbox) has the patches, the spec and the tests. Change them there and push.
Then pin the new commit here and build it:

```bash
./update.sh toolbox
```

```bash
./build.sh toolbox
```

Silverblue has toolbox in its base image, and `rpm-ostree install toolbox` does not change that one. With the
[repository](#install-from-the-repository), this command replaces it, and `rpm-ostree upgrade` then brings new versions.
Restart the computer after it:

```bash
rpm-ostree override replace --experimental --from repo=silverblue-rpms toolbox
```

To use the RPM that you built instead, name the file. `rpm-ostree upgrade` keeps it and does not update it:

```bash
rpm-ostree override replace ./out/toolbox-*.rpm
```

This command brings back the toolbox of Fedora:

```bash
rpm-ostree override reset toolbox
```

`update.sh` reports when upstream has a newer release than the one that the series is for. Moving the series is work in the fork.

## Extensions for GNOME

The repository has two small extensions for GNOME:

- `background-apps/` adds the apps of this repository to the "Background Apps" menu.
- `clear-button/` moves the "Clear" button of the notification list from the bottom left to the bottom right.

1. Install the extensions that you want for your user:

   ```bash
   ./install-extension.sh background-apps
   ./install-extension.sh clear-button
   ```

2. Log out and in again.

GNOME turns an extension off after an upgrade to a new major version. Then test it with that version and add the number
to its `metadata.json`. To remove an extension, run `gnome-extensions uninstall` with its name, for example
`clear-button@silverblue-rpms`.

GNOME lists apps that run without a window at the bottom of its system menu, under "Background Apps". It takes that
list from the desktop portal, which knows only Flatpaks. The extension adds the apps of this repository to the same
menu. A click on an app opens its window again, and the button next to it quits the app. The extension reads the list of
running programs only when you open the system menu. VirtualBox and Blender are not in the list, because they end with their window.

## Limits

- Spotify turns the sandbox of Chromium off for all its processes. The program does this itself, so each
  package of Spotify has it.
- The signature for Bitwarden is by Flathub, and not by Bitwarden. It proves which archive Flathub used.
- The lists of Telegram and Nextcloud versions are not signed. Someone who controls those sites can hide a new
  version, but cannot offer a changed one.
- Nextcloud brings its own copies of Qt and OpenSSL, and VirtualBox its own copy of Qt. A security fix in them arrives
  only with a new version of the app.
- The kernel modules of VirtualBox run with full rights. A flaw in them affects the whole computer.
- The main window of Signal runs outside the sandbox of Chromium. Signal chose this in its source, so
  each build of Signal has it. The other windows are inside.
- The apps run with your own permissions and can read your home folder. Fedora does not
  confine them as a Flatpak would.
- The RPMs in `out/` are not signed. Install them right after the build. The ones in the repository are signed.
- The signing key is a secret of this project on GitHub. Someone who controls the GitHub account can sign packages with it.
- A signature shows who published a file. It does not show that the program is free of bugs.
- The pins are only as safe as this repository. Protect the GitHub account with a second factor.

## Add a package

For a program with your own patches, or one that you maintain, the build stays in its Git repository:

1. Add a script to that repository that leaves one RPM in a folder, like `packaging/build.sh` in the fork of Emacs. It runs
   on the host, outside of the container, so use only repositories that you control.
2. Create `packages/NAME/repo.conf` with `git_url`, `git_branch`, `git_build` (the script) and `git_rpms` (the folder).
   `git_paths` can name the files that go into the package. For a series of patches, add `upstream_url`. `update.sh` then
   compares its tags with the first word in the file `release`.
3. Add it to the table at the top, then run `./update.sh NAME`, `./build.sh NAME` and `./test.sh`.

For the download of a vendor:

1. Create `packages/NAME` with `repo.conf`, `signing-key.asc` and `NAME.spec`. Start from the files of
   `signal-desktop`.
2. Confirm the fingerprint of the key in a second place, and name that place in `repo.conf`.
   For a vendor without a signed Debian repository, write a `newest.py` like the one of `telegram-desktop`.
3. Read the install script of the `.deb`. Do its work in the spec, without scriptlets. Only VirtualBox has one, because
   its kernel modules depend on the computer.
4. Read the license. If it allows copies, add `source_url` to `repo.conf`, and CI publishes the package. If it does not, add
   `publish=no`.
5. If the app has a menu entry, add it to the list in `background-apps/extension.js`.
6. Run `./update.sh NAME`, `./build.sh NAME` and `./test.sh`.

## Files

| Path | Content |
|:--|:--|
| `build.sh` | Builds a pinned version in the container |
| `update.sh` | Verifies the vendor's metadata and pins the newest version, or pins the newest commit |
| `test.sh` | Tests the scripts |
| `make-signing-key.sh` | Makes the key that signs the repository, one time |
| `.github/workflows/build.yml` | Runs CI |
| `ci/` | Scripts for CI: they choose what to build, sign it and write the website |
| `install-extension.sh` | Installs one of the extensions for GNOME |
| `lib.sh` | Functions that the scripts share |
| `Containerfile` | The build image |
| `repack.macros` | RPM settings for every spec |
| `background-apps/` | The extension for GNOME that lists these apps in the "Background Apps" menu |
| `clear-button/` | The extension for GNOME that moves the "Clear" button to the right |
| `packages/` | A folder for each package. It has the pinned version, and for a repacked app also the spec, the signing key and the RPM checksum |

Git ignores `cache/` (the downloads) and `out/` (the RPMs).

## License

The scripts, specs and extensions have the [Apache License 2.0](LICENSE). Some files come from other projects and keep
their license: `packages/nextcloud-client/files` has GPL-2.0-or-later, and `packages/telegram-desktop/files` has
GPL-3.0-or-later. Each program has its own license, which the website lists with a link to the source. The names and logos belong to
the vendors.
