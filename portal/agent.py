"""SpendWise conversational agent powered by Google ADK and LM Studio.

This module is embedded directly inside the SpendWise FastAPI portal and is
intentionally NOT structured as a standalone `adk web` agent directory.
"""

from __future__ import annotations

import os
import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv
from google.adk.agents import Agent
from google.adk.models.lite_llm import LiteLlm
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.tools import ToolContext
from google.genai import types

from .db import get_db_connection

load_dotenv()

# ------------------------------------------------------------------------------
# Model Configuration (LM Studio active; NVIDIA NIM intentionally disabled)
# ------------------------------------------------------------------------------
LMSTUDIO_API_BASE = os.environ.get("LMSTUDIO_API_BASE", "http://127.0.0.1:1234/v1")
LMSTUDIO_API_TOKEN = os.environ.get("LMSTUDIO_API_TOKEN") or "lm-studio"
LMSTUDIO_MODEL = os.environ.get("LMSTUDIO_MODEL", "openai/gemma-4-e4b-it")
if not LMSTUDIO_MODEL.startswith("openai/"):
    LMSTUDIO_MODEL = f"openai/{LMSTUDIO_MODEL}"

# NVIDIA_API_KEY = os.environ.get("NVIDIA_API_KEY")
# if not NVIDIA_API_KEY:
#     raise ValueError("NVIDIA_API_KEY is not set.")
# model_instance = LiteLlm(
#     model="openai/google/gemma-4-31b-it",
#     api_base="https://integrate.api.nvidia.com/v1",
#     api_key=NVIDIA_API_KEY,
# )

model_instance = LiteLlm(
    model=LMSTUDIO_MODEL,
    api_base=LMSTUDIO_API_BASE,
    api_key=LMSTUDIO_API_TOKEN,
)

# ------------------------------------------------------------------------------
# Read-Only SQL Guardrails
# ------------------------------------------------------------------------------
_ALLOWED_START_KEYWORDS = ("SELECT", "WITH", "SHOW", "DESCRIBE", "EXPLAIN", "PRAGMA")
_DISALLOWED_SQL_KEYWORDS = {
    "INSERT",
    "UPDATE",
    "DELETE",
    "DROP",
    "ALTER",
    "CREATE",
    "TRUNCATE",
    "MERGE",
    "ATTACH",
    "DETACH",
    "COPY",
    "EXPORT",
    "IMPORT",
    "CALL",
    "VACUUM",
    "GRANT",
    "REVOKE",
    "LOAD",
    "INSTALL",
}
_MAX_RETURNED_ROWS = 50


def _strip_sql_comments(sql_query: str) -> str:
    """Removes block and line comments from SQL for safe keyword inspection."""
    no_block = re.sub(r"/\*.*?\*/", " ", sql_query, flags=re.DOTALL)
    no_line = re.sub(r"--[^\r\n]*", " ", no_block)
    return no_line.strip()


def _strip_quoted_segments(sql_query: str) -> str:
    """Replaces single-quoted literals and double-quoted identifiers with spaces."""
    no_single = re.sub(r"'(?:''|[^'])*'", " ", sql_query)
    no_double = re.sub(r'"(?:""|[^"])*"', " ", no_single)
    return no_double


def validate_read_only_sql(sql_query: str) -> Tuple[bool, str]:
    """Validates that a SQL query is a single read-only statement.

    Returns:
        Tuple of (is_valid, cleaned_sql_or_error_message).
    """
    if not sql_query or not isinstance(sql_query, str):
        return False, "SQL query must be a non-empty string."

    cleaned = _strip_sql_comments(sql_query)
    if not cleaned:
        return False, "SQL query is empty after stripping comments."

    # Allow a single optional trailing semicolon, disallow stacked statements outside quotes.
    body = cleaned.rstrip().rstrip(";").strip()
    body_unquoted = _strip_quoted_segments(body)
    if ";" in body_unquoted:
        return False, "Multiple SQL statements are not allowed."

    first_token = body.split(None, 1)[0].upper()
    if first_token not in _ALLOWED_START_KEYWORDS:
        return (
            False,
            f"Disallowed statement '{first_token}'. Only read-only queries "
            f"({', '.join(_ALLOWED_START_KEYWORDS)}) are permitted.",
        )

    unquoted_upper = body_unquoted.upper()
    tokens = set(re.findall(r"\b[A-Za-z_]+\b", unquoted_upper))
    forbidden_found = sorted(tokens.intersection(_DISALLOWED_SQL_KEYWORDS))
    if forbidden_found or re.search(r"\bREPLACE\s+INTO\b", unquoted_upper):
        if re.search(r"\bREPLACE\s+INTO\b", unquoted_upper):
            forbidden_found.append("REPLACE INTO")
        return (
            False,
            f"Disallowed SQL keyword(s) detected: {', '.join(forbidden_found)}. "
            "Only read-only queries are permitted.",
        )

    return True, body


