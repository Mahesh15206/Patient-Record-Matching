"""FastAPI service (Member 2). Exposes health, version, matching, entity, and review endpoints."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Annotated, Any, Literal

import pandas as pd
import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from pm import db
from pm.blocking import candidates
from pm.config import ROOT, git_sha, settings
from pm.contracts import CANDIDATE_COLUMNS
from pm.ingest import load
from pm.matching import features, review, score, train
from pm.normalize import normalize
from pm.persist import links

app = FastAPI(title="Patient Record Matching", version="0.1.0")


class MatchRequest(BaseModel):
    record_id: str | None = Field(default=None, description="Optional caller record identifier")
    source: str = Field(default="api", description="Source system name")
    first_name: str | None = None
    middle_name: str | None = None
    last_name: str | None = None
    full_name: str | None = None
    dob: str | None = Field(default=None, description="Date of birth (YYYY-MM-DD or DD/MM/YYYY)")
    gender: str | None = None
    phone: str | None = None
    address: str | None = None
    postcode: str | None = None
    member_no: str | None = None
    top_k: int = Field(default=5, ge=1, le=50)

    @field_validator("dob")
    @classmethod
    def validate_dob(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        txt = value.strip()
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y"):
            try:
                parsed = dt.datetime.strptime(txt, fmt).date()
                if parsed < dt.date(1900, 1, 1) or parsed > dt.date.today():
                    raise ValueError("dob must be between 1900-01-01 and today")
                return value
            except ValueError as exc:
                if "between 1900-01-01" in str(exc):
                    raise
        raise ValueError("dob must be a valid date (e.g., YYYY-MM-DD or DD/MM/YYYY)")

    @field_validator("gender")
    @classmethod
    def validate_gender(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        allowed = {"m", "f", "u", "male", "female", "unknown", "1", "2"}
        if value.strip().lower() not in allowed:
            raise ValueError("gender must be one of M, F, U, male, female")
        return value


class MatchCandidate(BaseModel):
    record_id: str
    prob: float
    entity_id: int | None = None
    matched_keys: str
    reason: str


class MatchResponse(BaseModel):
    query_record_id: str
    model_version: str
    matches: list[MatchCandidate]


class ResolveRequest(BaseModel):
    decision: Literal["accept", "reject"]
    reason: str = ""


def _model_meta() -> dict[str, Any]:
    path = ROOT / settings()["paths"]["model_meta_path"]
    return json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).exists() else {}


def get_conn():
    try:
        with db.connect() as conn:
            yield conn
    except (RuntimeError, OSError, psycopg.Error) as exc:
        raise HTTPException(status_code=503, detail=f"Database unavailable: {exc}") from exc


def get_model_and_stats() -> tuple[train.Model, features.NameStats]:
    cfg = settings()
    model_path = ROOT / cfg["paths"]["model_path"]
    meta_path = ROOT / cfg["paths"]["model_meta_path"]
    stats_path = model_path.parent / "name_stats.json"
    stats = train.load_name_stats(stats_path)
    if meta_path.exists():
        return train.Model.load(model_path, meta_path), stats
    return (
        train.Model(
            model_type="rules",
            feature_columns=list(features.FEATURE_COLUMNS),
            model_version="rules-untrained",
            trained_at="",
        ),
        stats,
    )


def _to_candidate_pairs(found: pd.DataFrame, query_id: str) -> pd.DataFrame:
    """Adapt `candidates_for_record` ([record_id, matched_keys]) to CandidatePairs."""
    if found.empty:
        return pd.DataFrame(columns=CANDIDATE_COLUMNS)
    if "record_id_r" in found.columns and "record_id_l" in found.columns:
        return found[CANDIDATE_COLUMNS].copy()
    return pd.DataFrame(
        {
            "record_id_l": query_id,
            "record_id_r": found["record_id"].astype(str).values,
            "matched_keys": found["matched_keys"].astype(str).values,
        },
        columns=CANDIDATE_COLUMNS,
    )


@app.get("/health")
def health():
    status = {"status": "ok", "db": "unknown", "model_loaded": bool(_model_meta())}
    try:
        with db.connect() as conn:
            status["db"] = "ok" if db.ping(conn) else "error"
    except (RuntimeError, OSError, psycopg.Error) as exc:  # report, never crash the health check
        status.update(status="degraded", db=f"error: {exc.__class__.__name__}")
        return JSONResponse(status, status_code=503)
    return status


@app.get("/version")
def version():
    meta = _model_meta()
    return {
        "commit": git_sha(),
        "model_version": meta.get("model_version", "none"),
        "trained_at": meta.get("trained_at"),
        "model_type": meta.get("model_type"),
    }


@app.post("/match", response_model=MatchResponse)
def match_record(
    payload: MatchRequest,
    conn: Annotated[Any, Depends(get_conn)],
    bundle: Annotated[tuple[train.Model, features.NameStats], Depends(get_model_and_stats)],
) -> MatchResponse:
    model, name_stats = bundle
    raw_row = {
        "record_id": payload.record_id or f"{payload.source}:query",
        "source": payload.source,
        "first_name": payload.first_name,
        "middle_name": payload.middle_name,
        "last_name": payload.last_name,
        "full_name": payload.full_name,
        "dob_raw": payload.dob,
        "gender_raw": payload.gender,
        "phone_raw": payload.phone,
        "address_raw": payload.address,
        "postcode_raw": payload.postcode,
        "member_no_raw": payload.member_no,
    }
    raw_df = pd.DataFrame([raw_row])
    norm_df = normalize.normalize_df(raw_df, source=payload.source)
    query_rec = norm_df.iloc[0].to_dict()
    query_id = str(query_rec["record_id"])

    limit = int(settings().get("blocking", {}).get("single_record_limit", 200))
    found = candidates.candidates_for_record(conn, query_rec, limit=limit)
    cand_df = _to_candidate_pairs(found, query_id)
    if cand_df.empty:
        return MatchResponse(query_record_id=query_id, model_version=model.model_version, matches=[])

    cand_ids = cand_df["record_id_r"].astype(str).tolist()
    existing_recs = db.fetch_records(conn, cand_ids)
    combined_recs = pd.concat([norm_df, existing_recs], ignore_index=True).drop_duplicates(
        subset=["record_id"], keep="first"
    )
    feats = features.build_features(cand_df, combined_recs, name_stats)
    scored = score.score_pairs(model, feats)
    contribs = model.predict_contrib(feats)

    entity_map = links.entity_of(conn, cand_ids)
    rec_lookup = {str(r["record_id"]): r for r in combined_recs.to_dict(orient="records")}
    key_lookup = dict(zip(cand_df["record_id_r"].astype(str), cand_df["matched_keys"].astype(str)))

    ranked = (
        scored.assign(src_idx=range(len(scored)))
        .sort_values("prob", ascending=False)
        .head(payload.top_k)
    )
    stripped_ids = dict(
        zip(
            ranked["record_id_r"].astype(str),
            load.strip_namespace(ranked["record_id_r"]).astype(str),
        )
    )
    matches: list[MatchCandidate] = []
    for row in ranked.itertuples(index=False):
        target_id = str(row.record_id_r)
        idx = int(row.src_idx)
        feat_row = feats.iloc[idx].to_dict()
        reason = review.build_review_reason(
            feat_row=feat_row,
            feature_columns=model.feature_columns,
            contribs=contribs[idx] if contribs is not None else None,
            rec_l=rec_lookup.get(query_id),
            rec_r=rec_lookup.get(target_id),
            prob=float(row.prob),
        )
        matches.append(
            MatchCandidate(
                record_id=stripped_ids[target_id],
                prob=float(row.prob),
                entity_id=entity_map.get(target_id),
                matched_keys=key_lookup.get(target_id, ""),
                reason=reason,
            )
        )

    return MatchResponse(
        query_record_id=query_id,
        model_version=model.model_version,
        matches=matches,
    )


@app.get("/entities/{entity_id}")
def get_entity(entity_id: int, conn: Annotated[Any, Depends(get_conn)]) -> dict[str, Any]:
    df = links.entity_records(conn, entity_id)
    if df.empty:
        raise HTTPException(status_code=404, detail=f"Entity {entity_id} not found")
    df = df.copy()
    df["record_id"] = load.strip_namespace(df["record_id"])
    rows = df.where(pd.notna(df), None).to_dict(orient="records")
    return {"entity_id": entity_id, "count": len(rows), "records": rows}


@app.get("/review-queue")
def list_review_queue(
    conn: Annotated[Any, Depends(get_conn)],
    status: Annotated[str, Query()] = "open",
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
) -> dict[str, Any]:
    df = links.list_review(conn, status=status, limit=limit)
    if not df.empty:
        df = df.copy()
        for col in ("record_id_l", "record_id_r"):
            if col in df.columns:
                df[col] = load.strip_namespace(df[col])
    rows = df.where(pd.notna(df), None).to_dict(orient="records")
    return {"status": status, "count": len(rows), "items": rows}


@app.post("/review-queue/{review_id}/resolve")
def resolve_review(
    review_id: int,
    payload: ResolveRequest,
    conn: Annotated[Any, Depends(get_conn)],
) -> dict[str, Any]:
    try:
        new_status = links.resolve_review(
            conn,
            review_id=review_id,
            accept=(payload.decision == "accept"),
            reason=payload.reason or "manual review",
        )
    except ValueError as exc:
        msg = str(exc)
        code = 404 if "not found" in msg.lower() else 409
        raise HTTPException(status_code=code, detail=msg) from exc
    return {"resolved": True, "review_id": review_id, "status": new_status}
