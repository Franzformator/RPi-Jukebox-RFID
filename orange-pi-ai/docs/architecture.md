# Architektur-Vorschlag

## Ziel

Ein **lokaler KI-Knoten** auf dem Orange Pi 5 (16 GB, RK3588S), der von Claude als
**Delegations-Backend** für Hintergrundaufgaben genutzt wird:

- **Bildbewertung** (Beschreiben, Klassifizieren, Qualitäts-/Inhalts-Check)
- **Log-Auswertung** (Anomalien, Zusammenfassungen, Mustererkennung)
- **Text-Zusammenfassung / Vorverarbeitung** großer Inhalte, bevor sie ggf. zu Claude gehen

Designprinzip: **Tiefe vor Geschwindigkeit.** Aufgaben laufen asynchron als Jobs; lange
Laufzeiten (größere Modelle, mehr Kontext) sind ausdrücklich in Ordnung.

## Big Picture

```mermaid
flowchart LR
    subgraph Mac["🖥️  Mac (Orchestrierung)"]
        CC[Claude Code]
        MCP[MCP-Server\nop-ai]
        AN[Ansible / Make]
        CC -- delegiert Tasks --> MCP
    end

    subgraph LAN["🏠  Heimnetz"]
        subgraph VLAN["VLAN 'ai' (isoliert, Egress default-deny)"]
            subgraph OPi["🟧 Orange Pi 5 (16 GB)"]
                CAD[Caddy\nTLS Reverse Proxy]
                GW[FastAPI Gateway\nJob-Queue + Audit]
                OLL[Ollama\nText + Vision]
                MON[Monitoring\nGlances/Uptime-Kuma]
                CAD --> GW --> OLL
            end
        end
        WEB1[Ernährungs-Website]
        WEB2[IT-Homelab-Website]
    end

    MCP -- HTTPS + API-Key --> CAD
    AN -- SSH (über WireGuard) --> OPi
    WEB1 -- HTTPS server-seitig --> CAD
    WEB2 -- HTTPS server-seitig --> CAD

    Internet((🌐 Internet))
    OPi -. "nur im Wartungsfenster\n(Modelle/Updates)" .-> Internet
```

## Komponentenwahl & Begründung

### Betriebssystem
- **Empfehlung:** Ubuntu 24.04 arm64 von *Joshua Riek* (`ubuntu-rockchip`) — bester RK3588(S)-
  Support (Kernel, NPU-Treiber, Mali). Alternative: Armbian (Bookworm/Noble).
- 16 GB RAM erlauben komfortabel **7B–14B-Modelle in Q4-Quantisierung** parallel zu einem
  kleinen Vision-Modell.

### Inferenz: Ollama
- Liefert eine **OpenAI-kompatible API** (`/api/chat`, `/v1/chat/completions`), einfaches
  Modell-Management (`ollama pull`), gut für Text **und** Vision.
- Läuft auf dem RK3588 zuverlässig **CPU-basiert**. Erwartung (Q4, 8-Kern A76/A55):
  - Text 7B/8B: ~4–8 Tokens/s
  - Vision 7B (ein Bild): einige Sekunden bis ~1 Minute je nach Auflösung
  - Das ist für Hintergrundjobs völlig ausreichend.
- **Optionaler Beschleunigungspfad (fortgeschritten):** Rockchips **RKLLM/RKNN-Toolkit** nutzt
  die 6-TOPS-NPU. Höhere Tokenrate bei einigen Modellen, aber mehr Setup-Aufwand und
  Modell-Konvertierung. Standardmäßig **nicht** aktiviert; als Tuning-Option dokumentiert.

### Empfohlene Modelle
| Aufgabe | Modell | Anmerkung |
|---|---|---|
| Logs / Text-Analyse | `qwen2.5:7b` (oder `llama3.1:8b`) | starke Reasoning-Qualität, gut quantisierbar |
| Bildbewertung (Standard) | `qwen2.5vl:7b` oder `llava:7b` | solide Bildbeschreibung/Bewertung |
| Bildbewertung (leicht/schnell) | `moondream` | sehr ressourcenschonend |
| Embeddings (optional, RAG) | `nomic-embed-text` | für spätere Wissens-Indizes der Websites |