def _serialize_cell(value: Any) -> Any:
    """Converts DuckDB cell values into JSON-serializable primitives."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def get_database_schema() -> Dict[str, Any]:
    """Returns canonical DuckDB table schemas, Spend rules, and live category values.

    Use this tool first when you need exact column names, primary categories,
    bank names, or date ranges before writing SQL.
    """
    try:
        with get_db_connection(read_only=True) as con:
            categories = [
                row[0]
                for row in con.execute(
                    """
                    SELECT DISTINCT primary_category
                    FROM dim_merchants
                    WHERE primary_category IS NOT NULL AND TRIM(primary_category) != ''
                    ORDER BY primary_category ASC
                    """
                ).fetchall()
            ]
            expense_types = [
                row[0]
                for row in con.execute(
                    """
                    SELECT DISTINCT expense_type
                    FROM dim_merchants
                    WHERE expense_type IS NOT NULL
                    ORDER BY expense_type ASC
                    """
                ).fetchall()
            ]
            banks = [
                row[0]
                for row in con.execute(
                    "SELECT DISTINCT bank FROM transactions_refined WHERE bank IS NOT NULL ORDER BY bank ASC"
                ).fetchall()
            ]
            date_bounds = con.execute(
                """
                SELECT
                    MIN(COALESCE(TRY_CAST(te.transaction_datetime AS DATE), TRY_CAST(tr.load_date AS DATE))) AS min_date,
                    MAX(COALESCE(TRY_CAST(te.transaction_datetime AS DATE), TRY_CAST(tr.load_date AS DATE))) AS max_date
                FROM transactions_refined tr
                LEFT JOIN transactions_external te
                    ON CAST(tr.email_message_id AS VARCHAR) = CAST(te.email_message_id AS VARCHAR)
                """
            ).fetchone()

        return {
            "tables": {
                "transactions_refined": [
                    "email_message_id",
                    "bank",
                    "email_body",
                    "category (contains 'DEBIT' or 'CREDIT' alert direction)",
                    "sub_type ('UPI', 'BANK', 'CREDIT CARD', 'DEBIT CARD', 'AUTOPAY')",
                    "amount",
                    "info (raw merchant/transaction descriptor)",
                    "extracted_merchant",
                    "load_date",
                    "comments",
                ],
                "transactions_external": [
                    "email_message_id",
                    "transaction_datetime",
                    "Subject",
                    "email_Date",
                    "bank",
                ],
                "dim_merchants": [
                    "raw_info (joins to transactions_refined.info)",
                    "canonical_name",
                    "cleaned_name",
                    "primary_category (USE THIS for category)",
                    "expense_type ('EXPENSE', 'TRANSFER', 'INVESTMENT', 'INCOME')",
                    "comments",
                    "is_verified",
                ],
            },
            "distinct_primary_categories": categories,
            "distinct_expense_types": expense_types,
            "distinct_banks": banks,
            "date_range": {
                "min_date": _serialize_cell(date_bounds[0]) if date_bounds else None,
                "max_date": _serialize_cell(date_bounds[1]) if date_bounds else None,
            },
        }
    except Exception as exc:
        return {"error": f"Failed reading DuckDB schema: {str(exc)}"}


def execute_sql_query(sql_query: str, tool_context: ToolContext) -> Dict[str, Any]:
    """Executes a strictly read-only SQL query against the local DuckDB database.

    Args:
        sql_query: A single read-only DuckDB query (SELECT, WITH, SHOW, DESCRIBE, EXPLAIN, PRAGMA).

    Returns:
        Dictionary containing columns, rows (up to 50), row_count, and truncated status,
        or an error message if validation/execution fails.
    """
    is_valid, result_or_err = validate_read_only_sql(sql_query)
    if not is_valid:
        return {"error": result_or_err}

    clean_sql = result_or_err
    try:
        with get_db_connection(read_only=True) as con:
            cursor = con.execute(clean_sql)
            columns = [desc[0] for desc in cursor.description] if cursor.description else []
            all_rows = cursor.fetchall() if columns else []

        total_rows = len(all_rows)
        sliced_rows = all_rows[:_MAX_RETURNED_ROWS]
        formatted_rows = [
            {col: _serialize_cell(val) for col, val in zip(columns, row)}
            for row in sliced_rows
        ]

        query_payload = {
            "columns": columns,
            "rows": formatted_rows,
            "row_count": total_rows,
            "truncated": total_rows > _MAX_RETURNED_ROWS,
        }

        lead_kw = clean_sql.split(None, 1)[0].upper()
        if lead_kw in ("SELECT", "WITH") and columns and total_rows > 0:
            tool_context.state["last_query_result"] = query_payload

        return query_payload
    except Exception as exc:
        return {"error": f"DuckDB execution error: {str(exc)}"}


SYSTEM_INSTRUCTION = """
You are SpendWise AI, a strictly read-only personal finance assistant backed by DuckDB.

