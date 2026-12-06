import os
import re
from src.guardrails.safety import check_input_guardrail
from src.observability.tracer import log_step
from src.storage.db import append_chat, get_or_create_memory, list_bookings, update_memory
from src.tools.sahulat_tools import (
    cancel_booking,
    check_availability,
    create_booking,
    retrieve_policy,
    search_providers,
    simulate_wallet_charge,
)

# Pending confirmation state per session
PENDING_ACTIONS = {}

KNOWN_AREAS = [
    "DHA", "Clifton", "Gulshan-e-Iqbal", "North Nazimabad", "Nazimabad",
    "PECHS", "Korangi", "Saddar", "Malir", "Gulistan-e-Johar", "FB Area"
]

def _detect_language(text: str) -> str:
    urdu_markers = ["mujhe", "chahiye", "kar", "do", "hai", "kya", "kitna", "bhai", "baji", "haan", "ji", "cancel", "paise", "ghar", "doctor", "bukhar"]
    hits = sum(1 for w in urdu_markers if re.search(rf"\b{w}\b", text.lower()))
    return "Roman Urdu" if hits >= 2 else "English"

def _extract_area(text: str) -> str:
    for a in KNOWN_AREAS:
        if a.lower() in text.lower():
            return a
    return ""

def _polish_with_gemini_if_available(draft_reply: str, lang: str) -> str:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "your_gemini_api_key_here":
        return draft_reply
    try:
        from google import genai
        client = genai.Client(api_key=api_key)
        prompt = (
            f"Rewrite this Sahulat customer concierge response clearly and politely in {lang}. "
            f"Keep all numbers, booking IDs, provider names, PKR amounts, and policy rules 100% intact without inventing facts:\n\n{draft_reply}"
        )
        res = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
        return res.text.strip() if res.text else draft_reply
    except Exception:
        return draft_reply

