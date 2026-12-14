"""FastAPI service (Member 2). /health and /version work now; matching endpoints come later."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from pm.config import ROOT, git_sha, settings

app = FastAPI(title="Patient Record Matching", version="0.1.0")


def _model_meta() -> dict:
    path = ROOT / settings()["paths"]["model_meta_path"]
    return json.loads(Path(path).read_text()) if Path(path).exists() else {}


@app.get("/health")
def health():
    status = {"status": "ok", "db": "unknown", "model_loaded": bool(_model_meta())}
    try:
        from pm import db

        with db.connect() as conn:
            status["db"] = "ok" if db.ping(conn) else "error"
    except Exception as exc:  # report, never crash the health check
        status.update(status="degraded", db=f"error: {exc.__class__.__name__}")
        return JSONResponse(status, status_code=503)
    return status


@app.get("/version")
def version():
    meta = _model_meta()
    return {"commit": git_sha(), "model_version": meta.get("model_version", "none"),
            "trained_at": meta.get("trained_at")}
