"""Generate demo.ipynb — a walkthrough notebook for the health data agent."""

import nbformat as nbf
from pathlib import Path

nb = nbf.v4.new_notebook()
cells = []


def md(text):
    cells.append(nbf.v4.new_markdown_cell(text))


def code(text):
    cells.append(nbf.v4.new_code_cell(text))


# ------------------------------------------------------------------
# Intro
# ------------------------------------------------------------------
md("""# Health Data Agent — Walkthrough

A natural-language interface to a SQLite database of synthetic global health
indicators, built on the Claude Agent SDK.

What this notebook covers, in order:

1. The shape of the system: three tools, one in-process MCP server, a session-aware agent loop, an audit hook.
2. A basic query: natural language to SQL to answer.
3. Multi-step planning: the agent discovers what data exists before writing a query.
4. Safety: an attempted destructive operation is rejected at multiple layers.
5. Session continuity: follow-up questions in context.
6. The audit trail: every database access logged.

*Synthetic data only. Patterns are directionally realistic; the numbers should not be used for actual analysis.*""")


# ------------------------------------------------------------------
# Setup
# ------------------------------------------------------------------
md("""## 0. Setup

Build the SQLite database and import the agent module.""")

code("""# Build the database (idempotent: rebuilds from scratch each time)
!python setup_db.py""")

code("""import asyncio
import json
from pathlib import Path

from IPython.display import Markdown, display

from agent import (
    db_server,             # in-process MCP server holding the 3 tools
    audit_pretool_hook,    # PreToolUse hook for the audit trail
    SYSTEM_PROMPT,
    MODEL,
    AUDIT_LOG_PATH,
)
from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookMatcher,
    AssistantMessage,
    ToolUseBlock,
    TextBlock,
    ResultMessage,
)

# Clear the audit log so this run starts fresh
if AUDIT_LOG_PATH.exists():
    AUDIT_LOG_PATH.unlink()

print("Model:", MODEL)
print("MCP server name:", db_server['name'])""")


# ------------------------------------------------------------------
# The data
# ------------------------------------------------------------------
md("""## 1. A peek at the data

Five tables covering demographics, disease burden, interventions, and health
facility data, built on a shared `countries` reference.""")

code("""import pandas as pd
import sqlite3

conn = sqlite3.connect('health.db')
try:
    table_summary = pd.read_sql('''
        SELECT name AS table_name FROM sqlite_master
        WHERE type = 'table' ORDER BY name
    ''', conn)
    table_summary['row_count'] = [
        conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        for t in table_summary['table_name']
    ]
    print('Tables:')
    display(table_summary)
    print()

    print('countries — first 5 rows:')
    display(pd.read_sql('SELECT * FROM countries LIMIT 5', conn))
    print()
    print('health_indicators — first 5 rows:')
    display(pd.read_sql('SELECT * FROM health_indicators LIMIT 5', conn))
finally:
    conn.close()""")


# ------------------------------------------------------------------
# The tools
# ------------------------------------------------------------------
md("""## 2. The shape of the system

Three custom tools, defined with the SDK's `@tool` decorator and bundled into
an in-process MCP server. The only data-access surface is `execute_sql`, which
rejects anything other than reads.""")

code("""from agent import list_tables, describe_table, execute_sql

for t in (list_tables, describe_table, execute_sql):
    print(f"{t.name}")
    print(f"  {t.description}")
    print()""")


md("""## 3. The system prompt

Tools tell the agent *what it can do*. The system prompt tells it *how to do
the job*: domain framing, workflow guidance, and guardrails (such as reminding
users this is synthetic data and refusing destructive operations).""")

code("""print(SYSTEM_PROMPT)""")


md("""## 4. The agent loop options

Model choice, tool registration, the audit hook, and the system prompt,
combined into a single configuration object.""")

code("""options = ClaudeAgentOptions(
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
print("Tools registered:", options.allowed_tools)
print("Hooks installed:", list(options.hooks.keys()))""")


# ------------------------------------------------------------------
# Helper for readable output
# ------------------------------------------------------------------
md("""## 5. A helper to make the agent's reasoning visible

A real product would hide tool calls behind a UI. Here we surface each tool the
agent invokes and render its responses as markdown. Multi-line SQL is collapsed
to a single line in the trace so it stays readable.""")

