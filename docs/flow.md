# Agent Flow Diagram

All three agents are built with **LangGraph** across two graphs:

1. **Call Graph (`app/graph/call_graph.py`)** runs once per booked visit (Calling Agent + Detail Agent + RAG + MongoDB logging).
2. **Schedule Graph (`app/graph/schedule_graph.py`)** runs once after all calls finish (Decision Agent), so it can see every freed slot before filling from the waiting list.

```mermaid
flowchart TD
    subgraph G1["Call Graph (per visit)"]
        S((Start)) --> Call["Calling Agent<br/>(Press 1 / 2 / 3)"]
        Call -->|"1 confirm / 3 reschedule"| Detail["Detail Agent<br/>(Groq -> Gemini fallback)"]
        Call -->|"2 cancel (free slot)"| Log["MongoDB Log Node"]
        Call -->|"no answer (1 retry) /<br/>invalid key (2 repeats)"| Log

        Detail -->|"LLM error (both fail)"| Human["Human Handoff<br/>(route=human)"]
        Detail -->|"urgent safety hazard"| Advise["Warn: switch off if safe"] --> Human
        Detail -->|"opt-out (DND)"| DND["Set customers.dnd=true"] --> Human
        Detail -->|"question?"| RAG["RAG: E5-small + ChromaDB<br/>(top 3 + answerable check)"]
        RAG -->|"answerable=false"| Human
        Detail -->|"contradicts press 1 /<br/>tentative slot"| Clarify{"Asked once?"}
        Clarify -->|No| Detail
        Clarify -->|Yes| Human
        Detail -->|"requested slot full"| Offer["Offer free slots"] --> Human
        Detail -->|"valid details"| Log
        Human --> Log
        Log --> E1((End))
    end

    subgraph G2["Schedule Graph (after all calls)"]
        S2((Start)) --> Sched["Decision Agent<br/>(Deterministic Python Rules)"]
        Sched --> K["1. Keep confirmed visits"]
        K --> R["2. Place reschedules if slot free"]
        R --> H["3. Hold human & DND slots<br/>(do not give to waitlist)"]
        H --> W["4. Fill cancelled slots from waiting list"]
        W --> DB[("PostgreSQL schedule<br/>UNIQUE(tech, date, slot)")]
        W --> ML[("MongoDB decision_logs<br/>(one-line reason per choice)")]
        DB --> E2((End))
        ML --> E2
    end
```
