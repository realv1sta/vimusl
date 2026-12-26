# Interactive BusyBox ash shells read $ENV.  Point them at /etc/ashrc so
# terminals that launch a non-login /bin/sh still show [user@host cwd]$.
_visnux_environment_post() {
    if [ ! -e /etc/environment ]; then
        printf '# This file is parsed by pam_env.\nENV=/etc/ashrc\n' > /etc/environment
    elif ! grep -q '^ENV=' /etc/environment; then
        printf '\nENV=/etc/ashrc\n' >> /etc/environment
    fi
}

post_install() {
    _visnux_environment_post
}

post_upgrade() {
    _visnux_environment_post
}
