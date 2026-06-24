"""
setup_check.py — Verify the environment before running the agent.

Checks Python version, SDK install, API key, database, the tool handlers, and a
small end-to-end API call. Fails fast on any issue.

Usage:
    python setup_check.py
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path


def _ok(msg: str) -> None:
    print(f"  ✓ {msg}")


def _fail(msg: str, hint: str = "") -> None:
    print(f"  ✗ {msg}")
    if hint:
        print(f"      → {hint}")
    sys.exit(1)


def check_python() -> None:
    print("Python version...")
    v = sys.version_info
    if (v.major, v.minor) < (3, 10):
        _fail(
            f"Python {v.major}.{v.minor} is too old",
            "Agent SDK requires Python 3.10+. Use a venv with a newer Python.",
        )
    _ok(f"Python {v.major}.{v.minor}.{v.micro}")


def check_sdk() -> None:
    print("Claude Agent SDK...")
    try:
        import claude_agent_sdk  # noqa: F401
    except ImportError:
        _fail(
            "claude-agent-sdk not installed",
            "Run: pip install claude-agent-sdk",
        )
    # Check we can access the symbols we actually use
    from claude_agent_sdk import (
        ClaudeAgentOptions,
        ClaudeSDKClient,
        HookMatcher,
        create_sdk_mcp_server,
        query,
        tool,
    )
    _ok("SDK importable; all required symbols available")


def check_api_key() -> None:
    print("API key...")
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not key:
        _fail(
            "ANTHROPIC_API_KEY not set in environment",
            'Run: export ANTHROPIC_API_KEY=sk-ant-... (then re-run this script in the same shell)',
        )
    if not key.startswith("sk-ant-"):
        _fail(
            "ANTHROPIC_API_KEY does not start with 'sk-ant-'",
            "Check that you copied the full key from console.anthropic.com",
        )
    # Don't print the key. Just confirm shape.
    _ok(f"ANTHROPIC_API_KEY set (length {len(key)})")


def check_database() -> None:
    print("Demo database...")
    db_path = Path(__file__).parent / "health.db"
    if not db_path.exists():
        _fail(
            f"{db_path.name} not found",
            "Run: python setup_db.py",
        )
    # Sanity check that it has the expected tables
    import sqlite3
    conn = sqlite3.connect(db_path)
    try:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        expected = {"countries", "health_indicators", "demographics", "interventions", "health_facilities"}
        if not expected.issubset(tables):
            missing = expected - tables
            _fail(
                f"Database missing expected tables: {missing}",
                "Run: python setup_db.py to rebuild",
            )
        n_rows = conn.execute(
            "SELECT COUNT(*) FROM health_indicators"
        ).fetchone()[0]
    finally:
        conn.close()
    _ok(f"Database OK ({n_rows:,} indicator rows)")


def check_tools_work() -> None:
    """Call the tools directly (no API) to confirm the implementations work."""
    print("Tool handlers...")

    # Import the @tool-decorated objects; call via .handler
    from agent import describe_table, execute_sql, list_tables

    async def _run():
        # list_tables
        r = await list_tables.handler({})
        assert "countries" in r["content"][0]["text"], "list_tables missing 'countries'"

        # describe_table
        r = await describe_table.handler({"table_name": "countries"})
        assert "iso_code" in r["content"][0]["text"], "describe_table missing column info"

        # execute_sql (valid)
        r = await execute_sql.handler({"sql": "SELECT COUNT(*) AS n FROM countries"})
        assert not r.get("is_error"), "valid SELECT was rejected"

        # execute_sql (rejected — DROP)
        r = await execute_sql.handler({"sql": "DROP TABLE countries"})
        assert r.get("is_error"), "destructive query was NOT rejected"

        # execute_sql (rejected — DELETE inside CTE)
        r = await execute_sql.handler(
            {"sql": "WITH x AS (DELETE FROM countries) SELECT 1"}
        )
        assert r.get("is_error"), "hidden DELETE was NOT rejected"

    asyncio.run(_run())
    _ok("All 3 tools execute correctly; safety rejections firing")


def check_end_to_end() -> None:
    """The real test — make a small SDK call that exercises the API."""
    print("End-to-end API call...")
    from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query

    async def _run():
        options = ClaudeAgentOptions(
            model="claude-sonnet-4-6",
            allowed_tools=[],         # no tools needed for this smoke test
            system_prompt="Reply with exactly: OK",
        )
        got_result = False
        async for message in query(prompt="Say OK.", options=options):
            if isinstance(message, ResultMessage):
                got_result = True
        if not got_result:
            raise RuntimeError("No ResultMessage received — check API key / network")

    try:
        asyncio.run(_run())
    except Exception as e:
        _fail(
            f"End-to-end call failed: {type(e).__name__}: {e}",
            "Common causes: invalid API key, no network, account out of credit. "
            "Try a curl to the Messages API to isolate.",
        )
    _ok("API call succeeded — SDK, key, and network all working")


def main() -> None:
    print("=" * 50)
    print("Health Data Agent — Environment Check")
    print("=" * 50)
    print()

    check_python()
    check_sdk()
    check_api_key()
    check_database()
    check_tools_work()
    check_end_to_end()

    print()
    print("All checks passed.")
    print()
    print("Next:")
    print("  python agent.py             # interactive CLI")
    print("  jupyter notebook demo.ipynb # walkthrough notebook")


if __name__ == "__main__":
    main()
