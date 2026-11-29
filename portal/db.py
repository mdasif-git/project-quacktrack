import os
from pathlib import Path
from dotenv import load_dotenv
import duckdb
from typing import List, Dict, Any

load_dotenv()

raw_db_path = os.environ.get("DUCKDB_PATH")
if not raw_db_path:
    raise ValueError("DUCKDB_PATH environment variable is not set in .env")

DB_PATH = Path(raw_db_path)

# ==============================================================================
# 1. DATABASE CONFIGURATION & HELPERS
# ==============================================================================
DB_PATH_RAW = os.environ.get(
    "DUCKDB_PATH",
    "D:/projects/project-quacktrack/data/duck_db/expenses_transactions.db"
)
DB_PATH = Path(DB_PATH_RAW)

def get_db_connection(read_only: bool = True) -> duckdb.DuckDBPyConnection:
    if not DB_PATH.exists():
        raise FileNotFoundError(f"DuckDB database not found at {DB_PATH}")
    return duckdb.connect(database=str(DB_PATH), read_only=read_only)

def run_query(sql: str, params: tuple = ()) -> List[Dict[str, Any]]:
    """Executes a read-only query and returns rows as list of dicts."""
    with get_db_connection(read_only=True) as con:
        cur = con.execute(sql, params)
        cols = [desc[0] for desc in cur.description]
        rows = cur.fetchall()
        return [dict(zip(cols, row)) for row in rows]

def execute_write(sql: str, params: tuple = ()) -> None:
    """Executes a write query (UPDATE, INSERT, ALTER) in read-write mode."""
    with get_db_connection(read_only=False) as con:
        con.execute(sql, params)