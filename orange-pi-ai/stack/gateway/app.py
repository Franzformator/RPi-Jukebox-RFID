"""
Orange Pi AI Gateway — Task-Broker vor Ollama.

Zweck:
  - Auth (Bearer-API-Key, pro Client)
  - Asynchrone Job-Queue: "tief statt schnell" – Job einreichen, Ergebnis später abholen.
  - Vordefinierte Task-Profile (image / logs / summarize / chat), damit Aufrufer
    minimalen Kontext senden müssen (spart Tokens auf der Claude-Seite).
  - Audit-Log (SQLite) für Datenschutz-Transparenz.
  - Redet ausschließlich mit Ollama auf OLLAMA_URL (kein Internet-Egress).
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, Optional

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://ollama:11434")
TEXT_MODEL = os.environ.get("TEXT_MODEL", "qwen2.5:7b")
VISION_MODEL = os.environ.get("VISION_MODEL", "qwen2.5vl:7b")
JOB_TIMEOUT_S = int(os.environ.get("JOB_TIMEOUT_S", "1800"))
AUDIT_STORE_INPUT = os.environ.get("AUDIT_STORE_INPUT", "false").lower() == "true"
DB_PATH = os.environ.get("DB_PATH", "/data/gateway.db")

# API_KEYS = "name:secret,name2:secret2"  ->  {secret: name}
_API_KEYS: dict[str, str] = {}
for part in os.environ.get("API_KEYS", "").split(","):
    part = part.strip()
    if ":" in part:
        name, secret = part.split(":", 1)
        _API_KEYS[secret.strip()] = name.strip()


# ---------------------------------------------------------------- Task-Profile
# Vordefinierte System-Prompts. Aufrufer schicken nur die Nutzdaten.
TASK_PROFILES: dict[str, dict[str, Any]] = {
    "logs": {
        "model": TEXT_MODEL,
        "system": (
            "Du bist ein erfahrener SRE/Log-Analyst. Analysiere die gelieferten Logs gründlich. "
            "Nenne Fehler, Anomalien, mögliche Ursachen und konkrete nächste Schritte. "
            "Antworte strukturiert (Zusammenfassung, Befunde, Empfehlungen)."
        ),
    },
    "summarize": {
        "model": TEXT_MODEL,
        "system": "Fasse den Text präzise und vollständig zusammen. Behalte wichtige Fakten und Zahlen.",
    },
    "image": {
        "model": VISION_MODEL,
        "system": (
            "Du bewertest Bilder sorgfältig und sachlich. Beschreibe Inhalt, Qualität und "
            "relevante Auffälligkeiten. Beantworte die gestellte Frage präzise."
        ),
    },
    "chat": {"model": TEXT_MODEL, "system": "Du bist ein hilfreicher, präziser Assistent."},
}


# ---------------------------------------------------------------- Datenbank
def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _db() as c:
        c.execute(
            """CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, client TEXT, type TEXT, model TEXT,
                status TEXT, created REAL, started REAL, finished REAL,
                input_hash TEXT, input_size INTEGER, input_raw TEXT,
                result TEXT, error TEXT
            )"""
        )


def audit(job_id: str, **fields: Any) -> None:
    cols = ", ".join(f"{k}=?" for k in fields)
    with _db() as c:
        c.execute(f"UPDATE jobs SET {cols} WHERE id=?", (*fields.values(), job_id))


# ---------------------------------------------------------------- Modelle (API)
class JobRequest(BaseModel):
    type: str                       # logs | summarize | image | chat
    input: str                      # Text, oder bei image: Frage/Prompt
    image_b64: Optional[str] = None # optional: Bild als base64 (für type=image)
    model: Optional[str] = None     # override
    options: dict[str, Any] = {}    # Ollama-Optionen (temperature, num_ctx, ...)


class JobCreated(BaseModel):
    job_id: str
    status: str


# ---------------------------------------------------------------- Worker/Queue
_queue: "asyncio.Queue[str]" = asyncio.Queue()


async def call_ollama(model: str, system: str, prompt: str,
                      images: Optional[list[str]], options: dict[str, Any]) -> str:
    msg: dict[str, Any] = {"role": "user", "content": prompt}
    if images:
        msg["images"] = images
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system}, msg],
        "stream": False,
        "options": options or {},
    }
    async with httpx.AsyncClient(timeout=JOB_TIMEOUT_S) as client:
        r = await client.post(f"{OLLAMA_URL}/api/chat", json=payload)
        r.raise_for_status()
        return r.json()["message"]["content"]


async def run_job(job_id: str) -> None:
    with _db() as c:
        row = c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not row:
        return
    profile = TASK_PROFILES.get(row["type"], TASK_PROFILES["chat"])
    audit(job_id, status="running", started=time.time())
    try:
        # input_raw nur vorhanden, wenn AUDIT_STORE_INPUT; sonst aus Job-Cache.
        payload = _job_payloads.pop(job_id, None)
        if payload is None:
            raise RuntimeError("Job-Payload nicht mehr verfügbar")
        images = [payload["image_b64"]] if payload.get("image_b64") else None
        result = await call_ollama(
            model=row["model"], system=profile["system"],
            prompt=payload["input"], images=images, options=payload.get("options") or {},
        )
        audit(job_id, status="done", finished=time.time(), result=result)
    except Exception as e:  # noqa: BLE001
        audit(job_id, status="error", finished=time.time(), error=str(e))


# Payloads liegen nur im RAM (nicht zwingend in der DB) -> datenschutzfreundlich.
_job_payloads: dict[str, dict[str, Any]] = {}


async def worker() -> None:
    while True:
        job_id = await _queue.get()
        try:
            await run_job(job_id)
        finally:
            _queue.task_done()


# ---------------------------------------------------------------- App
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    task = asyncio.create_task(worker())
    yield
    task.cancel()


app = FastAPI(title="Orange Pi AI Gateway", version="1.0", lifespan=lifespan)


def auth(authorization: str = Header(default="")) -> str:
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Bearer-Token fehlt")
    token = authorization[7:]
    client = _API_KEYS.get(token)
    if not client:
        raise HTTPException(403, "Ungültiger API-Key")
    return client


def _enqueue(client: str, req: JobRequest, *, push: bool = True) -> str:
    """Job in DB anlegen + Payload im RAM ablegen. push=False für den synchronen Pfad,
    der run_job() selbst aufruft (kein Worker, also keine Doppelausführung)."""
    job_id = uuid.uuid4().hex
    profile = TASK_PROFILES.get(req.type, TASK_PROFILES["chat"])
    model = req.model or profile["model"]
    raw = req.input + (req.image_b64 or "")
    h = hashlib.sha256(raw.encode("utf-8", "ignore")).hexdigest()
    with _db() as c:
        c.execute(
            "INSERT INTO jobs (id,client,type,model,status,created,input_hash,input_size,input_raw)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (job_id, client, req.type, model, "queued", time.time(), h, len(raw),
             req.input if AUDIT_STORE_INPUT else None),
        )
    _job_payloads[job_id] = {"input": req.input, "image_b64": req.image_b64, "options": req.options}
    if push:
        _queue.put_nowait(job_id)
    return job_id


# ---------------------------------------------------------------- Endpunkte
@app.get("/healthz")
async def healthz() -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=5) as client:
        try:
            r = await client.get(f"{OLLAMA_URL}/api/tags")
            ok = r.status_code == 200
        except Exception:  # noqa: BLE001
            ok = False
    return {"status": "ok", "ollama": ok}


@app.get("/v1/models")
async def models(_: str = Depends(auth)) -> Any:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(f"{OLLAMA_URL}/api/tags")
        r.raise_for_status()
        return r.json()


@app.post("/v1/jobs", response_model=JobCreated)
async def create_job(req: JobRequest, client: str = Depends(auth)) -> JobCreated:
    if req.type not in TASK_PROFILES:
        raise HTTPException(400, f"Unbekannter type. Erlaubt: {list(TASK_PROFILES)}")
    job_id = _enqueue(client, req)
    return JobCreated(job_id=job_id, status="queued")


@app.get("/v1/jobs/{job_id}")
async def get_job(job_id: str, _: str = Depends(auth)) -> dict[str, Any]:
    with _db() as c:
        row = c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Job nicht gefunden")
    return {
        "job_id": row["id"], "status": row["status"], "type": row["type"],
        "model": row["model"], "result": row["result"], "error": row["error"],
        "created": row["created"], "finished": row["finished"],
    }


# Synchrone Bequemlichkeits-Endpunkte (warten bis fertig) – für kurze Aufgaben.
async def _run_sync(client: str, req: JobRequest) -> dict[str, Any]:
    job_id = _enqueue(client, req, push=False)  # nicht in die Worker-Queue
    await run_job(job_id)  # direkt ausführen und auf Ergebnis warten
    return await get_job(job_id, client)


@app.post("/v1/analyze/logs")
async def analyze_logs(req: JobRequest, client: str = Depends(auth)) -> dict[str, Any]:
    req.type = "logs"
    return await _run_sync(client, req)


@app.post("/v1/analyze/image")
async def analyze_image(req: JobRequest, client: str = Depends(auth)) -> dict[str, Any]:
    req.type = "image"
    return await _run_sync(client, req)
