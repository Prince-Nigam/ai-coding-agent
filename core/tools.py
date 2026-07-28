"""
Tool definitions and implementations for the AI Coding Agent.

Each tool is a callable that the LLM can invoke via function calling.
Tools cover: repo exploration, file I/O, shell execution, and search.
"""

import os
import re
import subprocess
import shutil
from pathlib import Path
from typing import Any

from core.logger import get_logger

logger = get_logger(__name__)

# --------------------------------------------------------------------------- #
#  Helpers
# --------------------------------------------------------------------------- #

# File extensions worth reading as text
TEXT_EXTENSIONS = {
    ".js", ".ts", ".jsx", ".tsx", ".json", ".md", ".txt",
    ".html", ".css", ".env", ".yml", ".yaml", ".sh", ".py",
    ".config", ".lock", ".gitignore", ".npmignore",
}

# Directories to always skip
SKIP_DIRS = {
    "node_modules", ".git", "__pycache__", ".venv", "venv",
    "dist", "build", ".next", ".nuxt", "coverage",
}


def _is_text_file(path: Path) -> bool:
    return path.suffix.lower() in TEXT_EXTENSIONS or path.suffix == ""


# --------------------------------------------------------------------------- #
#  Tool implementations
# --------------------------------------------------------------------------- #

def list_files(repo_path: str, subdirectory: str = "") -> dict:
    """
    List files and directories inside the repository (or a sub-path).
    Skips node_modules, .git and other noise directories.

    Returns a dict with 'tree' (list of relative paths) and 'summary'.
    """
    base = Path(repo_path)
    target = base / subdirectory if subdirectory else base

    if not target.exists():
        return {"error": f"Path does not exist: {target}"}

    tree = []
    for root, dirs, files in os.walk(target):
        # Prune skip dirs in-place so os.walk won't descend into them
        dirs[:] = [d for d in sorted(dirs) if d not in SKIP_DIRS]
        rel_root = Path(root).relative_to(base)
        for f in sorted(files):
            rel_path = str(rel_root / f)
            tree.append(rel_path)

    logger.info(f"[list_files] Found {len(tree)} files under '{subdirectory or '.'}'")
    return {"tree": tree, "count": len(tree)}


def read_file(repo_path: str, file_path: str) -> dict:
    """
    Read the content of a file inside the repository.

    Returns dict with 'content' (string) or 'error'.
    """
    full_path = Path(repo_path) / file_path

    if not full_path.exists():
        return {"error": f"File not found: {file_path}"}

    if not _is_text_file(full_path):
        return {"error": f"Binary or unsupported file type: {file_path}"}

    try:
        content = full_path.read_text(encoding="utf-8", errors="replace")
        logger.info(f"[read_file] Read {len(content)} chars from '{file_path}'")
        return {"content": content, "lines": content.count("\n") + 1}
    except Exception as exc:
        return {"error": str(exc)}


def write_file(repo_path: str, file_path: str, content: str) -> dict:
    """
    Write (create or overwrite) a file inside the repository.

    Returns dict with 'success' bool and optional 'error'.
    """
    full_path = Path(repo_path) / file_path
    full_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        full_path.write_text(content, encoding="utf-8")
        logger.info(f"[write_file] Wrote {len(content)} chars to '{file_path}'")
        return {"success": True, "path": file_path, "bytes": len(content.encode())}
    except Exception as exc:
        logger.error(f"[write_file] Error writing '{file_path}': {exc}")
        return {"success": False, "error": str(exc)}


def search_in_files(repo_path: str, pattern: str, file_glob: str = "**/*") -> dict:
    """
    Search for a regex pattern across files in the repository.

    Returns dict with 'matches' list of {file, line, text}.
    """
    base = Path(repo_path)
    matches = []

    try:
        regex = re.compile(pattern, re.IGNORECASE)
    except re.error as exc:
        return {"error": f"Invalid regex: {exc}"}

    for path in sorted(base.glob(file_glob)):
        if path.is_dir():
            continue
        # Skip noise dirs
        if any(skip in path.parts for skip in SKIP_DIRS):
            continue
        if not _is_text_file(path):
            continue
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            for i, line in enumerate(lines, start=1):
                if regex.search(line):
                    matches.append({
                        "file": str(path.relative_to(base)),
                        "line": i,
                        "text": line.strip(),
                    })
        except Exception:
            pass

    logger.info(f"[search_in_files] Pattern '{pattern}' → {len(matches)} matches")
    return {"matches": matches, "count": len(matches)}


