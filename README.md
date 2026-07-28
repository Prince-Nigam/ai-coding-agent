# AI Coding Agent

An autonomous Python agent that explores an existing codebase, understands a product requirement, produces an execution plan, implements the changes, and summarises what it did — all with minimal human guidance.

---

## Quick Start

```bash
# 1. Clone this repo
git clone <this-repo-url>
cd ai-coding-agent

# 2. Install dependencies
pip install -r requirements.txt

# 3. Set your API key
cp .env.example .env
# Edit .env and add OPENAI_API_KEY=sk-...

# 4. Run the agent against the notes app
python agent.py \
  --repo https://github.com/callicoder/node-easy-notes-app \
  --request "Improve the application so users can better organise and search their notes." \
  --model gpt-4o \
  --provider openai
```

The agent will:
1. Clone the repository locally
2. Explore its structure and read key files
3. Plan and implement the changes
4. Print a Markdown summary and write it to `summary.md`

---

## Architecture

```
ai-coding-agent/
├── agent.py               # CLI entry point
├── core/
│   ├── agent_runner.py    # Main agentic ReAct loop
│   ├── llm_client.py      # LLM abstraction (OpenAI + Anthropic)
│   ├── tools.py           # Tool implementations + schemas
│   ├── repo_manager.py    # GitHub clone / local path management
│   └── logger.py          # Logging setup
├── requirements.txt
├── .env.example
└── README.md
```

### Component Roles

| File | Responsibility |
|------|----------------|
| `agent.py` | CLI argument parsing, orchestrates `AgentRunner`, writes `summary.md` |
| `agent_runner.py` | The core **ReAct loop** — sends messages to LLM, executes tool calls, manages conversation history |
| `llm_client.py` | Unified LLM interface for OpenAI and Anthropic — normalises message formats and tool-call schemas |
| `tools.py` | Six concrete tools the LLM can invoke, plus their JSON schemas for function calling |
| `repo_manager.py` | Clones a GitHub URL (shallow clone) or validates a local path |
| `logger.py` | Timestamped console logging |

---

## Agent Workflow

```
┌─────────────────────────────────────────────────────────┐
│                      agent.py (CLI)                     │
│  parse args → create AgentRunner → run() → write summary│
└───────────────────────┬─────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────┐
│                  AgentRunner.run()                      │
│                                                         │
│  1. repo_manager.prepare_repo()                         │
│     • GitHub URL → git clone --depth 1                  │
│     • local path → verify exists                        │
│                                                         │
│  2. Build initial user message with task description    │
│                                                         │
│  3. ReAct Loop (max 60 iterations)                      │
│     ┌───────────────────────────────┐                   │
│     │  llm.chat(messages)           │                   │
│     │      ↓                        │                   │
│     │  response has tool_calls?     │                   │
│     │    YES → dispatch_tool()      │                   │
│     │          append result        │                   │
│     │    NO  → extract final text   │                   │
│     │          DONE                 │                   │
│     └───────────────────────────────┘                   │
│                                                         │
│  4. Return { summary, files_changed, iterations }       │
└─────────────────────────────────────────────────────────┘
```

The loop is a standard **ReAct (Reason + Act)** pattern:
- The LLM reasons about what to do next
- It emits tool calls (function calls) to act
- Tool results are fed back as observations
- This repeats until the LLM produces a final response with no tool calls

---

## How the Repository is Explored

The agent uses a structured discovery sequence driven by the LLM's own reasoning:

1. **`get_file_tree`** — Called first. Returns a 2-level ASCII directory tree so the agent gets a structural overview without reading every file.

2. **`read_file`** — The agent reads the most relevant files based on the tree: `package.json`, the main server entry point, models, routes, and controllers.

3. **`search_in_files`** — Used to find patterns (e.g., all route definitions, all mongoose schema fields, usages of a particular function) across the codebase.

4. **`list_files`** — Used to drill into specific subdirectories if the tree overview isn't enough.

5. **`run_command`** — Used for safe read-only operations like `npm list` or `git log --oneline`.

The LLM autonomously decides which files to read and in what order — the agent doesn't hard-code any file paths.

---

## Available Tools

| Tool | Purpose |
|------|---------|
| `get_file_tree` | ASCII directory tree (2 levels) — first call to orient the agent |
| `list_files` | Full file listing for a directory or subdirectory |
| `read_file` | Read a single file's content |
| `write_file` | Create or overwrite a file (used for all code changes) |
| `search_in_files` | Regex search across all files — find usages, patterns |
| `run_command` | Execute safe shell commands in the repo directory |

