# Health Data Agent

A natural-language SQL agent built on the [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python). It lets you ask plain-language questions about a database of (synthetic) global health indicators, and answers them by writing and running SQL on your behalf.

```
you > How has child vaccination coverage changed in India over the last decade?

  [tool] list_tables()
  [tool] describe_table(table_name="health_indicators")
  [tool] execute_sql(sql="SELECT year, value FROM health_indicators WHERE ...")

claude > India's DTP3 coverage rose from about 78% in 2015 to roughly 91% in
2024, a gain of ~13 points. The increase is steady year over year, with the
fastest improvement between 2016 and 2019...
```

It is a small, self-contained project meant to show how the core Agent SDK pieces fit together: custom tools, an in-process MCP server, a multi-turn session loop, lifecycle hooks, and a capability-based safety model. The data is synthetic.

## How it works

The agent has three tools that wrap a read-only SQLite database:

```
                      ┌──────────────────────────────┐
   user question ───▶ │        agent loop            │
                      │  (ClaudeSDKClient session)   │
                      └──────────────┬───────────────┘
                                     │ calls tools
                       ┌─────────────▼─────────────┐
   PreToolUse hook ◀── │  list_tables              │
   (audit log)         │  describe_table           │ ─▶ read-only SQLite
                       │  execute_sql (SELECT only)│
                       └───────────────────────────┘
```

Splitting schema discovery (`list_tables`, `describe_table`) from execution (`execute_sql`) gives the agent a natural plan: find out what data exists, look at the relevant table, then write a query. Each tool call stays small and focused, and the agent inspects the schema before composing SQL rather than guessing at column names.

## Design notes

**Safety is enforced by capability, not by instruction.** The system prompt asks the agent to stay read-only, but that is the weakest layer. The real enforcement lives below the model:

1. **Tool layer** — `execute_sql` only accepts statements beginning with `SELECT` or `WITH`, and rejects any disallowed keyword (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `PRAGMA`, and so on).
2. **Connection layer** — the SQLite connection is opened with `mode=ro`, so a mutating statement is rejected at the file-handle level even if it slipped past the keyword filter.

These layers are independent, so a gap in one is covered by the other. On a server-based database like Postgres you would add a third layer by connecting as a role with only `SELECT` grants; the tool-level filter still earns its place there because it produces a faster, clearer error the agent can recover from than a permission-denied.

**Every database access is audited.** A `PreToolUse` hook logs each tool call (tool name, inputs, timestamp) to `audit.log` before it runs. In production this would write to structured logging, but the primitive is the same: every query leaves a trace.

**Why the Agent SDK and not the Messages API?** The SDK runs the agent loop for you and provides the session memory, MCP tool integration, and lifecycle hooks this project relies on. The Messages API is lighter when an interaction is one or two turns over a fixed tool surface; the SDK fits multi-step exploration, a growing tool surface, and production concerns like auditing. The tradeoff is a heavier dependency (it runs a CLI subprocess) and an opinionated async/MCP design.

## Quickstart

Requires Python 3.10+ and an Anthropic API key. Running the agent calls the Anthropic API (Claude Sonnet), so it incurs normal API usage.

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Set your API key
export ANTHROPIC_API_KEY=sk-ant-...      # or copy .env.example to .env

# 3. Build the synthetic database
python setup_db.py

# 4. (optional) Verify the environment end to end
python setup_check.py

# 5. Run it
python agent.py                 # interactive CLI
# or
jupyter notebook demo.ipynb     # annotated walkthrough
```

Example questions:

- What was the malaria mortality rate in Sub-Saharan Africa in 2024?
- Compare health spending per capita across Southeast Asian countries in 2024.
- Which countries improved under-5 mortality the most between 2010 and 2024?

## Project structure

```
agent.py            The agent: tools, MCP server, audit hook, system prompt, CLI loop
setup_db.py         Builds the synthetic SQLite database (health.db)
setup_check.py      Preflight checks: Python, SDK, API key, DB, tools, end-to-end call
build_notebook.py   Regenerates demo.ipynb
demo.ipynb          Annotated walkthrough of the agent's behavior
requirements.txt    Dependencies
```

## The data

Five tables (`countries`, `health_indicators`, `demographics`, `interventions`, `health_facilities`) covering 20 countries from 2010 to 2025. Values are synthetic but follow directionally realistic regional and income-group patterns (for example, malaria mortality is higher in Sub-Saharan Africa and declining; vaccination coverage rises with income group). **The numbers are not real and should not be used for any actual analysis.**

## What this is and isn't

It is a working demonstration of the agent loop, custom tools, hooks, session management, and a read-only-by-capability safety model with an audit trail. It is not a production system: there is no authentication, rate limiting, caching, or connection pooling, the interface is CLI/notebook only, and the data is synthetic.

## License

MIT. See [LICENSE](LICENSE).
