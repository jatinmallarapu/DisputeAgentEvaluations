"""Queue triage recommendations; polling never returns raw worker exception messages."""

import json
import re
from pathlib import Path

import redis
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from .evaluation import cases
from .queue import Job, connection, enqueue
from .telemetry import tracer

app = FastAPI(title="Dispute Agent Evaluations", version="0.1.0")


@app.get("/examples")
def examples() -> list[dict]:
    # Demo examples expose inputs, never expected labels, to the interaction console.
    return [{"input": case.input.model_dump(), "scenario": case.scenario} for case in cases()[:8]]


@app.get("/evaluation")
def evaluation() -> dict:
    return json.loads(Path("artifacts/comparison.json").read_text())


@app.get("/health")
def health() -> dict:
    try:
        connection().ping()
    except redis.RedisError:
        raise HTTPException(503, "Queue unavailable") from None
    return {"status": "ok", "data": "synthetic_only", "mode": "recommendations_only"}


@app.post("/triage", status_code=202)
def triage(job: Job) -> dict:
    try:
        with tracer().start_as_current_span(
            "api.enqueue", record_exception=False, set_status_on_exception=False
        ):
            ident = enqueue(connection(), job)
        return {"job_id": ident, "status": "queued", "poll_url": f"/jobs/{ident}"}
    except redis.RedisError:
        raise HTTPException(503, "Queue unavailable; request was not confirmed") from None


@app.get("/jobs/{ident}")
def result(ident: str) -> dict:
    if not re.fullmatch(r"[a-f0-9]{32}", ident):
        raise HTTPException(404, "Unknown job")
    try:
        db = connection()
        data = db.get(f"dispute:result:{ident}")
        if data:
            return json.loads(data)
        if db.get(f"dispute:status:{ident}"):
            return {"status": "queued_or_running", "job_id": ident}
    except redis.RedisError:
        raise HTTPException(503, "Queue unavailable") from None
    raise HTTPException(404, "Job not found or expired")


@app.get("/")
def index():
    return FileResponse("web/index.html")
