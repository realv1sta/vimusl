# vimusl

`vimusl` is a pacman repository for a musl-based Linux system.  It is designed
to be usable with the real `pacstrap` from `arch-install-scripts` and provides
the installer meta packages `base`, `linux` and `linux-firmware`, along with
desktop, bootloader and GPU compatibility packages for the Visnux installer.

Repository URL:

```
https://github.com/realv1sta/vimusl/releases/latest/download
```

## What this repository is (and is not)

`vimusl` is **not** a rebuild of Arch Linux packages from source.  Building all
of Arch's glibc packages for musl is out of scope for this repository.

Instead, `vimusl` repackages **Alpine Linux edge x86_64 musl binary packages**
into Arch-format `.pkg.tar.zst` packages, and adds custom packages that provide
Arch-like names, meta package closures and configuration:

| Package | Purpose |
| --- | --- |
| `base` | Meta package for the minimal musl userland, including `git`, `sudo`, `tzdata` and `kbd-bkeymaps` |
| `base-devel` | Build toolchain meta package over Alpine `build-base` |
| `linux` | Meta package installing the LTS kernel, headers, modules, initramfs tooling and firmware |
| `linux-firmware` | Curated meta package for the Linux firmware blobs (including `sof-firmware`) |
| `vimusl-release` | `/etc/pacman.conf`, mirrorlist, release identity, motd and default OpenRC runlevel links |
| `vimusl-initramfs` | pacman hook, `vimusl-mkinitfs-trigger` and an `mkinitcpio` compatibility shim backed by Alpine `mkinitfs` |
| `vimusl-bootloaders` | Bootloader closure: `grub`, `efibootmgr`, `os-prober` and `limine` |
| `vimusl-desktop-base` | Common desktop runtime: udev, D-Bus, elogind, SDDM, NetworkManager, PipeWire, Xorg and desktop tools |
| `plasma`, `vimusl-desktop-kde` | KDE Plasma 6 (Alpine Plasma + elogind integration), Konsole and Dolphin |
| `vimusl-desktop-xfce` | Xfce 4 desktop closure with Xorg, Xfce components and Tumbler |
| `vimusl-gpu`, `vulkan-radeon`, `vulkan-intel`, `vulkan-nouveau` | GPU/Mesa/Vulkan/VA-API closure and Arch-compatible Vulkan package names |
| `xorg-xinit`, `xorg-xrandr` | Arch-compatible wrappers for Alpine `xinit` and `xrandr` |
| `power-profiles-daemon-openrc` | OpenRC service script for `power-profiles-daemon` |

The resulting system uses an Alpine musl userland (BusyBox, OpenRC, Alpine
`musl`, Alpine `mkinitfs`) managed by Alpine's musl-linked `pacman`.  There is
no glibc and no second repository enabled in the target's `/etc/pacman.conf`.

Additional notes:

- The repository is curated: it contains only the dependency closure needed
  for the minimal install and the Visnux KDE Plasma / Xfce desktop,
  bootloader and GPU selections (currently 974 packages, about 1.5 GiB), not
  all of Arch or Alpine.
- Packages are unsigned.  The target config uses `SigLevel = Optional TrustAll`.
- `base` does not install a bootloader; bootloader packages (`grub`,
  `grub-efi`, `grub-bios`, `limine`, `efibootmgr`, `os-prober`) are available
  through `vimusl-bootloaders` and the installer's bootloader selection.
- The musl path is OpenRC-only.  systemd, runit and dinit are glibc/Artix
  paths; rEFInd and proprietary NVIDIA drivers are not available in Alpine's
  musl repositories.

## Using with pacstrap

On an Arch-like host with `arch-install-scripts` installed, mount your target
filesystem at `/mnt` and run:

```sh
pacstrap -C config/pacman.conf -G -M /mnt base linux linux-firmware
```

For a desktop install, the Visnux installer adds the matching desktop,
bootloader and GPU packages, for example:

```sh
pacstrap -C /tmp/visnux-vimusl.conf -G -M /mnt \
  base base-devel linux linux-headers linux-firmware sof-firmware \
  grub efibootmgr os-prober vimusl-bootloaders vimusl-desktop-base \
  mesa vulkan-radeon vulkan-intel vimusl-desktop-xfce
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
  gettys from `/etc/inittab`.  The Visnux installer switches the target from
  BusyBox mdev to udev and enables `dbus`, `elogind`, `networkmanager`, `sddm`,
  `power-profiles-daemon`, `alsa`, `cgroups` and `udev-postmount`.

To use a local checkout of the repository instead of GitHub Releases, set
`Server = file:///path/to/vimusl/repo/x86_64` in a copy of
`tests/local-pacman.conf`.  The installer accepts `VISNUX_VIMUSL_SERVER` to
override the repository URL.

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

