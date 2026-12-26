_visnux_xfce_enable_elogind() {
    if [ -f /etc/init.d/elogind ] && [ -d /etc/runlevels/default ] && command -v rc-update >/dev/null 2>&1; then
        rc-update add elogind default >/dev/null 2>&1 || true
    fi
    if [ -d /etc/runit/runsvdir/default ] && [ -d /etc/runit/sv/elogind ]; then
        ln -sfn /etc/runit/sv/elogind /etc/runit/runsvdir/default/elogind
    fi
    if [ -d /etc/dinit.d/desktop.d ] && [ -f /etc/dinit.d/elogind ]; then
        ln -sfn ../elogind /etc/dinit.d/desktop.d/elogind
    fi
}

post_install() {
    _visnux_xfce_enable_elogind
}

post_upgrade() {
    _visnux_xfce_enable_elogind
}
