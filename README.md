<p align="center">
  <img src="docs/vimusl_logo.png" alt="vimusl logo" width="140">
</p>

# vimusl

`vimusl` is a pacman repository for a musl-based Linux system.  It is designed
to be usable with the real `pacstrap` from `arch-install-scripts` and provides
the installer meta packages `base`, `linux` and `linux-firmware`, along with
desktop, bootloader and GPU compatibility packages for the Visnux installer.

Repository URL:

```
https://github.com/realv1sta/vimusl/releases/latest/download
```

Package search: https://realv1sta.github.io/vimusl/

The search bar accepts multiple package names separated by spaces or commas
(for example `firefox chromium neovim`) and shows every requested match.
Quoted phrases (for example `"web browser"`) search descriptions as a phrase.

The static search site lives in `docs/` and covers every package in all four
repositories (`vimusl`, `v1-extra`, `v1-extra2` and `v1-multilib`).
`scripts/split_release.py` runs `scripts/generate_site.py` after every build,
regenerating `docs/packages.json` from the pacman databases so newly added
packages show up on the next site update.

## What this repository is (and is not)

`vimusl` is **not** a rebuild of Arch Linux packages from source.  Building all
of Arch's glibc packages for musl is out of scope for this repository.

Instead, `vimusl` repackages **Alpine Linux edge x86_64 musl binary packages**
into Arch-format `.pkg.tar.zst` packages, and adds custom packages that provide
Arch-like names, meta package closures and configuration:

| Package | Purpose |
| --- | --- |
| `base` | Meta package for the minimal musl userland, including `git`, `sudo`, `tzdata`, `kbd-bkeymaps` and `gcompat` (glibc compatibility layer) |
| `base-devel` | Build toolchain meta package over Alpine `build-base` |
| `linux` | Meta package installing the Alpine LTS kernel (`linux-lts`), headers, modules, initramfs tooling and firmware |
| `linux-arch`, `linux-arch-headers` | Arch Linux 7.3.11 kernel and module headers, repackaged for musl (`/boot/vmlinuz-arch`, `/boot/initramfs-arch`) |
| `vsx-kernel`, `vsx-kernel-headers` | VSX 7.3.8 kernel and module headers (package release 7.3.8-9), repackaged for musl (`/boot/vmlinuz-vsx`, `/boot/initramfs-vsx`) |
| `linux-firmware` | Curated meta package for GPU, Wi-Fi/Bluetooth, audio and regulatory firmware (Intel, Broadcom, Realtek, MediaTek, Qualcomm ath10k/11k/12k, Marvell, TI and others, plus `wireless-regdb` and `sof-firmware`) |
| `vimusl-release` | `/etc/pacman.conf`, mirrorlist, Visnux Linux `/usr/lib/os-release` identity, motd, default OpenRC runlevel links, Bash default shell setup, kitty `confirm_os_window_close 0`, the regular `[user@host cwd]$` prompt, GRUB `Visnux Linux` menu branding and D-Bus launch-helper permission repair |
| `vimusl-init` | `/sbin/init`, `reboot`, `poweroff`, `halt` and `shutdown` dispatcher selected by `/etc/vimusl-init` (with `shutdown -r/-h/-P now` support for all inits) |
| `vimusl-init-openrc`, `vimusl-init-dinit`, `vimusl-init-runit` | Init integration packages with service definitions/configs for OpenRC, dinit and runit |
| `vimusl-initramfs` | pacman hook, `vimusl-mkinitfs-trigger` and an `mkinitcpio` compatibility shim backed by Alpine `mkinitfs` |
| `vimusl-bootloaders` | Bootloader closure: `grub`, `efibootmgr`, `os-prober` and `limine` |
| `vimusl-desktop-base` | Common desktop runtime: udev, D-Bus, elogind-linked polkit, NetworkManager, PipeWire, Xorg and desktop tools |
| `plasma`, `vimusl-desktop-kde` | KDE Plasma 6 (Alpine Plasma + elogind/SDDM integration), Konsole and Dolphin |
| `vimusl-desktop-xfce` | Xfce 4 desktop closure with Xorg, Xfce components, LightDM, seatd and Tumbler |
| `vimusl-gpu`, `vulkan-radeon`, `vulkan-intel`, `vulkan-nouveau` | GPU/Mesa/Vulkan/VA-API closure and Arch-compatible Vulkan package names |
| `nvidia580`, `nvidia620` | Optional experimental proprietary NVIDIA driver stacks (580.196.11 and 620.85.02) in `v1-extra`; installing either pulls `musl-nvidia`, GLVND, `gcompat` and modules for the Arch and VSX kernels |
| `xorg-xinit`, `xorg-xrandr` | Arch-compatible wrappers for Alpine `xinit` and `xrandr` |
| `power-profiles-daemon-openrc` | OpenRC service script for `power-profiles-daemon` |
| `vimusl-gaming` | Optional gaming/emulation meta package: Lutris, RetroArch with curated libretro cores, Wine/winetricks, GameScope, MangoHud, vkBasalt, PCSX2, PPSSPP, Dolphin, PrismLauncher, ScummVM, DOSBox Staging and GameMode |
| `vimusl-wm-hyprland`, `vimusl-wm-sway`, `vimusl-wm-classic` | Optional window-manager meta packages: Hyprland + Hyprland tools/portals, Sway + Sway tools/portals, and River/Wayfire/Labwc/i3/Openbox with bars and launchers |
| `vimusl-desktop-cinnamon`, `vimusl-desktop-gnome`, `vimusl-desktop-lxde`, `vimusl-desktop-mate`, `vimusl-desktop-lxqt` | Optional desktop-environment meta packages; Cinnamon/LXDE/MATE/LXQt use LightDM/elogind via `vimusl-lightdm`, GNOME uses GDM via `gdm`/`gdm-openrc` |
| `vimusl-desktop-lxde`, `lxpanel`, `lxde-common`, ... | Complete LXDE set in `v1-extra2`: GTK3 builds of `lxpanel`, `lxde-common`, `lxde-icon-theme`, `lxmenu-data`, `lxrandr`, `lxinput`, `lxtask`, `gpicview`, `lxhotkey` plus `lxappearance`, `lxsession`, `lxterminal`, `lxdm` and the LXDE meta package |
| `ptyxis`, `vte3-gtk4` | Container-oriented GTK4 terminal (Ptyxis 50.1) in `v1-extra2` |
| `dell-thrower` | Native musl Qt6 rebuild of the Dell Thrower clicker game, with original WAV sounds, icon and desktop entry, in `v1-extra2` |
| `qemu-desktop`, `virt-viewer`, `dnsmasq`, `openbsd-netcat` | Virtualization and networking additions in `v1-extra2`: QEMU x86_64 desktop meta (system emulator, GUI/audio/display/block modules and `qemu-bridge-helper`), SPICE/VNC viewer, DNS/DHCP server with OpenRC service, and the Arch-compatible OpenBSD netcat package name (via `netcat-openbsd`) |
| `vimusl-multilib`, `lib32-*` | 32-bit compatibility layer in `v1-multilib`: Alpine x86 libraries relocated to `/usr/lib32` with `/lib/ld-musl-i386.so.1` and `/lib/ld-linux.so.2` (gcompat), plus X11/Wayland/Mesa/ALSA/PulseAudio/SDL2 runtime |
| `fastfetch` | Custom musl build from ELOV's `realv1sta/fastfetch` fork, with the built-in Visnux and VisnuxSmall ASCII logos (green tree, yellow trunk), image-logo support via ImageMagick 7/Chafa, bundled `/usr/share/fastfetch/vimusl_logo.png`, presets, completions, man page and license |
| `pfetch` | Native musl Rust build of pfetch-rs 3.1.1 with Visnux and HaliadeSys ASCII logos (Visnux is selected automatically on Visnux via os-release), ZETA package counting, bundled SQLite and MIT license, in `v1-extra2` |
| `ghostty`, `nushell`, `yazi`, `gitui`, `delta`, `skim`, `atuin`, `mcfly`, `just`, `direnv`, `watchexec`, `entr` | Terminal, shell, file-manager and developer CLI tools added in `v1-extra2` |
| `dust`, `duf`, `chafa`, `viu`, `timg`, `cava`, `ouch`, `hexyl`, `hyperfine`, `gum`, `glow`, `jless`, `fx`, `vhs` | Modern disk, image, audio, compression, benchmarking, formatting and terminal-recording utilities added in `v1-extra2` |
| `mako`, `greetd`, `ly`, `bspwm`, `mpvpaper` | Wayland notification daemon, login managers, tiling window manager and video wallpaper setter added in `v1-extra2` |
| `vimusl-desktop-tools` | Shared `v1-extra2` tool meta pulled in by every desktop meta: `pfetch` plus the complete terminal, CLI and desktop utility set |
| `vimusl-desktop-apps-common`, `vimusl-desktop-{kde,xfce,gnome,cinnamon,mate,lxqt,lxde}-apps` | Fresh-install desktop application sets: Firefox, Thunderbird, LibreOffice, Transmission, VLC and GIMP plus the native KDE/GNOME/Xfce/MATE/LXQt/LXDE/Cinnamon editors, viewers, archive managers, calculators, screenshot tools, panel plugins and utilities |

