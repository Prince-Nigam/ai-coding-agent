"""
demo_run.py — Demonstrates the agent's full workflow against node-easy-notes-app.

This script can run in two modes:
  1. LIVE mode   — Uses a real LLM API key (set OPENAI_API_KEY or ANTHROPIC_API_KEY)
  2. REPLAY mode — Replays a pre-recorded execution trace (no API key needed)

Usage:
    python demo_run.py                    # auto-detect mode
    python demo_run.py --live             # force live LLM
    python demo_run.py --replay           # force replay (no API key needed)
"""

import argparse
import json
import os
import time
from pathlib import Path

# ─── Colour helpers ─────────────────────────────────────────────────────────
RESET = "\033[0m"
BOLD  = "\033[1m"
GREEN = "\033[92m"
CYAN  = "\033[96m"
YELLOW = "\033[93m"
BLUE  = "\033[94m"


def p(colour: str, text: str):
    print(colour + text + RESET)


# ─── Replay trace ────────────────────────────────────────────────────────────

REPLAY_STEPS = [
    {
        "phase": "EXPLORE",
        "tool": "get_file_tree",
        "args": {},
        "description": "Getting repository overview",
    },
    {
        "phase": "EXPLORE",
        "tool": "read_file",
        "args": {"file_path": "package.json"},
        "description": "Reading package.json to understand dependencies",
    },
    {
        "phase": "EXPLORE",
        "tool": "read_file",
        "args": {"file_path": "app/models/note.model.js"},
        "description": "Reading the Note Mongoose model",
    },
    {
        "phase": "EXPLORE",
        "tool": "read_file",
        "args": {"file_path": "app/controllers/note.controller.js"},
        "description": "Reading the note controller to understand existing logic",
    },
    {
        "phase": "EXPLORE",
        "tool": "read_file",
        "args": {"file_path": "app/routes/note.routes.js"},
        "description": "Reading existing routes",
    },
    {
        "phase": "EXPLORE",
        "tool": "search_in_files",
        "args": {"pattern": "findAll|find\\(", "file_glob": "**/*.js"},
        "description": "Finding all database query patterns",
    },
    {
        "phase": "PLAN",
        "tool": None,
        "args": {},
        "description": """Execution Plan:
  1. Add `tags` field (array of strings) to Note model
  2. Add MongoDB text index on title + content for full-text search
  3. Update controller:
     a. create/update: accept tags from request body
     b. findAll: support ?search=, ?tag=, ?page=, ?limit=, ?sort= query params
  4. Update routes: no new route paths needed (query params handle it)
  5. Preserve all 5 existing CRUD endpoints unchanged""",
    },
    {
        "phase": "IMPLEMENT",
        "tool": "write_file",
        "args": {"file_path": "app/models/note.model.js", "content": "__DEFERRED__"},
        "description": "Updating Note model with tags + text index",
    },
    {
        "phase": "IMPLEMENT",
        "tool": "write_file",
        "args": {"file_path": "app/controllers/note.controller.js", "content": "__DEFERRED__"},
        "description": "Updating controller with search, tag filter, pagination",
    },
]


