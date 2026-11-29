import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from datetime import datetime, date
from fastapi import FastAPI, HTTPException, Query, Depends, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import duckdb
from dotenv import load_dotenv
from .db import run_query, execute_write
from .agent import spendwise_agent_service
load_dotenv()



def init_db_schema():
    """Ensures comments columns and dim_merchants table exist."""
    try:
        with get_db_connection(read_only=False) as con:
            con.execute("""
            CREATE TABLE IF NOT EXISTS dim_merchants (
                raw_info VARCHAR PRIMARY KEY,
                canonical_name VARCHAR,
                cleaned_name VARCHAR,
                primary_category VARCHAR,
                expense_type VARCHAR CHECK (expense_type IN ('EXPENSE', 'TRANSFER', 'INVESTMENT', 'INCOME')),
                comments VARCHAR,
                is_verified BOOLEAN DEFAULT FALSE,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """)
            con.execute("ALTER TABLE transactions_refined ADD COLUMN IF NOT EXISTS comments VARCHAR;")
            con.execute("ALTER TABLE transactions_refined ADD COLUMN IF NOT EXISTS category VARCHAR;")
            con.execute("ALTER TABLE dim_merchants ADD COLUMN IF NOT EXISTS comments VARCHAR;")
    except Exception as e:
        print(f"[Schema Init Warning] {e}")

init_db_schema()

# ==============================================================================
# 2. FASTAPI APP SETUP
# ==============================================================================
app = FastAPI(
    title="SpendWise — Personal Expense Intelligence",
    description="DuckDB-backed personal finance analytics portal with Google ADK agent integration.",
    version="2.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==============================================================================
# 3. PYDANTIC SCHEMAS
# ==============================================================================
class UserProfile(BaseModel):
    name: str
    email: str
    role: str  # 'Admin' | 'Viewer'

class SingleTransactionOverrideRequest(BaseModel):
    email_message_id: str
    category: str
    comments: Optional[str] = None

class MerchantUpdateRequest(BaseModel):
    raw_info: str
    canonical_name: Optional[str] = None
    category: str
    expense_type: str = "EXPENSE"
    comments: Optional[str] = None

class AgentChatRequest(BaseModel):
    message: str
    month: Optional[str] = None
    session_id: Optional[str] = None

# Current active session user (retrieved server-side)
SESSION_USER = {
    "name": "Asif Rahman",
    "email": "asif.admin@local.internal",
    "role": "Admin"
}

def require_admin():
    """Server-side RBAC guard for write operations."""
    if SESSION_USER.get("role") != "Admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unauthorized: Viewer role does not have permission to modify transaction records."
        )

# ==============================================================================
# 4. AUTHENTICATION & RBAC ENDPOINTS
# ==============================================================================
@app.get("/api/auth/me", response_model=UserProfile)
def get_current_user():
    """Returns the authenticated user identity and role from the server."""
    return SESSION_USER

@app.post("/api/auth/switch-role")
def switch_mock_role(role: str = Query(..., regex="^(Admin|Viewer)$")):
    """Helper to evaluate and simulate role behavior."""
    SESSION_USER["role"] = role
    if role == "Viewer":
        SESSION_USER["name"] = "Guest Auditor"
        SESSION_USER["email"] = "guest.viewer@local.internal"
    else:
        SESSION_USER["name"] = "Asif Rahman"
        SESSION_USER["email"] = "asif.admin@local.internal"
    return SESSION_USER

