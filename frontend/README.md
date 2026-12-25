# ProcWing Follow-Up Agent — Frontend

React + TypeScript + Vite interface for the local invoice follow-up assessment.

## Run locally

Start the API in one terminal:

```powershell
cd D:\followup-agent-assignment\backend
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Start the frontend in another terminal:

```powershell
cd D:\followup-agent-assignment\frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173

Vite proxies `/api` and `/health` to the local FastAPI server on port 8000. No frontend API URL or CORS setup is required for local development.

## Included screens

- Overview and operational metrics
- Invoice portfolio with search and status filters
- Human-review queue and all five review actions
- Customer replies with structured analysis
- Simulated outbound email activity
- Audit history

Outbound messages remain simulated. The UI does not connect to an email provider or send real messages. Authentication is intentionally omitted for this local assessment; do not expose either server publicly.

## Verify

```powershell
npm run build
npm run lint
```
