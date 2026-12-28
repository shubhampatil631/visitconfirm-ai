# VisitConfirm AI

A small LangGraph multi-agent text simulation that calls customers to confirm tomorrow's home-appliance repair visits, extracts structured details in Hindi/English/Hinglish, answers FAQ/price questions with RAG, and builds a conflict-free technician schedule.

## Architecture: Why Two Graphs?
The assignment asks to connect the three agents with LangGraph state, conditional routing, and human handoff. This repo splits them into two graphs:
- **`app/graph/call_graph.py`** (per customer): Calling Agent → Detail Agent (+ RAG lookup, urgent/opt-out checks, clarification retry) → MongoDB `log` node.
- **`app/graph/schedule_graph.py`** (after all calls): Decision Agent builds tomorrow's schedule.

Splitting the scheduler into a second graph guarantees it runs **once after every call completes**, so it sees all freed slots before filling them from the waiting list. Both graphs share typed state, deterministic routing rules, and human handoff.

**Guiding rule:** the LLM reads what the customer said; Python code decides what happens.

## Database Design & Double-Booking Guard
- **PostgreSQL** (`customers`, `technicians`, `visits`, `waiting_list`, `call_responses`, `schedule`): stores structured, relational data that needs foreign keys, transactions, and hard uniqueness constraints.
- **MongoDB** (`transcripts`, `extractions`, `decision_logs`): stores variable, nested conversation logs and extraction payloads that are appended and read back whole.

**Double-booking prevention:** `schedule` enforces:
```sql
UNIQUE (technician_id, visit_date, slot)
```
Even if two workers try to book the same technician slot at the same time, PostgreSQL rejects the second insert with `UniqueViolation`.

## Honest Known Limits
1. **Waiting-list customers are scheduled without a confirmation call:** freed slots from cancelled visits are assigned directly to waiting-list customers in `position` order.
2. **Held slots are reserved by scheduler logic, not by a database row:** `human` and `dnd` visits reserve a technician slot in the scheduler's in-memory `taken` set rather than inserting a placeholder row in `schedule`.

## Setup Steps
1. Start PostgreSQL and MongoDB:
   ```powershell
   docker compose up -d --wait
   ```
2. Create a Python 3.11 virtual environment and install dependencies:
   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\pip.exe install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` and fill in your keys and model names:
   - `GROQ_API_KEY`, `GROQ_MODEL` (e.g. `openai/gpt-oss-120b`) — primary
   - `GEMINI_API_KEY`, `GEMINI_MODEL` (e.g. `gemini-3.5-flash-lite`) — fallback
   - `LANGCHAIN_TRACING_V2=true`, `LANGCHAIN_API_KEY`, `LANGCHAIN_PROJECT=visitconfirm-ai`
   *(Do not also set `LANGSMITH_AGENT_ID` / `LANGSMITH_AGENT_ENVIRONMENT`, or LangSmith will raise `EnvAddressError`.)*
4. Seed the mock database (clears both PostgreSQL tables and MongoDB collections):
   ```powershell
   .\.venv\Scripts\python.exe -m app.db.seed
   ```
5. Run the test suite (8 cases + scheduler/reserved-slot test + double-booking test):
   ```powershell
   .\.venv\Scripts\pytest.exe -v -s
   ```
6. Run the full-day simulation or a single case:
   ```powershell
   .\.venv\Scripts\python.exe -m app.main --full-day
   .\.venv\Scripts\python.exe -m app.main --case 4
   ```

## Deliverables
- [docs/flow.md](docs/flow.md) — Mermaid flow diagram
- [docs/integration.md](docs/integration.md) — One-page integration design
- [docs/results.md](docs/results.md) — Real test outputs, SQL schema/query, MongoDB document/query, and failed trace
- [data/finetune.jsonl](data/finetune.jsonl) — 10 Hindi/Hinglish/English training examples validated against `CustomerReply`
- Manual items left for the author: record the 3-minute demo video, share the two LangSmith trace links (one success, one failure), and send the reply email.