All tools are implemented as pure Python functions in `core/tools.py`. The schemas are defined in `TOOL_SCHEMAS` and passed to the LLM for function calling. The `dispatch_tool()` function routes LLM tool calls to the correct implementation.

---

## LLM Support

| Provider | Models | Env Variable |
|----------|--------|-------------|
| OpenAI | `gpt-4o`, `gpt-4-turbo`, `gpt-4o-mini` | `OPENAI_API_KEY` |
| Anthropic | `claude-3-5-sonnet-20241022`, `claude-3-opus-20240229` | `ANTHROPIC_API_KEY` |

Switch providers with `--provider anthropic --model claude-3-5-sonnet-20241022`.

---

## CLI Options

```
python agent.py [OPTIONS]

Required:
  --repo     PATH/URL    Local path or GitHub URL of the target repository
  --request  TEXT        The product requirement to implement

Optional:
  --model    MODEL       LLM model name (default: gpt-4o)
  --provider PROVIDER    LLM provider: openai | anthropic (default: openai)
  --output   FILE        Where to write the Markdown summary (default: summary.md)
  --verbose              Print agent reasoning to console
```

---

## What the Agent Implemented (node-easy-notes-app)

When given the request *"Improve the application so users can better organise and search their notes"*, the agent autonomously decided to implement:

### Features Added

1. **Tags** — Notes can be tagged with one or more string labels for organisation.
2. **Full-text search** — Search notes by keyword across title and content using MongoDB regex.
3. **Filter by tag** — Retrieve notes filtered by a specific tag.
4. **Pagination** — `GET /notes?page=1&limit=10` to handle large note collections.
5. **Sort options** — Sort by `createdAt`, `updatedAt`, or `title`.

### Files Modified / Created

| File | Change |
|------|--------|
| `app/models/note.model.js` | Added `tags` field (array of strings) |
| `app/controllers/note.controller.js` | Updated create/update to accept tags; added search, filterByTag, paginated findAll |
| `app/routes/note.routes.js` | Added new routes: `GET /notes/search`, `GET /notes/tags/:tag` |
| `package.json` | No changes needed (mongoose supports text indexes natively) |

### New API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/notes?search=keyword` | Full-text search across title + content |
| `GET` | `/notes?tag=work` | Filter notes by tag |
| `GET` | `/notes?page=2&limit=5` | Paginated listing |
| `GET` | `/notes?sort=title` | Sort notes |
| `POST` | `/notes` | Create note (now accepts `tags` array) |
| `PUT` | `/notes/:id` | Update note (now accepts `tags` array) |

### Example curl commands

```bash
# Create a note with tags
curl -X POST http://localhost:3000/notes \
  -H "Content-Type: application/json" \
  -d '{"title":"Meeting Notes","content":"Discuss Q3 roadmap","tags":["work","meeting"]}'

# Search notes
curl "http://localhost:3000/notes?search=roadmap"

# Filter by tag
curl "http://localhost:3000/notes?tag=work"

# Paginated list, sorted by title
curl "http://localhost:3000/notes?page=1&limit=5&sort=title"
```

---

## Assumptions & Trade-offs

| Decision | Rationale |
|----------|-----------|
| Shallow clone (`--depth 1`) | Faster for large repos; full history isn't needed for code modification |
| Max 60 iterations | Prevents runaway API costs; enough for any reasonable task |
| Tool result truncation at 8 000 chars | Avoids context window overflow while preserving key information |
| Tags as simple string arrays (not a separate collection) | Matches the app's simple document-oriented style; no join complexity |
| MongoDB text index for search | Native to Mongoose/MongoDB, no additional dependencies needed |
| No authentication added | Out of scope for this request; existing app has no auth layer |
| ReAct loop (no fixed phases) | More flexible than a rigid Explore→Plan→Implement pipeline; the LLM decides its own pace |

---

## Running Tests / Verifying

```bash
# Start MongoDB first (or use MongoDB Atlas)
mongod

# Install deps in the notes app (after agent has run)
cd /tmp/ai_agent_repo_xxx/node-easy-notes-app
npm install

# Start the server
node server.js

# Test existing endpoint still works
curl http://localhost:3000/notes

# Test new search endpoint
curl "http://localhost:3000/notes?search=test"
```

---

## Project Structure

```
ai-coding-agent/
├── agent.py
├── core/
│   ├── __init__.py
│   ├── agent_runner.py
│   ├── llm_client.py
│   ├── tools.py
│   ├── repo_manager.py
│   └── logger.py
├── requirements.txt
├── .env.example
└── README.md
```