# ==============================================================================
# 5. DASHBOARD SUMMARY & CATEGORY APIS
# ==============================================================================
@app.get("/api/dashboard/summary")
def get_dashboard_summary(month: str = Query(..., regex=r"^\d{4}-\d{2}$")):
    """
    Returns latest month total debits (excluding transfers/investments)
    and computes percentage change vs previous month.
    """
    query = """
    WITH base AS (
        SELECT 
            tr.*, 
            COALESCE(
                TRY_CAST(te.transaction_datetime AS DATE),
                TRY_CAST(tr.load_date AS DATE)
            ) AS transaction_date,
            TRY_CAST(REPLACE(REPLACE(CAST(tr.amount AS VARCHAR), ',', ''), '₹', '') AS DOUBLE) AS clean_amount
        FROM transactions_refined AS tr 
        LEFT JOIN transactions_external AS te 
            ON CAST(tr.email_message_id AS VARCHAR) = CAST(te.email_message_id AS VARCHAR)
    ),
    categorized AS (
        SELECT 
            strftime('%Y-%m', b.transaction_date) AS ym,
            b.clean_amount
        FROM base b
        LEFT JOIN dim_merchants dm ON b.info = dm.raw_info
        WHERE b.transaction_date IS NOT NULL
          AND COALESCE(dm.expense_type, 'EXPENSE') = 'EXPENSE'
    )
    SELECT 
        ym,
        ROUND(SUM(COALESCE(clean_amount, 0)), 2) AS total_amount,
        COUNT(*) AS tx_count
    FROM categorized
    GROUP BY ym
    ORDER BY ym DESC;
    """
    try:
        rows = run_query(query)
        month_data = next((r for r in rows if r["ym"] == month), None)
        total_expenses = float(month_data["total_amount"]) if month_data else 0.0
        tx_count = int(month_data["tx_count"]) if month_data else 0

        # Previous month calculation
        cur_year, cur_month = map(int, month.split('-'))
        prev_dt = date(cur_year, cur_month - 1, 1) if cur_month > 1 else date(cur_year - 1, 12, 1)
        prev_ym = prev_dt.strftime('%Y-%m')
        prev_data = next((r for r in rows if r["ym"] == prev_ym), None)
        prev_total = float(prev_data["total_amount"]) if prev_data else 0.0

        pct_change = None
        if prev_total > 0:
            pct_change = round(((total_expenses - prev_total) / prev_total) * 100, 1)

        return {
            "month": month,
            "totalExpenses": total_expenses,
            "transactionCount": tx_count,
            "previousMonthTotal": prev_total,
            "percentageChange": pct_change
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/dashboard/categories")
def get_dashboard_categories(month: str = Query(..., regex=r"^\d{4}-\d{2}$")):
    """
    Returns breakdown of genuine expenses by category for the specified month.
    """
    query = """
    WITH base AS (
        SELECT 
            tr.*, 
            COALESCE(
                TRY_CAST(te.transaction_datetime AS DATE),
                TRY_CAST(tr.load_date AS DATE)
            ) AS transaction_date,
            TRY_CAST(REPLACE(REPLACE(CAST(tr.amount AS VARCHAR), ',', ''), '₹', '') AS DOUBLE) AS clean_amount
        FROM transactions_refined AS tr 
        LEFT JOIN transactions_external AS te 
            ON CAST(tr.email_message_id AS VARCHAR) = CAST(te.email_message_id AS VARCHAR)
    )
    SELECT 
        COALESCE(dm.primary_category, 'Uncategorized') AS category,
        ROUND(SUM(COALESCE(b.clean_amount, 0)), 2) AS amount,
        COUNT(*) AS transactionCount
    FROM base b
    LEFT JOIN dim_merchants dm ON b.info = dm.raw_info
    WHERE strftime('%Y-%m', b.transaction_date) = ?
      AND COALESCE(dm.expense_type, 'EXPENSE') = 'EXPENSE'
    GROUP BY 1
    ORDER BY amount DESC;
    """
    try:
        rows = run_query(query, (month,))
        total = sum(r["amount"] for r in rows) or 1.0
        return [
            {
                "category": r["category"],
                "amount": float(r["amount"]),
                "percentage": round((r["amount"] / total) * 100, 1),
                "transactionCount": int(r["transactionCount"])
            }
            for r in rows
        ]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==============================================================================
# 6. MONTH-OVER-MONTH SPENDING ANALYTICS
# ==============================================================================
@app.get("/api/analytics/monthly-spending")
def get_monthly_spending():
    """
    Returns month-over-month aggregated outflows for interactive charting.
    """
    query = """
    WITH base AS (
        SELECT 
            tr.*, 
            COALESCE(
                TRY_CAST(te.transaction_datetime AS DATE),
                TRY_CAST(tr.load_date AS DATE)
            ) AS transaction_date,
            TRY_CAST(REPLACE(REPLACE(CAST(tr.amount AS VARCHAR), ',', ''), '₹', '') AS DOUBLE) AS clean_amount
        FROM transactions_refined AS tr 
        LEFT JOIN transactions_external AS te 
            ON CAST(tr.email_message_id AS VARCHAR) = CAST(te.email_message_id AS VARCHAR)
    )
    SELECT 
        strftime('%Y-%m', b.transaction_date) AS month,
        strftime('%b %Y', b.transaction_date) AS displayMonth,
        ROUND(SUM(COALESCE(b.clean_amount, 0)), 2) AS totalAmount,
        COUNT(*) AS transactionCount
    FROM base b
    LEFT JOIN dim_merchants dm ON b.info = dm.raw_info
    WHERE b.transaction_date IS NOT NULL
      AND COALESCE(dm.expense_type, 'EXPENSE') = 'EXPENSE'
    GROUP BY 1, 2
    ORDER BY month ASC;
    """
    try:
        return run_query(query)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==============================================================================
# 7. TRANSACTIONS & RECORD EDITING APIS
# ==============================================================================
@app.get("/api/transactions")
def get_transactions(
    month: str = Query(..., regex=r"^\d{4}-\d{2}$"),
    category: str = "all",
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    sort_by: str = "date",
    sort_order: str = "desc"
):
    """
    Returns paginated transaction records for the active month with category overrides.
    """
    allowed_sorts = {
        "date": "tx_date",
        "merchantName": "merchantName",
        "category": "category",
        "amount": "amount"
    }
    sort_col = allowed_sorts.get(sort_by, "tx_date")
    sort_dir = "ASC" if sort_order.lower() == "asc" else "DESC"
    offset = max(0, (page - 1) * page_size)

    # Use direct string comparison on precomputed month_key ('YYYY-MM')
    base_filter = "WHERE month_key = ?"
    params: List[Any] = [month.strip()]

    if category and category.strip().lower() != "all":
        base_filter += " AND LOWER(category) = LOWER(?)"
        params.append(category.strip())

    if search and search.strip():
        base_filter += " AND (LOWER(merchantName) LIKE LOWER(?) OR LOWER(description) LIKE LOWER(?))"
        term = f"%{search.strip()}%"
        params.extend([term, term])

    query = f"""
    WITH base AS (
        SELECT 
            tr.*,
            COALESCE(
                TRY_CAST(te.transaction_datetime AS DATE),
                TRY_CAST(tr.load_date AS DATE)
            ) AS transaction_date,
            TRY_CAST(REPLACE(REPLACE(CAST(tr.amount AS VARCHAR), ',', ''), '₹', '') AS DOUBLE) AS clean_amount
        FROM transactions_refined AS tr
        LEFT JOIN transactions_external AS te 
            ON CAST(tr.email_message_id AS VARCHAR) = CAST(te.email_message_id AS VARCHAR)
    ),
    enriched AS (
        SELECT 
            CAST(b.email_message_id AS VARCHAR) AS id,
            b.transaction_date AS tx_date,
            strftime('%Y-%m-%d', b.transaction_date) AS date,
            strftime('%Y-%m', b.transaction_date) AS month_key,
            COALESCE(b.info, 'Unknown') AS raw_info,
            COALESCE(dm.cleaned_name, b.info, 'Unknown') AS merchantName,
            COALESCE(dm.primary_category, b.category, 'Uncategorized') AS category,
            b.category AS manual_override_category,
            COALESCE(b.comments, dm.comments, b.info, '') AS description,
            COALESCE(b.clean_amount, 0.0) AS amount,
            COALESCE(b.bank, '-') AS paymentMethod,
            'DEBIT' AS type,
            COALESCE(dm.expense_type, 'EXPENSE') AS expense_type
        FROM base b
        LEFT JOIN dim_merchants dm ON b.info = dm.raw_info
        WHERE b.transaction_date IS NOT NULL
          AND COALESCE(dm.expense_type, 'EXPENSE') = 'EXPENSE'
    )
    SELECT 
        id,
        date,
        merchantName,
        COALESCE(category, manual_override_category) AS category,
        description,
        amount,
        paymentMethod,
        type,
        expense_type
    FROM enriched
    {base_filter} AND amount != 0
    ORDER BY {sort_col} {sort_dir}
    LIMIT ? OFFSET ?;
    """

    count_query = f"""
    WITH base AS (
        SELECT 
            tr.*,
            COALESCE(
                TRY_CAST(te.transaction_datetime AS DATE),
                TRY_CAST(tr.load_date AS DATE)
            ) AS transaction_date
        FROM transactions_refined AS tr
        LEFT JOIN transactions_external AS te 
            ON CAST(tr.email_message_id AS VARCHAR) = CAST(te.email_message_id AS VARCHAR)
    ),
    enriched AS (
        SELECT 
            strftime('%Y-%m', b.transaction_date) AS month_key,
            COALESCE(dm.canonical_name, b.info, 'Unknown') AS merchantName,
            COALESCE(b.category, dm.primary_category, 'Uncategorized') AS category,
            COALESCE(b.comments, dm.comments, b.info, '') AS description,
            COALESCE(dm.expense_type, 'EXPENSE') AS expense_type
        FROM base b
        LEFT JOIN dim_merchants dm ON b.info = dm.raw_info
        WHERE b.transaction_date IS NOT NULL
          AND COALESCE(dm.expense_type, 'EXPENSE') = 'EXPENSE'
    )
    SELECT COUNT(*) AS total
    FROM enriched
    {base_filter};
    """

    try:
        total_rows = run_query(count_query, tuple(params))
        total_count = total_rows[0]["total"] if total_rows else 0

        paginated_params = tuple(params + [page_size, offset])
        data = run_query(query, paginated_params)

        return {
            "transactions": data,
            "total": total_count,
            "page": page,
            "page_size": page_size
        }
    except Exception as e:
        print(f"[Error] /api/transactions failed: {e}")
        raise HTTPException(status_code=500, detail=f"Failed loading transactions: {str(e)}")

@app.post("/api/transaction/override")
def override_single_transaction(req: SingleTransactionOverrideRequest, _=Depends(require_admin)):
    """
    Scope 1: Updates category & context note for ONLY this specific transaction in transactions_refined.
    """
    sql = """
    UPDATE transactions_refined
    SET category = ?,
        comments = ?
    WHERE CAST(email_message_id AS VARCHAR) = CAST(? AS VARCHAR);
    """
    try:
        clean_cat = req.category.strip()
        clean_comments = req.comments.strip() if req.comments else None
        execute_write(sql, (clean_cat, clean_comments, req.email_message_id))
        return {
            "status": "success",
            "message": f"Successfully updated transaction {req.email_message_id} to category '{clean_cat}'"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed transaction override: {str(e)}")

@app.post("/api/merchant/update")
def update_merchant(req: MerchantUpdateRequest, _=Depends(require_admin)):
    """
    Scope 2: Global update in dim_merchants affecting all past and future records for this merchant.
    """
    sql = """
    INSERT INTO dim_merchants (
        raw_info, canonical_name, cleaned_name, primary_category, expense_type, comments, is_verified, updated_at
    )
    VALUES (?, ?, ?, ?, ?, ?, TRUE, CURRENT_TIMESTAMP)
    ON CONFLICT (raw_info) DO UPDATE SET
        canonical_name = EXCLUDED.canonical_name,
        cleaned_name = EXCLUDED.cleaned_name,
        primary_category = EXCLUDED.primary_category,
        expense_type = EXCLUDED.expense_type,
        comments = EXCLUDED.comments,
        is_verified = TRUE,
        updated_at = CURRENT_TIMESTAMP;
    """
    try:
        raw = req.raw_info.replace("%20", " ").strip()
        canonical = (req.canonical_name or raw).replace("%20", " ").strip()
        cat = req.category.strip()
        comments_val = req.comments.strip() if req.comments else None
        execute_write(sql, (raw, canonical, canonical, cat, req.expense_type, comments_val))
        return {
            "status": "success",
            "message": f"Updated global mapping for '{canonical}' to category '{cat}'"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed updating dim_merchants: {str(e)}")


# ==============================================================================
# 8. DYNAMIC CATEGORIES
# ==============================================================================
@app.get("/api/categories")
def get_categories():
    """Returns all distinct primary categories directly from DuckDB (merchants + manual overrides)."""
    sql = """
    SELECT DISTINCT TRIM(LOWER(category)) AS category
    FROM (
        SELECT primary_category AS category 
        FROM dim_merchants 
        WHERE primary_category IS NOT NULL AND TRIM(primary_category) != ''
        
        UNION ALL
        
        SELECT category 
        FROM transactions_refined 
        WHERE category IS NOT NULL AND TRIM(category) != ''
    ) combined
    ORDER BY category ASC;
    """
    try:
        rows = run_query(sql)
        categories = [r["category"] for r in rows if r.get("category")]
        return {"categories": categories}
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to fetch categories: {str(e)}"
        )

# ==============================================================================
# 8. CONVERSATIONAL AI ASSISTANT (Google ADK / LM Studio / DuckDB Integration)
# ==============================================================================
@app.post("/api/agent/chat")
async def chat_with_agent(req: AgentChatRequest):
    """
    Conversational assistant powered by Google ADK + LM Studio (gemma-4-e4b-it)
    with strictly read-only DuckDB access.
    """
    if not req.message or not req.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    try:
        return await spendwise_agent_service.chat(
            message=req.message,
            month=req.month,
            session_id=req.session_id,
        )
    except Exception as exc:
        err_msg = str(exc)
        if "Connection" in err_msg or "connect" in err_msg.lower() or "1234" in err_msg:
            return {
                "text": "Could not reach LM Studio at http://127.0.0.1:1234/v1. Please ensure LM Studio is running with 'gemma-4-e4b-it' loaded.",
                "structured": None,
                "session_id": req.session_id,
            }
        raise HTTPException(status_code=500, detail=f"Agent execution failed: {err_msg}")

# ==============================================================================
# 9. STATIC FILES SERVING (Single-Page App)
# ==============================================================================
static_dir = Path(__file__).parent / "static"
if static_dir.exists():
    app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8085, reload=True)