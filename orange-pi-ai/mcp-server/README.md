# op-ai MCP-Server

Gibt Claude Code Werkzeuge, um Aufgaben an den lokalen Orange-Pi-KI-Knoten zu delegieren.

## Installation (auf dem Mac)

```bash
cd orange-pi-ai/mcp-server
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## Konfiguration

| Variable | Bedeutung |
|---|---|
| `OP_GATEWAY_URL` | z.B. `https://192.168.40.10` (LAN) oder die WireGuard-Adresse des Pi |
| `OP_API_KEY` | der für `mac-mcp` vergebene Key aus `API_KEYS` |
| `OP_CA_BUNDLE` | (optional) Pfad zur Caddy-Root-CA für saubere TLS-Verifikation |

## In Claude Code registrieren

Siehe `../claude-code/mcp-config.example.json`. Danach kann Claude diese Tools nutzen:

| Tool | Zweck |
|---|---|
| `op_health` | Erreichbarkeit/Status prüfen |
| `op_list_models` | verfügbare Modelle |
| `op_analyze_logs` | Logs auswerten (synchron) |
| `op_analyze_image` | Bild bewerten (lokaler Pfad → base64) |
| `op_summarize` | großen Text zusammenfassen (Token-Ersparnis) |
| `op_submit_job` | langen Hintergrund-Job einreichen → `job_id` |
| `op_get_job` | Ergebnis abholen (optional pollen) |

## Beispiel-Delegation

> „Claude, lass den Orange Pi diese Logdatei analysieren und gib mir nur die Befunde."

Claude ruft `op_analyze_logs` auf → der Pi rechnet → Claude bekommt nur das Ergebnis,
nicht die 10.000 Logzeilen im eigenen Kontext. Das spart Tokens.