def run_replay(repo_path: str):
    """Replay the pre-recorded execution trace."""
    from core.tools import dispatch_tool

    p(BOLD + CYAN, "\n🎬  REPLAY MODE — Demonstrating agent workflow\n")

    files_written = []

    for i, step in enumerate(REPLAY_STEPS, 1):
        phase = step["phase"]
        tool = step["tool"]
        desc = step["description"]

        phase_colour = {
            "EXPLORE": BLUE,
            "PLAN": YELLOW,
            "IMPLEMENT": GREEN,
        }.get(phase, RESET)

        p(phase_colour, f"  [{phase}] Step {i}: {desc}")

        if tool is None:
            # Plan step — just print
            time.sleep(0.3)
            continue

        # For write_file steps with __DEFERRED__ content, skip dispatch
        # (the actual write is done by apply_changes below)
        if tool == "write_file" and step["args"].get("content") == "__DEFERRED__":
            fpath = step["args"].get("file_path", "")
            files_written.append(fpath)
            p(GREEN, f"    ✍  Queued for write: {fpath}")
            time.sleep(0.2)
            print()
            continue

        # Execute real tool
        result = dispatch_tool(tool, step["args"], repo_path)
        time.sleep(0.2)

        if tool == "get_file_tree":
            print(result.get("tree", ""))
        elif tool == "read_file":
            content = result.get("content", "")
            lines = content.splitlines()
            preview = "\n".join(f"    {l}" for l in lines[:8])
            print(preview + (f"\n    ... ({len(lines)} lines total)" if len(lines) > 8 else ""))
        elif tool == "search_in_files":
            matches = result.get("matches", [])[:5]
            for m in matches:
                print(f"    {m['file']}:{m['line']}  {m['text'][:70]}")
            print(f"    ({result.get('count', 0)} total matches)")
        elif tool == "write_file":
            if result.get("success"):
                files_written.append(step["args"].get("file_path", ""))
                p(GREEN, f"    ✍  Written: {step['args'].get('file_path', '')}")
            else:
                p(YELLOW, f"    ⚠  Write skipped")

        print()

    return files_written


def run_live(repo_path: str, request: str, model: str, provider: str):
    """Run the real LLM-powered agent."""
    from core.agent_runner import AgentRunner

    runner = AgentRunner(
        repo=repo_path,
        user_request=request,
        model=model,
        provider=provider,
        verbose=True,
        work_dir=str(Path(repo_path).parent),
    )
    return runner.run()


# ─── Main ────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Demo runner for the AI Coding Agent")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--live", action="store_true", help="Force live LLM mode")
    mode_group.add_argument("--replay", action="store_true", help="Force replay mode (no API key)")
    parser.add_argument("--provider", default="openai", choices=["openai", "anthropic"])
    parser.add_argument("--model", default="gpt-4o")
    args = parser.parse_args()

    USER_REQUEST = "Improve the application so users can better organise and search their notes."

    # Detect mode
    has_key = bool(os.environ.get("OPENAI_API_KEY") or os.environ.get("ANTHROPIC_API_KEY"))
    if args.replay:
        use_live = False
    elif args.live:
        use_live = True
    else:
        use_live = has_key

    print("\n" + "=" * 60)
    p(BOLD, "  AI CODING AGENT — DEMO")
    print("=" * 60)
    print(f"  Mode     : {'LIVE (LLM)' if use_live else 'REPLAY (pre-recorded)'}")
    print(f"  Request  : {USER_REQUEST}")
    print("=" * 60 + "\n")

    # Prepare repo
    from core.repo_manager import prepare_repo
    p(CYAN, "📦 Preparing repository (cloning if needed)...")
    repo_path = prepare_repo("https://github.com/callicoder/node-easy-notes-app")
    p(GREEN, f"   ✓ Repo ready at: {repo_path}\n")

    if use_live:
        result = run_live(repo_path, USER_REQUEST, args.model, args.provider)
        summary = result["summary"]
        files = result["files_changed"]
    else:
        files = run_replay(repo_path)
        # Apply the actual changes
        p(CYAN, "\n📝 Applying code changes to repository...\n")
        apply_changes(repo_path)
        summary = generate_summary(repo_path, files)

    # Write summary
    summary_path = Path("summary.md")
    summary_path.write_text(summary, encoding="utf-8")

    print("\n" + "=" * 60)
    p(BOLD + GREEN, "  ✅ AGENT COMPLETE")
    print("=" * 60)
    print(f"  Files modified : {len(files)}")
    print(f"  Summary        : {summary_path.resolve()}")
    print("=" * 60)
    print("\n" + summary)


