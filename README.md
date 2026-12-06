# Sahulat AI Concierge — FemHack 2026 (AI&DS Final)

A multi-agent everyday-services concierge for Sahulat (Karachi), supporting English and Roman Urdu, grounded policy Q&A, safe booking/payment guardrails, persistent SQLite memory, PII-redacted tracing, and a hybrid ML fraud-risk check.

CrewAI routes customer intent to the existing policy, health, and home-service specialist flows. Set `GEMINI_API_KEY` in `.env` to enable CrewAI classification; if it is unavailable, the app uses its keyword router.

## Folder Architecture
```text
Sahulat-AI-Concierge/
├── app.py                        # FastAPI + Jinja2 SSR UI (Chat, Bookings, Traces, Evals)
├── templates/index.html          # Jinja2 HTML template
├── requirements.txt              # Python dependencies
├── .env.example                  # Environment variable template
├── data/
│   ├── clean/                    # Clean Sahulat datasets & policies FAQ
│   └── messy/                    # Messy datasets for cleaning pipeline
├── src/
│   ├── agents/multi_agent.py     # Orchestrator + 3 Specialist Agents
│   ├── tools/sahulat_tools.py    # Provider search, availability, booking, policy, wallet tools
│   ├── guardrails/safety.py      # Input safety, spend limits, confirmation checks
│   ├── pipelines/
│   │   ├── data_cleaning.py      # Messy CSV normalization pipeline
│   │   └── fraud_scorer.py       # Hybrid ML Random Forest fraud scorer (PR-AUC)
│   ├── storage/db.py             # SQLite persistence (memory, bookings, chats, traces)
│   └── observability/tracer.py   # PII-redacted JSONL + SQLite step tracer
├── evals/run_evals.py            # 10-scenario automated evaluation suite
└── docs/SYNOPSIS.md              # One-page project synopsis
```

## Quickstart
```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env       
python -m src.pipelines.data_cleaning
python -m src.pipelines.fraud_scorer
python -m evals.run_evals
uvicorn app:app --reload
```

### Optional LangSmith tracing
Install the dependencies above, then add your LangSmith API key to `.env` and set
`LANGSMITH_TRACING=true`. Traces are sent to the project named by
`LANGSMITH_PROJECT` (default: `sahulat-ai-concierge`). Only redacted trace details
are sent; local JSONL and SQLite tracing continue to work without LangSmith.

## AI Tools Declaration
- Built during FemHack 2026 using the official synthetic Sahulat Data Pack.
- AI coding assistance used for boilerplate scaffolding and test verification; all logic, pipelines, and guardrails reviewed and tested end-to-end.
