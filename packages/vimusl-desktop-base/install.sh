_visnux_desktop_base_links() {
    if [ -d /etc/dinit.d/desktop.d ]; then
        for svc in dbus networkmanager power-profiles-daemon alsa; do
            [ -e "/etc/dinit.d/$svc" ] && \
                ln -sfn "../$svc" "/etc/dinit.d/desktop.d/$svc"
        done
    fi
}

post_install() {
    _visnux_desktop_base_links
}

post_upgrade() {
    _visnux_desktop_base_links
}
