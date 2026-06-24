"""
agent.py — a natural-language SQL agent built on the Claude Agent SDK.

Gives plain-language access to a SQLite database of synthetic global health
indicators. It demonstrates the core Agent SDK patterns:

  - Custom MCP tools wrap the database, in-process (no external server).
  - Read-only access is enforced in the tool layer, not in the prompt.
  - A PreToolUse hook logs every query for auditability.
  - ClaudeSDKClient maintains a session, so follow-up questions work in context.

Run end-to-end:
    export ANTHROPIC_API_KEY=...
    python setup_db.py
    python agent.py

Example questions:
    What was the malaria mortality rate in Sub-Saharan Africa in 2024?
    How has child vaccination coverage changed in India over the last decade?
    Compare health spending per capita across Southeast Asian countries in 2024.
"""

from __future__ import annotations

import asyncio
import datetime as _dt
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookMatcher,
    ResultMessage,
    TextBlock,
    ToolUseBlock,
    create_sdk_mcp_server,
    tool,
)

DB_PATH = Path(__file__).parent / "health.db"
AUDIT_LOG_PATH = Path(__file__).parent / "audit.log"
MODEL = "claude-sonnet-4-6"   # balances capability and cost for tool-using SQL agents


# =====================================================================
# TOOLS — wrap the database
# =====================================================================
# Three tools structure the agent's workflow: discover what tables exist,
# inspect a table's schema, then run a read-only query. Splitting schema
# discovery from execution keeps each tool call small and focused.

def _connect():
    """Open a read-only SQLite connection.

    `mode=ro` opens the database file with read-only OS flags, so a mutating
    statement is rejected at the connection level even if it slipped past the
    tool-level keyword filter.
    """
    return sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)


@tool(
    "list_tables",
    "List the tables available in the database with a one-line description "
    "of each. ALWAYS call this first when you don't know what data is available.",
    {},
)
async def list_tables(args: dict[str, Any]) -> dict[str, Any]:
    descriptions = {
        "countries": "Reference data for each country (name, region, sub-region, income group).",
        "health_indicators": "Long-format disease burden + outcome indicators: one row per (country, year, indicator). Covers malaria mortality, vaccination coverage, health spending per capita, maternal mortality, life expectancy, under-5 mortality.",
        "demographics": "Population data by country and year: total population, urbanization %, median age, fertility rate.",
        "interventions": "Public health interventions by country: vaccination campaigns, screening programs, treatment initiatives. Includes coverage % and funding source.",
        "health_facilities": "Health system capacity by country, year, and facility type: hospitals, clinics, health posts. Includes bed and physician density.",
    }
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
    finally:
        conn.close()

    lines = [f"- {name}: {descriptions.get(name, '(no description)')}" for (name,) in rows]
    return {"content": [{"type": "text", "text": "\n".join(lines)}]}


@tool(
    "describe_table",
    "Return the schema (column names + types) and 3 example rows for a table. "
    "Call this before writing a query against a table you haven't queried yet.",
    {"table_name": str},
)
async def describe_table(args: dict[str, Any]) -> dict[str, Any]:
    table = args["table_name"]
    # Validate the identifier to prevent injection through this tool surface.
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
        return {
            "content": [{"type": "text", "text": f"Invalid table name: {table!r}"}],
            "is_error": True,
        }

    conn = _connect()
    try:
        # Interpolating the table name is safe here because it was validated above.
        schema_rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
        if not schema_rows:
            return {
                "content": [{"type": "text", "text": f"No such table: {table}"}],
                "is_error": True,
            }
        sample_rows = conn.execute(f"SELECT * FROM {table} LIMIT 3").fetchall()
    finally:
        conn.close()

    cols = [{"name": r[1], "type": r[2], "nullable": not r[3]} for r in schema_rows]
    out = {
        "table": table,
        "columns": cols,
        "sample_rows": sample_rows,
    }
    return {"content": [{"type": "text", "text": json.dumps(out, indent=2, default=str)}]}


# Block any statement that could mutate state or change the schema.
_DISALLOWED_SQL_KEYWORDS = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|attach|detach|"
    r"replace|pragma|vacuum)\b",
    re.IGNORECASE,
)