It maps these common invocations to `mkinitfs`.  The musl boot finalization
step verifies that the initramfs contains `modules.dep` for the installed
kernel and that the root filesystem driver is present in the initramfs or
built into the kernel.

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

- `busybox` gets a curated applet symlink set (including `sbin/loadkmap` and
  `bin/dumpkmap`) and a private helper applet path instead of
  `busybox --install`.
- `bash` depends on no BusyBox package and BusyBox depends on `bash`, so
  `/usr/bin/bash` exists before libalpm runs any package scriptlet during a
  fresh `pacstrap` transaction.
- `pacman` excludes Alpine's `/etc/pacman.conf`; its libalpm scriptlet shell
  is patched to `/bin/sh` so target-side scriptlets also work without relying
  on a specific shell.
- `grub` pulls in `grub-efi` and `grub-bios` module sets; `mesa` pulls in the
  DRI/EGL/GBM/GL/GLES and software Vulkan drivers.
- `polkit` is aliased to `polkit-elogind`; `icu-data` prefers `icu-data-full`
  so Qt and KDE do not pull conflicting ICU data variants.
- `kio5` excludes its duplicate `kcm_trash.desktop` entry in favour of the
  Qt6 `kio-extras` entry.
- Alpine `apk`-only upgrade notices and `busybox --install` removal hooks are
  removed.

## Verification

The current build has been tested with:

- Clean `pacstrap -C config/pacman.conf -G -M /mnt base linux linux-firmware`
  installations (178 packages) with no scriptlet/file-conflict errors and a
  generated `/boot/initramfs-lts`.
- A clean musl Xfce `pacstrap` installation (598 packages) followed by the
  installer's chroot setup script: user/group/password creation, `C.UTF-8`
  locale config, hostname/hosts, timezone, release identity, skeleton files,
  SDDM X11 config, OpenRC udev/system service runlevels and initramfs
  regeneration all succeed.
- A clean musl KDE Plasma `pacstrap` installation (907 packages) followed by
  the installer's chroot setup script: Plasma packages and Wayland session
  files verified, SDDM Wayland configuration in place and initramfs regenerated.
- Chroot tests for GRUB and Limine bootloader finalization: Limine installs
  `BOOTX64.EFI`/`limine.conf` with `/boot/vmlinuz-lts`, `/boot/initramfs-lts`
  and optional Windows entry; GRUB's Alpine `10_linux` script discovers the LTS
  kernel, generates entries referencing `vmlinuz-lts` and `initramfs-lts`, and
  passes the finalization checks.
- A QEMU/KVM boot of the installed Xfce musl target: the Alpine initramfs
  mounts and remounts the root filesystem read-write, OpenRC starts all
  configured sysinit/boot/default services (sysfs, devfs, udev,
  udev-trigger, udev-settle, modules, hwclock, root, localmount, loadkmap,
  sysctl, hostname, seedrng, bootmisc, syslog, loopback, klogd, machine-id,
  dbus, networkmanager, alsa, cgroups, udev-postmount,
  power-profiles-daemon, elogind, sddm), root login over serial works,
  hostname and `/etc/os-release` are correct, writing to `/` and mounting a
  tmpfs work, `pacman -Q` reports 598 packages, and `poweroff` shuts QEMU down
  cleanly.

## Publishing release assets

The repository is served from GitHub Releases under `realv1sta/vimusl`.  The
latest release assets must be named exactly `vimusl.db`, `vimusl.files`,
`SHA256SUMS`, and the package files from `repo/release/`:

```sh
(cd repo/release && sha256sum *.pkg.tar.zst vimusl.db vimusl.files > SHA256SUMS)
gh release upload v1 --repo realv1sta/vimusl --clobber repo/release/*
```

Remove any stale assets from the release that are no longer present in
`repo/release/` so the release does not retain old package versions.

## Limitations

- Alpine edge is rolling; package versions change over time.
- The installed userland is Alpine's, not Arch's.  Arch package names such as
  `base`, `linux` and `linux-firmware` are meta packages over Alpine packages
  (`linux-lts`, `linux-firmware-*`, etc.).
- Only the curated dependency closure is available from the repository.
- Packages are unsigned; verify release checksums out-of-band if needed.
- `base` does not install a bootloader.
- The musl path uses Alpine `mkinitfs`; its default features cover ext4, SATA,
  NVMe, virtio, USB, MMC and RAID.  Other root filesystems require adapting
  `/etc/mkinitfs/mkinitfs.conf` in the target.
