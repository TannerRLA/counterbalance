#!/bin/sh
# Install CounterBalance on a Raspberry Pi (or any Debian/Ubuntu machine). Run from the downloaded folder:
#     sudo sh deploy/install_pi.sh                 normal install (with the Wi-Fi setup hotspot)
#     sudo sh deploy/install_pi.sh --no-wifi       wired / no Wi-Fi setup features
#     sudo sh deploy/install_pi.sh --user NAME     run the app as NAME (default: the user who typed sudo)
# Safe to run again: it updates the code and restarts the service, and never touches your data.
set -eu

WIFI=1
APP_USER="${SUDO_USER:-}"
while [ $# -gt 0 ]; do
  case "$1" in
    --no-wifi) WIFI=0 ;;
    --user) APP_USER="${2:-}"; shift ;;
    *) echo "Unknown option: $1"; exit 2 ;;
  esac
  shift
done

[ "$(id -u)" -eq 0 ] || { echo "Run this with sudo:  sudo sh deploy/install_pi.sh"; exit 1; }
if [ -z "$APP_USER" ] || [ "$APP_USER" = root ]; then
  echo "I cannot tell which user should run the app. Use:  sudo sh deploy/install_pi.sh --user YOURNAME"; exit 1
fi
id "$APP_USER" >/dev/null 2>&1 || { echo "No such user: $APP_USER"; exit 1; }
if [ "$WIFI" = 1 ] && ! command -v nmcli >/dev/null 2>&1; then
  echo "NetworkManager (nmcli) was not found. The Wi-Fi setup hotspot needs it."
  echo "Either install it (sudo apt install network-manager) or run again with --no-wifi."; exit 1
fi

HOME_DIR=$(getent passwd "$APP_USER" | cut -d: -f6)
SRC=$(cd "$(dirname "$0")/.." && pwd)
APP_DIR="$HOME_DIR/counterbalance"
DATA_DIR="$HOME_DIR/counterbalance-data"
echo "Installing for user $APP_USER: program in $APP_DIR, your data in $DATA_DIR"

apt-get update -qq
apt-get install -y -qq python3-venv rsync

if [ "$SRC" != "$APP_DIR" ]; then
  mkdir -p "$APP_DIR"
  rsync -a --delete --exclude .git --exclude .venv --exclude __pycache__ "$SRC"/ "$APP_DIR"/
fi
mkdir -p "$DATA_DIR"
chown -R "$APP_USER": "$APP_DIR" "$DATA_DIR"
chmod 700 "$DATA_DIR"

echo "Setting up Python (this takes a few minutes on a small Pi)..."
runuser -u "$APP_USER" -- sh -c "cd '$APP_DIR' && python3 -m venv .venv && .venv/bin/pip install --quiet --upgrade pip && .venv/bin/pip install --quiet -r requirements.txt"

if [ "$WIFI" = 1 ]; then MODE_LINE="# Wi-Fi setup features on"; else MODE_LINE="Environment=CB_MODE=plain"; fi
render() {
  sed -e "s|__USER__|$APP_USER|g" -e "s|__APP_DIR__|$APP_DIR|g" -e "s|__DATA_DIR__|$DATA_DIR|g" -e "s|__MODE_LINE__|$MODE_LINE|g" "$1" > "$2"
}
render "$APP_DIR/deploy/counterbalance.service.in" /etc/systemd/system/counterbalance.service
UNITS="counterbalance"
if [ "$WIFI" = 1 ]; then
  render "$APP_DIR/deploy/counterbalance-wifi.service.in" /etc/systemd/system/counterbalance-wifi.service
  render "$APP_DIR/deploy/50-counterbalance-networkmanager.rules.in" /etc/polkit-1/rules.d/50-counterbalance-networkmanager.rules
  mkdir -p /etc/NetworkManager/dnsmasq-shared.d
  install -m 644 "$APP_DIR/deploy/counterbalance-captive.conf" /etc/NetworkManager/dnsmasq-shared.d/counterbalance-captive.conf
  UNITS="$UNITS counterbalance-wifi"
fi
systemctl daemon-reload
# shellcheck disable=SC2086
systemctl enable $UNITS >/dev/null 2>&1
# shellcheck disable=SC2086
systemctl restart $UNITS
sleep 4
# shellcheck disable=SC2086
systemctl is-active $UNITS

echo
echo "Done. Open  http://$(hostname).local  (or http://$(hostname -I | awk '{print $1}')) from a phone or tablet on the same Wi-Fi."
[ "$WIFI" = 1 ] && echo "The setup hotspot name and password are in $DATA_DIR/hotspot.json once the app has run."
exit 0
