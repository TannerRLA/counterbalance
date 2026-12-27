#!/bin/sh
# Run by counterbalance-cert.timer: if the Pi's name or IP address changed, issue a new certificate and restart HTTPS.
# usage: cert_watch.sh USER APP_DIR DATA_DIR
set -eu
out=$(runuser -u "$1" -- sh "$2/cert/ensure_cert.sh" "$3/tls")
[ "$out" = changed ] && systemctl restart counterbalance-tls
exit 0
