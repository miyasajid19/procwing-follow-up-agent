# ProcWing Follow-Up Agent

An autonomous, human-supervised accounts-receivable agent that tracks overdue invoices, sends scheduled reminder simulations, interprets customer replies, and escalates decisions that require an operator.

This repository contains a FastAPI backend, a React + TypeScript dashboard, PostgreSQL persistence, an OpenAI-compatible structured-output client built with `langchain-openai`, and a simulated outbound-email provider. **Outbound email is simulated: the application does not deliver messages to customers.**

## What it does

- Loads invoice and customer records from the included assessment dataset.
- Runs an autonomous follow-up schedule: Day 0 reminder, Day 3 follow-up, and Day 7 final notice.
- Moves invoices requiring judgment into a human-review queue instead of continuing automated chasing.
- Classifies customer replies into structured data with an LLM, then applies deterministic business rules before changing invoice state.
- Handles payment claims, disputes, dated payment promises, extension requests, contact changes, ambiguous replies, and unsubscribe requests.
- Records simulated emails, reply processing, status changes, and operator decisions in an audit trail.
- Provides a dashboard for invoice status, outstanding balances, customer replies, email activity, and human review.

## Architecture

```text
React + TypeScript + Vite
          |
          | /api (Vite development proxy)
          v
FastAPI REST API  <---->  PostgreSQL
          ^                    ^
          |                    |
Autonomous scheduler      SQLAlchemy models
  |          |
  |          +--> Reply processor --> LangChain OpenAI structured output
  |                                      |
  +--> Follow-up worker                  v
          |                        Deterministic decision engine
          v                                  |
    Email simulator                         v
          |                            Human review queue
          +---------------------> Audit log
```

The LLM extracts intent and relevant fields; it does not directly mutate database state. The decision engine applies the assessment rules. Human actions are recorded and can resume a fresh follow-up cycle where appropriate.

## Requirements

- Python 3.11 or newer
- [uv](https://docs.astral.sh/uv/)
- Node.js 22 or newer and npm
- PostgreSQL 15 or newer
- An OpenAI-compatible LLM endpoint for live reply-classification runs (unit tests do not require a live LLM)

## Quick start

### 1. Configure PostgreSQL and backend environment

Create a PostgreSQL database, then copy the example environment file:

```powershell
cd backend
Copy-Item .env.example .env
```

Set `DATABASE_URL` in `backend/.env` to your own PostgreSQL connection string. Configure the LLM variables only if you intend to process replies using a live model endpoint. Never commit `.env` or put credentials in source code.

### 2. Install backend dependencies and initialize sample data

```powershell
cd backend
uv sync
uv run python -m scripts.cold_start
```

**Warning:** `scripts.cold_start` truncates application data and reseeds the database. Use it only with a dedicated development/assessment database. Do not point it at production data.

### 3. Start the API

In a backend terminal:

```powershell
cd backend
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

API documentation: <http://127.0.0.1:8000/docs>

### 4. Start the autonomous workers

In a second backend terminal:

```powershell
cd backend
uv run python -m scripts.run_autonomous_workers
```

Run exactly one combined scheduler process per database. The follow-up worker and reply decision-maker run on independent schedules. Stop the scheduler with `Ctrl+C`.

### 5. Start the frontend

In another terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Open <http://127.0.0.1:5173>. Vite proxies `/api` and `/health` to the local FastAPI server on port 8000.

## Follow-up timing

The schedule is measured from the start or resumption of a chase:

| Playbook stage | Default schedule |
|---|---:|
| First reminder | Day 0 |
| Follow-up | Day 3 |
| Final notice | Day 7 |
| No response after final notice | Escalate to human review |

`FOLLOWUP_SIMULATED_DAY_SECONDS` controls how many real seconds represent one playbook day. For example, setting it to `5` makes Day 3 occur after 15 seconds and Day 7 after 35 seconds. This changes playbook timing, not the system clock. Keep simulation settings in a local `.env`; the checked-in example uses conservative defaults.

The worker polls for due actions. If a worker is temporarily unavailable, due actions remain persisted and are picked up on a later poll. A customer payment claim or dispute pauses automated chasing and requires human review. A dated promise pauses chasing until the promised date; an overdue promise is escalated. Unsubscribe requests prevent further messages. Resuming a chase starts a new Day 0 / Day 3 / Day 7 cycle.

## Configuration

See [`backend/.env.example`](backend/.env.example) for all supported settings. Important variables:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string |
| `OPENAI_BASE_URL` | OpenAI-compatible API base URL |
| `OPENAI_API_KEY` | Provider credential; keep private |
| `OPENAI_MODEL` | Model identifier |
| `OPENAI_MODEL_NAME` | Legacy model-name alias |
| `LLM_TIMEOUT_SECONDS` | LLM request timeout |
| `FOLLOWUP_SIMULATED_DAY_SECONDS` | Real seconds per simulated playbook day |
| `FOLLOWUP_WORKER_INTERVAL_SECONDS` | Follow-up scheduler polling interval |
| `DECISION_MAKER_WORKER_INTERVAL_SECONDS` | Reply-processing polling interval |
| `DECISION_MAKER_BATCH_SIZE` | Maximum replies per processing batch |
| `AUTO_WORKERS_ENABLED` | Enable or disable autonomous workers |

## Tests and quality checks

Backend (from `backend/`):

```powershell
uv sync --dev
uv run pytest -q
uv run ruff check app scripts seed test
uv run ruff format --check app scripts seed test
```

The PostgreSQL integration test is opt-in. Set `RUN_POSTGRES_INTEGRATION_TESTS=1` and configure `DATABASE_URL` to a dedicated test database before running it. The integration test performs its work in a rolled-back transaction; never point test runs at production data.

Frontend (from `frontend/`):

```powershell
npm ci
npm run lint
npm run build
```

## Repository layout

```text
backend/
  app/
    api/          FastAPI routes and dependencies
    core/         Shared configuration and database setup
    llm/          Structured LLM client, prompts, and schemas
    models/       SQLAlchemy entities
    schemas/      API response schemas
    services/     Follow-up, reply, audit, and email simulation logic
  scripts/         Database and worker commands
  seed/            Assessment seed data
  test/             Unit and PostgreSQL integration tests
  .env.example      Safe configuration template
frontend/
  src/              React dashboard, API client, and styles
invoices.csv        Assessment invoice dataset (placeholder addresses)
playbook.json       Follow-up sequence
sample_replies.md  Sample customer replies
instruction.md      Original assessment brief and implementation notes
```

## Safety and deployment notes

- Outbound email is simulated; no real customer email is sent.
- Authentication is intentionally not included for this local assessment. Do not expose the API or dashboard to an untrusted network without adding authentication, authorization, TLS, and deployment hardening.
- Use a dedicated development database. The cold-start command is destructive to application records.
- Keep `.env`, credentials, access tokens, database dumps, logs, virtual environments, dependency folders, and build outputs out of version control.
- The included invoice dataset uses placeholder `example.com` email addresses for assessment/testing.

## Assessment brief

See [`instruction.md`](instruction.md) for the original assignment requirements and operating notes.
