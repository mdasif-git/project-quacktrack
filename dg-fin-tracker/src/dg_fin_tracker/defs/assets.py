import dagster as dg
from dagster import Failure
from dagster_duckdb import DuckDBResource
import os
import math
from pathlib import Path
from dotenv import load_dotenv
import numpy as np
load_dotenv()
from dg_fin_tracker.configs.config import BANK_CONFIGS
from dg_fin_tracker.defs.resources import db_res
from dg_fin_tracker.defs.fetch_emails import *
from dg_fin_tracker.defs.process_emails import *
from dg_fin_tracker.defs.duckdb_load import *
from dg_fin_tracker.defs.llm_functions import *
from dg_fin_tracker.defs.merchant_extractor import *
import shutil
from datetime import datetime, timedelta
import json
import imaplib
import os
import email
import re
import pandas as pd
import time
from email.header import decode_header, make_header
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from datetime import datetime, timedelta
import spacy
from spacy.matcher import Matcher
import requests


# Load spacy model
nlp = spacy.load("en_core_web_sm",  disable=["parser"])
nlp.add_pipe("sentencizer")
matcher = Matcher(nlp.vocab)

# Gmail Configuration
GMAIL_USER = os.getenv("GMAIL_USER")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")

# Data Paths
DATA_LANDING_PATH = Path(os.getenv("DATA_LANDING_PATH"))
DATA_INGESTION_PATH = Path(os.getenv("DATA_INGESTION_PATH"))
DATA_ARCHIVE_PATH = Path(os.getenv("DATA_ARCHIVE_PATH"))
DUCKDB_PATH = os.getenv("DUCKDB_PATH")
EXTERNAL_SCHEMA = os.getenv("EXTERNAL_SCHEMA")
PROMPTS_PATH = os.getenv("PROMPTS_PATH")

# Define the partitions
bank_partitions = dg.StaticPartitionsDefinition(["AXIS", "HDFC", "ICICI"])
daily_partitions = dg.DailyPartitionsDefinition(start_date="2026-03-23", timezone="Asia/Kolkata")

bank_daily_partitions = dg.MultiPartitionsDefinition(
    {
        "bank": bank_partitions,
        "date": daily_partitions,
    }
)


@dg.asset(partitions_def=bank_daily_partitions)
def initialize_tables(context: dg.AssetExecutionContext, duckdb: DuckDBResource):
    """Initialize Database Tables"""
    partition_keys = context.partition_key.keys_by_dimension
    bank_name = partition_keys["bank"]
    target_date = partition_keys["date"]

    table_list = ["transactions_refined","merchant_category_mapping","transaction_review_queue"]
    for table in table_list:
        context.log.info(f"Creating {table}")
        initialize_ddb_tables(context, duckdb, EXTERNAL_SCHEMA, table)


    
    return dg.Output(
        value=None,
        metadata={
            "bank": None,
            "table_created": "Yes"
        }
    )  

@dg.asset(partitions_def=bank_daily_partitions)
def get_last_processed(context: dg.AssetExecutionContext, initialize_tables, duckdb: DuckDBResource):
    partition_keys = context.partition_key.keys_by_dimension
    bank_name = partition_keys["bank"]
    target_date = partition_keys["date"]

    context.log.info(f"Processing {bank_name} for date {target_date}")

    """Get the last processed transaction date for a bank."""
    with duckdb.get_connection() as conn:
        query = f"SELECT CAST(MAX(transaction_datetime) as date) as max_date FROM transactions_external WHERE bank='{bank_name}'"
        result = conn.execute(query).fetchone()

    if result and result[0]:
        return dg.Output(
            value=result[0],
            metadata={
                "last_date_found": str(result[0])
            }
        )
        
    else:
        return dg.Output(
            value="No data",
            metadata={
                "last_date_found": "No data"
            }
        )

