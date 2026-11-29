from pathlib import Path
import duckdb
import os
from dotenv import load_dotenv
load_dotenv()

db_path = os.environ.get("DUCKDB_PATH")
DUCKDB_PATH = Path(
    db_path
)


def execute_sql_query(sql_query: str) -> str:
    """Executes a read-only SQL query against the local DuckDB database.

    Use this tool to:
    1. Discover database schema using commands like 'SHOW TABLES;' or 'DESCRIBE <table_name>;'.
    2. Query rows, summarize totals, and inspect transactions.

    Args:
        sql_query: A valid DuckDB SQL query (SELECT, SHOW, DESCRIBE, PRAGMA only).

    Returns:
        The query results rendered as a formatted table string, or an error description.
    """
    # Guard against accidental write/drop mutations
    normalized = sql_query.strip().lower()
    disallowed_keywords = (
        "insert",
        "update",
        "delete",
        "drop",
        "alter",
        "create",
        "truncate",
    )
    if any(normalized.startswith(keyword) for keyword in disallowed_keywords):
        return (
            f"Error: Disallowed operation. Only read-only queries are permitted."
        )

    if not DUCKDB_PATH.exists():
        return f"Database file not found at: {DUCKDB_PATH}"

    try:
        # Open in read_only mode so active Dagster runs aren't locked
        with duckdb.connect(database=str(DUCKDB_PATH), read_only=True) as con:
            df = con.execute(sql_query).fetchall()
            # Format as clean markdown table for the LLM to read
            return df
    except Exception as exc:
        return f"DuckDB execution error: {str(exc)}"