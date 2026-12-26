post_install() {
    if [ ! -e /etc/vimusl-init ]; then
        printf 'openrc\n' > /etc/vimusl-init
    fi
}

post_upgrade() {
    post_install
}
