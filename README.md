# vimusl

`vimusl` is a pacman repository for a musl-based Linux system.  It is designed
to be usable with the real `pacstrap` from `arch-install-scripts` and provides
the installer meta packages `base`, `linux` and `linux-firmware`.

Repository URL:

```
https://github.com/realv1sta/vimusl/releases/latest/download
```

## What this repository is (and is not)

`vimusl` is **not** a rebuild of Arch Linux packages from source.  Building all
of Arch's glibc packages for musl is out of scope for this repository.

Instead, `vimusl` repackages **Alpine Linux edge x86_64 musl binary packages**
into Arch-format `.pkg.tar.zst` packages, and adds a few custom packages that
provide Arch-like names and configuration:

| Package | Purpose |
| --- | --- |
| `base` | Meta package for the minimal installer userland |
| `linux` | Meta package that installs the LTS kernel, modules, initramfs tooling and firmware |
| `linux-firmware` | Curated meta package for the Linux firmware blobs |
| `vimusl-release` | `/etc/pacman.conf`, mirrorlist, `os-release`, motd and OpenRC runlevel links |
| `vimusl-initramfs` | pacman hook, `vimusl-mkinitfs-trigger` and an `mkinitcpio` compatibility shim backed by Alpine `mkinitfs` |

The resulting system uses an Alpine musl userland (BusyBox, OpenRC, Alpine
`musl`, Alpine `mkinitfs`) managed by Alpine's musl-linked `pacman`.  There is
no glibc and no second repository enabled in the target's `/etc/pacman.conf`.

Additional notes:

- The repository is curated: it contains only the dependency closure needed for
  `base`, `linux` and `linux-firmware` (about 172 packages), not all of Arch or
  Alpine.
- Packages are unsigned.  The target config uses `SigLevel = Optional TrustAll`.
- No bootloader package is included.  Configure your bootloader (or use direct
  kernel boot) with `/boot/vmlinuz-lts` and `/boot/initramfs-lts`.

## Using with pacstrap

On an Arch-like host with `arch-install-scripts` installed, mount your target
filesystem at `/mnt` and run:

```sh
pacstrap -C config/pacman.conf -G -M /mnt base linux linux-firmware
```

- `-C config/pacman.conf` makes the host `pacman` use the `vimusl` repository.
- `-G` avoids copying the host Arch keyring (the repository is unsigned).
- `-M` avoids overwriting the target's `vimusl` mirrorlist.
- The target gets its own `/etc/pacman.conf` and `/etc/pacman.d/mirrorlist`
  from `vimusl-release`.

After installation, the target has:

- `/bin/sh -> /bin/busybox` and `/usr/bin/bash -> /bin/bash`
- `/bin/mount`, `/bin/umount`, `/bin/login`, `/bin/su`, `/bin/dmesg`,
  `/bin/hostname`, `/sbin/hwclock`, `/bin/lsblk` and the usual installer tools
- `/boot/vmlinuz-lts` and a generated `/boot/initramfs-lts`
- OpenRC enabled with `sysinit`, `boot` and `shutdown` services; `tty1`-`tty6`
  gettys from `/etc/inittab`

To use a local checkout of the repository instead of GitHub Releases, set
`Server = file:///path/to/vimusl/repo/x86_64` in a copy of
`tests/local-pacman.conf`.

## Initramfs

The kernel package's `.INSTALL` scriptlet and a pacman hook both call
`/usr/bin/vimusl-mkinitfs-trigger`, which runs Alpine `mkinitfs` for each
installed `/lib/modules/*` tree and writes `/boot/initramfs-<suffix>` (for the
LTS kernel: `/boot/initramfs-lts`).  Configuration lives in
`/etc/mkinitfs/mkinitfs.conf` and its `features.d` files, not in Arch's
`/etc/mkinitcpio.conf`.

An Arch-compatible shim is installed at `/usr/bin/mkinitcpio`:

```sh
mkinitcpio -P
mkinitcpio -p linux
mkinitcpio -g /boot/initramfs-lts -k /boot/vmlinuz-lts
```

It maps these common invocations to `mkinitfs`.

## Building the repository

Requirements on the build host: Python 3.11+, `bsdtar`, `zstd`, `repo-add`
(`pacman` tools), `git` and network access to Alpine's mirrors.

```sh
python3 scripts/build_repo.py --jobs 8 --zstd-level 9
```

Outputs:

- `repo/x86_64/` — pacman repository and `.pkg.tar.zst` packages
- `repo/release/` — release staging containing `vimusl.db`, `vimusl.files`
  and every package, ready to upload as GitHub Release assets
- `build/closure.json` — resolved package closure and virtual dependency choices

Alpine packages are cached under `.cache/` and repackaging is incremental.
Use `--offline` to build from cached APKs and `--plan` to print the closure
without downloading.

`build.toml` contains the package overrides:

- `busybox` gets a curated applet symlink set and a private helper applet path
  instead of `busybox --install`.
- `bash` depends on no BusyBox package and BusyBox depends on `bash`, so
  `/usr/bin/bash` exists before libalpm runs any package scriptlet during a
  fresh `pacstrap` transaction.
- `pacman` excludes Alpine's `/etc/pacman.conf`; its libalpm scriptlet shell
  is patched to `/bin/sh` so target-side scriptlets also work without relying
  on a specific shell.
- Alpine `apk`-only upgrade notices and `busybox --install` removal hooks are
  removed.

## Verification

The current build has been tested with:

- Clean `pacstrap -C /path/to/pacman.conf -G -M /mnt base linux linux-firmware`
  installations with 172 packages, no scriptlet/file-conflict errors, the
  target's own `/etc/pacman.conf` and mirrorlist, `/etc/os-release`, motd, and
  a generated `/boot/initramfs-lts`.  One install used a local file repository
  and another downloaded every package from the published GitHub Releases URL
  with an empty pacman cache.
- Chroot checks for `bash`, `sh`, `login`, `su`, `mount`, `mkinitcpio` and
  target-side `pacman -Sy` plus package reinstall (including the `busybox`
  package scriptlet) against a local HTTP mirror.
- A QEMU/KVM boot of the installed disk image using `/boot/vmlinuz-lts` and
  `/boot/initramfs-lts`: the initramfs mounts and remounts the root filesystem
  read-write, OpenRC starts its sysinit/boot services (mdev, modules, sysctl,
  hostname, loopback, syslog, seedrng), root login over serial works, mounting
  a tmpfs and writing to `/` work, `pacman -Q` reports 172 packages, and a
  normal `poweroff` shuts QEMU down cleanly.

## Publishing release assets

The repository is served from GitHub Releases under `realv1sta/vimusl`.  The
latest release assets must be named exactly `vimusl.db`, `vimusl.files`,
`SHA256SUMS`, and the package files from `repo/release/`:

```sh
(cd repo/release && sha256sum *.pkg.tar.zst vimusl.db vimusl.files > SHA256SUMS)
gh release create v1 --repo realv1sta/vimusl --title "vimusl v1" --notes "..."
gh release upload v1 --repo realv1sta/vimusl repo/release/*
```

## Limitations

- Alpine edge is rolling; package versions change over time.
- The installed userland is Alpine's, not Arch's.  Arch package names such as
  `base`, `linux` and `linux-firmware` are meta packages over Alpine packages
  (`linux-lts`, `linux-firmware-*`, etc.).
- Only the curated dependency closure is available from the repository.
- Packages are unsigned; verify release checksums out-of-band if needed.
- No bootloader is installed by `base`.
