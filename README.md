# Health Data Agent Mock Demo

Agent built on the [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python) letting you ask questions in natural language about a database of (synthetic) global health indicators, with the agent answering them by writing and running SQL on your behalf.

## How it works

The agent has access to tools wrapping a SQLite database:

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

The tools let the agent find out what data exists, look at relevant tables, and write queries.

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

Five synthetic tables (`countries`, `health_indicators`, `demographics`, `interventions`, `health_facilities`) covering 20 countries from 2010 to 2025.

## License

MIT. See [LICENSE](LICENSE).