The resulting system uses an Alpine musl userland (BusyBox, Alpine `musl`,
Alpine `mkinitfs`) managed by Alpine's musl-linked `pacman`, with OpenRC,
dinit or runit as the init system.  The 64-bit base system has no glibc;
`/etc/pacman.conf` enables the four `vimusl` repositories, and the optional
`vimusl-multilib` repository provides a 32-bit `gcompat` compatibility layer
for glibc-linked i686 binaries.

Additional notes:

- The repository is curated across four GitHub releases because GitHub limits
  a release to 1,000 assets:
  - `v1` (latest) contains the base/desktop/bootloader/GPU/kernel dependency
    closure (997 packages + `vimusl.db`, `vimusl.files`, `SHA256SUMS` = 1000
    assets).
  - `v1-extra` contains optional desktop packages, daily-driver applications,
    the Wayland desktop stack, glibc compatibility packages, the ported ELOV
    collection and dependencies, Wi-Fi/regulatory firmware split packages,
    gaming packages, window managers, Cinnamon/GNOME/MATE/LXQt desktop
    environments, the experimental NVIDIA driver stack and its private
    dependencies (995 packages + database/files + installer cache bundle +
    `SHA256SUMS` = 999 assets).
  - `v1-extra2` is the overflow optional release for new packages that no
    longer fit in `v1-extra`: complete LXDE (including its missing upstream
    components), Ptyxis, `vte3-gtk4`, `dell-thrower`, `qemu-desktop`,
    `virt-viewer`, `dnsmasq`/`dnsmasq-openrc`, `openbsd-netcat`, `pfetch`,
    37 terminal/CLI/desktop packages including their support libraries, and
    190 fresh-desktop application/support packages plus 9 app-set meta
    packages (296 packages + database/files + `SHA256SUMS` = 299 assets).
  - `v1-multilib` contains the 32-bit compatibility layer: `vimusl-multilib`
    plus 100 `lib32-*` packages (101 packages + database/files + `SHA256SUMS`
    = 104 assets).

  Altogether there are 2389 packages.  All four repositories are configured
  in `config/pacman.conf`, in the installed `/etc/pacman.conf`/mirrorlists
  shipped by `vimusl-release`, and by the Visnux installer.
- The `v1-extra` application set is defined by `[extra_packages].roots` in
  `build.toml`.  It includes terminal tools (`fish`, `zsh`, `starship`,
  `neovim`, `vim`, `helix`, `tmux`, `zellij`, `fzf`, `ripgrep`, `fd`, `bat`,
  `eza`, `lazygit`, `cmatrix`), system/network utilities (`btop`, `htop`, `nmap`,
  `wireshark`, `tailscale`, `openvpn`, `remmina`), development toolchains
  (`python3`, `nodejs`, `go`, `rust`, `clang18`, `openjdk21`, `cmake`,
  `meson`), browsers and communication (`firefox`, `chromium`, `thunderbird`,
  `telegram-desktop`), media/office/graphics (`mpv`, `vlc`, `yt-dlp`,
  `gimp`, `inkscape`, `krita`, `obs-studio`, `libreoffice`, `abiword`,
  `gnumeric`), container/VM tools (`docker`, `podman`, `flatpak`,
  `qemu-system-x86_64`, `virt-manager`), KDE utilities (`okular`, `gwenview`,
  `ark`, `spectacle`, `kdeconnect`), and the MangoWM/Wayland desktop stack
  (`mangowm`, `niri`, `waybar`, `swaybg`, `alacritty`, `fish`, `starship`,
  `py3-pywal`, `awww`, `pipx`, `nemo`, `vscodium`, `librewolf`, `ani-cli`)
  and `cemu`.  VSCodium and Cemu come from Alpine's `testing` repository
  (musl-native Electron and Wii U emulator), while `ani-cli` is a custom
  package shipped by this repository.  Install them with the normal repository
  command, for example `sudo pacman -S firefox neovim docker` or
  `sudo pacman -S mangowm waybar vscodium librewolf ani-cli`, and
  `sudo pacman -S niri swaybg cemu`.
  Additional requested packages in `v1-extra`: `openjdk25` (OpenJDK 25 JDK),
  `pcmanfm`, `papirus-icon-theme` and `prismlauncher` (also part of
  `vimusl-gaming`).
- ELOV's packages are ported to musl and published in `v1-extra`:
  `andy`, `beamy`, `damarts`, `elovclock`, `fakerm`, `fly-facts`, `hi`,
  `lfsinstaller`, `lwkbored`, `mayoo`, `opsec`, `opsec-premium`,
  `pisa-popa-kaka`, `scs` (native musl Rust build), `simpleroot`, `sirioja`,
  `sys-update`, `victo`, `wedding` and `xpen`.  The existing `fastfetch` and
  `vsx-kernel`/`vsx-kernel-headers` already cover the ELOV fork/kernel
  packages; the old `visnux` kernel and headers are intentionally not ported.
- Complete LXDE and Ptyxis are published in `v1-extra2`.  LXDE includes
  upstream GTK3 builds of `lxpanel` 0.11.1, `lxde-common` 0.99.4,
  `lxde-icon-theme` 0.5.2, `lxmenu-data` 0.1.7, `lxrandr` 0.3.3,
  `lxinput` 0.3.6, `lxtask` 0.1.12, `gpicview` 0.3.1 and `lxhotkey` 0.1.2,
  plus Alpine's `lxappearance`, `lxsession`, `lxterminal`, `lxdm` and
  `lxdm-openrc`, orchestrated by `vimusl-desktop-lxde`.  The meta package
  defaults to LightDM (through `vimusl-lightdm`) so PAM/elogind creates a
  proper logind session and `XDG_RUNTIME_DIR`; LXDM is installed as part of
  the complete set (with OpenRC, dinit and runit service definitions) and can
  be enabled manually, but Alpine's LXDM build lacks PAM session support.
  Ptyxis 50.1 is available as `sudo pacman -S ptyxis`; the GNOME meta package
  `vimusl-desktop-gnome` 1-3 now depends on Ptyxis instead of `gnome-terminal`.
- `dell-thrower` 1.0 is a native musl Qt6 port of the Dell Thrower game
  published in `v1-extra2` (install with `sudo pacman -S dell-thrower`).  The
  original glibc x86_64 tar only shipped the binary and assets, so the Qt6
  Widgets/Multimedia source in `packages/dell-thrower/src/main.cpp` was
  reconstructed from the binary and rebuilt for musl; it installs the
  `/usr/bin/dell-thrower` binary, desktop file, icon and both WAV sounds.