### Gateway (FastAPI Task-Broker) — Herzstück der Orchestrierung
Warum nicht direkt Ollama exponieren? Weil wir **Kontrolle** brauchen:
- **Auth** (Bearer-API-Key) — nur autorisierte Clients (MCP, Websites).
- **Asynchrone Job-Queue** — „tief statt schnell": Task einreichen → Job-ID → Ergebnis abholen.
  Lange Laufzeiten blockieren niemanden; Claude pollt nur.
- **Audit-Log** (SQLite) — jede Anfrage/Antwort nachvollziehbar (Datenschutz-Transparenz).
- **Task-Profile** — vordefinierte Prompts/Parameter pro Aufgabentyp (`image`, `logs`, `summarize`),
  damit Aufrufer minimalen Kontext schicken müssen → spart Tokens auf der Claude-Seite.
- **Egress-frei** — das Gateway redet nur mit `localhost:11434` (Ollama).

API (Details siehe `stack/gateway/app.py`):
```
POST /v1/jobs              {type, input, options}      → {job_id}
GET  /v1/jobs/{id}                                     → {status, result}
POST /v1/analyze/image     {image_b64|url, question}   → synchron (kurze Bilder)
POST /v1/analyze/logs      {text, question}            → synchron/async
GET  /v1/models            Liste verfügbarer Modelle
GET  /healthz
```

### MCP-Server (auf dem Mac)
Ein schlanker stdio-MCP-Server, den Claude Code als Werkzeug nutzt. Er übersetzt
Claude-Tool-Aufrufe in Gateway-HTTP-Calls. Tools:
`op_health`, `op_list_models`, `op_analyze_image`, `op_analyze_logs`, `op_summarize`,
`op_submit_job`, `op_get_job`.

So kann Claude sagen: *„Werte diese 500-Zeilen-Logdatei auf dem Pi aus"* — der Pi macht die
Schwerstarbeit, Claude bekommt nur das Ergebnis zurück → **deutliche Token-Ersparnis**.

### Reverse Proxy (Caddy)
- Terminiert **TLS im LAN** (interne CA oder selbstsigniert + im Mac-Trust-Store), damit
  API-Keys nie im Klartext über das Netz gehen.
- Einziger Eintrittspunkt; bindet Ollama/Monitoring **nicht** nach außen.

### Bereitstellung & Updates: Ansible
- Idempotente Rollen: `base` (Härtung + Firewall), `docker`, `ai_stack`, `monitoring`.
- **Fernwartung & Aktuell-Halten** komplett vom Mac: `make deploy`, `make update`,
  `make pull-models`, `make maintenance-open|lock`.
- Updates laufen kontrolliert im **Wartungsfenster** (Egress kurz auf, danach wieder zu).

## Datenfluss für die zwei Websites

Beide Websites (Ernährung, IT-Homelab) rufen die KI **server-seitig** über das Gateway auf —
**niemals aus dem Browser** und **niemals mit Roh-Personendaten**:

```mermaid
sequenceDiagram
    participant U as Nutzer (Browser)
    participant W as Website-Backend (LAN)
    participant G as Pi-Gateway
    participant O as Ollama (lokal)
    U->>W: Eingabe (z.B. Mahlzeitenfoto)
    W->>W: PII minimieren / anonymisieren
    W->>G: POST /v1/jobs (API-Key)
    G->>O: Inferenz (offline)
    O-->>G: Ergebnis
    G-->>W: Ergebnis + job_id (auditierbar)
    W-->>U: aufbereitetes Resultat
```

Vorteil: Personenbezogene Inhalte verlassen das LAN nicht; die Website hält nur einen
API-Key und kommuniziert über das isolierte VLAN mit dem Pi.

## Skalierungs- / Ausbaupfade
- **RAG/Wissensindex** je Website (Embeddings + lokale Vektor-DB wie `qdrant` oder `sqlite-vec`).
- **NPU-Beschleunigung** via RKLLM, wenn Durchsatz wichtiger wird.
- **Mehrere Worker** im Gateway, falls Jobaufkommen steigt.
- **Modell-Spiegel** im LAN (eigene Registry), um Wartungsfenster ganz ohne Internet zu fahren.
