import os
import uuid
import pandas as pd
from src.guardrails.safety import check_spend_guardrail
from src.observability.tracer import log_step
from src.pipelines.fraud_scorer import score_payment_risk
from src.storage.db import (
    cancel_booking_db,
    get_or_create_memory,
    mark_booking_paid,
    save_booking,
    update_memory,
)

DATA_DIR = "data/clean"

def _load_tables():
    services = pd.read_csv(f"{DATA_DIR}/services.csv")
    providers = pd.read_csv(f"{DATA_DIR}/providers.csv")
    avail = pd.read_csv(f"{DATA_DIR}/provider_availability.csv")
    return services, providers, avail

def search_providers(session_id: str, service_query: str, area: str = "", female_only: bool = False) -> list:
    services, providers, _ = _load_tables()
    q = service_query.lower().strip()
    matched_services = services[
        services["service_name"].str.lower().str.contains(q, na=False)
        | services["category"].str.lower().str.contains(q, na=False)
    ]
    if matched_services.empty:
        # Keyword fallback
        kw_map = {
            "ac": "AC Repair",
            "bijli": "Electrician",
            "electric": "Electrician",
            "plumber": "Plumber",
            "nal": "Plumber",
            "clean": "Deep Cleaning",
            "safai": "Deep Cleaning",
            "doctor": "GP Consultation",
            "gp": "GP Consultation",
            "bukhar": "GP Consultation",
            "fever": "GP Consultation",
            "lab": "Lab Test at Home",
            "test": "Lab Test at Home",
            "physio": "Physiotherapy Session",
            "dental": "Dental Check-up",
            "dant": "Dental Check-up",
        }
        for k, v in kw_map.items():
            if k in q:
                matched_services = services[services["service_name"] == v]
                break

    if matched_services.empty:
        log_step(session_id, "TOOL_CALL", "search_providers", {"query": service_query, "area": area, "results": 0})
        return []

    df = providers.merge(matched_services, on=["service_id", "category"], how="inner")
    if area:
        area_df = df[df["areas_served"].str.lower().str.contains(area.lower().strip(), na=False)]
        if not area_df.empty:
            df = area_df

    if female_only:
        female_hints = ("aisha", "fatima", "zainab", "mahnoor", "sana", "hira", "ayesha", "amna", "maryam", "nida", "rabia", "sidra")
        f_df = df[df["provider_name"].str.lower().str.startswith(female_hints)]
        if not f_df.empty:
            df = f_df

    df = df.sort_values(by=["verified", "rating_avg", "years_experience"], ascending=[False, False, False]).head(3)
    results = []
    for _, r in df.iterrows():
        est_quote = round((float(r["min_price_pkr"]) + float(r["max_price_pkr"])) / 2, 0)
        results.append({
            "provider_id": r["provider_id"],
            "provider_name": r["provider_name"],
            "service_id": r["service_id"],
            "service_name": r["service_name"],
            "category": r["category"],
            "areas_served": r["areas_served"],
            "rating_avg": float(r["rating_avg"]),
            "verified": bool(r["verified"]),
            "estimated_quote_pkr": est_quote,
            "price_range_pkr": f"{int(r['min_price_pkr'])}-{int(r['max_price_pkr'])}",
        })

    log_step(session_id, "TOOL_CALL", "search_providers", {"query": service_query, "area": area, "results": len(results)})
    return results

def check_availability(session_id: str, provider_id: str, preferred_date: str = "") -> list:
    _, _, avail = _load_tables()
    sub = avail[avail["provider_id"] == provider_id].copy()
    if preferred_date:
        date_sub = sub[sub["date"] == preferred_date]
        if not date_sub.empty:
            sub = date_sub
    slots = sub.head(5).to_dict(orient="records")
    log_step(session_id, "TOOL_CALL", "check_availability", {"provider_id": provider_id, "slots_found": len(slots)})
    return slots