- Virtualization and network tools are published in `v1-extra2`:
  `qemu-desktop` 1-1 depends on `qemu-system-x86_64`, `qemu-img`, `qemu-tools`,
  `qemu-bridge-helper`, GTK/OpenGL/SDL/EGL/curses/SPICE/D-Bus UI modules,
  PulseAudio/PipeWire/ALSA/SDL/SPICE/D-Bus audio modules, virtio/QXL display
  and USB redirection modules, plus curl/NFS/SSH block drivers; `virt-viewer`
  11.0 provides the SPICE/VNC graphical viewer; `dnsmasq` 2.93 (with
  `dnsmasq-common` and `dnsmasq-openrc`) provides the DNS/DHCP/TFTP server;
  and `openbsd-netcat` is an Arch-compatible meta package that pulls the
  existing `netcat-openbsd` package (`/usr/bin/nc`).  Install with
  `sudo pacman -S qemu-desktop virt-viewer dnsmasq openbsd-netcat`.
- `pfetch` 3.1.1 is published in `v1-extra2` (install with
  `sudo pacman -S pfetch`).  It is a native musl Rust build of pfetch-rs with
  Visnux and HaliadeSys ASCII logos (Visnux is selected automatically on
  Visnux via `/etc/os-release`), ZETA package manager counting, bundled
  SQLite, MIT license and runtime dependencies only on `libgcc` and `musl`.
- Terminal, shell, CLI and desktop additions are published in `v1-extra2`:
  `ghostty`, `nushell`, `yazi`, `gitui`, `delta`, `skim`, `atuin`, `mcfly`,
  `just`, `direnv`, `watchexec`, `entr`, `dust`, `duf`, `chafa`, `viu`,
  `timg`, `cava`, `ouch`, `hexyl`, `hyperfine`, `gum`, `glow`, `jless`, `fx`,
  `vhs`, `mako`, `greetd`, `ly`, `bspwm` and `mpvpaper`.  Their supporting
  packages `ttyd`, `chafa-libs`, `iniparser`, `libwebsockets`,
  `libwebsockets-evlib_uv` and `lua5.5-libs` are included in the same
  repository.  Install them with normal pacman commands, for example
  `sudo pacman -S ghostty nushell yazi`, `sudo pacman -S dust duf chafa` or
  `sudo pacman -S mako greetd ly bspwm mpvpaper`.
- Fresh-install desktop application sets are wired into every desktop meta
  through `vimusl-desktop-tools` and the per-desktop `vimusl-desktop-*-apps`
  meta packages.  `vimusl-desktop-base` pulls the shared tool set, while
  `vimusl-desktop-kde`/`plasma`, `vimusl-desktop-xfce`,
  `vimusl-desktop-gnome`, `vimusl-desktop-cinnamon`, `vimusl-desktop-mate`,
  `vimusl-desktop-lxqt` and `vimusl-desktop-lxde` pull their respective
  application sets.  Common apps cover Firefox, Thunderbird, LibreOffice,
  Transmission, VLC and GIMP; native additions include KDE (`kate`, `kwrite`,
  `gwenview`, `okular`, `ark`, `spectacle`, `kcalc`, `kfind`, `khelpcenter`,
  `kwalletmanager`, `partitionmanager`, `sweeper`, `dolphin-plugins` and the
  repaired `haruna`), GNOME (`gnome-text-editor`, `gnome-calculator`,
  `nautilus`, `papers`, `evince`, `loupe`, `eog`, `file-roller`,
  `gnome-disk-utility`, `gnome-system-monitor`, `gnome-software`,
  `gnome-connections`, `gnome-maps`, `gnome-weather`, `gnome-clocks`,
  `gnome-calendar`, `gnome-contacts`, `gnome-music`, `showtime`, `decibels`,
  `simple-scan`, `gnome-tweaks`, `gvfs` and `gnome-firmware`), Xfce
  (`mousepad`, `ristretto`, `parole`, `xfce4-taskmanager`,
  `xfce4-screenshooter`, `xfce4-notifyd`, `gigolo` and the panel plugins),
  Cinnamon (`xed`, `timeshift`, `warpinator`, `drawing`, `engrampa` and the
  GNOME-compatible viewers), MATE (`eom`, `atril`, `engrampa`, `mate-tweak`),
  LXQt (`lximage-qt`, `qpdfview`, `featherpad`, `qps`, `pavucontrol-qt`,
  `screengrab`, `oxygen-icons`) and LXDE (`mousepad`, `xarchiver`,
  `galculator`, `evince`).  `cronie` keeps its dependency name without
  conflicting with busybox-owned `/usr/bin/crontab` and `/usr/sbin/crond`.
- 32-bit multilib support is published in `v1-multilib` as `[vimusl-multilib]`.
  `sudo pacman -S vimusl-multilib` installs `lib32-musl`, `lib32-gcompat`,
  `lib32-libstdc++`, X11/Wayland/Mesa/ALSA/PulseAudio/SDL2/Vulkan-loader and
  their dependencies.  Alpine x86 packages are repackaged under `lib32-*`
  names with shared libraries relocated into `/usr/lib32`; the 32-bit loaders
  live at the unique paths `/lib/ld-musl-i386.so.1` and `/lib/ld-linux.so.2`,
  and `/etc/ld-musl-i386.path` directs 32-bit musl lookup to `/usr/lib32`.
  `lib32-gcompat`'s loader stub is patched to preload `/usr/lib32/compat.so`
  so 32-bit glibc-linked binaries work without conflicting with the 64-bit
  `gcompat` package.  Individual `lib32-*` packages can be installed directly.
- Display managers get a clean tty1: the musl installer and the
  `vimusl-release` upgrade hook comment out the `/etc/inittab` tty1 getty,
  drop runit/dinit tty1 getty wiring when a desktop is installed, and make the
  OpenRC SDDM service wait for `elogind`.  This avoids SDDM occasionally
  falling back to a text `login:` prompt on boot.
- GRUB entries are titled simply `Visnux Linux`: the installer sets
  `GRUB_DISTRIBUTOR="Visnux Linux"`, disables submenus/recovery, and rewrites
  generated `<distro>, with Linux <kernel>` entries; the package upgrade hook
  also updates `/etc/default/grub` and regenerates an existing
  `/boot/grub/grub.cfg` when GRUB is installed.
- `base` includes `gcompat`, Alpine's glibc compatibility layer, so many
  glibc-linked binaries can run on the musl system; the package is also
  directly installable from `[vimusl-extra]`.
- The default login shell for new users is `/bin/bash` (and existing
  `/bin/sh`/`/bin/ash` accounts are switched to Bash on package upgrade).
  `/etc/default/useradd` sets `SHELL=/bin/bash` for future `useradd` calls,
  and kitty is configured system-wide with `confirm_os_window_close 0` so
  closing a normal terminal does not prompt about `/bin/sh`.
- Desktop shutdown/reboot is repaired: the setuid
  `/usr/libexec/dbus-daemon-launch-helper` is owned by `root:messagebus`
  (mode 4750) in package post-install scripts and by the `vimusl-release`
  upgrade hook, so system D-Bus can activate `polkitd`.  Polkit is built from
  Alpine's elogind-linked payload (under the existing `polkit` and
  `polkit-noelogind-libs` package names, release 128-1), and Xfce also enables
  the `elogind` daemon, so polkit recognizes active local KDE/Xfce sessions.
  Without these, logind shutdown/reboot requests failed with polkit activation
  or authorization errors; `/sbin/shutdown` on OpenRC also tried a missing
  BusyBox applet.  `vimusl-init` now maps `shutdown -r/-h/-P` options properly
  for OpenRC, dinit and runit.
- Wi-Fi/Bluetooth/regulatory firmware is shipped through the `linux-firmware`
  meta package: in addition to Intel, Broadcom, Realtek and Qualcomm
  ath10k/ath11k, it now pulls in MediaTek (`linux-firmware-mediatek`), Qualcomm
  `ath12k`, Marvell (`mrvl`, `mwl8k`, `mwlwifi`, `libertas`), TI connectivity,
  RSI, WF200, ath9k_htc and `wireless-regdb`.  The corresponding split
  packages live in `v1-extra` to preserve the 1,000-asset primary limit but
  are part of the base/desktop closure and installer cache bundle, so fresh
  installs get them automatically.
