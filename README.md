# Sahulat AI Concierge — FemHack 2026 (AI&DS Final)

A multi-agent everyday-services concierge for Sahulat (Karachi), supporting English and Roman Urdu, grounded policy Q&A, safe booking/payment guardrails, persistent SQLite memory, PII-redacted tracing, and a hybrid ML fraud-risk check.

CrewAI routes customer intent to the existing policy, health, and home-service specialist flows. Set `GEMINI_API_KEY` in `.env` to enable CrewAI classification; if it is unavailable, the app uses its keyword router.

## Folder Architecture

SQLite database file: [`data/sahulat.db`](https://github.com/TheMaryamIsmail/Sahulat-AI/blob/main/data/sahulat.db). GitHub stores the file but does not display its tables; open it in VS Code with a SQLite viewer to inspect records.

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

## System architecture

```mermaid
flowchart LR
    U[Customer] --> UI[FastAPI app and Jinja2 UI]
    UI --> SAFE[Input safety guardrail]
    SAFE --> ROUTER[CrewAI intent router]
    ROUTER -->|No Gemini key or routing error| FALLBACK[Keyword routing fallback]
    FALLBACK --> ROUTES
    ROUTER --> ROUTES{Specialist route}
    ROUTES --> HOME[Home services flow]
    ROUTES --> HEALTH[Health appointments flow]
    ROUTES --> POLICY[Policy and support flow]
    HOME --> TOOLS[Provider, availability, booking tools]
    HEALTH --> TOOLS
    POLICY --> FAQ[Policy FAQ retrieval]
    TOOLS --> CONFIRM[Explicit booking/payment confirmation]
    CONFIRM --> SPEND[Spend and fraud guardrails]
    SPEND --> DB[(SQLite: memory, chats, bookings, traces)]
    DB --> UI
    ROUTER -. Optional Gemini classification .-> GEMINI[Gemini API]
    ROUTES --> TRACE[PII-redacted tracing]
    TOOLS --> TRACE
    TRACE --> LOCAL[JSONL log and SQLite trace table]
    TRACE -. Optional .-> LANGSMITH[LangSmith]
```

## Data and model pipeline

```mermaid
flowchart LR
    RAW[Messy synthetic CSV files] --> CLEAN[Data cleaning pipeline]
    CLEAN --> DATA[Clean customers, bookings, payments]
    DATA --> TRAIN[Fraud model training]
    TRAIN --> MODEL[Random Forest model artifact]
    PAY[Wallet payment request] --> FEATURES[Payment risk features]
    MODEL --> SCORE[Fraud risk score]
    FEATURES --> SCORE
    SCORE --> DECISION{Risk level}
    DECISION -->|Low or medium| PAID[Mark booking paid]
    DECISION -->|High| HOLD[Hold for manual verification]
    EVAL[10-scenario evaluation] --> REPORT[Evaluation report]
```

**Request flow:** FastAPI receives the chat message, checks safety, and asks CrewAI to classify the intent. The chosen specialist uses the service tools or policy FAQ. Booking and payment actions require explicit confirmation and pass spend/fraud checks before SQLite is updated. Traces are redacted before local or optional LangSmith logging.

**Data flow:** Run the cleaning pipeline to normalize the supplied synthetic data, train the fraud model from clean payment data, then run the evaluation scenarios. Wallet payments use the saved model to score risk before marking a booking paid.

## Deploy on Railway with persistent SQLite

1. Create a Railway project from this GitHub repository. Railway builds the included `Dockerfile`.
2. In the app service settings, add a persistent volume mounted at `/data`.
3. Add the variable `DB_PATH=/data/sahulat.db`. On first startup, the app copies the included `data/sahulat.db` into the empty volume. Later restarts keep using the volume database and do not overwrite it.
4. Add `GEMINI_API_KEY` and optional LangSmith variables in Railway's Variables settings. Do not put API secrets in GitHub.
5. Keep one app instance when using SQLite, since all app workers should write to the same database file.

Railway volumes persist across deploys and restarts. The volume must be mounted at `/data` for the `DB_PATH` setting above to work.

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