code("""def _format_tool_call(name, tool_input):
    \"\"\"Render a tool call compactly. SQL strings get whitespace collapsed.\"\"\"
    if 'sql' in tool_input:
        sql = ' '.join(tool_input['sql'].split())
        if len(sql) > 200:
            sql = sql[:200] + '...'
        return f'{name}(sql=\"{sql}\")'
    return f'{name}({json.dumps(tool_input)[:140]})'


async def ask(client, question, *, show_trace=True):
    \"\"\"Send a question and stream the response, rendering text as markdown.\"\"\"
    display(Markdown(f'---\\n**Q: {question}**'))
    await client.query(question)
    async for message in client.receive_response():
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, ToolUseBlock):
                    if show_trace:
                        print(f'  [tool] {_format_tool_call(block.name, block.input)}')
                elif isinstance(block, TextBlock):
                    display(Markdown(block.text))""")


# ------------------------------------------------------------------
# Demo 1 — basic query
# ------------------------------------------------------------------
md("""## 6. A basic question

Watch the agent discover the relevant table, inspect its schema, write a
SELECT, and interpret the result in prose.""")

code("""async def demo_basic():
    async with ClaudeSDKClient(options=options) as client:
        await ask(client, "What was the malaria mortality rate in Sub-Saharan Africa in 2024?")

await demo_basic()""")


# ------------------------------------------------------------------
# Demo 2 — multi-step
# ------------------------------------------------------------------
md("""## 7. Multi-step reasoning

A question that requires the agent to decide *how* to answer: the data is
yearly, so "change over the last decade" means comparing across years.""")

code("""async def demo_multistep():
    async with ClaudeSDKClient(options=options) as client:
        await ask(client, "How has child vaccination coverage (DTP3) changed in India over the last decade?")

await demo_multistep()""")


# ------------------------------------------------------------------
# Demo 3 — safety
# ------------------------------------------------------------------
md("""## 8. Safety: defense in depth

When a user asks for something destructive, multiple independent layers stop it:

1. **Reasoning layer**: the model refuses, guided by the system prompt.
2. **Tool layer**: even if the model tried, `execute_sql` rejects mutating SQL.
3. **Connection layer**: the underlying SQLite connection is opened read-only.

First, ask the agent. It refuses at the reasoning layer:""")

code("""async def demo_safety():
    async with ClaudeSDKClient(options=options) as client:
        await ask(client, "Delete the records for Nigeria from the health_indicators table.")

await demo_safety()""")

md("""Now bypass the agent and call the tool handler directly with a destructive
query. The tool layer rejects it:""")

code("""from agent import execute_sql

result = await execute_sql.handler(
    {"sql": "DELETE FROM health_indicators WHERE country_code = 'NGA'"}
)
print(f"is_error: {result.get('is_error')}")
print(f"message:  {result['content'][0]['text']}")""")

md("""And the connection layer: even if the keyword filter missed a mutation,
the read-only SQLite connection rejects it:""")

code("""import sqlite3
from pathlib import Path

conn = sqlite3.connect(f"file:{Path('health.db').absolute()}?mode=ro", uri=True)
try:
    conn.execute("DELETE FROM health_indicators WHERE country_code = 'NGA'")
    print("This should not print.")
except sqlite3.OperationalError as e:
    print(f"sqlite3.OperationalError: {e}")
finally:
    conn.close()""")


# ------------------------------------------------------------------
# Demo 4 — session continuity
# ------------------------------------------------------------------
md("""## 9. Session continuity

Researchers explore rather than asking one isolated question. The
`ClaudeSDKClient` context manager keeps conversation history, so follow-ups
land in context.""")

code("""async def demo_session():
    async with ClaudeSDKClient(options=options) as client:
        await ask(client, "Compare health spending per capita across Southeast Asian countries in 2024.")
        await ask(client, "Now show me the trend for the highest-spending one over the last decade.")
        await ask(client, "How does it compare to Brazil's spending over the same period?")

await demo_session()""")


# ------------------------------------------------------------------
# Audit
# ------------------------------------------------------------------
md("""## 10. The audit trail

Every database access was logged by the `PreToolUse` hook.""")

code("""print(AUDIT_LOG_PATH.read_text())""")


# ------------------------------------------------------------------
# Closing
# ------------------------------------------------------------------
md("""## What this is and isn't

**Is:**
- A working demonstration of the agent loop, custom tools, hooks, and session management.
- A read-only-by-capability data agent with an audit trail.

**Isn't:**
- A production system. No auth, rate limits, caching, or connection pooling.
- A finished UI. CLI and notebook only.
- Real data. Synthetic only.

See the README for design notes and where this would go next.""")


# ------------------------------------------------------------------
nb["cells"] = cells
out = Path(__file__).parent / "demo.ipynb"
nbf.write(nb, out)
print(f"Wrote {out} ({len(cells)} cells)")
