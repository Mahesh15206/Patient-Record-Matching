# API Reference (`src/pm/api/app.py`)

Run locally with:
```bash
uvicorn pm.api.app:app --host 0.0.0.0 --port 8000
```
Interactive OpenAPI docs are available at `/docs`.

## Endpoints

### `GET /health`
Pings PostgreSQL and checks if model metadata is loaded. Returns `200` when healthy or `503` (`{"status": "degraded", ...}`) if the database is unreachable.

Example response (`200`):
```json
{
  "status": "ok",
  "db": "ok",
  "model_loaded": true
}
```

### `GET /version`
Returns deployed `commit`, `model_version`, `trained_at`, and `model_type` from `models/model_meta.json`.

Example response (`200`):
```json
{
  "commit": "be257d9",
  "model_version": "20261214-be257d9",
  "trained_at": "2026-12-14T18:00:00+00:00",
  "model_type": "lightgbm"
}
```

### `POST /match`
Normalizes an incoming patient record, retrieves candidates via `candidates_for_record`, builds pair features, scores with the loaded model, and returns top-`k` matches with probabilities, linked `entity_id`, and human-readable reasons.

Malformed `dob` or `gender` values return HTTP `422` validation errors rather than `500`.

Example request:
```json
{
  "source": "lab",
  "first_name": "Bill",
  "last_name": "Smith",
  "dob": "1985-04-03",
  "gender": "M",
  "phone": "5551234567",
  "member_no": "998877",
  "top_k": 5
}
```

Example response (`200`):
```json
{
  "query_record_id": "lab:query",
  "model_version": "20261214-be257d9",
  "matches": [
    {
      "record_id": "clinic:1",
      "prob": 0.96,
      "entity_id": 101,
      "matched_keys": "bk_lastmeta_by,bk_phone",
      "reason": "DOB and phone match; last name matches; different sources"
    }
  ]
}
```

### `GET /entities/{entity_id}`
Returns all linked records and link confidence for `entity_id` (or `404` if not found).

Example response (`200`):
```json
{
  "entity_id": 101,
  "count": 1,
  "records": [
    {
      "record_id": "clinic:1",
      "source": "clinic",
      "full_name": "william smith",
      "dob": "1985-04-03",
      "gender": "M",
      "phone": "5551234567",
      "address_norm": "12 oak street",
      "confidence": 0.96,
      "method": "model",
      "model_version": "20261214-be257d9"
    }
  ]
}
```

### `GET /review-queue?status=open&limit=50`
Lists review queue items filtered by status (`open`, `accepted`, `rejected`).

Example response (`200`):
```json
{
  "status": "open",
  "count": 1,
  "items": [
    {
      "review_id": 1,
      "record_id_l": "clinic:1",
      "record_id_r": "lab:9",
      "prob": 0.52,
      "reason": "DOB matches; phone differs; different sources",
      "status": "open",
      "created_at": "2026-12-14T18:00:00+00:00"
    }
  ]
}
```

### `POST /review-queue/{review_id}/resolve`
Accepts or rejects a review queue item (`{"decision": "accept" | "reject", "reason": "..."}`) and applies merge/unmerge via `pm.persist.links`.

Example request:
```json
{
  "decision": "accept",
  "reason": "Confirmed via phone verification"
}
```

Example response (`200`):
```json
{
  "resolved": true,
  "item": {
    "review_id": 1,
    "record_id_l": "clinic:1",
    "record_id_r": "lab:9",
    "prob": 0.52,
    "reason": "DOB matches; phone differs; different sources",
    "status": "accepted"
  }
}
```