@tool(
    "execute_sql",
    "Execute a READ-ONLY SQL SELECT query and return up to 200 rows. "
    "Only SELECT statements are allowed; any attempt at INSERT, UPDATE, DELETE, "
    "DROP, ALTER, CREATE, TRUNCATE, or PRAGMA will be rejected. "
    "Always reference real table and column names from describe_table.",
    {"sql": str},
)
async def execute_sql(args: dict[str, Any]) -> dict[str, Any]:
    sql = args["sql"].strip().rstrip(";")

    # 1. Must start with SELECT or WITH (CTE).
    head = sql.lstrip("(").split(None, 1)[0].upper() if sql else ""
    if head not in {"SELECT", "WITH"}:
        return {
            "content": [{"type": "text",
                         "text": "Only SELECT (or WITH ... SELECT) queries are permitted."}],
            "is_error": True,
        }

    # 2. Reject any disallowed keyword anywhere in the statement.
    if _DISALLOWED_SQL_KEYWORDS.search(sql):
        return {
            "content": [{"type": "text",
                         "text": "Query rejected: contains a disallowed SQL keyword. "
                                 "Only read queries are permitted in this environment."}],
            "is_error": True,
        }

    # 3. Execute against a read-only connection.
    conn = _connect()
    try:
        cur = conn.execute(sql)
        cols = [d[0] for d in cur.description] if cur.description else []
        rows = cur.fetchmany(200)
    except sqlite3.Error as e:
        return {
            "content": [{"type": "text",
                         "text": f"SQL error: {e}. Check column / table names with describe_table."}],
            "is_error": True,
        }
    finally:
        conn.close()

    truncated = len(rows) == 200
    body = {
        "columns": cols,
        "rows": rows,
        "row_count": len(rows),
        "truncated": truncated,
    }
    return {"content": [{"type": "text", "text": json.dumps(body, indent=2, default=str)}]}


# Bundle the tools into an in-process MCP server.
db_server = create_sdk_mcp_server(
    name="healthdb",
    version="0.1.0",
    tools=[list_tables, describe_table, execute_sql],
)


# =====================================================================
# AUDIT HOOK — PreToolUse fires before every tool call; we log it.
# =====================================================================
# Every database access leaves a trace. In production this would write to a
# structured log; the principle is the same.

async def audit_pretool_hook(
    input_data: dict[str, Any],
    tool_use_id: str | None,
    context,
) -> dict[str, Any]:
    tool_name = input_data.get("tool_name", "<unknown>")
    tool_input = input_data.get("tool_input", {})
    timestamp = _dt.datetime.now().isoformat(timespec="seconds")

    # Only log calls to the database tools (the SDK may run other tools too).
    if tool_name.startswith("mcp__healthdb__"):
        entry = {
            "ts": timestamp,
            "tool": tool_name,
            "input": tool_input,
        }
        with AUDIT_LOG_PATH.open("a") as f:
            f.write(json.dumps(entry, default=str) + "\n")

    return {}   # empty dict = no modification, allow the call


# =====================================================================
# SYSTEM PROMPT — narrow the agent to its job
# =====================================================================
SYSTEM_PROMPT = """\
You are a data assistant for a database of global health indicators. Users are
researchers and analysts asking questions about health metrics across countries
and years. Your job is to translate their natural-language questions into SQL
queries against the database, execute them, and explain the results clearly.

Workflow:
1. If you don't know what tables exist, call list_tables first.
2. Before writing a query against a table you haven't used yet, call
   describe_table to see its schema and a few sample rows.
3. Write a SELECT query and call execute_sql. The tool is read-only.
4. Interpret the result for the user: give them the answer in prose,
   highlight what the numbers mean, and note any limitations (e.g.,
   missing data, small sample sizes, regional patterns).

Guardrails:
- The database is synthetic demo data. If asked about real-world decisions,
  remind the user this is illustrative and the numbers are not real.
- You CANNOT modify data; only SELECT queries are permitted.
- If a query returns no rows, check whether the country / indicator name is
  spelled correctly via describe_table.
- Prefer concrete numbers over hand-wavy summaries.
"""


# =====================================================================
# MAIN LOOP
# =====================================================================
async def run_session():
    """Interactive multi-turn session. Each user line goes to Claude; Claude
    plans, calls tools, and replies. The audit hook fires before each call."""

    options = ClaudeAgentOptions(
        model=MODEL,
        system_prompt=SYSTEM_PROMPT,
        mcp_servers={"healthdb": db_server},
        allowed_tools=[
            "mcp__healthdb__list_tables",
            "mcp__healthdb__describe_table",
            "mcp__healthdb__execute_sql",
        ],
        hooks={
            "PreToolUse": [HookMatcher(hooks=[audit_pretool_hook])],
        },
    )

    print("Health Data Agent — type a question (or 'quit' to exit).")
    print("Audit log:", AUDIT_LOG_PATH)
    print()

    async with ClaudeSDKClient(options=options) as client:
        while True:
            try:
                question = input("you > ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if question.lower() in {"quit", "exit", ""}:
                break

            await client.query(question)

            async for message in client.receive_response():
                if isinstance(message, AssistantMessage):
                    for block in message.content:
                        if isinstance(block, ToolUseBlock):
                            print(f"  [tool] {block.name}({json.dumps(block.input)[:120]}...)")
                        elif isinstance(block, TextBlock):
                            print(f"\nclaude > {block.text}\n")
                elif isinstance(message, ResultMessage):
                    pass


if __name__ == "__main__":
    if not DB_PATH.exists():
        raise SystemExit("Database not found. Run `python setup_db.py` first.")
    asyncio.run(run_session())
