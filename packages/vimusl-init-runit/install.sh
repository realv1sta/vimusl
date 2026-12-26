post_install() {
    printf 'runit\n' > /etc/vimusl-init
}

post_upgrade() {
    post_install
}
