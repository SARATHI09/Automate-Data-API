import requests
import pandas as pd
import json
import time
import os

BASE_URL = "https://nr2.aizzentec.ai"

# ------------------------------------------------------
# AUTO-MAP EXCEL COLUMN NAMES
# ------------------------------------------------------
COLUMN_MAP = {
    "item_code": ["item code", "item_code", "itemcode", "code", "ITEM CODE"],
    "price_list_rate": ["expected", "expected_rate", "price_list_rate", "rate"],
    "supplier": ["supplier", "vendor"],
    "company": ["company"],
    "currency": ["currency", "curr"],
    "stock_uom": ["stock_uom", "stock uom", "stock uom"]
}


def normalize_columns(df):
    new_cols = {}
    for col in df.columns:
        clean = col.strip().lower().replace(" ", "_")
        mapped = None

        for target, patterns in COLUMN_MAP.items():
            for p in patterns:
                if clean == p.lower().replace(" ", "_"):
                    mapped = target
                    break
            if mapped:
                break

        new_cols[col] = mapped if mapped else clean

    df = df.rename(columns=new_cols)
    return df


# ------------------------------------------------------
# PRICE LIST SELECTOR
# ------------------------------------------------------
def get_price_list_for_currency(currency: str):
    currency = currency.strip().upper()

    # Fix cases like "4 INR"
    if " " in currency:
        currency = currency.split()[-1]

    return f"Standard Buying - {currency}"


# ------------------------------------------------------
# ERP LOGIN
# ------------------------------------------------------
def erp_login():
    user = os.getenv("ERP_USER")
    pwd = os.getenv("ERP_PASS")

    if not user or not pwd:
        raise Exception("Set ERP_USER and ERP_PASS first.")

    login_url = f"{BASE_URL}/api/method/login"
    res = requests.post(login_url, data={"usr": user, "pwd": pwd})

    print(f"Login: {res.status_code} {res.text}")

    if res.status_code != 200:
        raise Exception("Login failed")

    session = requests.Session()
    session.cookies.update(res.cookies)
    return session


# ------------------------------------------------------
# FETCH RATE USING ERP UI LOGIC
# ------------------------------------------------------
def fetch_item_ui_rate(session, item_code, currency, supplier, company, stock_uom):

    # Clean currency properly
    currency = currency.strip().upper()
    if " " in currency:
        currency = currency.split()[-1]

    price_list = get_price_list_for_currency(currency)

    url = f"{BASE_URL}/api/method/erpnext.stock.get_item_details.get_item_details"

    args = {
        "doctype": "Purchase Order",
        "company": company,
        "supplier": supplier,
        "item_code": item_code,
        "qty": 1,
        "uom": stock_uom,
        "transaction_date": "2025-12-10",
        "price_list": price_list,
        "currency": currency,
        "ignore_pricing_rule": 1,
        "conversion_rate": 1
    }

    payload = {"args": json.dumps(args)}

    for attempt in range(1, 3):
        res = session.post(url, data=payload)

        if res.status_code != 200:
            if attempt == 2:
                return f"ERROR: HTTP {res.status_code} - {res.text}"
            time.sleep(1)
            continue

        try:
            data = res.json().get("message", {})
            rate = data.get("price_list_rate")

            if rate is None:
                if attempt == 2:
                    return "ERROR: No rate returned"
                time.sleep(1)
                continue

            return float(rate)

        except Exception as e:
            if attempt == 2:
                return f"ERROR: {str(e)}"
            time.sleep(1)

    return "ERROR"


# ------------------------------------------------------
# MAIN PROGRAM
# ------------------------------------------------------
def main():
    print("Reading Excel...\n")

    df = pd.read_excel("input_data.xlsx")
    df = normalize_columns(df)

    required = ["item_code", "price_list_rate", "supplier", "company", "currency", "stock_uom"]

    for col in required:
        if col not in df.columns:
            raise Exception(f"❌ Missing required column: {col}")

    session = erp_login()

    results = []

    print("\n=== STARTING VALIDATION ===\n")

    for idx, row in df.iterrows():
        item_code = str(row["item_code"]).strip()
        expected_rate = float(row["price_list_rate"])
        supplier = str(row["supplier"]).strip()
        company = str(row["company"]).strip()
        currency = str(row["currency"]).strip()
        stock_uom = str(row["stock_uom"]).strip()

        print(f"Row {idx+1} → {item_code}")

        fetched_rate = fetch_item_ui_rate(
            session=session,
            item_code=item_code,
            currency=currency,
            supplier=supplier,
            company=company,
            stock_uom=stock_uom
        )

        print(f"Expected: {expected_rate}")
        print(f"Fetched : {fetched_rate}")

        if isinstance(fetched_rate, float):
            result = "PASS" if abs(fetched_rate - expected_rate) < 0.0001 else "FAIL"
        else:
            result = "ERROR"

        print(f"→ {result}\n")

        results.append({
            "item_code": item_code,
            "expected_rate": expected_rate,
            "fetched_rate": fetched_rate,
            "supplier": supplier,
            "company": company,
            "currency": currency,
            "stock_uom": stock_uom,
            "result": result
        })

    master_df = pd.DataFrame(results)
    master_df.to_excel("po_validation_result.xlsx", index=False)
    master_df[master_df["result"] == "PASS"].to_excel("passed_items.xlsx", index=False)
    master_df[master_df["result"] == "FAIL"].to_excel("failed_DataRetest.xlsx", index=False)
    master_df[master_df["result"] == "ERROR"].to_excel("error_items.xlsx", index=False)

    print("\n=== DONE ===")
    print("Output Files:")
    print(" → po_validation_result.xlsx")
    print(" → passed_items.xlsx")
    print(" → failed_DataRetest.xlsx")
    print(" → error_items.xlsx")


if __name__ == "__main__":
    main()
