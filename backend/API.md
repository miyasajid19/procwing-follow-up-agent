# Follow-Up Agent API

## Run locally

From the `backend` directory:

```powershell
uv run python -m scripts.db_migrate_audit
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

- Swagger UI: http://127.0.0.1:8000/docs
- OpenAPI JSON: http://127.0.0.1:8000/openapi.json
- Health check: http://127.0.0.1:8000/health
- API prefix: `/api/v1`

Authentication is intentionally omitted for this assessment. The API is intended for local demonstration and should not be exposed publicly.

## Human review

`POST /api/v1/review-queue/{invoice_id}/actions`

Supported actions:
- `{"action":"confirm_payment"}`
- `{"action":"approve_extension","extension_date":"YYYY-MM-DD"}`
- `{"action":"reject_extension"}`
- `{"action":"resolve_dispute"}`
- `{"action":"resume_chasing"}`

Send an optional `X-Operator-Name` header to label the person taking the action. The default label is `assessment-operator`. This label is for assessment audit traceability only; it is not a verified identity.

Each successful action writes an audit record in the same database transaction as the invoice update. The record stores:
- operator label and action
- invoice entity and ID
- before and after state
- timestamp
- request ID, user agent, and client IP where available

If the transaction fails, both the invoice update and audit event roll back.

## Audit history

`GET /api/v1/audit-logs`

Optional filters: `event_type`, `entity_type`, `entity_id`; pagination uses `page` and `page_size`.

Audit rows are append-only by application convention. Do not expose this endpoint outside the local assessment environment without adding access controls.

## Other endpoints

See Swagger UI for dashboard, customers, invoices, replies, simulated outbound email history, review queue, and worker operations. Follow-up worker actions create simulated records only; no real emails are delivered.
