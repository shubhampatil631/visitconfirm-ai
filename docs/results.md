# Results & Verification Outputs

All outputs below were captured from real runs in `D:\agents\visitconfirm-ai` on 2026-12-27.

## 1. Test Suite (`pytest -v -s`) — 10 Passed

```text
[Case 1] Presses 7 repeatedly
  route=human | reason=Invalid key pressed 3 times; sent to human.
  agent_message=Too many invalid keys. Passing this call to a human agent.
PASSED
[Case 2] Does not answer
  route=human | reason=No answer after 1 retry; slot kept for human follow-up.
  agent_message=No answer after retry. Keeping the slot and passing to a human agent.
PASSED
[Case 3] Presses 1 then says I will not be home
  route=human | reason=Confirmed via keypress but reply conflicted or remained unclear.
  agent_message=Since your availability is unclear, I am passing this visit to a human agent.
  extracted={"intent": "unclear", "problem": null, "landmark": null, "slot": null, "slot_certainty": "tentative", "urgent": false, "opt_out": false, "question": null, "language": "en"}
  --- Full conversation ---
    agent: Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
    customer: [keypress:1]
    agent: Thank you. Your visit is confirmed. Please share the problem, landmark, and preferred slot.
    customer: Actually, I will not be home
    agent: It sounds like you won't be home. Would you like to cancel or reschedule?
    customer: I am not sure yet
    agent: Since your availability is unclear, I am passing this visit to a human agent.
PASSED
[Case 4] Says Come sometime after lunch, maybe
  route=human | reason=Preferred slot remained tentative after clarification; sent to human.
  agent_message=Since the time slot is still tentative, I am passing this visit to a human agent.
  extracted={"intent": "reschedule", "problem": null, "landmark": null, "slot": "14-16", "slot_certainty": "tentative", "urgent": false, "opt_out": false, "question": null, "language": "en"}
  --- Full conversation ---
    agent: Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
    customer: [keypress:3]
    agent: Sure, let's reschedule. Please share the problem, landmark, and preferred slot.
    customer: Come sometime after lunch, maybe
    agent: Just to confirm, should we book the 14-16 slot? Please reply with a confirmed time slot.
    customer: Still not sure about the exact time
    agent: Since the time slot is still tentative, I am passing this visit to a human agent.
PASSED
[Case 5] Asks for a slot that is already full (14-16)
  route=human | reason=Requested slot 14-16 is full; offered 10-12, 12-14.
  agent_message=Sorry, the 14-16 slot is already full. Available slots are: 10-12, 12-14. Passing to a human agent to confirm.
  extracted={"intent": "reschedule", "problem": null, "landmark": null, "slot": "14-16", "slot_certainty": "confirmed", "urgent": false, "opt_out": false, "question": null, "language": "en"}
PASSED
[Case 6] Reports a burning smell from the appliance
  route=human | reason=Urgent safety issue reported; escalated to human.
  agent_message=Please switch off the appliance immediately if it is safe to do so. I am escalating this to a human agent right away.
  extracted={"intent": "unclear", "problem": "burning smell", "landmark": null, "slot": null, "slot_certainty": "none", "urgent": true, "opt_out": false, "question": null, "language": "en"}
PASSED
[Case 7] Asks How much will the repair cost?
  route=human | reason=Question not fully answerable from FAQ/price list; sent to human.
  agent_message=We can’t provide a total repair cost until a technician inspects the appliance. The inspection/visit fee starts at Rs 199 (e.g., Rs 199 for microwave or water purifier, Rs 249 for washing machine, refrigerator, geyser, Rs 299 for AC). A human agent will confirm the full cost after inspection. I am passing this to a human agent to confirm.
  extracted={"intent": "question", "problem": null, "landmark": null, "slot": null, "slot_certainty": "none", "urgent": false, "opt_out": false, "question": "How much will the repair cost?", "language": "en"}
PASSED
[Case 8] Says Do not call me again
  route=dnd | reason=Customer opted out (DND set); human should review the visit.
  agent_message=Understood. I have marked you as Do Not Call and stopped further calls.
  extracted={"intent": "opt_out", "problem": null, "landmark": null, "slot": null, "slot_certainty": "none", "urgent": false, "opt_out": true, "question": null, "language": "en"}
PASSED
tests/test_cases.py::test_scheduler_waiting_list_and_reserved_slots PASSED
tests/test_cases.py::test_double_booking_prevented PASSED

======================== 10 passed in 79.39s (0:01:19) ========================
```

## 2. PostgreSQL Table Schema (`app/db/schema.sql`)

Tables: `customers` (with `dnd`), `technicians`, `visits`, `waiting_list`, `call_responses`, `schedule`:

```sql
CREATE TABLE IF NOT EXISTS schedule (
    id SERIAL PRIMARY KEY,
    visit_id INT NOT NULL UNIQUE REFERENCES visits(id),
    technician_id INT NOT NULL REFERENCES technicians(id),
    visit_date DATE NOT NULL,
    slot TEXT NOT NULL CHECK (slot IN ('10-12', '12-14', '14-16', '16-18')),
    reason TEXT NOT NULL,
    -- Prevents two visits from ever taking the same technician slot.
    UNIQUE (technician_id, visit_date, slot)
);
```

## 3. Tomorrow's Schedule SQL Query & Real Output

