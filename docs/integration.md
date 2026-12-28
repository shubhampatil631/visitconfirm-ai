# Integration Design (One Page)

How VisitConfirm AI plugs into an existing home-appliance booking platform.

```mermaid
flowchart LR
    BP["Booking Platform<br/>(REST API)"] -->|"POST /confirmations/start<br/>(Idempotency-Key)"| SVC["VisitConfirm Service<br/>(Call + Schedule Graphs)"]
    SVC -->|"POST /calls"| TEL["Telephony<br/>(Twilio / Exotel)"]
    TEL -->|"Webhook: DTMF / STT<br/>(call_sid)"| SVC
    SVC --> PG[("PostgreSQL<br/>visits, schedule, DND")]
    SVC --> MG[("MongoDB<br/>transcripts, logs")]
    SVC -->|"Webhook: status &<br/>schedule update"| BP
    SVC -->|"Ticket API"| OPS["Human Support Queue"]
```

## 1. APIs
- **Trigger batch (Platform -> AI):** `POST /api/v1/confirmations/start` with `{ "visit_date": "YYYY-MM-DD" }` and header `Idempotency-Key: confirm-YYYY-MM-DD`. Returns `202 Accepted` with `batch_id`.
- **Get final schedule (Platform -> AI):** `GET /api/v1/schedule?date=YYYY-MM-DD` returns technician assignments with one-line reasons.
- **Human escalation (AI -> Platform):** `POST /api/v1/tickets` with `{ "visit_id", "reason", "transcript_id", "priority": "urgent|normal" }`.

## 2. Webhooks
- **Inbound telephony webhook:** `POST /webhooks/telephony/events` (DTMF keypress, transcript, no-answer, hangup). Signature-verified; deduplicated by `provider_event_id`.
- **Outbound status webhook:** `POST <platform>/webhooks/visitconfirm` sending `confirmed | cancelled | reschedule | human | dnd` updates and final `schedule` rows, signed with HMAC.

## 3. Database Tables
- **PostgreSQL (transactional state):** `customers` (`dnd`), `technicians`, `visits`, `waiting_list`, `call_responses`, `schedule` with `UNIQUE (technician_id, visit_date, slot)` preventing double-booking under concurrency.
- **MongoDB (append-only records):** `transcripts`, `extractions`, `decision_logs` indexed on `visit_id` and `route`.

## 4. Failure Handling, Retries & Idempotency
- **Idempotency keys:** Batch start uses `confirm-{visit_date}`; telephony callbacks deduplicate on `provider_event_id`; schedule inserts rely on `UNIQUE(visit_id)` and `UNIQUE(technician_id, visit_date, slot)`.
- **Timeouts & retries:** LLM calls have a `20s` timeout and `max_retries=1` with **Groq -> Gemini failover** (`with_fallbacks()`). Webhooks retry up to 3 times with exponential backoff (5s, 25s, 125s) on `5xx`/timeout only.
- **Circuit / total failure:** If both LLMs fail, intent is **never guessed**; the error is logged to MongoDB and a human ticket is created.
- **Manual fallback:** Any `route="human"` or failed webhook appears in the Support Queue (`db.decision_logs.find({route: "human"})`). Dispatchers can confirm, cancel, or assign a technician directly in the booking platform UI while the original slot remains held.
