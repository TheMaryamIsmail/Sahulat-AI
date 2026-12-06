# One-Page Project Synopsis — Sahulat AI Concierge (FemHack 2026)

## 1. Problem Statement
Pakistani households juggle separate apps, phone calls, and unclear pricing for everyday home repairs, healthcare appointments, and policy/refund queries. Language barriers (English vs. Roman Urdu) and lack of transparent verification or payment safeguards cause friction and drop-offs.

## 2. Target Audience
Urban households in Karachi (e.g., DHA, Clifton, Gulshan-e-Iqbal, PECHS, North Nazimabad) booking verified home services and medical visits in English or Roman Urdu.

## 3. Technical Approach (Option 4 + Justified Hybrid ML)
- **Data Cleaning Pipeline:** Standardizes messy area names, payment methods (`jazz cash` -> `JazzCash`), text amounts (`1500 PKR`), mixed dates, duplicate IDs, and out-of-range prices.
- **Multi-Agent Architecture:** An **Orchestrator Agent** detects language/intent, updates persistent user memory (area, preferences, cumulative spend), and routes requests across three specialists: **Home Services Agent**, **Health Appointments Agent**, and **Policy & Support Agent** (grounded in `sahulat_policies_faq.md`).
- **Guardrails & Hybrid ML:** Enforces explicit user confirmation before any booking or wallet charge, blocks session spending above PKR 15,000, redacts PII (phone, email, CNIC, card) from logs, refuses unsafe/adversarial prompts, and runs a Random Forest fraud risk scorer (trained on `payments.csv`, evaluated via held-out PR-AUC) before wallet charges.
- **Persistence & Observability:** SQLite stores memory, bookings, chat history, and agent/tool traces across app restarts.

## 4. Success Criteria
- >= 90% pass rate on the 10-scenario evaluation suite (happy paths, missing info, memory persistence, guardrails, adversarial prompts).
- Zero PII leaks in `logs/sahulat_trace.jsonl` and `trace_logs`.