- Optional desktop/WM/gaming stacks are published in `v1-extra` and install
  with normal pacman commands, for example:
  `sudo pacman -S vimusl-gaming`, `sudo pacman -S vimusl-wm-hyprland`,
  `sudo pacman -S vimusl-wm-sway`, `sudo pacman -S vimusl-wm-classic`,
  `sudo pacman -S vimusl-desktop-cinnamon`, `sudo pacman -S vimusl-desktop-gnome`,
  `sudo pacman -S vimusl-desktop-mate`, `sudo pacman -S vimusl-desktop-lxqt`
  or `sudo pacman -S vimusl-desktop-lxde`.  Some of these live in the
  `v1-extra2` overflow release; `sudo pacman -S ptyxis` installs the GTK4
  terminal (also pulled in by `vimusl-desktop-gnome` 1-3 instead of
  `gnome-terminal`) and `sudo pacman -S dell-thrower` installs the game.  Individual
  packages from each set can also be installed directly.
  All desktop metas depend on `vimusl-desktop-base`, `vimusl-gpu`, `dbus-x11`
  and `gnome-keyring`; Cinnamon/LXDE/MATE/LXQt also depend on
  `vimusl-lightdm` (LightDM, elogind and seatd for OpenRC, dinit and runit),
  while GNOME uses GDM (`gdm`/`gdm-openrc`) and its install script enables GDM
  and disables LightDM/SDDM links for OpenRC, dinit and runit.  The LXDE meta
  installs LXDM too but defaults to LightDM for a proper PAM/logind session.  GNOME uses its Wayland GDM
  session; a small Visnux SVG wallpaper and schema override replace the large
  `gnome-backgrounds` package, and a few optional GNOME helpers (OBEX transfer,
  CUPS helper, OpenRC settings daemon, GStreamer recording plugins) are omitted
  to fit the 1,000-asset release budget.
- If an older installation has a stale pacman sync database and tries to fetch
  retired package versions (for example `cinnamon-desktop-6.8.1-0` or
  `libgnomekbd-3.28.1-3`, which return 404), refresh the repository databases
  with `sudo rm -f /var/lib/pacman/sync/vimusl* && sudo pacman -Sy` (or
  `sudo pacman -Syu`) before installing.  The current Cinnamon packages are
  `cinnamon 6.8.4-4`, `cinnamon-session 6.8.0-0`,
  `cinnamon-desktop 6.8.4-0`, `libgnomekbd 3.28.1-4` and
  `vimusl-desktop-cinnamon 1-4`.  `cinnamon` 6.8.4-4 depends on
  `cinnamon-session`, `cinnamon-settings-daemon`, `cinnamon-control-center`,
  `cinnamon-screensaver`, `nemo`, `ibus`, `accountsservice` and
  `libaccountsservice`, and `cinnamon-session` pulls `dbus-x11` for
  `dbus-launch`.  This fixes the missing
  `org.cinnamon.settings-daemon.peripherals.touchscreen` schema, the immediate
  logout loop (`cinnamon-session: not found`, then `No session bus and could
  not exec dbus-launch`), the black screen from missing `IBus` and
  `AccountsService` GI typelibs/`libaccountsservice.so.1`, and the
  "Cinnamon just crashed" fallback loop (Cinnamon was restarting every 5
  seconds because the polkit agent rejected an empty `cinnamon-session` id on
  elogind systems without ConsoleKit/systemd).  `vimusl-desktop-cinnamon` 1-4
  also adds a **Cinnamon (Software Rendering)** session for VMs/machines
  without GPU acceleration.
- The installer's Base/TTY option now installs `vimusl-desktop-base` (Xorg,
  PipeWire, NetworkManager, fonts, `ncurses`/`clear`), `sof-firmware` and the
  selected GPU driver set (`$GPU_PKGS`, including Mesa and Vulkan/VA-API
  drivers) without installing a display manager or desktop environment.  This
  lets Cinnamon/GNOME/MATE/LXQt be installed later from the TTY without a
  minimal runtime or driver gap.  `vimusl-desktop-base` 1-4 creates the dinit
  `desktop.d` service links in its install script instead of shipping them as
  package files, so upgrading older Base/TTY installs no longer conflicts with
  the links created by the previous installer.
- Mesa 26.3.3 is built with GLVND enabled: `mesa-egl` and `mesa-gl` ship the
  Mesa vendor libraries alongside the `libglvnd` dispatch libraries
  (`libEGL`, `libGL`, `libGLX`, `libGLES*`, `libGLdispatch`), `mesa-gles` is an
  empty compatibility meta package, and `libglvnd` is published in `v1-extra`
  (but included in the installer cache bundle).
- Experimental proprietary NVIDIA support is an opt-in swap ported from
  Chimera Linux's musl NVIDIA work and published in `v1-extra`: `nvidia580`
  (580.196.11) and `nvidia620` (620.85.02), split into `-libs`, `-firmware`,
  `-kmod` (modules for the Arch 7.3.11 and VSX 7.3.8 kernels), optional
  `-opencl`, the shared tools `nvidia-settings`, `nvidia-modprobe`,
  `nvidia-persistenced`, `nvidia-xconfig` and the `nvidia-egl-*` external
  platform libraries.  Installing either stack pulls `musl-nvidia` (Chimera's
  NVIDIA-compatible musl with ifunc/static TLS support), `gcompat` 1.1.0-6 and
  `libglvnd`, replacing stock `musl`; confirm the conflict prompt to remove
  `musl`:

  ```sh
  sudo pacman -S nvidia620              # or nvidia580
  sudo pacman -S nvidia620-opencl       # optional
  ```

  `musl` 1.2.6-8 declares conflicts/replaces on `musl-nvidia` (and
  `musl-nvidia` conflicts/replaces `musl`) so the swap can be reversed.  Remove
  the NVIDIA packages first, then install stock musl and confirm removing
  `musl-nvidia`:

  ```sh
  sudo pacman -Rns nvidia620 nvidia620-opencl   # omit opencl if not installed
  sudo pacman -S musl
  ```

  Reboot after switching drivers.  The package contents and loader
  resolution were verified in a test root, but no NVIDIA GPU was available in
  the build environment, so real-hardware GL/Vulkan/NVENC runtime behavior has
  not been validated here.
- Packages are unsigned.  The target config uses `SigLevel = Optional TrustAll`.
- Xfce uses LightDM + seatd and also installs/enables `elogind` so LightDM,
  Xfce's logind shutdown path and polkit session tracking work.  The KDE path
  keeps `elogind` + SDDM because Plasma 6 Wayland, SDDM and kscreenlocker
  require a logind provider; both desktops use elogind-linked polkit.
- GTK image loaders are wired explicitly: Alpine's `gdk-pixbuf` relies on
  `install_if` glycin loaders, which pacman cannot auto-install.  vimusl's
  `gdk-pixbuf` 2.44.8-1 therefore depends on `glycin-image-rs` and
  `glycin-svg`; without the raster loader PNG/JPEG icons fail to decode and
  Xfce exits back to the LightDM greeter right after a successful login.
- `base` does not install a bootloader; bootloader packages (`grub`,
  `grub-efi`, `grub-bios`, `limine`, `efibootmgr`, `os-prober`) are available
  through `vimusl-bootloaders` and the installer's bootloader selection.
- The musl path supports OpenRC (default), dinit and runit.  systemd and
  rEFInd are glibc-only.  Proprietary NVIDIA drivers are not part of Alpine's
  musl repositories; they are available only through the experimental
  `musl-nvidia` swap described above.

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
- `/boot/vmlinuz-lts` and a generated `/boot/initramfs-lts` (or
  `/boot/vmlinuz-arch` + `/boot/initramfs-arch`, or
  `/boot/vmlinuz-vsx` + `/boot/initramfs-vsx` when an external kernel is
  selected)
