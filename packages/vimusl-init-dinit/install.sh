post_install() {
    printf 'dinit\n' > /etc/vimusl-init
}

post_upgrade() {
    post_install
}
