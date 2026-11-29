import json
import os
from pathlib import Path
import duckdb
from openai import OpenAI
from dotenv import load_dotenv
load_dotenv()
import os
from google.adk.agents import Agent
from google.adk.models.lite_llm import LiteLlm
from .tools import execute_sql_query



#Local settings
api_base = "http://127.0.0.1:1234/v1"
api_token=os.environ.get("LMSTUDIO_API_TOKEN")
lms_model_name = "openai/gemma-4-e4b-it"
# 1. Verify NVIDIA API key
NVIDIA_API_KEY = os.environ.get("NVIDIA_API_KEY")
if not NVIDIA_API_KEY:
    raise ValueError("NVIDIA_API_KEY is not set.")

# 2. Configure the LiteLlm model wrapper for NVIDIA NIM
# model_instance = LiteLlm(
#     model="openai/google/gemma-4-31b-it",
#     api_base="https://integrate.api.nvidia.com/v1",
#     api_key=NVIDIA_API_KEY,
# )
model_instance = LiteLlm(
    model=lms_model_name,
    api_base=api_base,
    api_key=api_token,
)


SYSTEM_INSTRUCTION = """
You are a financial data assistant with direct read-only access to a DuckDB database.

Operational Guidelines:
1. When asked what data exists or to answer transaction questions, your first step MUST be to inspect the database schema using `execute_sql_query` (e.g., run `SHOW TABLES;` or `DESCRIBE <table_name>;`).
2. Only write SELECT queries based on confirmed table names and column names.
3. If a table contains many rows, use `LIMIT` clauses (e.g., LIMIT 10) for exploratory queries.
4. Present your findings clearly using formatted markdown tables and concise summaries.
"""

# 3. Define the ADK Agent
# Point to your Nemotron model identifier
root_agent = Agent(
    name="nemotron_financial_agent",
    model=model_instance,
    description="QuackTrack financial assistant powered by NVIDIA Nemotron.",
    instruction=SYSTEM_INSTRUCTION,
    tools = [execute_sql_query]
)