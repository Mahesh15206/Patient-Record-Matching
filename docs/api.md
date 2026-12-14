# API Reference (`src/pm/api/app.py`)

Run locally with:
```bash
uvicorn pm.api.app:app --host 0.0.0.0 --port 8000
```
Interactive OpenAPI docs are available at `/docs`.

## Endpoints

### `GET /health`
Pings PostgreSQL and checks if model metadata is loaded. Returns `200` when healthy or `503` (`{"status": "degraded", ...}`) if the database is unreachable.

### `GET /version`
Returns deployed `commit`, `model_version`, `trained_at`, and `model_type` from `models/model_meta.json`.

### `POST /match`
Normalizes an incoming patient record, retrieves candidates via `candidates_for_record`, builds pair features, scores with the loaded model, and returns top-`k` matches with probabilities, linked `entity_id`, and human-readable reasons.

Malformed `dob` or `gender` values return HTTP `422` validation errors rather than `500`.

### `GET /entities/{entity_id}`
Returns all linked records and link confidence for `entity_id` (or `404` if not found).

### `GET /review-queue?status=open&limit=50`
Lists review queue items filtered by status (`open`, `accepted`, `rejected`).

### `POST /review-queue/{review_id}/resolve`
Accepts or rejects a review queue item (`{"decision": "accept" | "reject", "reason": "..."}`) and applies merge/unmerge via `pm.persist.links`.
