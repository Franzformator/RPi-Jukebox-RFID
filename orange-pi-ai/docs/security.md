# Sicherheits- & Datenschutzkonzept

Leitziel: **Personenbezogene Daten dürfen das LAN nicht verlassen** — bei gleichzeitig
guter Nutzbarkeit und Performance der lokalen KI.

## Bedrohungsmodell (kurz)

| # | Bedrohung | Gegenmaßnahme |
|---|---|---|
| T1 | Pi sendet Inhalte/Telemetrie ins Internet | **Egress default-deny** (Host + UniFi), Inferenz offline |
| T2 | Kompromittierter Dienst exfiltriert Daten | Egress-Allowlist, kein Outbound außer Wartung, Audit-Log |
| T3 | Unbefugter Zugriff aus dem LAN | API-Key-Auth, TLS, Dienste nur an LAN/VLAN gebunden |
| T4 | Fernzugriff von außen | Kein Port-Forwarding; nur **WireGuard**-VPN |
| T5 | Veraltete, verwundbare Software | `unattended-upgrades`, kontrollierte Ansible-Updates |
| T6 | Brute-Force/SSH-Angriffe | Key-only SSH, `fail2ban`, kein Root-Login |
| T7 | Datenleck über die Websites | Server-seitige Aufrufe, PII-Minimierung vor der Anfrage |

## Was ist Pflicht, was Kür?

| Kontrolle | Status | Zweck |
|---|---|---|
| **nftables Egress-default-deny (Host)** | **Pflicht** | verhindert, dass der Pi nach außen funkt – der eigentliche Schutz gegen Datenabfluss |
| API-Key-Auth + TLS (Caddy) | **Pflicht** | nur autorisierte Clients, keine Klartext-Keys |
| SSH-Härtung + fail2ban | **Pflicht** | Zugriffsschutz |
| **Eigenes VLAN** | optional | Blast-Radius eingrenzen, falls ein Container kompromittiert wird |
| **WireGuard** | optional | nur für Administration von **außerhalb** des Hauses |

> Kurz: Der **Egress-Block** trägt den Datenschutz. VLAN und WireGuard sind Defense-in-Depth-Kür.

## Kernkontrolle: Egress default-deny (Anti-Exfiltration)

Das ist der wichtigste Baustein. Der Pi ist standardmäßig **stumm nach außen**.

**Ebene 1 – Host-Firewall (`nftables`)** (Rolle `base`):
- `output`-Policy = **drop**.
- Erlaubt: Loopback, etablierte/zugehörige Verbindungen, DNS **nur** zum lokalen Resolver,
  Verkehr ins LAN/VLAN-CIDR und ins WireGuard-Subnetz.
- **Verboten**: jeglicher direkter Internet-Egress.
- Verworfene Egress-Pakete werden **geloggt** → auffälliges Verhalten wird sichtbar.

**Ebene 2 – UniFi-VLAN-Firewall** (siehe `unifi-network-setup.md`):
- Eigenes VLAN `ai`. Firewall-Regel: VLAN `ai` → WAN = **drop** (mit Logging).
- VLAN `ai` → andere VLANs nur gezielt erlauben (z.B. Website-Backends).
- Spiegelt die Host-Regeln (Defense in Depth: selbst wenn die Host-FW fällt, hält das Netz).

### Wartungsfenster (kontrollierter Egress)
Modell- und Paket-Downloads brauchen kurzzeitig Internet. Ablauf:

```bash
make maintenance-open    # öffnet Egress (Host) + Hinweis: UniFi-Regel temporär deaktivieren
make update              # apt-Upgrades
make pull-models         # ollama pull ...
make maintenance-lock    # schließt Egress wieder → Normalzustand
```

`maintenance-open` ist bewusst **manuell und protokolliert**. Kein Automatismus, der
unbemerkt Internet öffnet. Optionaler Endausbau: lokaler Paket-/Modell-Spiegel, dann ist
selbst das Wartungsfenster ohne echtes Internet möglich.

## Zugriffssicherheit

- **TLS im LAN** über Caddy; API-Keys gehen nie im Klartext über das Netz.
- **API-Key-Auth** am Gateway (Bearer). Pro Client ein eigener Key (MCP, Website-1, Website-2)
  → granulares Sperren/Rotieren, und im Audit-Log unterscheidbar.
- Ollama und Monitoring sind **nicht** öffentlich exponiert (nur intern hinter Caddy bzw.
  an `127.0.0.1`/VLAN gebunden).

## Administration

**Standard (rein lokal):** Verwaltung vom Mac per **SSH über das LAN**. Kein VPN nötig,
solange du im selben Netz bist. Das ist der empfohlene, schlanke Default.

**Optional – Zugriff von außerhalb des Hauses:** Erst dann ist ein VPN sinnvoll. Dann
**WireGuard** (im UniFi-Gateway integriert), **kein** Port-Forwarding auf den Pi, **kein**
Drittanbieter-Coordinator. Tailscale ist bequemer, sein Koordinationsserver liegt aber in der
Cloud; für strikte „nichts verlässt das Haus"-Politik ist plain WireGuard/UniFi-VPN sauberer.
Aktivierung: `wireguard_cidr` in `all.yml` setzen.

## Host-Härtung (Rolle `base`)

- SSH: nur Key-Auth, `PermitRootLogin no`, `PasswordAuthentication no`.
- `fail2ban` gegen SSH-Brute-Force.
- `unattended-upgrades` für Sicherheitspatches (zieht nur im offenen Wartungsfenster,
  ansonsten gepuffert / via Ansible angestoßen).
- Minimaler Dienst-Footprint; Container laufen unprivilegiert, `no-new-privileges`.
- Zeitliche Synchronisation über lokalen NTP, falls vorhanden.

## Datenschutz-Transparenz (Audit)

Das Gateway schreibt für jeden Job einen Audit-Eintrag (Zeit, Client, Typ, Modell,
Eingabe-Hash/-Größe, Status). So lässt sich belegen, **was** die KI verarbeitet hat — und
dass nichts nach außen ging. Eingaben können optional gehasht statt im Klartext gespeichert
werden (`AUDIT_STORE_INPUT=false`).

## Richtlinien für die Website-Anbindung

1. KI-Aufrufe **immer server-seitig**, nie aus dem Browser (API-Key bleibt geheim).
2. **PII-Minimierung vor dem Aufruf**: Namen/IDs/Standorte entfernen oder pseudonymisieren,
   nur das Nötige senden.
3. Website-Backends erreichen den Pi nur über das VLAN + API-Key, getrennt pro Site.
4. Ergebnisse werden mit `job_id` referenziert → nachvollziehbar, löschbar.

## Checkliste vor Produktivbetrieb

- [ ] `nftables`-Egress aktiv, Drop-Logging sichtbar (`journalctl -k | grep EGRESS-DROP`)
- [ ] UniFi: VLAN `ai` → WAN blockiert
- [ ] SSH key-only, `fail2ban` aktiv
- [ ] API-Keys gesetzt & rotiert, getrennt pro Client
- [ ] WireGuard funktioniert, kein Port-Forward auf den Pi
- [ ] Audit-Log wird geschrieben
- [ ] Wartungsfenster getestet (open → update → lock)
