_visnux_gdm_post() {
    # GDM needs tty1 free and waits for elogind/dbus.
    if [ -f /etc/inittab ] && grep -q '^tty1::respawn:/sbin/getty' /etc/inittab; then
        sed -i 's|^tty1::respawn:/sbin/getty|#tty1::respawn:/sbin/getty|' /etc/inittab
    fi
    if [ -f /etc/dinit.d/gettys ]; then
        sed -i '/^depends-on[[:space:]]*=[[:space:]]*getty@tty1$/d' /etc/dinit.d/gettys
    fi
    if [ -d /etc/runlevels/default ] && command -v rc-update >/dev/null 2>&1; then
        for svc in lightdm sddm; do
            if [ -f "/etc/init.d/$svc" ]; then
                rc-update del "$svc" default >/dev/null 2>&1 || true
            fi
        done
        if [ -f /etc/init.d/gdm ]; then
            rc-update add gdm default >/dev/null 2>&1 || true
        fi
    fi
    if [ -d /etc/runit/runsvdir/default ] && [ -d /etc/runit/sv ]; then
        for svc in lightdm sddm getty-tty1; do
            rm -f "/etc/runit/runsvdir/default/$svc"
        done
        for svc in elogind gdm; do
            if [ -d "/etc/runit/sv/$svc" ]; then
                ln -sfn "/etc/runit/sv/$svc" "/etc/runit/runsvdir/default/$svc"
            fi
        done
    fi
    if [ -d /etc/dinit.d/desktop.d ]; then
        for svc in lightdm sddm; do
            [ -L "/etc/dinit.d/desktop.d/$svc" ] && rm -f "/etc/dinit.d/desktop.d/$svc"
        done
        for svc in elogind gdm; do
            if [ -e "/etc/dinit.d/$svc" ]; then
                ln -sfn "../$svc" "/etc/dinit.d/desktop.d/$svc"
            fi
        done
    fi
}

post_install() {
    _visnux_gdm_post
}

post_upgrade() {
    _visnux_gdm_post
}