- `/sbin/init -> /usr/lib/vimusl/init`, which dispatches to OpenRC, dinit or
  runit according to `/etc/vimusl-init` (`openrc`, `dinit` or `runit`)
- OpenRC enabled with `sysinit`, `boot` and `shutdown` services; `tty1`-`tty6`
  gettys from `/etc/inittab`.  The Visnux installer switches the target from
  BusyBox mdev to udev and enables `dbus`, `networkmanager`,
  `power-profiles-daemon`, `alsa`, `cgroups`, `elogind` and `udev-postmount`.
  For Xfce it enables `seatd` and `lightdm` and configures LightDM with
  `logind-check-graphical=false` and the `lightdm-gtk-greeter`/`xfce` session;
  for KDE it enables `elogind` and `sddm`.  dinit and runit use the equivalent
  service definitions described below.

To use a local checkout of the repository instead of GitHub Releases, set
`Server = file:///path/to/vimusl/repo/x86_64` in a copy of
`tests/local-pacman.conf`.  The installer accepts `VISNUX_VIMUSL_SERVER` to
override the repository URL.

## Kernels and init systems

`vimusl` ships three kernel choices, each with a matching headers package:

| Selection | Packages | Modules directory | Boot files |
| --- | --- | --- | --- |
| Alpine LTS | `linux` (`linux-lts` + `linux-lts` headers) | `/lib/modules/7.3.11-0-lts` | `/boot/vmlinuz-lts`, `/boot/initramfs-lts` |
| Arch Linux | `linux-arch` + `linux-arch-headers` | `/lib/modules/7.3.11-arch1-2` | `/boot/vmlinuz-arch`, `/boot/initramfs-arch` |
| VSX | `vsx-kernel` + `vsx-kernel-headers` | `/lib/modules/7.3.8-vsx` | `/boot/vmlinuz-vsx`, `/boot/initramfs-vsx` |

The Arch and VSX packages are repackaged from their original x86_64 packages:

- The original `/usr/lib/modules/<kver>` tree is moved to
  `/lib/modules/<kver>`, `kernel-suffix` is written (`-arch` or `-vsx`) and a
  fresh `modules.dep`/module index is generated with `depmod`.
- The kernel image is exposed as `/boot/vmlinuz-<suffix>`; the module tree
  gets a `/lib/modules/<kver>/vmlinuz` symlink and the headers tree is moved
  to `/lib/modules/<kver>/build`.  The Arch headers package also provides
  `/usr/src/linux` pointing at that tree; VSX omits the conflicting
  `/usr/src/linux` symlink (and its broken `scripts/kernel-doc`) so both header
  packages can be installed together.
- The headers' original glibc-built host tools are removed and replaced with
  musl-built kernel tools from Alpine's `linux-lts-dev`; the headers package
  depends on the musl development headers and Perl needed to build out-of-tree
  modules against either kernel.
- Both kernel packages carry the same `.INSTALL` post-install/upgrade trigger
  as `linux-lts`, so `vimusl-mkinitfs-trigger` regenerates the appropriate
  `/boot/initramfs-<suffix>`.

Init selection is stored in `/etc/vimusl-init` and handled by `vimusl-init`:

- `vimusl-init-openrc` (pulled in by `base` for the default minimal install)
  depends on the OpenRC stack and sets the default `openrc` selection.
- `vimusl-init-dinit` installs `/etc/dinit.d/{boot,core,desktop,...}` and
  helper scripts under `/usr/lib/vimusl/dinit/`; the `boot` service starts the
  core system (pseudo filesystems, udev, hostname, sysctl, localmount, keymap,
  machine-id, cgroups, gettys) and the `desktop` target waits on symlinks in
  `/etc/dinit.d/desktop.d/`.  Serial getty is started via `getty-serial` only
  when a serial port is the active kernel console, avoiding a repeated
  `getty@ttyS0` respawn loop on normal hardware.  `vimusl-desktop-base` links
  D-Bus, NetworkManager, power-profiles-daemon and ALSA there; both desktops
  add `elogind` (Xfce also adds `seatd` and `lightdm`, KDE adds `sddm`).
- `vimusl-init-runit` installs the `/etc/runit/{1,2,3}` stage scripts,
  `/etc/runit/ctrlaltdel` and service directories under `/etc/runit/sv/`.
  Services are enabled by symlinking them into `/etc/runit/runsvdir/default/`;
  the Visnux installer does this automatically for services whose executables
  are installed.

Manual examples:

```sh
# minimal OpenRC install (default)
pacstrap -C config/pacman.conf -G -M /mnt base linux linux-firmware
# Arch kernel with dinit
pacstrap -C config/pacman.conf -G -M /mnt base linux-arch linux-arch-headers \
  vimusl-init-dinit
# VSX kernel with runit
pacstrap -C config/pacman.conf -G -M /mnt base vsx-kernel vsx-kernel-headers \
  vimusl-init-runit
```

For a manual dinit or runit install, write `dinit` or `runit` to
`/etc/vimusl-init` if it was created as `openrc` by the default meta package;
the Visnux installer writes the selected value directly.

## Initramfs

The kernel package's `.INSTALL` scriptlet and a pacman hook both call
`/usr/bin/vimusl-mkinitfs-trigger`, which runs Alpine `mkinitfs` for each
installed `/lib/modules/*` tree and writes `/boot/initramfs-<suffix>` (for the
LTS kernel: `/boot/initramfs-lts`; for Arch: `/boot/initramfs-arch`; for VSX:
`/boot/initramfs-vsx`).  Configuration lives in `/etc/mkinitfs/mkinitfs.conf`
and its `features.d` files, not in Arch's `/etc/mkinitcpio.conf`.  The trigger
reads `kernel-suffix` from each module tree, so all three kernels work with the
same Alpine initramfs builder and root-mounting init script.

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
(`pacman` tools), `depmod` (kmod), `readelf` (binutils), `git` and network
access to Alpine's mirrors and the Arch/VSX package URLs.

```sh
python3 scripts/build_repo.py --jobs 8 --zstd-level 9
python3 scripts/split_release.py
```

`build_repo.py` produces a full staging tree and builds the 32-bit multilib
packages from Alpine's x86 repository; `split_release.py` splits it according
to `[release_extra]`, the `extra_only`/`extra2_only` closures recorded for
`[extra_packages]`/`[extra_packages2]` roots, and `build/multilib.json`, and
generates all pacman databases.  Outputs:

- `repo/x86_64/` — all `.pkg.tar.zst` packages plus local `vimusl`,
  `vimusl-extra`, `vimusl-extra2` and `vimusl-multilib` databases
- `repo/release/` — primary `v1` release staging containing `vimusl.db`,
  `vimusl.files`, `SHA256SUMS` and 997 core packages (1000 assets)
- `repo/release-extra/` — optional `v1-extra` staging containing
  `vimusl-extra.db`, `vimusl-extra.files`, `SHA256SUMS`, the 995 extra
  packages and `vimusl-packages.tar` (a single-request cache bundle of the
  1064 base/desktop/glibc-compat packages; 999 assets)
- `repo/release-extra2/` — `v1-extra2` staging with LXDE, Ptyxis,
  `vte3-gtk4`, `dell-thrower`, `pfetch`, `qemu-desktop`, `virt-viewer`,
  `dnsmasq`, `openbsd-netcat`, the 37 extra terminal/CLI/desktop packages,
  and the fresh-desktop application sets and app-set meta packages
  (296 packages + database/files/SHA = 299 assets)
- `repo/release-multilib/` — `v1-multilib` staging with 100 `lib32-*` packages
  plus `vimusl-multilib` (101 packages + database/files/SHA = 104 assets)
- `build/closure.json`, `build/multilib.json` — resolved package closures and
  virtual dependency choices
- `docs/` — static package search site (`index.html`, `style.css`, `app.js`)
  and generated `packages.json` covering all packages in all four repositories

