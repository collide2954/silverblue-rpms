# silverblue-rpms

Scripts that repack the official Linux download of an app as an RPM package for Fedora Silverblue 45. The
app files are not changed. The RPMs are built on your own computer, and no CI is used.

| Package | Source | Installs to |
|:--|:--|:--|
| `claude-desktop` | Anthropic, `downloads.claude.ai` | `/usr/lib/claude-desktop` |
| `dotnet-sdk-11.0` | Microsoft, `builds.dotnet.microsoft.com` | `/usr/lib/dotnet` |
| `gh` | GitHub, `cli.github.com` | `/usr/bin/gh` |
| `nextcloud-client` | Nextcloud, `github.com/nextcloud-releases` | `/usr/lib/nextcloud-client` |
| `signal-desktop` | Signal, `updates.signal.org` | `/usr/lib/signal-desktop` |
| `spotify-client` | Spotify, `repository.spotify.com` | `/usr/lib/spotify-client` |
| `telegram-desktop` | Telegram, `td.telegram.org` | `/usr/lib/telegram-desktop` |

Anthropic, Signal and Spotify do not support their apps on Fedora.

## Build and install

Silverblue already has the tools (`podman`, `curl` and `gpg`). A toolbox is not needed. Run the scripts on
the host.

1. Build the pinned version:

   ```bash
   ./build.sh signal-desktop
   ```

2. Install it, then restart the computer:

   ```bash
   rpm-ostree install ./out/signal-desktop-*.rpm
   ```

The first build also downloads the build image, which takes about a minute.

## Update

`rpm-ostree upgrade` does not update these apps, because no RPM repository has them. Signal releases
about once a week, and some of its releases fix security bugs, so look for a new version every week.

1. Look for new versions of all packages. A new version changes `packages/NAME/lock`:

   ```bash
   ./update.sh
   ```

2. Build each package that changed:

   ```bash
   ./build.sh signal-desktop
   ```

3. Replace the installed version, then restart the computer:

   ```bash
   rpm-ostree install --uninstall signal-desktop ./out/signal-desktop-*.rpm
   ```

4. Commit `packages/NAME/lock` and `packages/NAME/rpm.sha256`.

To go back to an earlier version, check out its commit and build again. To remove an app, run
`rpm-ostree uninstall NAME`.

## Checks on each download

`update.sh` pins a version only if all of these are true:

- The repository metadata has a good signature by the key in `packages/NAME/signing-key.asc`, and the
  fingerprint of that key is the one in `repo.conf`.
- The metadata is not past its end date. Signal, GitHub and Spotify set no end date, so the limit is 30
  days for Signal, 45 for GitHub and 120 for Spotify.
- The package index has the checksum that the metadata lists.
- The new version is not older than the pinned one, and a pinned version keeps its checksum.

Telegram, .NET and Nextcloud sign something else, so their folders have a script with other checks. See
[Telegram](#telegram), [.NET SDK](#net-sdk) and [Nextcloud](#nextcloud).

`build.sh` then downloads the pinned file and compares its SHA-256 checksum with the lock file. The build
runs in a container without a network connection, from a base image that is pinned by digest. It
stops when a new release brings a different install script, a new setuid file or a new folder, so
that you can read the change first.

Each build of one commit makes the same RPM, to the byte. `packages/NAME/rpm.sha256` holds the checksum of the
result, and `build.sh` fails when a rebuild differs. After a change to a spec, to `repack.macros` or
to the `Containerfile`, raise `Release` in the spec, delete `rpm.sha256` and build again.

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
source of version 7.5.4.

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

- `/etc/dotnet/install_location` tells the apps that you build where the runtime is.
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

Nextcloud also publishes its client on [Flathub](https://flathub.org/apps/com.nextcloud.desktopclient.nextcloud).

## Limits

- Spotify turns the sandbox of Chromium off for all its processes. The program does this itself, so each
  package of Spotify has it.
- The lists of Telegram and Nextcloud versions are not signed. Someone who controls those sites can hide a new
  version, but cannot offer a changed one.
- Nextcloud brings its own copies of Qt and OpenSSL. A security fix in them arrives only with a new version of
  the client.
- The main window of Signal runs outside the sandbox of Chromium. Signal chose this in its source, so
  each build of Signal has it. The other windows are inside.
- The apps run with your own permissions and can read your home folder. Fedora does not
  confine them as a Flatpak would.
- The RPMs are not signed. Install them from `out/` right after the build.
- A signature shows who published a file. It does not show that the program is free of bugs.
- The pins are only as safe as this repository. Protect the GitHub account with a second factor.

## Add a package

1. Create `packages/NAME` with `repo.conf`, `signing-key.asc` and `NAME.spec`. Start from the files of
   `signal-desktop`.
2. Confirm the fingerprint of the key in a second place, and name that place in `repo.conf`.
   For a vendor without a signed Debian repository, write a `newest.py` like the one of `telegram-desktop`.
3. Read the install script of the `.deb`. Do its work in the spec, without scriptlets.
4. Run `./update.sh NAME`, `./build.sh NAME` and `./test.sh`.

## Files

| Path | Content |
|:--|:--|
| `build.sh` | Builds a pinned version in the container |
| `update.sh` | Verifies the vendor's metadata and pins the newest version |
| `test.sh` | Tests the scripts |
| `lib.sh` | Functions that the scripts share |
| `Containerfile` | The build image |
| `repack.macros` | RPM settings for every spec |
| `packages/` | A folder for each package, with its spec, signing key, pinned version and RPM checksum |

Git ignores `cache/` (the downloads) and `out/` (the RPMs).