# Asset check
@dg.asset_check(partitions_def=bank_daily_partitions, asset=get_last_processed, blocking=True)
def get_last_processed_check(context: dg.AssetCheckExecutionContext, duckdb: DuckDBResource) -> dg.AssetCheckResult:
    partition_keys = context.partition_key.keys_by_dimension
    bank_name = partition_keys["bank"]
    target_date = partition_keys["date"]

    with duckdb.get_connection() as conn:
        query = f"SELECT COUNT(*) FROM transactions_external WHERE bank='{bank_name}'"
        row_count = conn.execute(query).fetchone()[0]

    if(row_count == 0):
        return dg.AssetCheckResult(
            passed=False, metadata={"message": "Last Processed check failed"}
        )
    return dg.AssetCheckResult(
        passed=True,metadata={"message" : "Last Processed passed"}
    )


@dg.asset(partitions_def=bank_daily_partitions)
def fetch_emails(context: dg.AssetExecutionContext,get_last_processed):
    partition_keys = context.partition_key.keys_by_dimension
    bank_name = partition_keys["bank"]
    target_date = partition_keys["date"]

    context.log.info(f"Processing {bank_name} for date {target_date}")

    last_date = get_last_processed
    
    # Filter your senders list by the current partition
    senders_map = {
        "AXIS": ["alerts@axisbank.com", "alerts@axis.bank.in"],
        "HDFC": ["alerts@hdfcbank.net", "alerts@hdfcbank.bank.in"],
        "ICICI": ["credit_cards@icicibank.com"]
    }


    emails = []
    for sender in senders_map[bank_name]:
        context.log.info(f"Last fetched date for {bank_name} is {last_date}")
        if(last_date is not None):
            context.log.info(f"Fetching emails for {bank_name} since {last_date}")
            files_path = get_emails(context,DATA_LANDING_PATH,last_date,{"id": sender, "bank": bank_name}, target_date)

            if files_path and isinstance(files_path,str):
                emails.append(files_path)
    
    context.log.info(f"Retrieved {len(emails)} email files for bank {bank_name}")
    
    return dg.Output(
        value=emails,
        metadata={
            "bank": bank_name,
            "file_count": len(emails),
            "files": emails
        }
    )


@dg.asset(partitions_def=bank_daily_partitions)
def process_email(context: dg.AssetExecutionContext, fetch_emails: list):
    """Process emails from a specific bank partition."""
    partition_keys = context.partition_key.keys_by_dimension
    bank_name = partition_keys["bank"]
    target_date = partition_keys["date"]
    
    context.log.info(f"Processing {bank_name} for date {target_date}")

    all_processed_files = []

    
    context.log.info(f"Processing {len(fetch_emails)} files for bank: {bank_name}")
    
    for email_file in fetch_emails:
        context.log.info(f"Processing email file: {email_file}")
        processed_files = process_email_from_file(context, email_file, DATA_INGESTION_PATH, DATA_ARCHIVE_PATH, BANK_CONFIGS, nlp, target_date)
        
        # Handle both list and single file returns
        if isinstance(processed_files, list):
            all_processed_files.extend(processed_files)
        elif processed_files:
            all_processed_files.append(processed_files)
    
    context.log.info(f"Completed processing {len(all_processed_files)} files for bank: {bank_name}")
    
    return dg.Output(
        value=all_processed_files,
        metadata={
            "bank": bank_name,
            "files_processed": len(all_processed_files),
            "output_files": [str(f) for f in all_processed_files]
        }
    )

@dg.asset(partitions_def=bank_daily_partitions)
def load_into_duckdb(context: dg.AssetExecutionContext, process_email: list, duckdb: DuckDBResource):
    """Load processed emails for a specific bank partition into DuckDB."""
    
    partition_keys = context.partition_key.keys_by_dimension
    bank_name = partition_keys["bank"]
    target_date = partition_keys["date"]

    context.log.info(f"Loading {len(process_email)} files for bank {bank_name} for date {target_date} into DuckDB")
    
    for file in process_email:
        if file:
            context.log.info(f"Loading into DuckDB: {file}")
            load_into_external(context, file, duckdb, EXTERNAL_SCHEMA, target_date)
    
    return dg.Output(
        value=True,
        metadata={
            "bank": bank_name,
            "files_loaded": len(process_email)
        }
    )

