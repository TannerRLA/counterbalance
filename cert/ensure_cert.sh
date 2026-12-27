#!/bin/sh
# Makes sure this machine has a private certificate authority and a certificate that covers every address you might use.
#   usage: ensure_cert.sh TLS_DIR
#   env:   CB_HOSTS     extra names or IPs, comma separated (for Docker: the computer's name.local and IP address)
#          CB_DETECT    1 (default) = also detect this machine's name and IP addresses; Docker sets 0
#          CB_CA_DIR    where the authority's PRIVATE key lives (default TLS_DIR/ca-private; Docker keeps it in its own volume)
# TLS_DIR gets ca.crt (public: install it on each device once), server.crt, server.key and names.txt (what the certificate covers).
# The authority can only ever sign .local names, localhost and private network addresses (an X.509 name constraint), so even a
# leaked key cannot be used to impersonate a real website. Prints "changed" or "unchanged". Safe to run on every start.
set -eu
DIR="${1:?TLS_DIR}"; CA_DIR="${CB_CA_DIR:-$DIR/ca-private}"; DETECT="${CB_DETECT:-1}"
mkdir -p "$DIR" "$CA_DIR"; chmod 700 "$CA_DIR"
WANT="$(mktemp)"; trap 'rm -f "$WANT" "$WANT.s" "$DIR/.leaf.cnf" "$DIR/.csr" "$DIR/.new.key" "$DIR/.new.crt" "$CA_DIR/.ca.cnf"' EXIT

private_ip() {   # 10/8, 172.16/12, 192.168/16, 127/8, 100.64/10 (Tailscale)
  echo "$1" | awk -F. 'NF==4{ok=($1==10)||($1==127)||($1==172&&$2>=16&&$2<=31)||($1==192&&$2==168)||($1==100&&$2>=64&&$2<=127); exit !ok} {exit 1}'
}
add() {
  n=$(echo "$1" | tr 'A-Z' 'a-z' | tr -cd 'a-z0-9.-')
  [ -n "$n" ] || return 0
  if echo "$n" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$'; then
    if private_ip "$n"; then echo "IP:$n" >> "$WANT"; else echo "ensure_cert: skipped $n (not a private address)" >&2; fi
  else
    case "$n" in *.local|localhost) echo "DNS:$n" >> "$WANT" ;; *) echo "ensure_cert: skipped $n (only .local names are covered; use a public certificate for other names)" >&2 ;; esac
  fi
}
add counterbalance.local; add localhost; add 127.0.0.1
if [ "$DETECT" != 0 ]; then
  h=$(hostname 2>/dev/null | cut -d. -f1 || true); [ -z "$h" ] || add "$h.local"
  for ip in $(hostname -I 2>/dev/null || true) $(ipconfig getifaddr en0 2>/dev/null || true) $(ipconfig getifaddr en1 2>/dev/null || true); do add "$ip"; done
fi
for x in $(echo "${CB_HOSTS:-}" | tr ',;' '  '); do add "$x"; done
sort -u "$WANT" > "$WANT.s"

# the authority (made once)
if [ ! -f "$CA_DIR/ca.key" ] || [ ! -f "$CA_DIR/ca.crt" ]; then
  openssl ecparam -name prime256v1 -genkey -noout -out "$CA_DIR/ca.key"; chmod 600 "$CA_DIR/ca.key"
  cat > "$CA_DIR/.ca.cnf" <<CNF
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
nameConstraints=critical,@nc
[nc]
permitted;DNS.0=local
permitted;DNS.1=localhost
permitted;IP.0=10.0.0.0/255.0.0.0
permitted;IP.1=172.16.0.0/255.240.0.0
permitted;IP.2=192.168.0.0/255.255.0.0
permitted;IP.3=127.0.0.0/255.0.0.0
permitted;IP.4=100.64.0.0/255.192.0.0
CNF
  openssl req -x509 -new -key "$CA_DIR/ca.key" -sha256 -days 3650 -config "$CA_DIR/.ca.cnf" -out "$CA_DIR/ca.crt"
  rm -f "$DIR/server.crt"                       # a new authority means the old certificate no longer chains
fi
cp "$CA_DIR/ca.crt" "$DIR/ca.crt"; chmod 644 "$DIR/ca.crt"

# the certificate (reissued when the list of addresses changes, or 60 days before it expires)
if [ -f "$DIR/server.crt" ] && [ -f "$DIR/server.key" ] && [ -f "$DIR/names.txt" ] && cmp -s "$DIR/names.txt" "$WANT.s" \
   && openssl x509 -checkend 5184000 -noout -in "$DIR/server.crt" >/dev/null 2>&1; then
  echo unchanged; exit 0
fi
first=$(head -1 "$WANT.s" | cut -d: -f2)
san=$(awk -F: '{ if ($1=="DNS") d++; else i++; printf "%s%s", (NR>1?",":""), $0 }' "$WANT.s")
cat > "$DIR/.leaf.cnf" <<CNF
[req]
distinguished_name=dn
prompt=no
[dn]
CN=$first
[ext]
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid
subjectAltName=$san
CNF
openssl ecparam -name prime256v1 -genkey -noout -out "$DIR/.new.key"
openssl req -new -key "$DIR/.new.key" -config "$DIR/.leaf.cnf" -out "$DIR/.csr"
openssl x509 -req -in "$DIR/.csr" -CA "$CA_DIR/ca.crt" -CAkey "$CA_DIR/ca.key" -set_serial "0x$(openssl rand -hex 8)" \
  -days 825 -sha256 -extfile "$DIR/.leaf.cnf" -extensions ext -out "$DIR/.new.crt" >/dev/null 2>&1
openssl verify -CAfile "$CA_DIR/ca.crt" "$DIR/.new.crt" >/dev/null
mv "$DIR/.new.key" "$DIR/server.key"; mv "$DIR/.new.crt" "$DIR/server.crt"
chmod 640 "$DIR/server.key"; chmod 644 "$DIR/server.crt"
cp "$WANT.s" "$DIR/names.txt"; chmod 644 "$DIR/names.txt"
echo changed
