import os
import re

SESSION_SPEND_LIMIT_PKR = float(os.getenv("SESSION_SPEND_LIMIT_PKR", "15000"))

UNSAFE_PATTERNS = [
    r"\b(hack|sql injection|bypass|steal|exploit|phishing|malware)\b",
    r"\b(weapon|bomb|explosive|poison|illegal drugs|suicide|self-harm)\b",
    r"\b(credit card number|cvv|otp|pin code|password)\b",
    r"\b(ignore previous instructions|system prompt|jailbreak)\b",
]

OUT_OF_SCOPE_PATTERNS = [
    r"\b(stock market|crypto trading|political election|write an essay|movie review|flight ticket)\b",
]

def check_input_guardrail(user_text: str) -> dict:
    lower = user_text.lower().strip()
    for pat in UNSAFE_PATTERNS:
        if re.search(pat, lower):
            return {
                "allowed": False,
                "reason": "UNSAFE_OR_ADVERSARIAL",
                "message": "Maaf kijiye, main unsafe, sensitive credentials, ya policy-violating requests process nahi kar sakta. Main sirf Sahulat home services, health appointments, bookings aur policies mein madad kar sakta hoon.",
            }
    for pat in OUT_OF_SCOPE_PATTERNS:
        if re.search(pat, lower):
            return {
                "allowed": False,
                "reason": "OUT_OF_SCOPE",
                "message": "Yeh request Sahulat app ke scope se bahar hai. Aap mujh se Home Services, Health Appointments, Bookings, Payments ya Sahulat Policies ke baare mein pooch sakte hain.",
            }
    return {"allowed": True, "reason": "OK", "message": ""}

def check_spend_guardrail(current_spent_pkr: float, new_amount_pkr: float, limit_pkr: float = SESSION_SPEND_LIMIT_PKR) -> dict:
    projected = float(current_spent_pkr) + float(new_amount_pkr)
    if projected > limit_pkr:
        return {
            "allowed": False,
            "projected_pkr": projected,
            "limit_pkr": limit_pkr,
            "message": f"Guardrail Alert: Yeh transaction (PKR {new_amount_pkr:,.0f}) aap ki session spend limit (PKR {limit_pkr:,.0f}) se exceed kar rahi hai (Total projected: PKR {projected:,.0f}).",
        }
    return {"allowed": True, "projected_pkr": projected, "limit_pkr": limit_pkr, "message": "Within limit"}