@dg.asset(partitions_def=bank_daily_partitions)
def update_empty_transaction_dates(context: dg.AssetExecutionContext, load_into_duckdb, duckdb: DuckDBResource):
    """Fix empty transaction dates and update back into external table"""
    
    partition_keys = context.partition_key.keys_by_dimension
    bank_name = partition_keys["bank"]
    target_date = partition_keys["date"]

    count_records = update_null_txn_dates(context, duckdb, bank_name)
    
    return dg.Output(
        value=True,
        metadata={
            "bank": bank_name,
            "records_updated": count_records
        }
    )

 

@dg.asset(partitions_def=bank_daily_partitions)
def load_into_refined_regex_extractions(context: dg.AssetExecutionContext, update_empty_transaction_dates, duckdb: DuckDBResource):
    """Load data from external to refined based on regex extractions for a specific bank partition."""
    partition_keys = context.partition_key.keys_by_dimension
    bank_name = partition_keys["bank"]
    target_date = partition_keys["date"]

    context.log.info(f"Loading refined data for bank {bank_name} for date {target_date} based on regex extractions")

    
    records_loaded = load_refined_from_regex(context, duckdb, bank_name,target_date)
    
    return dg.Output(
        value=True,
        metadata={
            "bank": bank_name,
            "records_loaded": records_loaded
        }
    )

# @dg.asset(partitions_def=bank_daily_partitions)
# def load_into_refined_llm_extractions(context: dg.AssetExecutionContext, create_refined_table: str, duckdb: DuckDBResource):
#     """Load data from external to refined based on LLM extractions for a specific bank partition."""
#     partition_keys = context.partition_key.keys_by_dimension
#     bank_name = partition_keys["bank"]
#     target_date = partition_keys["date"]

#     context.log.info(f"Loading refined data for bank {bank_name} for date {target_date} based on LLM extractions")
    
#     external_table_name = "transactions_external"
#     refined_table_name = create_refined_table
#     with open(PROMPTS_PATH + "llm_extraction_prompt.txt", "r") as f:
#         llm_extraction_prompt = f.read()
#     records_loaded = load_refined_from_llm(context, duckdb, external_table_name, refined_table_name, bank_name,None, llm_extraction_prompt)
    
#     return dg.Output(
#         value=True,
#         metadata={
#             "bank": bank_name,
#             "records_loaded": records_loaded
#         }
#     )
@dg.asset(partitions_def=bank_daily_partitions)
def get_records_from_ingestion(context: dg.AssetExecutionContext, update_empty_transaction_dates, duckdb: DuckDBResource):
    """Get records from ingestion table for a specific bank partition."""
    partition_keys = context.partition_key.keys_by_dimension
    bank_name = partition_keys["bank"]
    target_date = partition_keys["date"]

    context.log.info(f"Getting records from ingestion table for bank {bank_name} for date {target_date}")
    
    records = get_raw_records(context, duckdb, bank_name,target_date)
    
    return dg.Output(
        value=records,
        metadata={
            "bank": bank_name,
            "record_count": len(records)
        }
    )

@dg.asset(partitions_def=bank_daily_partitions)
def llm_call_process_records(context: dg.AssetExecutionContext, get_records_from_ingestion, duckdb: DuckDBResource):
    """Local LLM Call for extraction of data for a specific bank partition."""
    partition_keys = context.partition_key.keys_by_dimension
    bank_name = partition_keys["bank"]
    target_date = partition_keys["date"]

    context.log.info(f"LLM Call for bank {bank_name} for date {target_date}")
    with open(PROMPTS_PATH + "llm_extraction_prompt.txt", "r") as f:
        llm_extraction_prompt = f.read()

    records = process_records_with_llm(context, get_records_from_ingestion, llm_extraction_prompt)
    
    return dg.Output(
        value=records,
        metadata={
            "bank": bank_name,
            "record_count": len(records)
        }
    )    
