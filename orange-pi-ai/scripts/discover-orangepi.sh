#!/usr/bin/env bash
# Findet einen Orange Pi (oder ähnliche RK3588/SBC) im lokalen Netz.
# Auf dem MAC ausführen. Benötigt: nmap (brew install nmap). arp ist vorinstalliert.
set -euo pipefail

# OUIs/Hersteller, die typisch für Orange Pi / Rockchip-Boards sind.
PATTERNS='orangepi|xunlong|rockchip|radxa|shenzhen'

# Subnetz automatisch bestimmen (oder als Argument: ./discover-orangepi.sh 192.168.40.0/24)
detect_cidr() {
  local ip mask
  ip=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)
  [ -z "$ip" ] && { echo "Konnte lokale IP nicht ermitteln – CIDR als Argument angeben." >&2; exit 1; }
  echo "${ip%.*}.0/24"
}

CIDR="${1:-$(detect_cidr)}"
echo "==> Scanne $CIDR nach SBC-typischen Geräten ..."

if command -v nmap >/dev/null 2>&1; then
  # Ping-Sweep, füllt zugleich die ARP-Tabelle.
  sudo nmap -sn "$CIDR" >/dev/null 2>&1 || true
fi

echo "==> ARP-Tabelle (verdächtige Geräte hervorgehoben):"
arp -a | while read -r line; do
  if echo "$line" | grep -Eiq "$PATTERNS"; then
    printf '  \033[1;32m%s  <== Kandidat\033[0m\n' "$line"
  else
    echo "  $line"
  fi
done

cat <<'EOF'

Hinweise:
- Findet das Skript nichts Markiertes, im UniFi-Controller unter "Client Devices"
  nach Hostname/Hersteller (orangepi / Xunlong / Rockchip) suchen.
- Gefundene IP anschließend im UniFi als feste IP reservieren.
- Danach: ./scripts/bootstrap-ssh.sh <user>@<ip>
EOF
