# Claude Desktop RPM for Fedora 45 (Silverblue)

Repacks Anthropic's official Claude Desktop `.deb` as an RPM. The app itself is
not modified. Anthropic does not support the app on Fedora.

## Install

Set up a toolbox with the build tools, once:

```bash
toolbox create
```

```bash
toolbox run sudo dnf install -y rpm-build binutils desktop-file-utils zstd
```

Build the RPM from this folder. It takes about a minute plus the download:

```bash
toolbox run ./build.sh
```

Install it from the host, not the toolbox, then reboot:

```bash
rpm-ostree install ./out/claude-desktop-*.rpm
```

## Update

`rpm-ostree upgrade` does not update Claude, because Anthropic has no RPM
repository. For a new version, run `toolbox run ./build.sh` again, then swap the
package on the host and reboot:

```bash
rpm-ostree install --uninstall claude-desktop ./out/claude-desktop-*.rpm
```

## Remove

```bash
rpm-ostree uninstall claude-desktop
```

## Fedora Workstation

Run `./build.sh` directly, then:

```bash
sudo dnf install ./out/claude-desktop-*.rpm
```

## What the build script checks

It accepts a download only if the repository metadata is signed by the key
Anthropic publishes (`31DD DE24 DDFA B679 F42D 7BD2 BAA9 29FF 1A7E CACE`) and
the `.deb` matches the checksum in that metadata.
