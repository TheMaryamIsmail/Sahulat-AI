import os
import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import average_precision_score
from sklearn.model_selection import train_test_split

MODEL_PATH = "models/fraud_rf_model.joblib"

def build_features(payments_df: pd.DataFrame, bookings_df: pd.DataFrame, services_df: pd.DataFrame) -> pd.DataFrame:
    merged = payments_df.merge(
        bookings_df[["booking_id", "service_id", "quoted_price_pkr", "channel"]],
        on="booking_id",
        how="left",
    ).merge(
        services_df[["service_id", "min_price_pkr", "max_price_pkr"]],
        on="service_id",
        how="left",
    )
    merged["paid_dt"] = pd.to_datetime(merged["paid_at"], errors="coerce")
    merged["hour"] = merged["paid_dt"].dt.hour.fillna(12)
    merged["is_late_night"] = merged["hour"].isin([0, 1, 2, 3, 4, 5]).astype(int)
    merged["price_diff"] = (merged["amount_pkr"] - merged["quoted_price_pkr"]).fillna(0)
    merged["price_ratio"] = (merged["amount_pkr"] / merged["max_price_pkr"].replace(0, 1)).fillna(1.0)

    method_dummies = pd.get_dummies(merged["method"].fillna("Unknown"), prefix="method")
    feature_cols = pd.concat(
        [merged[["amount_pkr", "hour", "is_late_night", "price_diff", "price_ratio"]], method_dummies],
        axis=1,
    )
    return feature_cols

def train_fraud_model(data_dir: str = "data/clean") -> dict:
    payments = pd.read_csv(f"{data_dir}/payments.csv")
    bookings = pd.read_csv(f"{data_dir}/bookings.csv")
    services = pd.read_csv(f"{data_dir}/services.csv")

    X = build_features(payments, bookings, services)
    y = payments["is_flagged_fraud"].astype(int)

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )

    clf = RandomForestClassifier(n_estimators=150, class_weight="balanced", random_state=42)
    clf.fit(X_train, y_train)

    y_probs = clf.predict_proba(X_test)[:, 1]
    pr_auc = round(float(average_precision_score(y_test, y_probs)), 4)

    os.makedirs("models", exist_ok=True)
    joblib.dump({"model": clf, "columns": list(X.columns), "pr_auc": pr_auc}, MODEL_PATH)
    return {"pr_auc": pr_auc, "train_rows": len(X_train), "test_rows": len(X_test)}

def score_payment_risk(amount_pkr: float, method: str = "Sahulat Wallet", hour: int = 14, max_price_pkr: float = 6000.0) -> dict:
    if not os.path.exists(MODEL_PATH):
        train_fraud_model()
    bundle = joblib.load(MODEL_PATH)
    clf = bundle["model"]
    cols = bundle["columns"]

    row = {c: 0 for c in cols}
    row["amount_pkr"] = amount_pkr
    row["hour"] = hour
    row["is_late_night"] = 1 if hour in [0, 1, 2, 3, 4, 5] else 0
    row["price_diff"] = 0.0
    row["price_ratio"] = amount_pkr / max(max_price_pkr, 1.0)
    m_col = f"method_{method}"
    if m_col in row:
        row[m_col] = 1

    X_one = pd.DataFrame([row])[cols]
    prob = float(clf.predict_proba(X_one)[0][1])
    risk_level = "HIGH" if prob >= 0.45 else ("MEDIUM" if prob >= 0.20 else "LOW")
    return {"fraud_probability": round(prob, 4), "risk_level": risk_level, "model_pr_auc": bundle["pr_auc"]}

if __name__ == "__main__":
    print(train_fraud_model())
