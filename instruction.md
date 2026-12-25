# Follow-Up Agent

ProcWing builds AI agents that run supply-chain back-office work. A person steps in only when a decision is needed. This assignment is a small version of one of them: an agent that chases overdue invoices by email.

## What you're given

- `invoices.csv`: 20 customers and 43 overdue invoices. The email addresses are placeholders; replace them with test inboxes you control.
- `playbook.json`: the follow-up sequence. A reminder on day 0, a follow-up on day 3 and a final notice on day 7, counted from when chasing starts.
- `sample_replies.md`: 41 replies customers might send, to test your agent with.

## What the agent does

### 1. Sends follow-ups
For each overdue invoice, create simulated outbound-email records following the playbook. The current provider never delivers messages to customer addresses. Make the timing adjustable, so a full cycle can run in minutes, not days.

### 2. Reads replies
Read the customers' replies and match each reply to the right customer and invoice.

### 3. Acts on each reply

| The customer… | The agent… |
|---|---|
| Promises to pay | Records the promised date and amount and stops chasing. If the date passes without payment, the invoice goes to the workspace. |
| Disputes the invoice | Records the reason, stops chasing, and sends it to the workspace. |
| Says they've paid | Stops chasing and sends it to the workspace for someone to confirm the payment. |
| Says anything else | Logs it and continues the playbook. |

### 4. Flags silence
If the playbook runs out and the customer still hasn't replied, the invoice goes to the workspace.

## The workspace

A page where a person sees what needs their attention and acts on it.

**Needs attention:** every invoice the agent has handed over, showing the customer, invoice, amount, why it's there and what the customer said. A person can act on each one:
- *Says paid:* confirm the payment was received, or mark it not received so chasing resumes.
- *Dispute:* mark it resolved so chasing resumes, or close the invoice.
- *Promise date passed* or *no reply:* resume chasing, or close with a note.

**All invoices:** every invoice and its current status, such as chasing, promised, disputed, waiting for confirmation, paid or closed.

**Activity:** everything the agent did (emails sent, replies read, status changes), each with the reason.

## Submit

A repo with a README that explains how to run it and, briefly, how it works.

## Next round

A deep dive into your submission. We'll run it together, and you'll walk us through how you built it and why.


## Reset and reseed the database

To start the assignment from a completely clean state, run this from the `backend` directory:

    uv run python -m scripts.cold_start --confirm

This truncates every table registered in the application's `followup_agent` PostgreSQL schema, resets generated IDs, and reloads customers, invoices, playbook steps, and sample replies from the repository seed files. It does not touch other PostgreSQL schemas. The `--confirm` flag is required because this permanently deletes the current application data. The truncate and seed run in one transaction, so a failed seed rolls back the reset.

## Run the agent autonomously

Run these commands from the backend directory.

1. Apply the additive migrations (they preserve existing invoice data):

    uv run python -m scripts.db_migrate_worker
    uv run python -m scripts.db_migrate_replies

For an existing database created before the stable human-review reason codes, normalize the existing review queue once:

    uv run python -m scripts.normalize_review_queue

2. Configure backend/.env for a fast local simulation:

    AUTO_WORKERS_ENABLED=true
    FOLLOWUP_SIMULATED_DAY_SECONDS=5
    FOLLOWUP_WORKER_INTERVAL_SECONDS=5
    DECISION_MAKER_WORKER_INTERVAL_SECONDS=15
    DECISION_MAKER_BATCH_SIZE=100

3. Start the combined autonomous scheduler and leave it running:

    uv run python -m scripts.run_autonomous_workers

It runs the follow-up worker and reply decision-maker on independent recurring schedules. Start only one scheduler process for this database. Stop it with Ctrl+C. The FastAPI server and React dashboard are separate processes; starting the API alone does not start the workers.

Optional manual test operations:

    uv run python -m scripts.run_worker --once --dry-run
    uv run python -m scripts.run_worker --once
    uv run python -m scripts.process_replies --limit 100

### Timing and no-skip behaviour

- FOLLOWUP_SIMULATED_DAY_SECONDS: real seconds representing one playbook day. The local value 5 makes Day 1 equal 5 seconds, Day 3 equal 15 seconds, and Day 7 equal 35 seconds from chase start.
- FOLLOWUP_WORKER_INTERVAL_SECONDS: how often due invoice actions are checked. At 5 seconds, the worker checks at least once per simulated day.
- DECISION_MAKER_WORKER_INTERVAL_SECONDS: how often pending customer replies are processed.

The clock is based on the real UTC system clock. Simulation changes the duration used to calculate playbook offsets; it does not change the computer's date. Due actions remain stored in PostgreSQL until processed, so a late poll or worker restart does not discard a reminder. If more than one step is overdue after downtime, the worker catches up one stage per cycle rather than skipping stages.

### Assessment workflow

- Day 0: Reminder.
- Day 3: Follow-up.
- Day 7: Final notice.
- Immediately after the final notice, if no reply or payment has been recorded, the invoice is escalated to the human workspace and automatic chasing stops.
- A dated payment promise pauses chasing. If its date passes without payment, it is escalated.
- A dispute or customer claim of payment pauses chasing and enters the human workspace.
- Other informational replies are logged and the existing playbook schedule continues.
- An unsubscribe request opts the customer out; the worker never sends further messages to that contact.

Human decisions are reason-specific: confirm a claimed payment, mark it not received and restart chasing, resolve a dispute and restart chasing, approve/reject an extension, resume after silence or an expired promise, or close an invoice with an operator note. Resuming starts a fresh Day 0 / Day 3 / Day 7 cycle. Every simulated email, processed reply, escalation, and human decision is recorded in Activity/Audit history.

Outbound email is simulated only. No message is delivered to a customer address.

## Reply processing and decision engine

The reply workflow is split into three responsibilities:

- app/llm/: OpenAI-compatible client, extraction prompt, JSON contract, and validation.
- app/services/reply_processor.py: loads pending replies, calls the LLM, stores the analysis, and invokes the decision engine.
- app/services/reply_decision_engine.py: applies deterministic business rules to invoice/customer state. The LLM never writes to the database.

Configure the LLM in backend/.env using OPENAI_BASE_URL, OPENAI_API_KEY, OPENAI_MODEL, and LLM_TIMEOUT_SECONDS. Keep credentials private and do not commit the .env file.

The decision engine handles dated payment promises, disputes, customer claims of payment, ambiguous replies, contact changes, and unsubscribe requests. Payment claims are sent for human confirmation; they are never automatically marked paid. Unsubscribe requests opt the customer out, and the follow-up worker excludes opted-out customers.

Run checks from the backend directory:

    uv run pytest -q
    uv run ruff check app scripts seed test
    uv run ruff format --check app scripts seed test

The reply processor requires a configured LLM endpoint. Replies are only processed by the worker when they are pending; failed replies can be retried explicitly.