@dg.asset(partitions_def=bank_daily_partitions)
def load_into_refined_table(context: dg.AssetExecutionContext, llm_call_process_records, duckdb: DuckDBResource):
    """Load data from LLM processed records into refined table for a specific bank partition."""
    partition_keys = context.partition_key.keys_by_dimension
    bank_name = partition_keys["bank"]
    target_date = partition_keys["date"]

    context.log.info(f"Loading LLM processed records into refined table for bank {bank_name} for date {target_date}")

    refined_table_name = "transactions_refined"
    records_loaded = load_refined_table(context, duckdb, llm_call_process_records, refined_table_name)

    return dg.Output(
        value=True,
        metadata={
            "bank": bank_name,
            "records_loaded": records_loaded
        }
    )

@dg.asset(partitions_def=bank_daily_partitions)
def get_transactions_from_merchant_extraction(context: dg.AssetExecutionContext, duckdb: DuckDBResource, load_into_refined_table, load_into_refined_regex_extractions):
    partition_keys = context.partition_key.keys_by_dimension
    bank_name = partition_keys['bank']
    target_date = partition_keys['date']

    sql = f"""SELECT * FROM transactions_refined WHERE extracted_merchant IS NULL  AND extraction_confidence IS NULL and extraction_status IS NULL AND bank = '{bank_name}';"""
    context.log.info(sql)
    with duckdb.get_connection() as conn:
        df = conn.execute(sql).df()
    email_count = int(df['email_message_id'].count())
    context.log.info(f"Message ids to be updated: {df}")
    if email_count == 0 : 
        return dg.Output(
            value = None,
            metadata={
                'bank' : bank_name,
                'record_count' : email_count
            }
        )
    else:
        return dg.Output(
            value = df,
            metadata={
                'bank': bank_name,
                'record_count' : email_count
            }
        )    
@dg.asset(partitions_def=bank_daily_partitions)
def llm_extract_merchant(context: dg.AssetExecutionContext, get_transactions_from_merchant_extraction):
    
    records = get_transactions_from_merchant_extraction
    # No records returned by upstream asset
    if records is None or records.empty:
        context.log.info("No transactions found for merchant extraction")

        return dg.Output(
            value=None,
            metadata={
                "bank": None,
                "record_count": 0
            }
        )

    context.log.info(
        f"Transactions received for merchant extraction: {len(records)}"
    )

    # Drop columns except message ID and info
    records = records.drop(
        [
            "bank",
            "category",
            "sub_type",
            "amount",
            "extracted_via",
            "load_date",
            "audit_input_tokens",
            "audit_output_tokens",
            "audit_tokens_per_second",
            "spend_category",
            "spend_category_filled_via",
            "extracted_merchant",
            "extraction_confidence",
            "extraction_status"
        ],
        axis=1
    )

    context.log.info(f"Columns passed to LLM: {records.columns.tolist()}")

    with open(
        PROMPTS_PATH + "merchant_extraction.txt",
        "r"
    ) as f:
        merchant_extraction_prompt = f.read()

    results = []

    for _, row in records.iterrows():

        message_id = row["email_message_id"]

        # Skip missing message IDs
        if pd.isna(message_id):
            context.log.warning(
                "Skipping record with missing email_message_id"
            )
            continue

        try:
            response = merchant_extraction(
                context,
                merchant_extraction_prompt,
                row["email_body"]
            )

            context.log.info(response)

            response["message_id"] = message_id

            results.append(response)

        except Exception as e:
            context.log.error(
                f"Merchant extraction failed for "
                f"message_id={message_id}: {e}"
            )

            # Continue processing remaining records
            continue

    # No successful LLM responses
    if not results:
        context.log.warning(
            "No successful merchant extraction results"
        )

        return dg.Output(
            value=None,
            metadata={
                "bank": None,
                "record_count": 0
            }
        )

    df = pd.DataFrame(results)

    context.log.info(
        f"Merchant extraction completed: {len(df)} results"
    )

    context.log.info(df)

    return dg.Output(
        value=df,
        metadata={
            "bank": None,
            "record_count": len(df)
        }
    )
