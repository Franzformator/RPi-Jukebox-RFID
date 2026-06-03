#!/usr/bin/env bash
# Einmalige SSH-Key-Einrichtung für den Orange Pi. Auf dem MAC ausführen.
# Aufruf: ./scripts/bootstrap-ssh.sh orangepi@192.168.40.10
set -euo pipefail

TARGET="${1:?Aufruf: $0 <user>@<ip>}"
KEY="${HOME}/.ssh/orangepi_ed25519"

if [ ! -f "$KEY" ]; then
  echo "==> Erzeuge SSH-Key $KEY"
  ssh-keygen -t ed25519 -f "$KEY" -N "" -C "orangepi-ai-admin"
fi

echo "==> Kopiere Public-Key auf $TARGET (Passwort des Pi nötig)"
ssh-copy-id -i "${KEY}.pub" "$TARGET"

echo "==> Teste Key-basierten Login"
ssh -i "$KEY" -o BatchMode=yes "$TARGET" 'echo OK: $(hostname) – $(uname -m)'

cat <<EOF

Fertig. Trage in ansible/inventory.ini ein:
  ansible_host=<ip>
  ansible_user=${TARGET%@*}
  ansible_ssh_private_key_file=${KEY}

Danach:  make deploy
EOF