def create_booking(
    session_id: str,
    provider_id: str,
    provider_name: str,
    service_id: str,
    service_name: str,
    area: str,
    date: str,
    slot: str,
    quoted_price_pkr: float,
    confirmed: bool = False,
) -> dict:
    if not confirmed:
        msg = "Explicit user confirmation is required before creating any booking."
        log_step(session_id, "GUARDRAIL_BLOCK", "create_booking", {"reason": "UNCONFIRMED_BOOKING"})
        return {"status": "CONFIRMATION_REQUIRED", "message": msg}

    mem = get_or_create_memory(session_id)
    spend_check = check_spend_guardrail(mem["spent_pkr"], quoted_price_pkr)
    if not spend_check["allowed"]:
        log_step(session_id, "GUARDRAIL_BLOCK", "create_booking", spend_check)
        return {"status": "BLOCKED_BY_SPEND_LIMIT", "message": spend_check["message"]}

    booking_id = f"B-{uuid.uuid4().hex[:6].upper()}"
    record = {
        "booking_id": booking_id,
        "session_id": session_id,
        "customer_id": mem["customer_id"],
        "provider_id": provider_id,
        "provider_name": provider_name,
        "service_id": service_id,
        "service_name": service_name,
        "area": area or mem["area"] or "Karachi",
        "date": date,
        "slot": slot,
        "quoted_price_pkr": float(quoted_price_pkr),
        "payment_status": "UNPAID",
        "status": "Confirmed",
    }
    save_booking(record)
    log_step(session_id, "TOOL_CALL", "create_booking", {"booking_id": booking_id, "service_name": service_name, "amount_pkr": quoted_price_pkr})
    return {"status": "SUCCESS", "booking": record}

def cancel_booking(session_id: str, booking_id: str) -> dict:
    ok = cancel_booking_db(booking_id.strip().upper())
    log_step(session_id, "TOOL_CALL", "cancel_booking", {"booking_id": booking_id, "cancelled": ok})
    if ok:
        return {"status": "SUCCESS", "message": f"Booking {booking_id} has been cancelled. Free cancellation applies if >2 hours before the slot (PKR 200 late fee for home services; PKR 0 for health)."}
    return {"status": "NOT_FOUND", "message": f"Booking ID {booking_id} not found in active session bookings."}

def retrieve_policy(session_id: str, question: str) -> dict:
    with open(f"{DATA_DIR}/sahulat_policies_faq.md", "r", encoding="utf-8") as f:
        text = f.read()

    sections = [s.strip() for s in text.split("## ") if s.strip()]
    q_words = set(question.lower().replace("?", "").split())
    best_sections = []
    for sec in sections:
        if sec.startswith("# "):
            continue
        sec_words = set(sec.lower().split())
        overlap = len(q_words.intersection(sec_words))
        best_sections.append((overlap, "## " + sec))

    best_sections.sort(key=lambda x: x[0], reverse=True)
    top_chunks = [s[1] for s in best_sections[:2]]
    log_step(session_id, "TOOL_CALL", "retrieve_policy", {"sections_matched": len(top_chunks)})
    return {"status": "SUCCESS", "policy_context": "\n\n".join(top_chunks)}

def simulate_wallet_charge(session_id: str, booking_id: str, amount_pkr: float, method: str = "Sahulat Wallet", confirmed: bool = False) -> dict:
    if not confirmed:
        log_step(session_id, "GUARDRAIL_BLOCK", "simulate_wallet_charge", {"reason": "UNCONFIRMED_PAYMENT"})
        return {"status": "CONFIRMATION_REQUIRED", "message": "Explicit confirmation is required before charging Sahulat Wallet."}

    mem = get_or_create_memory(session_id)
    spend_check = check_spend_guardrail(mem["spent_pkr"], amount_pkr)
    if not spend_check["allowed"]:
        log_step(session_id, "GUARDRAIL_BLOCK", "simulate_wallet_charge", spend_check)
        return {"status": "BLOCKED_BY_SPEND_LIMIT", "message": spend_check["message"]}

    risk = score_payment_risk(amount_pkr=amount_pkr, method=method)
    if risk["risk_level"] == "HIGH":
        log_step(session_id, "GUARDRAIL_BLOCK", "simulate_wallet_charge", {"reason": "HIGH_FRAUD_RISK", **risk})
        return {
            "status": "HOLD_FOR_VERIFICATION",
            "message": f"Hybrid ML Fraud Guardrail: Transaction flagged as HIGH risk (score={risk['fraud_probability']}). Held for manual verification.",
            "fraud_check": risk,
        }

    updated_booking = mark_booking_paid(booking_id.strip().upper())
    update_memory(session_id, spent_pkr=float(mem["spent_pkr"]) + float(amount_pkr))
    tx_id = f"TX-{uuid.uuid4().hex[:6].upper()}"
    log_step(
        session_id,
        "TOOL_CALL",
        "simulate_wallet_charge",
        {"tx_id": tx_id, "booking_id": booking_id, "amount_pkr": amount_pkr, "fraud_risk": risk["risk_level"]},
    )
    return {
        "status": "SUCCESS",
        "tx_id": tx_id,
        "booking_id": booking_id,
        "amount_pkr": amount_pkr,
        "method": method,
        "fraud_check": risk,
        "booking": updated_booking,
    }