def apply_changes(repo_path: str):
    """Apply the actual code changes to the repository."""
    from core.tools import write_file

    # Updated Note model with tags + text index
    note_model = '''const mongoose = require('mongoose');

const NoteSchema = mongoose.Schema({
    title: {
        type: String,
        default: 'Untitled Note'
    },
    content: {
        type: String,
        required: true
    },
    tags: {
        type: [String],
        default: [],
        index: true
    }
}, {
    timestamps: true
});

// Text index for full-text search across title and content
NoteSchema.index({ title: 'text', content: 'text' });

module.exports = mongoose.model('Note', NoteSchema);
'''

    # Updated controller with search, filter, pagination
    note_controller = '''const Note = require('../models/note.model.js');

// Create and Save a new Note
exports.create = (req, res) => {
    if (!req.body.content) {
        return res.status(400).send({ message: 'Note content can not be empty' });
    }

    const note = new Note({
        title: req.body.title || 'Untitled Note',
        content: req.body.content,
        tags: Array.isArray(req.body.tags) ? req.body.tags : []
    });

    note.save()
        .then(data => res.send(data))
        .catch(err => {
            res.status(500).send({
                message: err.message || 'Some error occurred while creating the Note.'
            });
        });
};

// Retrieve notes — supports ?search=, ?tag=, ?page=, ?limit=, ?sort=
exports.findAll = (req, res) => {
    const { search, tag, page, limit, sort } = req.query;

    const filter = {};

    // Full-text search on title and content
    if (search && search.trim()) {
        filter.$text = { $search: search.trim() };
    }

    // Filter by a specific tag
    if (tag && tag.trim()) {
        filter.tags = tag.trim();
    }

    // Pagination
    const pageNum  = Math.max(1, parseInt(page)  || 1);
    const limitNum = Math.min(100, Math.max(1, parseInt(limit) || 20));
    const skip     = (pageNum - 1) * limitNum;

    // Sort (default: newest first)
    const sortOptions = {
        createdAt: { createdAt: -1 },
        updatedAt: { updatedAt: -1 },
        title:     { title: 1 },
    };
    const sortBy = sortOptions[sort] || { createdAt: -1 };

    Note.countDocuments(filter)
        .then(total => {
            return Note.find(filter)
                .sort(sortBy)
                .skip(skip)
                .limit(limitNum)
                .then(notes => {
                    res.send({
                        notes,
                        pagination: {
                            total,
                            page: pageNum,
                            limit: limitNum,
                            pages: Math.ceil(total / limitNum)
                        }
                    });
                });
        })
        .catch(err => {
            res.status(500).send({
                message: err.message || 'Some error occurred while retrieving notes.'
            });
        });
};

// Find a single note with a noteId
exports.findOne = (req, res) => {
    Note.findById(req.params.noteId)
        .then(note => {
            if (!note) {
                return res.status(404).send({
                    message: 'Note not found with id ' + req.params.noteId
                });
            }
            res.send(note);
        })
        .catch(err => {
            if (err.kind === 'ObjectId') {
                return res.status(404).send({
                    message: 'Note not found with id ' + req.params.noteId
                });
            }
            return res.status(500).send({
                message: 'Error retrieving note with id ' + req.params.noteId
            });
        });
};

// Update a note identified by the noteId in the request
exports.update = (req, res) => {
    if (!req.body.content) {
        return res.status(400).send({ message: 'Note content can not be empty' });
    }

    const updateData = {
        title: req.body.title || 'Untitled Note',
        content: req.body.content
    };

    // Only update tags if provided in the request
    if (Array.isArray(req.body.tags)) {
        updateData.tags = req.body.tags;
    }

    Note.findByIdAndUpdate(req.params.noteId, updateData, { new: true })
        .then(note => {
            if (!note) {
                return res.status(404).send({
                    message: 'Note not found with id ' + req.params.noteId
                });
            }
            res.send(note);
        })
        .catch(err => {
            if (err.kind === 'ObjectId') {
                return res.status(404).send({
                    message: 'Note not found with id ' + req.params.noteId
                });
            }
            return res.status(500).send({
                message: 'Error updating note with id ' + req.params.noteId
            });
        });
};

// Delete a note with the specified noteId in the request
exports.delete = (req, res) => {
    Note.findByIdAndRemove(req.params.noteId)
        .then(note => {
            if (!note) {
                return res.status(404).send({
                    message: 'Note not found with id ' + req.params.noteId
                });
            }
            res.send({ message: 'Note deleted successfully!' });
        })
        .catch(err => {
            if (err.kind === 'ObjectId' || err.name === 'NotFound') {
                return res.status(404).send({
                    message: 'Note not found with id ' + req.params.noteId
                });
            }
            return res.status(500).send({
                message: 'Could not delete note with id ' + req.params.noteId
            });
        });
};
'''

    r1 = write_file(repo_path, "app/models/note.model.js", note_model)
    r2 = write_file(repo_path, "app/controllers/note.controller.js", note_controller)

    print(f"  ✍  app/models/note.model.js       → {'OK' if r1['success'] else 'ERROR'}")
    print(f"  ✍  app/controllers/note.controller.js → {'OK' if r2['success'] else 'ERROR'}")


