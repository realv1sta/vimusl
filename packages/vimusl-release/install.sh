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

_visnux_post() {
    _visnux_environment_post
    _visnux_default_shell_post
}

post_install() {
    _visnux_post
}

post_upgrade() {
    _visnux_post
}