```sql
SELECT t.name, s.slot, c.name AS customer, s.reason
FROM schedule s
JOIN technicians t ON t.id = s.technician_id
JOIN visits v ON v.id = s.visit_id
JOIN customers c ON c.id = v.customer_id
WHERE s.visit_date = CURRENT_DATE + 1
ORDER BY t.name, s.slot;
```

```text
  Amit   | 10-12 | Rohan Sharma    | Confirmed by customer
  Amit   | 12-14 | Ananya Iyer     | Confirmed by customer
  Amit   | 16-18 | Kavita Desai    | Confirmed by customer
  Ravi   | 10-12 | Karan Mehta     | Rescheduled slot available
  Ravi   | 12-14 | Deepak Kumar    | Filled freed slot 12-14 from waiting list (#1)
  Ravi   | 14-16 | Pooja Singh     | Filled freed slot 14-16 from waiting list (#2)
  Sanjay | 12-14 | Rahul Kulkarni  | Filled freed slot 12-14 from waiting list (#3)
  Sanjay | 14-16 | Sneha Patel     | Filled freed slot 14-16 from waiting list (#4)
```

*(Slot totals: `10-12` = 2 scheduled + 1 held for Priya; `12-14` = 1 confirmed + 2 waiting list; `14-16` = 2 waiting list + 1 held for Arjun; `16-18` = 1 confirmed + 2 held for Meera & Siddharth.)*

## 4. MongoDB Sample Document & Handoff Query

### One saved document (`transcripts`, visit 7)

```json
{
  "visit_id": 7,
  "customer_name": "Arjun Reddy",
  "messages": [
    {
      "role": "agent",
      "text": "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule."
    },
    {
      "role": "customer",
      "text": "[keypress:1]"
    },
    {
      "role": "agent",
      "text": "Thank you. Your visit is confirmed. Please share the problem, landmark, and preferred slot."
    },
    {
      "role": "customer",
      "text": "Burning smell from washing machine"
    },
    {
      "role": "agent",
      "text": "Please switch off the appliance immediately if it is safe to do so. I am escalating this to a human agent right away."
    }
  ],
  "created_at": "2026-12-27 08:05:13.129000"
}
```

### Handoff query

```js
db.decision_logs.find({ route: "human" })
```

Real output (8 documents):

```json
[
  {
    "visit_id": 2,
    "customer_name": "Priya Nair",
    "route": "human",
    "reason": "No answer after 1 retry; slot kept for human follow-up.",
    "details": {},
    "created_at": "2026-12-27 08:05:03.805000"
  },
  {
    "visit_id": 7,
    "customer_name": "Arjun Reddy",
    "route": "human",
    "reason": "Urgent safety issue reported; escalated to human.",
    "details": {},
    "created_at": "2026-12-27 08:05:13.172000"
  },
  {
    "visit_id": 8,
    "customer_name": "Meera Joshi",
    "route": "human",
    "reason": "Question not fully answerable from FAQ/price list; sent to human.",
    "details": {},
    "created_at": "2026-12-27 08:05:35.067000"
  },
  {
    "visit_id": 9,
    "customer_name": "Siddharth Rao",
    "route": "human",
    "reason": "Customer opted out (DND set); human should review the visit.",
    "details": {},
    "created_at": "2026-12-27 08:05:39.795000"
  },
  {
    "visit_id": 2,
    "customer_name": "Priya Nair",
    "route": "human",
    "reason": "Slot 10-12 held for human follow-up; not given to waiting list.",
    "details": {},
    "created_at": "2026-12-27 08:05:44.863000"
  },
  {
    "visit_id": 7,
    "customer_name": "Arjun Reddy",
    "route": "human",
    "reason": "Slot 14-16 held for human follow-up; not given to waiting list.",
    "details": {},
    "created_at": "2026-12-27 08:05:44.947000"
  },
  {
    "visit_id": 8,
    "customer_name": "Meera Joshi",
    "route": "human",
    "reason": "Slot 16-18 held for human follow-up; not given to waiting list.",
    "details": {},
    "created_at": "2026-12-27 08:05:44.963000"
  },
  {
    "visit_id": 9,
    "customer_name": "Siddharth Rao",
    "route": "human",
    "reason": "Customer opted out (DND); slot 16-18 held for human review.",
    "details": {},
    "created_at": "2026-12-27 08:05:44.976000"
  }
]
```

## 5. Failed LangSmith Trace Run (Env Override Only, `.env` Untouched)

Command: set `GROQ_MODEL="invalid-groq-model-for-trace-test"` and `GEMINI_MODEL="invalid-gemini-model-for-trace-test"` for that one shell call, then ran `python -m app.main --case 3`.

```text
LLM extraction failed for visit 3: NotFoundError
Seeded 3 technicians, 14 customers, 10 visits for 2026-12-28, and 4 waiting-list entries. Cleared MongoDB collections.
Case 3: Presses 1 then says I will not be home
Route: human | Reason: Both LLM providers failed (NotFoundError); sent to human.
  agent: Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
  customer: [keypress:1]
  agent: Thank you. Your visit is confirmed. Please share the problem, landmark, and preferred slot.
  customer: Actually, I will not be home
  agent: Sorry, I am having trouble understanding right now. Connecting you to a human agent.
```

## 6. JSONL Sample Validation

```text
Validated 10/10 JSONL examples against CustomerReply.
```
