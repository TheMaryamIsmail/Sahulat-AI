import os
import re
import pandas as pd

AREA_MAP = {
    "dha": "DHA",
    "d.h.a": "DHA",
    "gulshan e iqbal": "Gulshan-e-Iqbal",
    "gulshan-e-iqbal": "Gulshan-e-Iqbal",
    "gulshan": "Gulshan-e-Iqbal",
    "north nazimabad": "North Nazimabad",
    "nazimabad": "Nazimabad",
    "pechs": "PECHS",
    "p.e.c.h.s": "PECHS",
    "clifton": "Clifton",
    "korangi": "Korangi",
    "saddar": "Saddar",
    "malir": "Malir",
    "johar": "Gulistan-e-Johar",
    "gulistan-e-johar": "Gulistan-e-Johar",
    "gulistan e johar": "Gulistan-e-Johar",
    "fb area": "FB Area",
    "federal b area": "FB Area",
}

METHOD_MAP = {
    "jazz cash": "JazzCash",
    "jazzcash": "JazzCash",
    "easy paisa": "Easypaisa",
    "easypaisa": "Easypaisa",
    "raast": "Raast",
    "card": "Card",
    "sahulat wallet": "Sahulat Wallet",
    "wallet": "Sahulat Wallet",
    "cash on service": "Cash on Service",
    "cash": "Cash on Service",
}

def normalize_area(val):
    if pd.isna(val):
        return "Unknown"
    cleaned = re.sub(r"\s+", " ", str(val).strip())
    key = cleaned.lower()
    return AREA_MAP.get(key, cleaned.title() if cleaned.islower() else cleaned)

def clean_customers(messy_path: str, out_path: str) -> dict:
    df = pd.read_csv(messy_path)
    raw_rows = len(df)
    df = df.drop_duplicates(subset=["customer_id"], keep="first").copy()
    df["full_name"] = df["full_name"].astype(str).str.strip().str.title()
    df["area"] = df["area"].apply(normalize_area)
    df["city"] = df["city"].astype(str).str.strip().str.title()
    df["email"] = df["email"].fillna("missing@sahulat.pk")
    df["signup_date"] = pd.to_datetime(df["signup_date"], format="mixed", errors="coerce").dt.strftime("%Y-%m-%d")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    df.to_csv(out_path, index=False)
    return {"file": "customers", "raw_rows": raw_rows, "clean_rows": len(df)}

def clean_bookings(messy_path: str, valid_customers: set, services_df: pd.DataFrame, out_path: str) -> dict:
    df = pd.read_csv(messy_path)
    raw_rows = len(df)
    df = df.drop_duplicates(subset=["booking_id"], keep="first").copy()
    df = df[df["customer_id"].isin(valid_customers)].copy()
    df["area"] = df["area"].apply(normalize_area)
    df["status"] = df["status"].astype(str).str.strip().str.title()
    df["booked_at"] = pd.to_datetime(df["booked_at"], format="mixed", errors="coerce").dt.strftime("%Y-%m-%d %H:%M:%S")
    df["scheduled_for"] = pd.to_datetime(df["scheduled_for"], format="mixed", errors="coerce").dt.strftime("%Y-%m-%d")

    price_bounds = services_df.set_index("service_id")[["min_price_pkr", "max_price_pkr"]].to_dict("index")
    def fix_price(row):
        val = pd.to_numeric(str(row["quoted_price_pkr"]).replace("PKR", "").strip(), errors="coerce")
        bounds = price_bounds.get(row["service_id"], {"min_price_pkr": 500, "max_price_pkr": 25000})
        if pd.isna(val) or val <= 0 or val > bounds["max_price_pkr"] * 2:
            return round((bounds["min_price_pkr"] + bounds["max_price_pkr"]) / 2, 0)
        return val

    df["quoted_price_pkr"] = df.apply(fix_price, axis=1)
    df.to_csv(out_path, index=False)
    return {"file": "bookings", "raw_rows": raw_rows, "clean_rows": len(df)}

def clean_payments(messy_path: str, valid_bookings: set, out_path: str) -> dict:
    df = pd.read_csv(messy_path)
    raw_rows = len(df)
    df = df.drop_duplicates(subset=["payment_id"], keep="first").copy()
    df = df[df["booking_id"].isin(valid_bookings)].copy()
    df["method"] = df["method"].astype(str).str.strip().str.lower().map(lambda x: METHOD_MAP.get(x, x.title()))
    df["amount_pkr"] = (
        df["amount_pkr"]
        .astype(str)
        .str.replace(r"[^0-9.-]", "", regex=True)
        .pipe(pd.to_numeric, errors="coerce")
    )
    df = df[df["amount_pkr"] > 0].copy()
    df["paid_at"] = pd.to_datetime(df["paid_at"], format="mixed", errors="coerce").dt.strftime("%Y-%m-%d %H:%M:%S")
    df.to_csv(out_path, index=False)
    return {"file": "payments", "raw_rows": raw_rows, "clean_rows": len(df)}

def run_cleaning_pipeline(base_data_dir: str = "data") -> list:
    services_df = pd.read_csv(f"{base_data_dir}/clean/services.csv")
    c_stats = clean_customers(
        f"{base_data_dir}/messy/customers_messy.csv",
        f"{base_data_dir}/clean/customers_cleaned_from_messy.csv",
    )
    cust_df = pd.read_csv(f"{base_data_dir}/clean/customers_cleaned_from_messy.csv")
    b_stats = clean_bookings(
        f"{base_data_dir}/messy/bookings_messy.csv",
        set(cust_df["customer_id"]),
        services_df,
        f"{base_data_dir}/clean/bookings_cleaned_from_messy.csv",
    )
    book_df = pd.read_csv(f"{base_data_dir}/clean/bookings_cleaned_from_messy.csv")
    p_stats = clean_payments(
        f"{base_data_dir}/messy/payments_messy.csv",
        set(book_df["booking_id"]),
        f"{base_data_dir}/clean/payments_cleaned_from_messy.csv",
    )
    return [c_stats, b_stats, p_stats]

if __name__ == "__main__":
    print(run_cleaning_pipeline())