### Canonical Tables & Joins (ONLY use these 3 tables)
1. `transactions_refined AS tr`
2. `LEFT JOIN transactions_external AS te ON CAST(tr.email_message_id AS VARCHAR) = CAST(te.email_message_id AS VARCHAR)`
3. `LEFT JOIN dim_merchants AS dm ON tr.info = dm.raw_info`

### Exact Business Rules (CRITICAL)
1. **Effective Transaction Date**:
   `COALESCE(TRY_CAST(te.transaction_datetime AS DATE), TRY_CAST(tr.load_date AS DATE)) AS transaction_date`
   Filter by month using `strftime('%Y-%m', transaction_date) = 'YYYY-MM'`.
2. **Clean Amount**:
   `TRY_CAST(REPLACE(REPLACE(CAST(tr.amount AS VARCHAR), ',', ''), '₹', '') AS DOUBLE) AS clean_amount`
3. **Merchant Name**:
   `COALESCE(dm.cleaned_name, dm.canonical_name, tr.extracted_merchant, tr.info, 'Unknown')`
4. **Category (`use_primary_category`)**:
   ALWAYS use `COALESCE(dm.primary_category, 'Uncategorized')` for spend categories.
   NEVER group categories by `tr.category`, because `tr.category` stores `'DEBIT'` or `'CREDIT'` (the bank alert direction).
5. **Definition of "Spend"**:
   "Spend" means debit outflows that are either `'EXPENSE'` (`dm.expense_type = 'EXPENSE'`) OR credit card bills (`LOWER(COALESCE(dm.primary_category, '')) IN ('credit card transfer', 'credit card expenses')`), excluding `'CREDIT'` alerts:
   `UPPER(COALESCE(tr.category, 'DEBIT')) != 'CREDIT' AND (COALESCE(dm.expense_type, 'EXPENSE') = 'EXPENSE' OR LOWER(COALESCE(dm.primary_category, '')) IN ('credit card transfer', 'credit card expenses'))`
   - If the user asks specifically for **all debits** (including P2P transfers, ATM withdrawals, or investments), filter by `UPPER(COALESCE(tr.category, '')) = 'DEBIT'`.
   - If the user asks about **income** (`salary`, `dividends`) or **investments**, filter by `dm.expense_type IN ('INCOME', 'INVESTMENT')`.
6. **Notes & Context**:
   Check `COALESCE(tr.comments, dm.comments)` when the user asks why a transaction or merchant was categorized a certain way (e.g. Bharat Petroleum notes).

