#!/usr/bin/env bash
# Firewall de salida del devcontainer: política DROP y una allowlist de hosts (allowlist.txt).
# Corre como root en postStartCommand. Orden: PRIMERO se resuelven los hosts (todavía hay
# red), DESPUÉS se cierra. Si algo falla, `set -e` corta y la verificación final aborta si la
# caja sale a un host que no está en la lista.
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
LISTA="$DIR/allowlist.txt"

# 1. Resolver la allowlist a IPs, con la red todavía abierta.
ipset create permitidos hash:net -exist
ipset flush permitidos

# Rangos publicados de GitHub (sus IPs rotan; resolver por DNS no alcanza).
curl -fsS https://api.github.com/meta \
  | jq -r '(.web + .api + .git)[]' | grep -v ':' \
  | while read -r cidr; do ipset add permitidos "$cidr" -exist; done

grep -vE '^\s*(#|$)' "$LISTA" | while read -r host; do
  for ip in $(dig +short A "$host" | grep -E '^[0-9.]+$'); do
    ipset add permitidos "$ip" -exist
  done
done

# 2. Cerrar: lo mínimo para funcionar + la allowlist; el resto se rechaza.
iptables -F OUTPUT
iptables -A OUTPUT -o lo -j ACCEPT
iptables -A OUTPUT -p udp --dport 53 -j ACCEPT
iptables -A OUTPUT -p tcp --dport 53 -j ACCEPT
iptables -A OUTPUT -m state --state ESTABLISHED,RELATED -j ACCEPT
iptables -A OUTPUT -m set --match-set permitidos dst -p tcp --dport 443 -j ACCEPT
iptables -A OUTPUT -j REJECT --reject-with icmp-admin-prohibited
iptables -P OUTPUT DROP

# 3. Verificar: lo permitido responde y lo no declarado NO.
curl -fsS --max-time 5 https://api.github.com/zen >/dev/null \
  || { echo "firewall: github.com debería responder"; exit 1; }
if curl -fsS --max-time 5 https://sts.amazonaws.com >/dev/null 2>&1; then
  echo "firewall: AWS respondió y no está en la allowlist — la caja está abierta"; exit 1
fi
echo "firewall: salida limitada a $(grep -cvE '^\s*(#|$)' "$LISTA") hosts declarados + rangos de GitHub."
