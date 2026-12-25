# silverblue-rpms

Scripts that repack the official `.deb` of an app as an RPM package for Fedora Silverblue 45. The app files
are not changed. The RPMs are built on your own computer, and no CI is used.

| Package | Source | Installs to |
|:--|:--|:--|
| `claude-desktop` | Anthropic, `downloads.claude.ai` | `/usr/lib/claude-desktop` |
| `signal-desktop` | Signal, `updates.signal.org` | `/usr/lib/signal-desktop` |

Neither vendor supports its app on Fedora.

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
- The metadata is not past its end date. Signal sets no end date, so the limit is 30 days.
- The package index has the checksum that the metadata lists.
- The new version is not older than the pinned one, and a pinned version keeps its checksum.

`build.sh` then downloads the pinned `.deb` and compares its SHA-256 checksum with the lock file. The build
runs in a container without a network connection, from a base image that is pinned by digest. It
stops when a new release brings a different install script, a new setuid file or a new folder, so
that you can read the change first.

Each build of one commit makes the same RPM, to the byte. `packages/NAME/rpm.sha256` holds the checksum of the
result, and `build.sh` fails when a rebuild differs. After a change to a spec, to `repack.macros` or
to the `Containerfile`, raise `Release` in the spec, delete `rpm.sha256` and build again.

`./test.sh` proves the refusals. It signs a small repository with a throwaway key, alters it in 15
ways and expects an error each time. It also runs ShellCheck.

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

## Limits

- The main window of Signal runs outside the sandbox of Chromium. Signal chose this in its source, so
  each build of Signal has it. The other windows are inside.
- Signal and Claude run with your own permissions and can read your home folder. Fedora does not
  confine them as a Flatpak would.
- The RPMs are not signed. Install them from `out/` right after the build.
- A signature shows who published a file. It does not show that the program is free of bugs.
- The pins are only as safe as this repository. Protect the GitHub account with a second factor.

## Add a package

1. Create `packages/NAME` with `repo.conf`, `signing-key.asc` and `NAME.spec`. Start from the files of
   `signal-desktop`.
2. Confirm the fingerprint of the key in a second place, and name that place in `repo.conf`.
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
