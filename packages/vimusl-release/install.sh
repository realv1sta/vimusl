# Interactive BusyBox ash shells read $ENV.  Point them at /etc/ashrc so
# terminals that launch a non-login /bin/sh still show [user@host cwd]$.
_visnux_environment_post() {
    if [ ! -e /etc/environment ]; then
        printf '# This file is parsed by pam_env.\nENV=/etc/ashrc\n' > /etc/environment
    elif ! grep -q '^ENV=' /etc/environment; then
        printf '\nENV=/etc/ashrc\n' >> /etc/environment
    fi
}

# Make bash the default login shell for root and regular users that currently
# use BusyBox ash.
_visnux_default_shell_post() {
    if [ -x /usr/sbin/usermod ] && [ -f /etc/passwd ]; then
        while IFS=: read -r uname _ uid _ _ _ shell; do
            case "$shell" in
                /bin/sh|/bin/ash|/bin/busybox)
                    if [ "$uid" = "0" ] || { [ "$uid" -ge 1000 ] 2>/dev/null && [ "$uid" -lt 65534 ]; }; then
                        /usr/sbin/usermod -s /bin/bash "$uname" 2>/dev/null || true
                    fi
                    ;;
            esac
        done < /etc/passwd
    fi
}

# Display managers (SDDM Wayland in particular) need tty1 and must wait for
# elogind.  Free tty1 from getty and make OpenRC's sddm service depend on
# elogind when a display manager is installed.
_visnux_display_manager_post() {
    if [ ! -x /usr/bin/sddm ] && [ ! -x /usr/bin/lightdm ] && [ ! -x /usr/sbin/gdm ] && [ ! -x /usr/sbin/lxdm ]; then
        return 0
    fi
    if [ -f /etc/inittab ] && grep -q '^tty1::respawn:/sbin/getty' /etc/inittab; then
        sed -i 's|^tty1::respawn:/sbin/getty|#tty1::respawn:/sbin/getty|' /etc/inittab
    fi
    if [ -L /etc/runit/runsvdir/default/getty-tty1 ]; then
        rm -f /etc/runit/runsvdir/default/getty-tty1
    fi
    if [ -f /etc/dinit.d/gettys ]; then
        sed -i '/^depends-on[[:space:]]*=[[:space:]]*getty@tty1$/d' /etc/dinit.d/gettys
    fi
    for svc in sddm lightdm lxdm; do
        if [ -f "/etc/init.d/$svc" ] && ! grep -q 'need .*elogind' "/etc/init.d/$svc"; then
            sed -i 's/need dbus localmount/need dbus localmount elogind/' "/etc/init.d/$svc"
            sed -i 's/need localmount dbus/need localmount dbus elogind/' "/etc/init.d/$svc"
        fi
    done
    if [ -f /etc/init.d/gdm ] && ! grep -q 'need .*elogind' /etc/init.d/gdm; then
        sed -i 's/need dbus/need dbus elogind/' /etc/init.d/gdm
    fi
}

# The setuid D-Bus activation helper must be executable by the messagebus
# user (group messagebus, mode 4750).  If it was installed before the dbus
# package created that account, its ownership was left root:root and D-Bus
# activation (polkit/logind shutdown menu) fails with EACCES.
_visnux_dbus_helper_post() {
    if [ -e /usr/libexec/dbus-daemon-launch-helper ] && grep -q '^messagebus:' /etc/group 2>/dev/null; then
        chown root:messagebus /usr/libexec/dbus-daemon-launch-helper 2>/dev/null || true
        chmod 4750 /usr/libexec/dbus-daemon-launch-helper 2>/dev/null || true
    fi
}

_visnux_post() {
    _visnux_environment_post
    _visnux_default_shell_post
    _visnux_grub_post
    _visnux_display_manager_post
    _visnux_dbus_helper_post
}

# Brand GRUB as Visnux Linux instead of the default "<distro>, with Linux <kernel>"
# entry style, and make sure upgrades rewrite an existing generated grub.cfg.
_visnux_set_grub_var() {
    key="$1"
    val="$2"
    if grep -q "^#*${key}=" /etc/default/grub; then
        sed -i "s|^#*${key}=.*|${key}=\"${val}\"|" /etc/default/grub
    else
        printf '%s="%s"\n' "$key" "$val" >> /etc/default/grub
    fi
}

_visnux_grub_post() {
    if [ -f /etc/default/grub ]; then
        _visnux_set_grub_var GRUB_DISTRIBUTOR "Visnux Linux"
        _visnux_set_grub_var GRUB_DISABLE_SUBMENU "true"
        _visnux_set_grub_var GRUB_DISABLE_RECOVERY "true"
    fi
    if [ -x /usr/sbin/grub-mkconfig ] && [ -f /boot/grub/grub.cfg ]; then
        /usr/sbin/grub-mkconfig -o /boot/grub/grub.cfg >/dev/null 2>&1 || true
    fi
    if [ -f /boot/grub/grub.cfg ]; then
        sed -i "s/^\([[:space:]]*menuentry \)'[^']*, with Linux [^']*'/\1'Visnux Linux'/" /boot/grub/grub.cfg 2>/dev/null || true
    fi
}

post_install() {
    _visnux_post
}

post_upgrade() {
    _visnux_post
}
