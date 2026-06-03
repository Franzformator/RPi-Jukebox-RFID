"""
op-ai — MCP-Server für Claude Code.

Läuft auf dem Mac und gibt Claude Werkzeuge an die Hand, um Aufgaben an den lokalen
Orange-Pi-KI-Knoten zu delegieren. So macht der Pi die rechenintensive Arbeit
(Bildbewertung, Log-Analyse, Zusammenfassungen) und Claude spart Tokens.

Konfiguration über Umgebungsvariablen:
  OP_GATEWAY_URL   z.B. https://192.168.40.10   (oder über WireGuard erreichbare Adresse)
  OP_API_KEY       der für 'mac-mcp' vergebene Key
  OP_CA_BUNDLE     (optional) Pfad zur Caddy-Root-CA; sonst TLS-Verify aus (nur LAN!)

Start (für Claude Code, siehe claude-code/mcp-config.example.json):
  uv run server.py    bzw.   python server.py
"""
from __future__ import annotations

import base64
import os
import time
from pathlib import Path
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

GATEWAY = os.environ.get("OP_GATEWAY_URL", "https://orangepi.local").rstrip("/")
API_KEY = os.environ.get("OP_API_KEY", "")
CA_BUNDLE = os.environ.get("OP_CA_BUNDLE")  # Pfad zur Root-CA
# Im reinen LAN/VPN mit interner Caddy-CA ist verify=CA_BUNDLE sauber;
# ohne Bundle wird verify deaktiviert (Daten bleiben im LAN, kein MITM-Risiko nach außen).
_VERIFY: Any = CA_BUNDLE if CA_BUNDLE else False

mcp = FastMCP("op-ai")


def _client() -> httpx.Client:
    return httpx.Client(
        base_url=GATEWAY,
        headers={"Authorization": f"Bearer {API_KEY}"},
        verify=_VERIFY,
        timeout=120,
    )


@mcp.tool()
def op_health() -> dict:
    """Prüft, ob der Orange-Pi-KI-Knoten und Ollama erreichbar sind."""
    with httpx.Client(base_url=GATEWAY, verify=_VERIFY, timeout=10) as c:
        return c.get("/healthz").json()


@mcp.tool()
def op_list_models() -> dict:
    """Listet die auf dem Orange Pi verfügbaren Modelle."""
    with _client() as c:
        return c.get("/v1/models").json()


@mcp.tool()
def op_analyze_logs(logs: str, question: str = "") -> dict:
    """Wertet Logdaten auf dem Orange Pi aus (Fehler, Anomalien, Ursachen, Empfehlungen).

    logs: der Log-Text. question: optionale Fokus-Frage. Läuft synchron (kurze Eingaben).
    Für sehr große/lange Analysen op_submit_job(type='logs', ...) nutzen.
    """
    prompt = (question + "\n\n" if question else "") + logs
    with _client() as c:
        return c.post("/v1/analyze/logs", json={"type": "logs", "input": prompt}).json()


@mcp.tool()
def op_analyze_image(image_path: str, question: str = "Beschreibe und bewerte das Bild.") -> dict:
    """Bewertet ein Bild auf dem Orange Pi (lokales Vision-Modell).

    image_path: lokaler Pfad auf dem Mac. Das Bild wird base64-kodiert an den Pi gesendet.
    question: was über das Bild beantwortet werden soll.
    """
    data = Path(image_path).expanduser().read_bytes()
    b64 = base64.b64encode(data).decode()
    with _client() as c:
        return c.post("/v1/analyze/image",
                      json={"type": "image", "input": question, "image_b64": b64}).json()


@mcp.tool()
def op_summarize(text: str) -> dict:
    """Fasst einen (großen) Text auf dem Orange Pi zusammen — spart Claude-Tokens."""
    with _client() as c:
        return c.post("/v1/analyze/logs",  # nutzt synchronen Pfad
                      json={"type": "summarize", "input": text}).json()


@mcp.tool()
def op_submit_job(type: str, input: str, image_b64: str = "", model: str = "") -> dict:
    """Reiht einen asynchronen Hintergrund-Job ein ('tief statt schnell').

    type: 'logs' | 'summarize' | 'image' | 'chat'. Gibt eine job_id zurück;
    Ergebnis später mit op_get_job(job_id) abholen. Ideal für lange Analysen.
    """
    payload: dict[str, Any] = {"type": type, "input": input}
    if image_b64:
        payload["image_b64"] = image_b64
    if model:
        payload["model"] = model
    with _client() as c:
        return c.post("/v1/jobs", json=payload).json()


@mcp.tool()
def op_get_job(job_id: str, wait_s: int = 0) -> dict:
    """Holt den Status/das Ergebnis eines Jobs. wait_s>0 pollt bis fertig (max. wait_s Sek.)."""
    deadline = time.time() + wait_s
    with _client() as c:
        while True:
            res = c.get(f"/v1/jobs/{job_id}").json()
            if res.get("status") in ("done", "error") or time.time() >= deadline:
                return res
            time.sleep(3)


if __name__ == "__main__":
    mcp.run()