### Operational Guidelines
- Use `get_database_schema` if you need exact `primary_category` spellings or date bounds.
- Use `execute_sql_query` (read-only) to compute exact figures. Never invent or guess amounts.
- Use clean, readable SQL column aliases (e.g., `AS "Category"`, `AS "Merchant"`, `AS "Total Spend"`, `AS "Transactions"`).
- Format monetary values in Indian Rupees (`₹`, e.g. `₹1,250.00`) and keep answers concise and clear.
"""


def _build_structured_card(query_result: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Converts the turn's latest SQL result into a SpendWise UI card when appropriate."""
    if not query_result:
        return None

    columns = query_result.get("columns") or []
    rows = query_result.get("rows") or []
    if not columns or not rows:
        return None

    # Single aggregate value -> metric card
    if len(rows) == 1 and len(columns) == 1:
        col = columns[0]
        val = rows[0][col]
        if isinstance(val, (int, float)):
            formatted = f"₹{val:,.2f}" if any(k in col.lower() for k in ("spend", "amount", "total", "sum", "avg")) else f"{val:,}"
        else:
            formatted = str(val) if val is not None else "—"
        return {"type": "metric", "label": col, "value": formatted}

    # Compact tabular result -> table card (SpendWise UI renders column keys directly)
    if len(rows) <= 15 and len(columns) <= 6:
        display_rows = []
        for row in rows:
            formatted_row = {}
            for col in columns:
                val = row.get(col)
                if isinstance(val, float) and any(
                    k in col.lower() for k in ("spend", "amount", "total", "sum", "avg", "price")
                ):
                    formatted_row[col] = f"₹{val:,.2f}"
                elif val is None:
                    formatted_row[col] = "—"
                else:
                    formatted_row[col] = val
            display_rows.append(formatted_row)
        return {"type": "table", "columns": columns, "rows": display_rows}

    return None


class SpendWiseAgentService:
    """Manages the SpendWise ADK Runner and in-memory multi-turn chat sessions."""

    APP_NAME = "spendwise"
    USER_ID = "spendwise_user"

    def __init__(self) -> None:
        self.session_service = InMemorySessionService()
        self.agent = Agent(
            name="spendwise_financial_agent",
            model=model_instance,
            description="Read-only SpendWise DuckDB conversational finance assistant.",
            instruction=SYSTEM_INSTRUCTION,
            tools=[get_database_schema, execute_sql_query],
        )
        self.runner = Runner(
            app_name=self.APP_NAME,
            agent=self.agent,
            session_service=self.session_service,
            auto_create_session=True,
        )

    async def chat(
        self,
        message: str,
        month: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Runs one conversational turn against DuckDB and returns text + structured card."""
        active_session_id = session_id or f"session-{uuid.uuid4().hex}"
        active_month = month or datetime.now().strftime("%Y-%m")
        today_str = datetime.now().strftime("%Y-%m-%d")

        # Clear any prior turn's structured result before running this turn.
        existing_session = await self.session_service.get_session(
            app_name=self.APP_NAME,
            user_id=self.USER_ID,
            session_id=active_session_id,
        )
        if existing_session is not None:
            existing_session.state.pop("last_query_result", None)

        contextualized_prompt = (
            f"[Active SpendWise Month: {active_month} | Current Date: {today_str}]\n"
            f"User Question: {message.strip()}"
        )
        content = types.Content(
            role="user",
            parts=[types.Part.from_text(text=contextualized_prompt)],
        )

        final_text_parts: List[str] = []
        async for event in self.runner.run_async(
            user_id=self.USER_ID,
            session_id=active_session_id,
            new_message=content,
        ):
            if event.is_final_response() and event.content and event.content.parts:
                for part in event.content.parts:
                    if getattr(part, "text", None):
                        final_text_parts.append(part.text)

        updated_session = await self.session_service.get_session(
            app_name=self.APP_NAME,
            user_id=self.USER_ID,
            session_id=active_session_id,
        )
        last_query_result = (
            updated_session.state.get("last_query_result") if updated_session else None
        )

        reply_text = "\n".join(p.strip() for p in final_text_parts if p and p.strip()).strip()
        if not reply_text:
            reply_text = "I queried your DuckDB records, but did not generate a summary response."

        return {
            "text": reply_text,
            "structured": _build_structured_card(last_query_result),
            "session_id": active_session_id,
        }


spendwise_agent_service = SpendWiseAgentService()
