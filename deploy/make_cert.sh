#!/usr/bin/env bash
# Makes (once) a private certificate authority and issues a certificate for your CounterBalance box.
# Run it on YOUR computer (Mac or Linux), not on the Pi, so the authority's key never sits on the Pi.
#   usage: deploy/make_cert.sh CA_DIR OUT_DIR HOSTNAME        e.g.  deploy/make_cert.sh ~/counterbalance-ca ./tls counterbalance.local
# CA_DIR gets ca.key (keep it private) and ca.crt (public: install it on each tablet and computer once).
# OUT_DIR gets server.crt and server.key, which go on the Pi in ~/counterbalance-data/tls/.
set -euo pipefail
CA="${1:?CA_DIR}"; OUT="${2:?OUT_DIR}"; HOST="${3:?HOSTNAME (the name you type, e.g. counterbalance.local)}"
mkdir -p "$CA" "$OUT"; chmod 700 "$CA"
if [ ! -f "$CA/ca.key" ]; then
  openssl ecparam -name prime256v1 -genkey -noout -out "$CA/ca.key"; chmod 600 "$CA/ca.key"
  cat > "$CA/ca.cnf" <<CNF
[req]
distinguished_name=dn
x509_extensions=v3
prompt=no
[dn]
CN=CounterBalance Local CA
O=CounterBalance
[v3]
basicConstraints=critical,CA:TRUE,pathlen:0
keyUsage=critical,keyCertSign,cRLSign
subjectKeyIdentifier=hash
CNF
  openssl req -x509 -new -key "$CA/ca.key" -sha256 -days 7300 -config "$CA/ca.cnf" -out "$CA/ca.crt"
fi
openssl ecparam -name prime256v1 -genkey -noout -out "$OUT/server.key"; chmod 600 "$OUT/server.key"
cat > "$OUT/leaf.cnf" <<CNF
[req]
distinguished_name=dn
prompt=no
[dn]
CN=$HOST
[ext]
basicConstraints=CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth
subjectAltName=DNS:$HOST
CNF
openssl req -new -key "$OUT/server.key" -config "$OUT/leaf.cnf" -out "$OUT/server.csr"
openssl x509 -req -in "$OUT/server.csr" -CA "$CA/ca.crt" -CAkey "$CA/ca.key" -CAcreateserial -days 3650 -sha256 -extfile "$OUT/leaf.cnf" -extensions ext -out "$OUT/server.crt"
rm -f "$OUT/server.csr" "$OUT/leaf.cnf"
openssl verify -CAfile "$CA/ca.crt" "$OUT/server.crt"
echo "Install $CA/ca.crt on each tablet/computer. Copy $OUT/server.crt and server.key to the Pi (see README)."
