# UniFi: Netzwerk-Setup, Pi finden & Absichern

> Hinweis: In dieser Session ist **kein UniFi-MCP** verbunden, daher kann ich die UniFi-Konfiguration
> nicht direkt für dich vornehmen. Diese Anleitung führt durch die manuellen Schritte im
> UniFi-Network-Controller. Falls du später einen UniFi-MCP einbindest, lassen sich die meisten
> Schritte automatisieren.

## 1. Orange Pi im Netz finden

### Variante A – UniFi-Controller (empfohlen)
1. UniFi Network → **Client Devices**.
2. Nach Hersteller/Hostname filtern: `orangepi`, `Xunlong`, `Rockchip` oder die MAC-OUI des Boards.
3. IP/MAC notieren. Direkt eine **feste IP** vergeben:
   Client → *Settings* → **Fixed IP Address** (DHCP-Reservierung).

### Variante B – vom Mac (Skript)
```bash
./scripts/discover-orangepi.sh           # arp + nmap-Sweep, hebt verdächtige Geräte hervor
```

> **VLAN und WireGuard sind optional.** Für ein flaches Heimnetz mit Administration vom Mac
> im selben LAN brauchst du **weder** ein VLAN **noch** WireGuard. Der wesentliche Schutz
> (Host-`nftables`-Egress-Sperre) wirkt auch ohne. Die folgenden Abschnitte 2 und 4 sind
> Defense-in-Depth-Kür – Abschnitt 3 (Egress) kann auch als reine Pro-Gerät-Firewallregel
> auf die Pi-IP umgesetzt werden.

## 2. (Optional) Eigenes VLAN „ai" anlegen (Isolation)

UniFi Network → **Settings → Networks → Create New**:
- Name: `ai`
- VLAN ID: z.B. `40`
- Gateway/Subnet: z.B. `192.168.40.1/24`
- DHCP: an (oder feste IP für den Pi)

Pi-Switch-Port bzw. WLAN-SSID diesem VLAN zuordnen. Trage das gewählte CIDR später in
`ansible/group_vars/all.yml` als `lan_cidr` ein.

## 3. Egress-Sperre (Kernschutz gegen Datenabfluss)

UniFi Network → **Settings → Firewall & Security → Create Rule** (bzw. *Firewall Rules*):

**Regel 1 – Internet blockieren:**
- Type: `Internet Out` (bzw. `LAN Out` Richtung WAN)
- Source: Network `ai`
- Destination: any (WAN)
- Action: **Drop**
- Logging: **aktiv**

**Regel 2 – Inter-VLAN gezielt erlauben (nur was nötig ist):**
- Erlaube `ai` ↔ Website-Backend-Hosts auf den benötigten Ports (z.B. 443 zum Gateway).
- Alles andere zwischen VLANs: blockieren.

**Regel 3 – Management erlauben:**
- Mac (bzw. Management-VLAN / WireGuard-Subnetz) → `ai` auf SSH (22) und 443.

> Ergebnis: Der Pi kann **nicht** ins Internet, ist aber aus dem Management-Netz und für die
> Website-Backends erreichbar.

## 4. (Optional) WireGuard – nur für Zugriff von außerhalb des Hauses

UniFi Network → **Settings → VPN → VPN Server → WireGuard**:
1. WireGuard-Server aktivieren, Subnetz z.B. `10.6.0.0/24`.
2. Client „mac" anlegen, Konfiguration/QR exportieren, auf dem Mac importieren
   (WireGuard.app oder `wg-quick`).
3. Sicherstellen, dass das WireGuard-Subnetz **nach VLAN `ai`** darf (Regel 3 oben).
4. Trage `10.6.0.0/24` in `all.yml` als `wireguard_cidr` ein, damit die Host-Firewall es zulässt.

Damit administrierst du den Pi von unterwegs, **ohne** Port-Forwarding und **ohne** Dritt-Cloud.

## 5. DNS

- Stelle für VLAN `ai` den **lokalen Resolver** (UniFi-Gateway) als DNS ein.
- Optional: externe DNS (8.8.8.8 etc.) für das VLAN blockieren, damit kein DNS-Tunneling möglich ist.
- Der lokale Resolver wird in der Host-Firewall als einziges erlaubtes DNS-Ziel hinterlegt
  (`dns_server` in `all.yml`).

## 6. Verifikation

Nach dem Ansible-Deploy auf dem Pi:
```bash
# Egress muss scheitern:
curl -m 5 https://github.com            # → timeout/Fehler = korrekt
# LAN/Gateway muss klappen:
curl -k https://localhost/healthz       # → ok
# Drop-Logs sichtbar:
journalctl -k | grep EGRESS-DROP
```
