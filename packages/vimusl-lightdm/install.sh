_visnux_lightdm_enable() {
    if [ -d /etc/runlevels/default ] && command -v rc-update >/dev/null 2>&1; then
        for svc in elogind seatd lightdm; do
            if [ -f "/etc/init.d/$svc" ]; then
                rc-update add "$svc" default >/dev/null 2>&1 || true
            fi
        done
    fi
    if [ -d /etc/runit/runsvdir/default ] && [ -d /etc/runit/sv ]; then
        for svc in elogind seatd lightdm; do
            if [ -d "/etc/runit/sv/$svc" ]; then
                ln -sfn "/etc/runit/sv/$svc" "/etc/runit/runsvdir/default/$svc"
            fi
        done
    fi
    if [ -d /etc/dinit.d/desktop.d ]; then
        for svc in elogind seatd lightdm; do
            if [ -f "/etc/dinit.d/$svc" ]; then
                ln -sfn "../$svc" "/etc/dinit.d/desktop.d/$svc"
            fi
        done
    fi
}

post_install() {
    _visnux_lightdm_enable
}

post_upgrade() {
    _visnux_lightdm_enable
}
