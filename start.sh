#!/bin/sh
# Start CounterBalance with HTTPS (Mac or Linux). It finds this computer's name and address, writes them to .env, makes the
# certificate for them, and starts the containers. Run it again whenever the computer's address changes.
#   usage: ./start.sh            (Windows: put CB_HOSTS=yourname.local,192.168.1.20 in .env, then run
#                                 docker compose --profile https up -d --build)
# Extra names or addresses you want covered: add  CB_HOSTS_EXTRA=name.local,192.168.1.30  to .env.
set -eu
cd "$(dirname "$0")"
touch .env
name=""; ips=""
case "$(uname -s)" in
  Darwin) name=$(scutil --get LocalHostName 2>/dev/null || hostname -s); ips="$(ipconfig getifaddr en0 2>/dev/null || true) $(ipconfig getifaddr en1 2>/dev/null || true)" ;;
  *)      name=$(hostname -s 2>/dev/null || hostname)
          # real network addresses only: skip Docker's own bridge networks
          ips=$(ip -4 -o addr show scope global 2>/dev/null | awk '$2 !~ /^(docker|br-|veth|virbr|lo)/ {print $4}' | cut -d/ -f1)
          [ -n "$ips" ] || ips=$(hostname -I 2>/dev/null || true) ;;
esac
extra=$(grep '^CB_HOSTS_EXTRA=' .env | tail -1 | cut -d= -f2- || true)
hosts="$name.local"
for ip in $ips; do hosts="$hosts,$ip"; done
[ -z "$extra" ] || hosts="$hosts,$extra"
grep -v '^CB_HOSTS=' .env > .env.new || true
echo "CB_HOSTS=$hosts" >> .env.new && mv .env.new .env
echo "Covering: $hosts"
docker compose --profile https up -d --build
port=$(grep '^CB_PORT=' .env | cut -d= -f2- || true); port=${port:-8080}
echo
echo "Done. On each phone, tablet and computer, open  http://$name.local:$port/trust  once and follow the steps."
echo "After that, use  https://$name.local:8443"