The Alpine index includes `main`, `community` and `testing`; `testing` supplies
the musl-native `electron` and `vscodium` packages.

Alpine packages are cached under `.cache/` and repackaging is incremental.
Use `--offline` to build from cached APKs and `--plan` to print the closure
without downloading.

`build.toml` contains the package overrides:

- `busybox` gets a curated applet symlink set (including `sbin/loadkmap` and
  `bin/dumpkmap`), `ssl_client`, and a private helper applet path instead of
  `busybox --install`.
- `bash` depends on no BusyBox package and BusyBox depends on `bash`, so
  `/usr/bin/bash` exists before libalpm runs any package scriptlet during a
  fresh `pacstrap` transaction.
- `pacman` excludes Alpine's `/etc/pacman.conf`; its libalpm scriptlet shell
  is patched to `/bin/sh` so target-side scriptlets also work without relying
  on a specific shell.
- `grub` pulls in `grub-efi` and `grub-bios` module sets; `mesa` pulls in the
  DRI/EGL/GBM/GL/GLES and software Vulkan drivers.
- Alpine `main`, `community` and `testing` all track **edge**.  Because edge
  is still part-way through its Python 3.15 rebuild (some packages link
  `libpython3.14` while `python3` is already 3.15), `[alpine].pinned_branch`
  keeps the Python 3.14 stack and the packages that require Python 3.15 on
  the last consistent **v3.25** build; all other packages use edge.  Pinned
  v3.25 packages that need the old `libxml2.so.2` soname use the small
  `libxml2-compat` custom package built from libxml2 2.13.9.
- Packages whose previously published edge version was newer than the pinned
  v3.25 version carry **epoch 1** via `[epochs]` in `build.toml`.  This makes
  existing systems upgrade to the consistent repository version instead of
  having `pacman -Syu` warn that the local package is newer than `vimusl`.
- `polkit` and `polkit-noelogind-libs` are rebuilt from Alpine's
  `polkit-elogind`/`polkit-elogind-libs` payloads under their existing package
  names (bumped to 128-1) so installed systems upgrade cleanly and polkit uses
  elogind session tracking; `icu-data` prefers `icu-data-full` so Qt and KDE do
  not pull conflicting ICU data variants.
- Alpine's `.trigger` hooks are translated into pacman hooks (GLib schema
  compilation, MIME/icon/font/pixbuf caches, depmod, CA certificates, D-Bus
  reload, desktop database, appstream cache).  Triggers that conflict with
  vimusl's own kernel/initramfs handling (`busybox`, `grub`, `mkinitfs`) are
  dropped.
- Alpine APK ownership is restored in generated post-install/post-upgrade
  scriptlets because pacman ignores tar owner names.  The
  `alpine-baselayout-data` scriptlet is skipped until BusyBox exists; BusyBox
  fixes `/etc/shadow` ownership.
- Alpine `install_if` satellites are wired explicitly: the D-Bus launch
  helper, util-linux split tools, Kitty X11/Wayland backends, breeze cursors
  and wallpapers, KDE default icon theme, AT-SPI core, locale utility,
  GStreamer/PipeWire/Qt multimedia plugins, spell-check/input-method/VIPS
  plugins, OpenRC service scripts and related runtime packages.  Limine ships
  only its x86_64 disk/USB pieces (no cross-architecture EFI or CD/PXE images).
- Perl is added to `base-devel` and to packages that ship Perl scripts;
  `kitty`'s `apk` probe is resolved against the closure, `kio-fuse`'s
  post-install `modprobe` is dropped, and `iso-codes-lang` (broken upstream) is
  excluded.
- `kio5` excludes its duplicate `kcm_trash.desktop` entry in favour of the
  Qt6 `kio-extras` entry.
- Alpine `apk`-only upgrade notices are neutralised.
- `[external.*]` entries fetch, checksum and repackage `linux-arch`,
  `linux-arch-headers`, `vsx-kernel` and `vsx-kernel-headers`: moving module
  trees, generating `modules.dep`, writing `kernel-suffix`, installing
  `/usr/lib/vimusl/init`-compatible system files and replacing glibc host
  tools with musl-built tools from Alpine's `linux-lts-dev`.
- `[external.*]` entries with `prebuilt = true` pass through pinned
  `.pkg.tar.zst` files unchanged (verified by SHA-256 and package metadata)
  instead of rebuilding from an APK.  This covers the 11 GLVND-enabled Mesa
  packages, the `musl-nvidia`/`gcompat`/`libglvnd`/NVIDIA stack, and the four
  Python-3.14-compatible optional packages whose edge versions moved to
  Python 3.15 (`gnumeric`, `obs-studio`, `py3-re2`, `yt-dlp-core`).  Entries
  with `extra = true` and their dependencies are resolved in the extra stage
  so optional packages do not leak into the primary closure.  The `musl`
  Alpine package itself is overridden to version `1.2.6-r8` with
  `add_conflicts`/`add_replaces` for `musl-nvidia`.
- `[release_extra].no_cache_bundle` excludes the large NVIDIA packages and
  their private dependencies from `vimusl-packages.tar`, keeping the installer
  bundle below GitHub's 2 GiB single-asset limit.

## Verification

The current build (2389 packages) has been tested with:

- Edge refresh: the primary/extra dependency closure resolves 1906 Alpine
  packages, 76 custom packages and 39 external packages; `v1-extra2` carries
  17 LXDE/Ptyxis packages plus `dell-thrower`, `pfetch`, 40
  virtualization/network packages (38 Alpine + 2 custom), 37 terminal/CLI
  and desktop packages with their support libraries, 175 fresh-desktop
  application/support packages and 9 app-set meta packages; `v1-multilib` carries
  101 packages (100 `lib32-*` packages and the `vimusl-multilib` meta).  A
  fresh Xfce +
  OpenRC install
  was boot-tested in QEMU with a password login through LightDM (all Xfce
  session processes running and an active seat0 logind session).  The same
  Xfce + LightDM password login was repeated after the GLVND-enabled Mesa and
  `musl` 1.2.6-8 rebuild.
- NVIDIA port: all 31 prebuilt packages pass SHA-256/metadata checks; local
  pacman transactions install `nvidia620` (+ OpenCL) and `nvidia580` including
  `musl-nvidia`, `gcompat`, `libglvnd`, GLVND EGL/X11/GBM platforms, kernel
  modules at `/lib/modules/{7.3.11-arch1-2,7.3.8-vsx}/extra/nvidia/` and the
  initramfs hook; `nvidia-smi` resolves entirely through Chimera's musl loader
  and glibc shims in a chroot, and the stack removes cleanly back to stock
  `musl` 1.2.6-8 via the conflict/replaces swap.
- Cinnamon/Base fix: a fresh pacstrap with `vimusl-desktop-base`,
  `vimusl-init-dinit` and `cinnamon` 6.8.4-4 pulls in `cinnamon-session`,
  `cinnamon-settings-daemon`, `cinnamon-control-center`,
  `cinnamon-screensaver`, `nemo`, `ibus`, `accountsservice`,
  `libaccountsservice` and `dbus-x11`; `gschemas.compiled` contains
  `org.cinnamon.settings-daemon.peripherals.touchscreen`, `cinnamon --version`
  reports 6.8.4, and `/usr/bin/clear` is installed.  A 45-second LightDM
  password-login test in QEMU keeps a single Cinnamon shell stable (`Cinnamon
  registered as the Polkit agent for the active session (c3)` and no
  restarts) instead of looping back to the greeter, black-screening, or
  restarting every five seconds into fallback mode; dinit `gettys` uses
  `getty-serial` (active serial console only) instead of repeatedly spawning
  `getty@ttyS0` on physical hardware.
