import os
from pathlib import Path
import re
import duckdb
import pandas as pd
from dg_fin_tracker.configs.config import TAXONOMY_RULES
from dotenv import load_dotenv
from datetime import datetime

load_dotenv()
DUCKDB_PATH = os.getenv("DUCKDB_PATH")


def clean_descriptor(raw: str) -> str:
    """Unwraps protocol wrappers and audit disclaimers."""
    if not isinstance(raw, str) or not raw.strip():
        return "Unknown"

    s = raw.strip()
    s = re.sub(
        r"\s*If this transaction was not initiated by you.*$",
        "",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"\s*To block UPI:.*$", "", s, flags=re.IGNORECASE)

    # Strip prefixes
    s = re.sub(r"^UPI/(?:P2[AM]|CRADJ)/\d+/(?:NA/)?", "", s)
    s = re.sub(r"^NEFT/[^/]+/", "", s)
    s = re.sub(r"^RTGS/[^/]+/", "", s)
    s = re.sub(r"^IMPS/[^/]+/", "", s)
    s = re.sub(r"^to VPA\s+", "", s)
    return s.strip() or "Unknown"



def extract_merchant_records(raw_info: str): 
    # 2. Process Raw CSV


    cleaned = clean_descriptor(raw_info)
    lowered_cleaned = cleaned.lower()
    now_ts = datetime.now()

    # 1. Match against known taxonomy patterns
    for rule in TAXONOMY_RULES:
        if re.search(rule["pattern"], raw_info) or re.search(
            rule["pattern"], cleaned
        ):
            # Derive recognizable brand names
            canonical = rule["canonical"]
            if "swiggy" in lowered_cleaned:
                canonical = "Swiggy"
            elif "zomato" in lowered_cleaned:
                canonical = "Zomato"
            elif "blinkit" in lowered_cleaned:
                canonical = "Blinkit"
            elif "bharat petr" in lowered_cleaned:
                canonical = "Bharat Petroleum"
            elif (
                "amazon" in lowered_cleaned and rule["category"] == "shopping"
            ):
                canonical = "Amazon India"

            return {
                "raw_info": raw_info,
                "canonical_name": canonical,
                "cleaned_name": cleaned,
                "primary_category": rule["category"],
                "expense_type": rule["expense_type"],
                "is_verified": True,
                "updated_at": now_ts,
                "comments": "Auto-classified via Dagster taxonomy",
            }

    # 2. Fallback for uncataloged strings (e.g. personal UPI P2A transfers)
    return {
        "raw_info": raw_info,
        "canonical_name": cleaned.title(),
        "cleaned_name": cleaned,
        "primary_category": None,  # Signals pending manual classification
        "expense_type": (
            "TRANSFER"  # Safe default until confirmed as an expense
        ),
        "is_verified": False,  # Needs review
        "updated_at": now_ts,
        "comments": "Uncataloged entity - review needed",
    }
