import json
import os
import uuid
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from dotenv import load_dotenv

load_dotenv()

from evals.run_evals import run_10_scenarios
from src.agents.multi_agent import orchestrate_turn
from src.pipelines.data_cleaning import run_cleaning_pipeline
from src.pipelines.fraud_scorer import train_fraud_model
from src.storage.db import get_chat_history, get_or_create_memory, get_traces, init_db, list_bookings

app = FastAPI(title="Sahulat AI Concierge — Jinja2 UI")
templates = Jinja2Templates(directory="templates")
init_db()

LATEST_STATUS = {}
LATEST_EVAL = {}


def _render_home(request: Request, session_id: str):
    init_db()
    mem = get_or_create_memory(session_id)
    history = get_chat_history(session_id)
    bookings = list_bookings()
    traces = get_traces(limit=35)

    eval_report = LATEST_EVAL.get(session_id)
    if not eval_report and os.path.exists("docs/eval_report.json"):
        try:
            with open("docs/eval_report.json", "r", encoding="utf-8") as f:
                eval_report = json.load(f)
        except Exception:
            eval_report = None

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "session_id": session_id,
            "mem": mem,
            "history": history,
            "bookings": bookings,
            "traces": traces,
            "status_message": LATEST_STATUS.pop(session_id, ""),
            "eval_report": eval_report,
        },
    )


@app.get("/", response_class=HTMLResponse)
async def home(request: Request, session_id: str = ""):
    sid = session_id.strip() or f"user-{uuid.uuid4().hex[:6]}"
    return _render_home(request, sid)


@app.post("/chat", response_class=HTMLResponse)
async def chat_turn(request: Request, session_id: str = Form(...), message: str = Form(...)):
    sid = session_id.strip() or f"user-{uuid.uuid4().hex[:6]}"
    if message.strip():
        orchestrate_turn(sid, message.strip())
    return _render_home(request, sid)


@app.post("/new-session")
async def new_session():
    new_sid = f"user-{uuid.uuid4().hex[:6]}"
    LATEST_STATUS[new_sid] = f"Started fresh session {new_sid}. Previous SQLite bookings & traces remain persisted."
    return RedirectResponse(url=f"/?session_id={new_sid}", status_code=303)


@app.post("/run-cleaning", response_class=HTMLResponse)
async def trigger_cleaning(request: Request, session_id: str = Form(...)):
    sid = session_id.strip() or f"user-{uuid.uuid4().hex[:6]}"
    stats = run_cleaning_pipeline("data")
    LATEST_STATUS[sid] = f"Data Cleaning Pipeline completed: {stats}"
    return _render_home(request, sid)


@app.post("/train-fraud", response_class=HTMLResponse)
async def trigger_fraud_train(request: Request, session_id: str = Form(...)):
    sid = session_id.strip() or f"user-{uuid.uuid4().hex[:6]}"
    metrics = train_fraud_model("data/clean")
    LATEST_STATUS[sid] = f"Hybrid ML Fraud Model trained — Held-out PR-AUC: {metrics['pr_auc']} (train={metrics['train_rows']}, test={metrics['test_rows']})"
    return _render_home(request, sid)


@app.post("/run-evals", response_class=HTMLResponse)
async def trigger_evals(request: Request, session_id: str = Form(...)):
    sid = session_id.strip() or f"user-{uuid.uuid4().hex[:6]}"
    report = run_10_scenarios()
    LATEST_EVAL[sid] = report
    LATEST_STATUS[sid] = f"10-Scenario Evaluation completed — Pass Rate: {report['pass_rate_pct']}% ({report['passed']}/{report['total_scenarios']})"
    return _render_home(request, sid)