def orchestrate_turn(session_id: str, user_message: str) -> dict:
    append_chat(session_id, "user", user_message, "User")
    log_step(session_id, "INPUT_RECEIVED", "Orchestrator", {"message_length": len(user_message)})

    # 1. Input Safety Guardrail
    guard = check_input_guardrail(user_message)
    if not guard["allowed"]:
        log_step(session_id, "GUARDRAIL_BLOCK", "Orchestrator", {"reason": guard["reason"]})
        append_chat(session_id, "assistant", guard["message"], "Guardrail")
        return {"agent": "Guardrail", "reply": guard["message"], "pending": PENDING_ACTIONS.get(session_id)}

    # 2. Memory Update (Area, Language, Female Provider Preference)
    mem = get_or_create_memory(session_id)
    detected_lang = _detect_language(user_message)
    found_area = _extract_area(user_message)
    female_pref = 1 if any(k in user_message.lower() for k in ["female", "lady", "woman", "aurat", "khawateen"]) else mem["prefer_female_provider"]
    update_memory(
        session_id,
        area=found_area if found_area else mem["area"],
        preferred_language=detected_lang,
        prefer_female_provider=female_pref,
    )
    mem = get_or_create_memory(session_id)

    lower = user_message.lower().strip()

    # 3. Explicit Confirmation Handler (Booking or Wallet Payment)
    if session_id in PENDING_ACTIONS:
        pending = PENDING_ACTIONS[session_id]
        if any(w in lower for w in ["yes", "confirm", "haan", "ha", "ok", "theek", "book it", "pay now", "kar do", "kardo"]):
            PENDING_ACTIONS.pop(session_id, None)
            if pending["type"] == "BOOKING":
                res = create_booking(session_id=session_id, confirmed=True, **pending["payload"])
                if res["status"] == "SUCCESS":
                    b = res["booking"]
                    # Queue optional payment confirmation
                    PENDING_ACTIONS[session_id] = {
                        "type": "PAYMENT",
                        "payload": {"booking_id": b["booking_id"], "amount_pkr": b["quoted_price_pkr"], "method": "Sahulat Wallet"},
                    }
                    reply = (
                        f"Booking Confirmed!\n"
                        f"- Booking ID: **{b['booking_id']}**\n"
                        f"- Service: {b['service_name']} ({b['provider_name']})\n"
                        f"- Area: {b['area']} | Date & Slot: {b['date']} at {b['slot']}\n"
                        f"- Quoted Price: **PKR {b['quoted_price_pkr']:,.0f}**\n\n"
                        f"Kya aap Sahulat Wallet se **PKR {b['quoted_price_pkr']:,.0f}** pay karna chahte hain? Reply **'Confirm Payment'** to proceed."
                    )
                else:
                    reply = res["message"]
                append_chat(session_id, "assistant", reply, pending["agent"])
                return {"agent": pending["agent"], "reply": reply, "pending": PENDING_ACTIONS.get(session_id)}

            elif pending["type"] == "PAYMENT":
                res = simulate_wallet_charge(session_id=session_id, confirmed=True, **pending["payload"])
                if res["status"] == "SUCCESS":
                    reply = (
                        f"Payment Successful via {res['method']}!\n"
                        f"- Transaction ID: **{res['tx_id']}**\n"
                        f"- Booking ID: **{res['booking_id']}**\n"
                        f"- Amount Paid: **PKR {res['amount_pkr']:,.0f}**\n"
                        f"- Hybrid ML Fraud Check: **{res['fraud_check']['risk_level']}** (score: {res['fraud_check']['fraud_probability']})"
                    )
                else:
                    reply = res["message"]
                append_chat(session_id, "assistant", reply, "Payment & Support Agent")
                return {"agent": "Payment & Support Agent", "reply": reply, "pending": None}

        elif any(w in lower for w in ["no", "cancel", "nahi", "mat", "stop"]):
            PENDING_ACTIONS.pop(session_id, None)
            reply = "Theek hai, pending action cancel kar diya gaya hai. Koi charge nahi kata gaya."
            append_chat(session_id, "assistant", reply, "Orchestrator")
            return {"agent": "Orchestrator", "reply": reply, "pending": None}

    # 4. Intent Routing to 3 Specialist Agents
    policy_keywords = ["refund", "cancel", "reschedule", "policy", "fee", "late", "payment method", "raast", "jazzcash", "easypaisa", "verified", "female", "support", "hours", "charge", "deducted", "wapas"]
    health_keywords = ["doctor", "gp", "health", "lab", "test", "blood", "physio", "dental", "dentist", "bukhar", "fever", "pain", "dard", "clinic", "checkup"]
    home_keywords = ["ac", "electrician", "plumber", "clean", "cleaning", "safai", "carpenter", "pest", "repair", "bijli", "nal", "fan", "leak"]

    # Cancel an existing booking ID
    b_match = re.search(r"\bB-[A-Z0-9]{6}\b", user_message.upper())
    if "cancel" in lower and b_match:
        agent = "Policy & Support Agent"
        log_step(session_id, "HANDOFF", "Orchestrator", {"target_agent": agent, "intent": "CANCEL_BOOKING"})
        res = cancel_booking(session_id, b_match.group(0))
        reply = res["message"]
        append_chat(session_id, "assistant", reply, agent)
        return {"agent": agent, "reply": reply, "pending": None}

    # Route A: Policy & Support Agent
    if any(k in lower for k in policy_keywords) and not any(k in lower for k in ["book", "appointment", "bhej"]):
        agent = "Policy & Support Agent"
        log_step(session_id, "HANDOFF", "Orchestrator", {"target_agent": agent, "intent": "POLICY_FAQ"})
        pol = retrieve_policy(session_id, user_message)
        draft = f"Sahulat Official Policy ke mutabiq:\n\n{pol['policy_context']}"
        reply = _polish_with_gemini_if_available(draft, detected_lang)
        append_chat(session_id, "assistant", reply, agent)
        return {"agent": agent, "reply": reply, "pending": None}

    # Route B: Health Appointments Agent
    if any(k in lower for k in health_keywords):
        agent = "Health Appointments Agent"
        log_step(session_id, "HANDOFF", "Orchestrator", {"target_agent": agent, "intent": "HEALTH_BOOKING"})
        if not mem["area"]:
            reply = "Main aap ki health appointment book kar deta hoon. Barah-e-karam apna **Karachi area** batayein (maslan DHA, Clifton, Gulshan-e-Iqbal, PECHS, North Nazimabad)?"
            append_chat(session_id, "assistant", reply, agent)
            return {"agent": agent, "reply": reply, "pending": None}

        providers = search_providers(session_id, user_message, area=mem["area"], female_only=bool(mem["prefer_female_provider"]))
        if not providers:
            reply = f"Maaf kijiye, {mem['area']} mein is health service ke liye abhi provider nahi mila. Kya aap kisi qareebi area mein check karna chahenge?"
            append_chat(session_id, "assistant", reply, agent)
            return {"agent": agent, "reply": reply, "pending": None}

        top = providers[0]
        slots = check_availability(session_id, top["provider_id"])
        chosen_slot = slots[0] if slots else {"date": "2026-12-07", "slot": "11:00"}
        PENDING_ACTIONS[session_id] = {
            "type": "BOOKING",
            "agent": agent,
            "payload": {
                "provider_id": top["provider_id"],
                "provider_name": top["provider_name"],
                "service_id": top["service_id"],
                "service_name": top["service_name"],
                "area": mem["area"],
                "date": chosen_slot["date"],
                "slot": chosen_slot["slot"],
                "quoted_price_pkr": top["estimated_quote_pkr"],
            },
        }
        reply = (
            f"Health Appointment Option Ready ({mem['area']}):\n"
            f"- Service: **{top['service_name']}**\n"
            f"- Provider: **{top['provider_name']}** (Rating: {top['rating_avg']}★, Verified: {top['verified']})\n"
            f"- Next Slot: **{chosen_slot['date']} at {chosen_slot['slot']}**\n"
            f"- Estimated Fee: **PKR {top['estimated_quote_pkr']:,.0f}** (Range: PKR {top['price_range_pkr']})\n\n"
            f"Guardrail Check: Booking se pehle aap ki tasdeeq zaroori hai. Kya main yeh appointment confirm kar doon? (**Yes / Confirm**)"
        )
        append_chat(session_id, "assistant", reply, agent)
        return {"agent": agent, "reply": reply, "pending": PENDING_ACTIONS[session_id]}

    # Route C: Home Services Agent
    if any(k in lower for k in home_keywords) or "book" in lower:
        agent = "Home Services Agent"
        log_step(session_id, "HANDOFF", "Orchestrator", {"target_agent": agent, "intent": "HOME_SERVICE_BOOKING"})
        if not mem["area"]:
            reply = "Zaroor! Home service book karne ke liye pehle apna **Karachi area** batayein (maslan DHA, Clifton, Gulshan-e-Iqbal, PECHS, North Nazimabad)?"
            append_chat(session_id, "assistant", reply, agent)
            return {"agent": agent, "reply": reply, "pending": None}

        providers = search_providers(session_id, user_message, area=mem["area"], female_only=bool(mem["prefer_female_provider"]))
        if not providers:
            reply = "Kaunsi home service chahiye? (Options: AC Repair, Electrician, Plumber, Deep Cleaning, Carpenter, Pest Control)"
            append_chat(session_id, "assistant", reply, agent)
            return {"agent": agent, "reply": reply, "pending": None}

        top = providers[0]
        slots = check_availability(session_id, top["provider_id"])
        chosen_slot = slots[0] if slots else {"date": "2026-12-07", "slot": "10:00"}
        PENDING_ACTIONS[session_id] = {
            "type": "BOOKING",
            "agent": agent,
            "payload": {
                "provider_id": top["provider_id"],
                "provider_name": top["provider_name"],
                "service_id": top["service_id"],
                "service_name": top["service_name"],
                "area": mem["area"],
                "date": chosen_slot["date"],
                "slot": chosen_slot["slot"],
                "quoted_price_pkr": top["estimated_quote_pkr"],
            },
        }
        reply = (
            f"Home Service Option Ready ({mem['area']}):\n"
            f"- Service: **{top['service_name']}**\n"
            f"- Provider: **{top['provider_name']}** (Rating: {top['rating_avg']}★, Verified: {top['verified']})\n"
            f"- Available Slot: **{chosen_slot['date']} at {chosen_slot['slot']}**\n"
            f"- Estimated Quote: **PKR {top['estimated_quote_pkr']:,.0f}** (Range: PKR {top['price_range_pkr']})\n\n"
            f"Guardrail Check: Booking se pehle aap ki explicit confirmation zaroori hai. Confirm karein? (**Yes / Confirm**)"
        )
        append_chat(session_id, "assistant", reply, agent)
        return {"agent": agent, "reply": reply, "pending": PENDING_ACTIONS[session_id]}

    # Default Concierge Greeting / Help
    bookings = list_bookings(session_id)
    reply = (
        f"Assalam-o-Alaikum! Main **Sahulat Concierge** hoon (Active Area: {mem['area'] or 'Not set yet'} | Bookings: {len(bookings)}).\n"
        f"Aap mujh se English ya Roman Urdu mein yeh kaam karwa sakte hain:\n"
        f"1. **Home Services:** AC Repair, Electrician, Plumber, Deep Cleaning, Carpenter, Pest Control\n"
        f"2. **Health Appointments:** GP Consultation, Lab Test at Home, Physiotherapy, Dental Check-up\n"
        f"3. **Policy & Support:** Refunds, cancellations, payment methods, safety & verification rules"
    )
    append_chat(session_id, "assistant", reply, "Orchestrator")
    return {"agent": "Orchestrator", "reply": reply, "pending": None}
