import re
import duckdb

from config import (
    DATA_ARCHIVE_PATH,
    DATA_INGESTION_PATH,
    DATA_LANDING_PATH,
    logger,
    AXIS_TEMPLATES,
    DUCKDB_PATH
)


def extract_data(email_body):
    # 1. Identify which template to use based on keywords
    if "Credit Card" in email_body:
        pattern = TEMPLATES["DEBIT_CC"]
    elif "UPI" in email_body:
        pattern = TEMPLATES["DEBIT_UPI"]
    elif "AUTOPAY" in email_body or "debited" in email_body:
        pattern = TEMPLATES["DEBIT_AUTOPAY"]
    elif "credited" in email_body:
        pattern = TEMPLATES["CREDIT"]
    else:
        return None

    # 2. Apply Regex
    match = re.search(pattern, email_body, re.DOTALL)
    if match:
        return {
            "type": "DEBIT" if "debited" in email_body.lower() or "Debit" in email_body else "CREDIT",
            "amount": match.group("amount"),
            "info": match.group("info").strip()
        }
    return "No match found"


conn = duckdb.connect(DUCKDB_PATH)

axis_result = conn.sql("select * from transactions_external where bank = 'AXIS' and CAST(transaction_datetime AS DATE) >= '2026-01-01';")

