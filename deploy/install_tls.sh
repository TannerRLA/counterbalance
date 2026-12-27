#!/bin/sh
# Turn on HTTPS (port 443) on the Pi, after install_pi.sh. First copy server.crt and server.key (from deploy/make_cert.sh)
# into ~/counterbalance-data/tls/ on the Pi. Then:   sudo sh deploy/install_tls.sh [--user NAME] [--no-wifi]
set -eu
APP_USER="${SUDO_USER:-}"; WIFI=1
while [ $# -gt 0 ]; do
  case "$1" in --user) APP_USER="${2:-}"; shift ;; --no-wifi) WIFI=0 ;; *) echo "Unknown option: $1"; exit 2 ;; esac; shift
done
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo:  sudo sh deploy/install_tls.sh"; exit 1; }
{ [ -n "$APP_USER" ] && [ "$APP_USER" != root ] && id "$APP_USER" >/dev/null 2>&1; } || { echo "Use:  sudo sh deploy/install_tls.sh --user YOURNAME"; exit 1; }
HOME_DIR=$(getent passwd "$APP_USER" | cut -d: -f6)
APP_DIR="$HOME_DIR/counterbalance"; DATA_DIR="$HOME_DIR/counterbalance-data"
[ -f "$DATA_DIR/tls/server.crt" ] && [ -f "$DATA_DIR/tls/server.key" ] || { echo "Missing $DATA_DIR/tls/server.crt and server.key (make them with deploy/make_cert.sh)."; exit 1; }
chown -R "$APP_USER": "$DATA_DIR/tls"; chmod 600 "$DATA_DIR/tls/server.key"
if [ "$WIFI" = 1 ]; then MODE_LINE="# Wi-Fi setup features on"; else MODE_LINE="Environment=CB_MODE=plain"; fi
sed -e "s|__USER__|$APP_USER|g" -e "s|__APP_DIR__|$APP_DIR|g" -e "s|__DATA_DIR__|$DATA_DIR|g" -e "s|__MODE_LINE__|$MODE_LINE|g" \
  "$APP_DIR/deploy/counterbalance-tls.service.in" > /etc/systemd/system/counterbalance-tls.service
systemctl daemon-reload
systemctl enable counterbalance-tls >/dev/null 2>&1
systemctl restart counterbalance-tls
sleep 3
systemctl is-active counterbalance-tls
echo "HTTPS is on. Open https://$(hostname).local  (port 80 stays on for the Wi-Fi setup page)."