- Desktop environment matrix: MATE and LXQt login through LightDM in QEMU
  reach their desktops (MATE panel/caja and the LXQt session); GNOME 51 logs
  in through GDM's Wayland session in QEMU with `gnome-shell`, `mutter`,
  `Xwayland`, `xdg-desktop-portal-gnome` and the Visnux SVG wallpaper active.
  KDE/Xfce/Cinnamon/LXDE/MATE/LXQt/GNOME metas declare the common desktop
  base, GPU drivers, session bus, keyring and display-manager dependencies.
- LXDE and Ptyxis: a fresh `vimusl-desktop-lxde` + `ptyxis` + `vimusl-multilib`
  pacstrap was boot-tested in QEMU with OpenRC and LightDM.  LightDM starts
  Xorg and autologin creates an active logind session; `lxsession`,
  `openbox`, `lxpanel`, `pcmanfm --desktop` and `lxpolkit` stay running, and
  the screenshot shows the LXDE wallpaper and panel.  `ptyxis --version`
  reports 50.1 with GTK 4.24.2.  LXDM/lxdm-openrc are installed by the meta
  package with OpenRC/dinit/runit units, but are left disabled by default.
- Dell Thrower: the native musl Qt6 build installs via `dell-thrower` 1.0-1
  with its icon, desktop entry and both WAV sounds; a fresh target install
  starts the app with `QT_QPA_PLATFORM=offscreen` (Qt FFmpeg multimedia backend
  loaded, event loop running until timeout) and its binary links only for
  `libQt6Widgets`/`libQt6Gui`/`libQt6Core` on musl, with no glibc dependency.
- Virtualization/network additions: extracted package payloads were
  smoke-tested with the Alpine musl runtime: `qemu-system-x86_64 11.1.4`
  starts a `q35` VM with `virtio-vga` and lists `qxl`, `virtio-gpu-pci` and
  `usb-redir` modules, `qemu-img 11.1.4` reports its version,
  `virt-viewer --version` reports 11.0, `dnsmasq --version` reports 2.93 and
  `dnsmasq --test` passes; `qemu-bridge-helper` is installed setuid, and
  `openbsd-netcat` resolves `netcat-openbsd` providing `/usr/bin/nc`.
- `pfetch` 3.1.1-3 payload was smoke-tested inside the Alpine musl runtime:
  `pfetch --version` reports `pfetch-rs 3.1.1`, the Visnux and HaliadeSys
  logos render correctly, and `readelf` shows only `libgcc_s.so.1` and
  `libc.musl-x86_64.so.1` as shared dependencies.
- Terminal/CLI/desktop additions: all 37 new `v1-extra2` packages (the 31
  requested roots plus `chafa-libs`, `iniparser`, `libwebsockets`,
  `libwebsockets-evlib_uv`, `lua5.5-libs` and `ttyd`) have a complete
  dependency closure against the existing repositories, and their ELF
  `NEEDED` libraries and file lists have no missing or colliding paths.
  Smoke-tested inside the Alpine musl runtime: `nu 0.104.1`, `yazi 26.9.1`,
  `sk 0.20.5`, `atuin 18.23.0`, `mcfly 0.9.4`, `just 1.59.0`, `direnv 2.38.2`,
  `watchexec 2.8.0`, `dust 1.2.7`, `duf 0.9.1`, `ouch 0.6.1`, `hexyl 0.17.0`,
  `hyperfine 2.0.0`, `gum 0.16.2`, `glow 3.0.0`, `jless 0.9.0`, `fx 40.0.2`,
  `vhs 0.11.0` and `ttyd 1.7.7`; package metadata also renders `greetd` and
  the remaining X11/Wayland/GUI binaries with their declared repository
  dependencies.
- Fresh-desktop application additions: all 172 new Alpine application packages
  resolve completely against the existing repositories (no missing package
  or shared-library dependencies), their expected GUI binaries are covered by
  the new `vimusl-desktop-*-apps` meta package dependency graph, and their file
  lists do not collide with existing packages.  `haruna` 1.9.1-1 now declares
  package-level dependencies instead of unprovided sonames, and `cronie` 1.8.0
  excludes its redundant `crontab`/`crond` files so it does not conflict with
  busybox applet links.
- Repository-wide audit and fresh-install test pass (2389 packages across all
  four releases): every release archive matches its SHA-256 digest and package
  metadata/DB entry, all dependency closures resolve, all 76 meta packages
  install cleanly with `pacstrap` from a local repository, and all DE/WM meta
  closures contain their expected desktop components.  The audit found and
  fixed these issues: `rofi-x11-wayland` is now included by the shared desktop
  tools meta so `vimusl-wm-classic` actually provides `/usr/bin/rofi`;
  `lxpanel` now depends on `wireless-tools` so its network-status plugin loads
  `libiw.so.30`; busybox provides `/usr/bin/sh` and `/bin/env` compatibility
  links; `udev-init-scripts` no longer carries an untracked `.dummy`
  placeholder; the duplicate `opencl-icd-loader` package was removed in favour
  of the primary `opencl` provider; KDE/Xfce create the shared `elogind` dinit
  symlink from their install scripts; the `yelp` help viewer and `orca` screen
  reader are included in the fresh-desktop app sets (with `yelp` shared by all
  desktops); `tk` and `texlive-luatex` are included with TeX Live extras; the
  `wine64-preloader` symlink is repaired; and `tcsh` is included for Vim's
  bundled helper.  All checked ELF binaries resolve their shared libraries and
  loaders, all native executable scripts have available interpreters (the
  Android-only openconnect helper is intentionally platform-specific), and
  the shared installer cache bundle matches every packaged file.  Fastfetch
  2.73.1-6 is built with `ENABLE_IMAGE_LOGO`, ImageMagick 7 and Chafa support:
  kitty and Chafa image rendering were verified with the bundled Visnux logo,
  and `vimusl-fastfetch-image` supplies the runtime image libraries.
- Multilib: a fresh target installing `vimusl-multilib` contains
  `/lib/ld-musl-i386.so.1`, `/lib/ld-linux.so.2`, `/usr/lib32/compat.so` and
  `/etc/ld-musl-i386.path`.  A 32-bit musl `busybox` runs, a 32-bit musl
  `curl` dynamically loads OpenSSL, zlib, brotli, zstd, c-ares, libidn2,
  libpsl and nghttp2 from `/usr/lib32` and prints its version, and a 32-bit
  glibc executable linked against `/lib/ld-linux.so.2` prints `hello glibc32`
  through the relocated `lib32-gcompat` loader.
- Earlier full CLI scan of all packages: no unresolved dependencies, no real
  missing `NEEDED` shared libraries (the lone scanner hit is Neovim's
  path-qualified `lpeg.so` Lua module, present in `lua5.1-lpeg`), no glibc
  interpreters or `NEEDED` libs, no duplicate file ownership, no `.INSTALL`
  syntax errors, and all shared objects are musl
  (`/lib/ld-musl-x86_64.so.1`).  The three dangling symlinks are expected
  optional paths: `java-common` creates `/usr/lib/jvm/default-jvm` from its
  install trigger, and Thunderbird's hunspell/hyphen links light up once
  optional dictionary packages are installed.
- Clean local musl desktop installations with the restored optional packages:
  - Xfce + Arch kernel + dinit (630 packages), including Noto/emoji/Hack fonts,
    AT-SPI, locale utility and ELOV-fork fastfetch with the built-in Visnux and
    VisnuxSmall ASCII logos;
  - KDE Plasma 6 + Arch kernel + OpenRC (964 packages), including breeze
    cursors/wallpapers/default icon theme, restored multimedia/portal plugins,
    and a QEMU/KVM boot with SDDM, elogind/`org.freedesktop.login1`, polkitd and
    the kwin_wayland/`sddm-greeter-qt6` greeter.
- Earlier full-closure `pacstrap`, minimal `base linux linux-firmware` QEMU
  boot, all Xfce init (OpenRC/dinit/runit) QEMU boots and the KDE
  dinit/OpenRC QEMU boots remain applicable to the same core package set and
  service configuration.  Those checks verified initramfs generation for the
  LTS, Arch and VSX kernels, LightDM/seatd on Xfce, SDDM/elogind on KDE, the
  translated GLib/MIME/font/icon/CA-certificate trigger hooks, and clean
  `poweroff`.
