# Orange Pi 5 — Lokale KI für Hintergrundaufgaben

Ein vollständig reproduzierbares Deployment-Kit, um einen **Orange Pi 5 (16 GB RAM, RK3588S)**
als **lokalen, offline arbeitenden KI-Knoten** im Heimnetz aufzusetzen. Schwerpunkt:
**tiefe Hintergrund-Analysen** (Bildbewertung, Log-Auswertung, Zusammenfassungen) —
Geschwindigkeit ist zweitrangig, Datenschutz und Nachvollziehbarkeit stehen im Vordergrund.

Das Ganze ist so gebaut, dass **Claude (Claude Code auf dem Mac)** Aufgaben über einen
**MCP-Server** an den Pi delegieren kann, um Tokens/Kosten zu sparen.

> **Wo läuft was?**
> Dieses Repo wird **von deinem Mac aus** ausgeführt (Ansible, Discovery-Skripte, MCP-Server).
> Der Mac ist der Steuer-/Orchestrierungsknoten, der Orange Pi der Ausführungsknoten.
> Es wird nichts in der Cloud betrieben — die KI-Inferenz passiert vollständig lokal.

## Komponenten-Überblick

| Schicht | Technologie | Zweck |
|---|---|---|
| Betriebssystem | Ubuntu 24.04 (Rockchip, Joshua Riek) oder Armbian | Stabile arm64-Basis mit RK3588-Support |
| Inferenz | **Ollama** | Modell-Server (OpenAI-kompatibel), Text + Vision |
| Modelle | Qwen2.5 7B (Logs/Text), Qwen2.5-VL / LLaVA / moondream (Bilder) | Analyse, Bewertung, Zusammenfassung |
| Gateway | **FastAPI Task-Broker** | Auth, Job-Queue (asynchron, „tief statt schnell"), Audit-Log |
| Reverse Proxy | **Caddy** | TLS im LAN, ein einziger abgesicherter Eingang |
| Orchestrierung | **MCP-Server** (auf dem Mac) | Claude delegiert Aufgaben → Token-Ersparnis |
| Bereitstellung | **Ansible** (vom Mac) | Fernkonfiguration, Härtung, Updates, Modell-Pflege |
| Netzwerk | Host-`nftables`-Egress-Sperre (Pflicht); UniFi-VLAN + WireGuard (optional) | Datenabfluss verhindern; optionale Isolation/Fernwartung |

## Schnellstart (vom Mac aus)

```bash
# 0. Voraussetzungen auf dem Mac
brew install ansible nmap   # ssh ist vorinstalliert

# 1. Orange Pi im Netz finden
./scripts/discover-orangepi.sh

# 2. SSH-Key einrichten (einmalig)
./scripts/bootstrap-ssh.sh orangepi@192.168.x.y

# 3. Inventar + Variablen anlegen
cp ansible/inventory.example.ini ansible/inventory.ini
cp ansible/group_vars/all.example.yml ansible/group_vars/all.yml
$EDITOR ansible/inventory.ini ansible/group_vars/all.yml   # IP, VLAN-CIDR, API-Key ...

# 4. Komplette Bereitstellung (Härtung + Docker + KI-Stack + Monitoring)
make deploy

# 5. Modelle ziehen (im Wartungsfenster mit geöffnetem Egress)
make pull-models

# 6. MCP-Server für Claude Code registrieren
cat claude-code/mcp-config.example.json   # ins ~/.claude einbinden
```

## Sicherheits-Kurzfassung (Details in `docs/security.md`)

1. **Egress default-deny** — der Pi darf von sich aus *nicht* ins Internet. Erlaubt sind nur
   LAN + lokaler DNS + VPN. Modell-/Paket-Downloads laufen nur in einem bewussten
   **Wartungsfenster** (`make maintenance-open` / `make maintenance-lock`).
2. **Host-Firewall (`nftables`)** ist der eigentliche Schutz. Ein UniFi-VLAN ist *optionale*
   Defense-in-Depth, kein Muss.
3. **Administration lokal per SSH** vom Mac. WireGuard nur *optional*, falls du den Pi von
   außerhalb des Hauses verwalten willst (kein Dritt-Cloud-Coordinator).
4. **Audit-Log** im Gateway: jede an die KI gesendete Anfrage ist nachvollziehbar.
5. **Inferenz ist offline** — sind die Modelle einmal lokal, fließen Inhalte nie nach außen.

## Verzeichnisstruktur

```
orange-pi-ai/
├── docs/                      Architektur, Sicherheit, UniFi-Anleitung
├── scripts/                   Discovery + SSH-Bootstrap (auf dem Mac)
├── ansible/                   Fernkonfiguration, Härtung, Updates
│   ├── site.yml               Hauptplaybook
│   ├── maintenance.yml        Egress öffnen/schließen, OS- & Modell-Updates
│   └── roles/                 base · docker · ai_stack · monitoring
├── stack/                     Docker-Compose-Stack (läuft auf dem Pi)
│   ├── docker-compose.yml
│   ├── Caddyfile
│   └── gateway/               FastAPI Task-Broker (Job-Queue + Audit)
├── mcp-server/                MCP-Server für Claude Code (auf dem Mac)
├── claude-code/               Beispiel-MCP-Registrierung
└── Makefile
```

Siehe `docs/architecture.md` für das große Bild und `docs/security.md` für das Bedrohungsmodell.
