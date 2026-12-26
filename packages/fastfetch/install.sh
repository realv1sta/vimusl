post_install() {
    # Keep existing Visnux fastfetch configs on the yellow trunk color used by
    # the built-in logo (older installer seeded the brown RGB value).
    for f in /etc/fastfetch/config.jsonc \
             /etc/skel/.config/fastfetch/config.jsonc \
             /root/.config/fastfetch/config.jsonc \
             /home/*/.config/fastfetch/config.jsonc; do
        [ -f "$f" ] || continue
        sed -i 's/"2": "38;2;65;45;15"/"2": "33"/' "$f" 2>/dev/null || true
    done
}

post_upgrade() {
    post_install
}