- Minimal, Xfce and KDE closure counts in the 1925-package build were 220 /
  639-642 / 976-979 packages depending on init selection (the extra 12
  packages are the Wi-Fi/regulatory firmware additions to `linux-firmware`);
  adding `glycin-image-rs` via `gdk-pixbuf` raises the GTK/Xfce/KDE closures
  by one package.
- A full CLI sanity scan of all packages confirms the same results after the
  application set was added.  The only shebang findings are optional/non-target
  files (fish/zsh and Android shell integration scripts, pacman bash config
  hints, CMake compiler-ID templates, pywal's optional Python 2 GTK reload
  script and Perl-internal scripts).
- Out-of-tree module builds against both `/lib/modules/7.3.11-arch1-2/build`
  and `/lib/modules/7.3.8-vsx/build` using the target's musl GCC, including
  objtool/BTF processing, produce valid `.ko` files.
- Installer musl finalization logic checks the selected kernel/headers/init
  package set, matches `kernel-suffix` to the selected image, regenerates
  initramfs with `mkinitcpio -P`, and verifies the modules and root filesystem
  driver in the generated archive.
- VSX 7.3.8-8 was boot-tested with Xfce/dinit in QEMU: the rebuilt kernel
  includes `CONFIG_DRM_BOCHS=y`, 607 modules, and the LightDM/Xorg greeter now
  starts under QEMU's bochs VGA; the ELOV headers package was stripped of
  glibc host tools and given the Alpine musl kernel tools.
- VSX 7.3.8-9 (ELOV commit `7f23d5c`) was repackaged for vimusl: the kernel
  and headers keep the 7.3.8-vsx module tree, generated `modules.dep`,
  `/boot/vmlinuz-vsx`, kernel-suffix/pkgbase metadata, the ELOV preset excluded
  and musl-built kernel tools installed in the headers tree.  The updated
  kernel and headers packages and the installer cache bundle were published to
  `v1` and `v1-extra`.
- `vimusl-init` 1-3 was boot-tested in QEMU on OpenRC: `shutdown -r now` and
  `shutdown -h now` restart/power off cleanly.  With the repaired D-Bus launch
  helper and elogind-linked polkit, `pkcheck` authorizes
  `org.freedesktop.login1.power-off` and `.reboot` from active LightDM (Xfce)
  and SDDM (KDE) sessions, and `vimusl-release` 1-10 repairs existing installs
  on upgrade.
- Xfce + OpenRC was boot-tested in QEMU with a fresh `vimusl-desktop-xfce`
  1-4 install and an actual password login through the LightDM GTK greeter
  (injected via the QEMU monitor).  `xfce4-session`, `xfwm4`, `xfce4-panel`,
  `xfdesktop`, `xfsettingsd` and `xfce4-power-manager` stay running as
  `testuser`, and `loginctl` reports an active seat0 session; the previous
  login loop was caused by the missing `glycin-image-rs` loader.
- Earlier verification of the installer's chroot setup (users/passwords,
  locale/hostname/timezone/release identity, SDDM/LightDM configuration),
  GRUB/Limine placeholders for LTS, and the base OpenRC path remains
  applicable; the OpenRC path is preserved with `/sbin/init` dispatching back
  to BusyBox init.

## Publishing release assets

The repository is served from GitHub Releases under `realv1sta/vimusl`.
GitHub allows at most 1,000 assets per release, so the published repository is
split into four pacman repositories:

- `[vimusl]` in the main `v1` release (latest): `vimusl.db`, `vimusl.files`,
  `SHA256SUMS` and 997 core packages (1000 assets total);
- `[vimusl-extra]` in the `v1-extra` prerelease: `vimusl-extra.db`,
  `vimusl-extra.files`, `SHA256SUMS`, 995 optional/application/glibc-compat
  packages (including the Wi-Fi/regulatory firmware split packages required by
  `linux-firmware`, gaming, window managers, extra desktop environments
  including GNOME, and the NVIDIA stack) and the installer cache bundle
  (999 assets total);
- `[vimusl-extra2]` in the `v1-extra2` prerelease: `vimusl-extra2.db`,
  `vimusl-extra2.files`, `SHA256SUMS` and 296
  LXDE/Ptyxis/desktop/application/meta packages (299 assets total);
- `[vimusl-multilib]` in the `v1-multilib` prerelease: `vimusl-multilib.db`,
  `vimusl-multilib.files`, `SHA256SUMS` and 101 multilib packages (104 assets
  total).

`config/pacman.conf`, `config/mirrorlist{,-extra,-extra2,-multilib}` and the
matching files in `packages/vimusl-release/files/etc/` define all four
repositories.  The installer writes all four `[vimusl*]` sections into its
temporary pacman config.

After `build_repo.py`, run `scripts/split_release.py`, then upload changed/new
files from `repo/release{,-extra,-extra2,-multilib}/` to `v1`, `v1-extra`,
`v1-extra2` and `v1-multilib` (using `gh release upload --clobber` or the API
one file at a time so no release exceeds 1,000 assets).  Keep `v1` as the
latest release and the other three as prereleases, and remove stale assets.

`v1-extra` also carries `vimusl-packages.tar`, a concatenated tar of the 1064
base/desktop packages (currently 2,137,866,240 bytes, about 1.99 GiB, under
GitHub's 2 GiB per-asset limit).  Extra application packages and the NVIDIA
driver stack are intentionally excluded from the bundle to keep it below that
limit; the Wi-Fi/regulatory firmware packages are included because they are
dependencies of the installed `linux-firmware` meta package.  The installer
downloads the bundle once, extracts it into `/mnt/var/cache/pacman/pkg`, and
then `pacstrap` only
fetches the small repository databases — avoiding GitHub's HTTP 429 rate limit
on large bursts of individual release downloads.  Applications installed later
through `[vimusl-extra]` are fetched normally from the release.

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
- systemd is not available on the musl path.  The default `base` meta package
  still installs the OpenRC stack; selecting dinit or runit adds the matching
  init integration package and switches `/etc/vimusl-init`.
- Proprietary NVIDIA support is experimental and requires the `musl-nvidia`
  swap; it has not been tested on physical NVIDIA GPUs in this build
  environment.  Stock Mesa/GLVND remains the default for all other GPUs.
- Xfce installs and enables `elogind` alongside LightDM/seatd so logind
  session tracking, Xfce's shutdown/reboot actions and elogind-linked polkit
  work; KDE Plasma 6 Wayland, SDDM and kscreenlocker require the same logind
  provider (`elogind` + SDDM).
- Alpine's `iso-codes-lang` package is broken upstream (it currently contains
  only 465 dangling `.mo` symlinks and no translation files), so it is excluded
  from the repository; KDE's `ki18n` works without those missing translations.
- Because of GitHub's 1,000-asset limit, optional desktop packages are spread
  across `[vimusl-extra]`/`v1-extra` and `[vimusl-extra2]`/`v1-extra2`, while
  32-bit libraries are in `[vimusl-multilib]`/`v1-multilib`; targets need all
  four repository sections (the current `vimusl-release` config/mirrorlists
  and installer provide them).  Limine omits cross-architecture EFI and
  CD/PXE images.
- Multilib currently covers 32-bit musl and glibc-compat C/C++ runtime,
  X11/Wayland, Mesa/EGL/GL, ALSA, PulseAudio, SDL2 and Vulkan-loader.  It does
  not yet include full 32-bit GTK/Qt toolkits, 32-bit Vulkan ICDs or 32-bit
  Wine/Steam; `lib32-*` packages are x86_64 pacman packages with 32-bit
  payloads and are only supported on x86_64 installations.
- External kernel headers are repackaged from Arch/VSX packages; their
  glibc-built host tools are replaced with Alpine's musl-built tools.  Building
  out-of-tree modules also requires `base-devel` (GCC/make/Perl) in the target.
