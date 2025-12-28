import os
import time
import json
import requests
import pandas as pd
from datetime import datetime

BASE_URL = "https://nr2.aizzentec.ai"
INPUT_XLSX = "input_data.xlsx"   # main input

# ------------------------------------------------------
# AUTO DELETE OLD OUTPUT FILES BEFORE EVERY RUN
# ------------------------------------------------------
OUTPUT_FILES = [
    "stage1_all.xlsx", "stage1_passed.xlsx", "stage1_failed.xlsx", "stage1_error.xlsx",
    "stage2_all.xlsx", "stage2_passed.xlsx", "stage2_failed.xlsx", "stage2_error.xlsx",
    "po_validation_result.xlsx", "final_passed.xlsx", "final_failed.xlsx", "final_error.xlsx"
]

def clear_old_outputs():
    print("\n🧹 Cleaning old output files...")
    for f in OUTPUT_FILES:
        if os.path.exists(f):
            os.remove(f)
            print(f"  Deleted → {f}")
    print("✔ Clean output folder.\n")


# ------------------------------------------------------
# COLUMN NORMALIZATION RULES
# ------------------------------------------------------
COLUMN_MAP = {
    "item_code": ["item code", "item_code", "itemcode", "code", "ITEM CODE"],
    "price_list_rate": ["expected", "expected_rate", "price_list_rate", "rate"],
    "supplier": ["supplier", "vendor"],
    "company": ["company"],
    "currency": ["currency", "curr"],
    "buying_uom": ["buying_uom", "buying uom", "buying-uom", "buom"],
    "stock_uom": ["stock_uom", "stock uom", "stock-uom", "suom"]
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
    return df.rename(columns=new_cols)


# ------------------------------------------------------
# ERP LOGIN — NEW SESSION FOR EACH ROW
# ------------------------------------------------------
def erp_fresh_session():
    user = os.getenv("ERP_USER")
    pwd = os.getenv("ERP_PASS")

    if not user or not pwd:
        raise Exception("Set ERP_USER and ERP_PASS before running.")

    login_url = f"{BASE_URL}/api/method/login"

    sess = requests.Session()
    res = sess.post(login_url, data={"usr": user, "pwd": pwd})

    if res.status_code != 200:
        raise Exception(f"LOGIN FAILED: {res.status_code} {res.text}")

    sess.cookies.update(res.cookies)
    return sess


# ------------------------------------------------------
# PRICE LIST PICKER
# ------------------------------------------------------
def get_price_list(currency):
    currency = currency.strip().upper()
    if " " in currency:
        currency = currency.split()[-1]
    return f"Standard Buying - {currency}"


# ------------------------------------------------------
# FETCH RATE (NO CACHE)
# ------------------------------------------------------
def fetch_rate_fresh(item_code, company, supplier, currency, uom):
    session = erp_fresh_session()  # NEW SESSION → NO CACHE

    currency = currency.strip().upper()
    if " " in currency:
        currency = currency.split()[-1]

    price_list = get_price_list(currency)

    url = (
        f"{BASE_URL}/api/method/erpnext.stock.get_item_details.get_item_details"
        f"?nocache={time.time()}"
    )

    args = {
        "doctype": "Purchase Order",
        "company": company,
        "supplier": supplier,
        "item_code": item_code,
        "qty": 1,
        "uom": uom,
        "price_list": price_list,
        "currency": currency,
        "ignore_pricing_rule": 1,
        "conversion_rate": 1,
        "transaction_date": datetime.now().strftime("%Y-%m-%d"),
        "anti_cache_key": str(time.time())
    }

    payload = {"args": json.dumps(args)}

    headers = {
        "Cache-Control": "no-cache, no-store, must-revalidate",
        "Pragma": "no-cache",
        "Expires": "0"
    }

    try:
        res = session.post(url, data=payload, headers=headers, timeout=30)
    except Exception as e:
        return f"ERROR: Request failed: {e}"

    if res.status_code != 200:
        return f"ERROR: HTTP {res.status_code} - {res.text}"

    try:
        msg = res.json().get("message", {})
        rate = msg.get("price_list_rate")
        if rate is None:
            return "ERROR: No rate returned"
        return float(rate)
    except Exception as e:
        return f"ERROR: {e}"


# ------------------------------------------------------
# RUN ONE STAGE (BUYING UOM or STOCK UOM)
# ------------------------------------------------------
def run_stage(df, uom_column, stage_prefix):
    rows = []

    for idx, row in df.iterrows():
        item_code = str(row["item_code"]).strip()
        expected = float(row["price_list_rate"])
        supplier = str(row["supplier"]).strip()
        company = str(row["company"]).strip()
        currency = str(row["currency"]).strip()
        uom = str(row[uom_column]).strip()

        print(f"[{stage_prefix}] Row {idx+1}: {item_code} | UOM={uom}")

        fetched = fetch_rate_fresh(
            item_code=item_code,
            company=company,
            supplier=supplier,
            currency=currency,
            uom=uom
        )

        if isinstance(fetched, float):
            result = "PASS" if abs(fetched - expected) < 0.0001 else "FAIL"
            note = ""
        else:
            result = "ERROR"
            note = fetched

        row_data = row.to_dict()
        row_data[f"{stage_prefix}_fetched_rate"] = fetched
        row_data[f"{stage_prefix}_result"] = result
        row_data[f"{stage_prefix}_note"] = note
        rows.append(row_data)

    return pd.DataFrame(rows)


# ------------------------------------------------------
# FINAL RESULT LOGIC
# ------------------------------------------------------
def derive_final_status(row):
    s1 = row.get("stage1_result")
    s2 = row.get("stage2_result")

    if s1 == "PASS":
        return "PASS"
    if s2 == "PASS":
        return "PASS"
    if s1 == "ERROR" or s2 == "ERROR":
        return "ERROR"
    return "FAIL"


# ------------------------------------------------------
# MAIN
# ------------------------------------------------------
def main():

    clear_old_outputs()  # <--- CLEAN ALL OLD XLSX FIRST

    print("Reading Excel:", INPUT_XLSX)
    df = pd.read_excel(INPUT_XLSX)
    df = normalize_columns(df)

    required = ["item_code", "price_list_rate", "supplier", "company", "currency",
                "buying_uom", "stock_uom"]

    for c in required:
        if c not in df.columns:
            raise Exception(f"Missing column: {c}")

    # -------------------------
    # STAGE 1
    # -------------------------
    print("\n=== STAGE 1 (BUYING UOM) ===")
    stage1 = run_stage(df, "buying_uom", "stage1")
    stage1.to_excel("stage1_all.xlsx", index=False)
    stage1[stage1["stage1_result"] == "PASS"].to_excel("stage1_passed.xlsx", index=False)
    stage1[stage1["stage1_result"] == "FAIL"].to_excel("stage1_failed.xlsx", index=False)
    stage1[stage1["stage1_result"] == "ERROR"].to_excel("stage1_error.xlsx", index=False)

    failed_s1 = stage1[stage1["stage1_result"] == "FAIL"]

    # -------------------------
    # STAGE 2 (ONLY FAILED ROWS)
    # -------------------------
    if failed_s1.empty:
        print("\nNo Stage-1 failures. Stage-2 skipped.")
        stage2 = pd.DataFrame()
    else:
        print("\n=== STAGE 2 (STOCK UOM RETEST) ===")
        stage2 = run_stage(failed_s1, "stock_uom", "stage2")
        stage2.to_excel("stage2_all.xlsx", index=False)
        stage2[stage2["stage2_result"] == "PASS"].to_excel("stage2_passed.xlsx", index=False)
        stage2[stage2["stage2_result"] == "FAIL"].to_excel("stage2_failed.xlsx", index=False)
        stage2[stage2["stage2_result"] == "ERROR"].to_excel("stage2_error.xlsx", index=False)

    # -------------------------
    # FINAL MERGED RESULT
    # -------------------------
    final = stage1.merge(
        stage2[["item_code", "stage2_fetched_rate", "stage2_result", "stage2_note"]],
        on="item_code",
        how="left"
    )

    final["final_result"] = final.apply(derive_final_status, axis=1)

    final.to_excel("po_validation_result.xlsx", index=False)
    final[final["final_result"] == "PASS"].to_excel("final_passed.xlsx", index=False)
    final[final["final_result"] == "FAIL"].to_excel("final_failed.xlsx", index=False)
    final[final["final_result"] == "ERROR"].to_excel("final_error.xlsx", index=False)

    print("\n=== DONE ===")


if __name__ == "__main__":
    main()