def run_command(repo_path: str, command: str, timeout: int = 60) -> dict:
    """
    Run a shell command inside the repository directory.

    Returns dict with 'stdout', 'stderr', 'returncode'.
    Restricted to safe, read-only-style commands (install, lint, etc.).
    """
    # Safety guard: block destructive commands
    blocked = ["rm -rf", "rmdir /s", "drop ", "delete ", "format "]
    cmd_lower = command.lower()
    for b in blocked:
        if b in cmd_lower:
            return {"error": f"Blocked command pattern: '{b}'"}

    logger.info(f"[run_command] $ {command}")
    try:
        result = subprocess.run(
            command,
            shell=True,
            cwd=repo_path,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return {
            "stdout": result.stdout[:4000],
            "stderr": result.stderr[:2000],
            "returncode": result.returncode,
        }
    except subprocess.TimeoutExpired:
        return {"error": "Command timed out", "returncode": -1}
    except Exception as exc:
        return {"error": str(exc), "returncode": -1}


def get_file_tree(repo_path: str) -> dict:
    """
    Return a compact ASCII tree of the repository structure (2 levels deep).
    Useful for a quick overview.
    """
    base = Path(repo_path)
    lines = [str(base.name) + "/"]

    def _walk(directory: Path, prefix: str, depth: int):
        if depth > 2:
            return
        try:
            entries = sorted(directory.iterdir(), key=lambda p: (p.is_file(), p.name))
        except PermissionError:
            return

        entries = [e for e in entries if e.name not in SKIP_DIRS]
        for i, entry in enumerate(entries):
            connector = "└── " if i == len(entries) - 1 else "├── "
            lines.append(prefix + connector + entry.name + ("/" if entry.is_dir() else ""))
            if entry.is_dir():
                extension = "    " if i == len(entries) - 1 else "│   "
                _walk(entry, prefix + extension, depth + 1)

    _walk(base, "", 1)
    tree_str = "\n".join(lines)
    logger.info(f"[get_file_tree] Generated tree ({len(lines)} lines)")
    return {"tree": tree_str}


# --------------------------------------------------------------------------- #
#  Tool schemas for OpenAI / Anthropic function calling
# --------------------------------------------------------------------------- #

TOOL_SCHEMAS = [
    {
        "name": "list_files",
        "description": (
            "List all files in the repository or a specific subdirectory. "
            "Use this to explore the project structure and find relevant files."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "subdirectory": {
                    "type": "string",
                    "description": "Optional subdirectory path relative to repo root (e.g. 'app/models'). Leave empty for root.",
                    "default": "",
                }
            },
            "required": [],
        },
    },
    {
        "name": "get_file_tree",
        "description": (
            "Get a compact ASCII tree of the repository structure (up to 2 levels deep). "
            "Use this first to get a high-level overview of the project layout."
        ),
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
    {
        "name": "read_file",
        "description": "Read the full content of a specific file in the repository.",
        "parameters": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path to the file relative to the repo root (e.g. 'app/models/note.model.js').",
                }
            },
            "required": ["file_path"],
        },
    },
    {
        "name": "write_file",
        "description": (
            "Create or overwrite a file in the repository with the given content. "
            "Use this to implement changes — new files, modified files, etc."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path relative to the repo root where the file should be written.",
                },
                "content": {
                    "type": "string",
                    "description": "Full file content to write (UTF-8 string).",
                },
            },
            "required": ["file_path", "content"],
        },
    },
    {
        "name": "search_in_files",
        "description": (
            "Search for a regex pattern across all text files in the repository. "
            "Useful for finding usages, imports, or specific patterns."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "pattern": {
                    "type": "string",
                    "description": "Regex pattern to search for (case-insensitive).",
                },
                "file_glob": {
                    "type": "string",
                    "description": "Optional glob pattern to restrict search (e.g. '**/*.js'). Default searches all files.",
                    "default": "**/*",
                },
            },
            "required": ["pattern"],
        },
    },
    {
        "name": "run_command",
        "description": (
            "Run a shell command in the repository directory. "
            "Use for safe operations like 'npm install', 'git status', or listing deps."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": "Shell command to execute in the repo root.",
                },
                "timeout": {
                    "type": "integer",
                    "description": "Timeout in seconds (default 60).",
                    "default": 60,
                },
            },
            "required": ["command"],
        },
    },
]


# --------------------------------------------------------------------------- #
#  Dispatcher
# --------------------------------------------------------------------------- #

def dispatch_tool(tool_name: str, args: dict[str, Any], repo_path: str) -> Any:
    """Execute a tool by name with the given arguments."""
    tools_map = {
        "list_files": list_files,
        "get_file_tree": get_file_tree,
        "read_file": read_file,
        "write_file": write_file,
        "search_in_files": search_in_files,
        "run_command": run_command,
    }

    fn = tools_map.get(tool_name)
    if fn is None:
        return {"error": f"Unknown tool: {tool_name}"}

    # Inject repo_path as first argument
    return fn(repo_path=repo_path, **args)