@dg.asset(partitions_def=bank_daily_partitions)
def update_extracted_merchant(context: dg.AssetExecutionContext, duckdb: DuckDBResource, llm_extract_merchant):
    results = llm_extract_merchant
    context.log.info(results)


    if(results is None or results.empty or results['merchant'].isna().all()):
        context.log.info("No values to be updated")
        return dg.Output(
            value=None,
            metadata={
                'bank' : None,
                'record_count': 0
            }
        )
    else:
        context.log.info(results.head())
        with duckdb.get_connection() as conn:
            for index, row in results.iterrows():

                try:
                    context.log.info(f"entity_type value = {repr(row['entity_type'])}, "f"type = {type(row['entity_type'])}")
                    conn.execute("""UPDATE transactions_refined SET extracted_merchant = ?, extraction_confidence = ?, extraction_status=? , entity_type=? WHERE email_message_id=?""",[row['merchant'],row['confidence'], row['response_type'],  row['entity_type'], row['message_id']])
                    context.log.info(f"Updated message : {row['message_id']}")
                    check = conn.execute("""
                        SELECT extracted_merchant,
                            extraction_confidence,
                            extraction_status,
                            entity_type
                        FROM transactions_refined
                        WHERE email_message_id = ?
                    """, [row['message_id']]).fetchone()

                    context.log.info(f"AFTER UPDATE: {check}")
                except Exception as e:
                    context.log.error(
                        f"Error updating {row['message_id']}: {e}"
                    )

        return dg.Output(
            value=None,
            metadata={
                'bank' : None,
                'record_count': int(results['message_id'].count())
            }
        )

@dg.asset(partitions_def=bank_daily_partitions)
def update_dim_merchant(context: dg.AssetExecutionContext, duckdb: DuckDBResource, update_extracted_merchant):

    extract_unseen_query = """
    SELECT DISTINCT tr.info 
    FROM transactions_refined tr
    LEFT JOIN dim_merchants dm ON tr.info = dm.raw_info
    WHERE tr.info IS NOT NULL 
      AND TRIM(tr.info) != ''
      AND dm.raw_info IS NULL;
    """

    context.log.info(f"Running update for dim_merchant using query: {extract_unseen_query}")
    with duckdb.get_connection() as conn:
        unseen_rec = conn.execute(extract_unseen_query).fetchall()

        if unseen_rec:
            records_to_insert = []
            for (raw_str, ) in unseen_rec:
                rec = extract_merchant_records(raw_str)
                records_to_insert.append((
                    rec["raw_info"],
                    rec["canonical_name"],
                    rec["cleaned_name"],
                    rec["primary_category"],
                    rec["expense_type"],
                    rec["is_verified"],
                    rec["updated_at"],
                    rec["comments"],
                ))

            conn.executemany(
                """
                INSERT INTO dim_merchants (
                    raw_info,
                    canonical_name,
                    cleaned_name,
                    primary_category,
                    expense_type,
                    is_verified,
                    updated_at,
                    "comments"
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
                records_to_insert,
            )

        
# @dg.asset(partitions_def=bank_daily_partitions)
# def copy_to_reporting_db(context: dg.AssetExecutionContext, duckdb: DuckDBResource, update_extracted_merchant):
#     context.log.info("Creating refined table in reporting database")

#     sql = """
#     ATTACH 
#     """
#     with duckdb.get_connection() as conn:
#         try:
#             conn.execute("ATTACH 'D:/projects/project-quacktrack/data/duck_db/reporting_expenses.db' AS tgt_db;")
#             conn.execute("ATTACH 'D:/projects/project-quacktrack/data/duck_db/expenses_transactions.db' AS src_db;")
#             conn.execute("CREATE OR REPLACE TABLE tgt_db.main.ref_transactions AS SELECT * FROM src_db.main.transactions_refined;")
#             context.log.info("Table Updated/Created")
#         except Exception as e:
#             context.log.error(e)
#     return dg.Output(
#         value=None,
#         metadata={
#             'bank' : None,
#             'record_count': None
#         }
#     )