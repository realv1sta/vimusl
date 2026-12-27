_visnux_lxde_post() {
    # LXDE defaults to LightDM (which registers a proper logind session through
    # PAM/elogind).  LXDM is still shipped as part of the complete LXDE set but
    # is left disabled by default because Alpine's build lacks PAM support.
    if [ -f /etc/inittab ] && grep -q '^tty1::respawn:/sbin/getty' /etc/inittab; then
        sed -i 's|^tty1::respawn:/sbin/getty|#tty1::respawn:/sbin/getty|' /etc/inittab
    fi
    if [ -f /etc/dinit.d/gettys ]; then
        sed -i '/^depends-on[[:space:]]*=[[:space:]]*getty@tty1$/d' /etc/dinit.d/gettys
    fi
    if [ -d /etc/runlevels/default ] && command -v rc-update >/dev/null 2>&1; then
        for svc in lxdm sddm gdm; do
            if [ -f "/etc/init.d/$svc" ]; then
                rc-update del "$svc" default >/dev/null 2>&1 || true
            fi
        done
        for svc in elogind seatd lightdm; do
            if [ -f "/etc/init.d/$svc" ]; then
                rc-update add "$svc" default >/dev/null 2>&1 || true
            fi
        done
    fi
    if [ -d /etc/runit/runsvdir/default ] && [ -d /etc/runit/sv ]; then
        for svc in lxdm sddm gdm getty-tty1; do
            rm -f "/etc/runit/runsvdir/default/$svc"
        done
        for svc in elogind seatd lightdm; do
            if [ -e "/etc/runit/sv/$svc" ] || [ -d "/etc/runit/sv/$svc" ]; then
                ln -sfn "/etc/runit/sv/$svc" "/etc/runit/runsvdir/default/$svc"
            fi
        done
    fi
    if [ -d /etc/dinit.d/desktop.d ]; then
        for svc in lxdm sddm gdm; do
            [ -L "/etc/dinit.d/desktop.d/$svc" ] && rm -f "/etc/dinit.d/desktop.d/$svc"
        done
        for svc in elogind seatd lightdm; do
            if [ -e "/etc/dinit.d/$svc" ]; then
                ln -sfn "../$svc" "/etc/dinit.d/desktop.d/$svc"
            fi
        done
    fi
}

post_install() {
    _visnux_lxde_post
}

post_upgrade() {
    _visnux_lxde_post
}