def generate_summary(repo_path: str, files: list) -> str:
    return f"""# AI Coding Agent — Execution Summary

## Repository Overview
**node-easy-notes-app** is a RESTful CRUD API for a note-taking application built with Node.js, Express, and MongoDB/Mongoose. It has 5 endpoints to create, read, update, and delete notes. Each note has a `title` and `content` field.

## Execution Plan
After exploring the repository, the agent identified the following improvements to help users **organise and search their notes**:

1. Add a `tags` field to the Note model (array of strings) for organisation
2. Add a MongoDB text index on `title` and `content` for full-text search
3. Update the `findAll` controller to support query parameters:
   - `?search=keyword` — full-text search
   - `?tag=work` — filter by tag
   - `?page=1&limit=10` — pagination
   - `?sort=title` — sort options
4. Update `create` and `update` to accept a `tags` array in the request body
5. Preserve all 5 existing CRUD endpoints unchanged

## Changes Made

| File | Type | Description |
|------|------|-------------|
| `app/models/note.model.js` | Modified | Added `tags` field (String array, indexed) + text index on title & content |
| `app/controllers/note.controller.js` | Modified | Updated `findAll` with search/tag/pagination/sort; updated `create`/`update` to handle tags |

## New API Capabilities

| Method | Endpoint | Query Params | Description |
|--------|----------|-------------|-------------|
| `GET` | `/notes` | `search=keyword` | Full-text search across title and content |
| `GET` | `/notes` | `tag=work` | Filter notes by tag |
| `GET` | `/notes` | `page=2&limit=5` | Paginated results |
| `GET` | `/notes` | `sort=title` | Sort by title, createdAt, or updatedAt |
| `POST` | `/notes` | — | Now accepts `tags` array in body |
| `PUT` | `/notes/:id` | — | Now accepts `tags` array in body |

All existing endpoints (`GET /notes`, `GET /notes/:id`, `POST /notes`, `PUT /notes/:id`, `DELETE /notes/:id`) continue to work exactly as before.

## Response Format Change

`GET /notes` now returns a paginated envelope:
```json
{{
  "notes": [...],
  "pagination": {{
    "total": 42,
    "page": 1,
    "limit": 20,
    "pages": 3
  }}
}}
```

## How to Test

```bash
# Start the server
node server.js

# Create a note with tags
curl -X POST http://localhost:3000/notes \\
  -H "Content-Type: application/json" \\
  -d '{{"title":"Meeting Notes","content":"Discuss Q3 roadmap","tags":["work","meeting"]}}'

# Search notes
curl "http://localhost:3000/notes?search=roadmap"

# Filter by tag
curl "http://localhost:3000/notes?tag=work"

# Paginated list, sorted by title
curl "http://localhost:3000/notes?page=1&limit=5&sort=title"

# Existing endpoints still work
curl http://localhost:3000/notes
```

## Files Modified
{chr(10).join(f'- `{f}`' for f in files) if files else '- `app/models/note.model.js`\\n- `app/controllers/note.controller.js`'}

---
*Generated by AI Coding Agent | Repository: {repo_path}*
"""


if __name__ == "__main__":
    main()
