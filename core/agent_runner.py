"""
AgentRunner - Core agentic loop.

Workflow:
  1. Prepare repo (clone or use local)
  2. Explore phase   → agent calls tools to understand the codebase
  3. Plan phase      → agent produces a written execution plan
  4. Implement phase → agent calls write_file tools to make changes
  5. Summarise phase → agent produces a final summary of all changes
"""

import json
import time
from pathlib import Path
from typing import Any

from core.llm_client import get_llm_client
from core.repo_manager import prepare_repo
from core.tools import dispatch_tool
from core.logger import get_logger

logger = get_logger(__name__)

# Max iterations to prevent infinite loops
MAX_ITERATIONS = 60

# System prompt for the agent
SYSTEM_PROMPT = """You are an expert AI coding agent. Your job is to:
1. Explore a software repository to understand its structure, technology stack, and existing functionality.
2. Understand a product requirement from the user.
3. Create an execution plan describing what you will implement and which files you will modify.
4. Implement the changes by writing/modifying files in the repository.
5. Produce a clear summary of everything you did.

## Guidelines
- ALWAYS start by calling `get_file_tree` to get a structural overview of the repo.
- Read key files (package.json, main entry point, models, routes, controllers) to understand the codebase.
- Think step-by-step before writing any code.
- Preserve all existing functionality — do NOT remove or break existing API endpoints.
- Write clean, idiomatic code that matches the existing style of the project.
- When adding new features, also update relevant existing files (e.g., routes, models).
- After all writes are done, produce a comprehensive summary in Markdown format.

## Tool usage order (recommended)
1. `get_file_tree` — get project overview
2. `read_file` on key files — understand the code
3. `search_in_files` — find relevant patterns
4. `write_file` — implement changes (can be called multiple times)
5. Finish with a detailed summary in your final message.

## Output format for your final summary
Use Markdown with sections:
- **Repository Overview** — what the app does
- **Execution Plan** — your plan before implementing
- **Changes Made** — bullet list of every file created/modified with description
- **New API Endpoints** — table of new routes
- **How to Test** — curl examples or instructions
"""


class AgentRunner:
    def __init__(
        self,
        repo: str,
        user_request: str,
        model: str = "gpt-4o",
        provider: str = "openai",
        verbose: bool = False,
        work_dir: str = None,
    ):
        self.repo_input = repo
        self.user_request = user_request
        self.model = model
        self.provider = provider
        self.verbose = verbose
        self.work_dir = work_dir

        self.repo_path: str = None
        self.llm = None
        self.messages: list[dict] = []
        self.files_written: list[str] = []
        self.iteration = 0

    # ----------------------------------------------------------------------- #
    #  Public entry point
    # ----------------------------------------------------------------------- #

    def run(self) -> dict:
        """
        Execute the full agent workflow.

        Returns:
            {
                "summary": str,           # Markdown summary
                "files_changed": list,    # list of file paths modified
                "repo_path": str,
                "iterations": int,
            }
        """
        start_time = time.time()

        # 1. Prepare repo
        print("📦 Preparing repository...")
        self.repo_path = prepare_repo(self.repo_input, self.work_dir)
        print(f"   ✓ Repo ready at: {self.repo_path}\n")

        # 2. Initialise LLM
        self.llm = get_llm_client(self.provider, self.model)

        # 3. Build initial user message
        self._add_user_message(
            f"""Please help me with the following task on the repository located at: {self.repo_path}

## User Request
{self.user_request}

## Instructions
1. First explore the repository to understand its structure and code.
2. Determine the best implementation approach.
3. Write an explicit execution plan.
4. Implement the changes.
5. When done, provide a comprehensive Markdown summary of everything you did.

Begin now."""
        )

        # 4. Run the agentic loop
        summary = self._run_loop()

        elapsed = time.time() - start_time
        print(f"\n⏱  Total time: {elapsed:.1f}s | Iterations: {self.iteration}")

        return {
            "summary": summary,
            "files_changed": self.files_written,
            "repo_path": self.repo_path,
            "iterations": self.iteration,
        }

    # ----------------------------------------------------------------------- #
    #  Agentic loop
    # ----------------------------------------------------------------------- #

    def _run_loop(self) -> str:
        """Main ReAct loop: think → act → observe → repeat."""

        while self.iteration < MAX_ITERATIONS:
            self.iteration += 1
            print(f"🔄 Iteration {self.iteration}/{MAX_ITERATIONS}")

            # Call LLM
            response = self.llm.chat(self.messages, system=SYSTEM_PROMPT)

            content = response["content"]
            tool_calls = response["tool_calls"]
            stop_reason = response["stop_reason"]

            if self.verbose and content:
                print(f"\n💬 Agent: {content[:500]}{'...' if len(content) > 500 else ''}\n")

            # If no tool calls → agent is done
            if not tool_calls:
                # Add final assistant message to history
                self._add_assistant_message(content)
                print("✅ Agent finished (no more tool calls)")
                return content

            # Add assistant message with tool calls to history
            self._add_assistant_message_with_tools(content, tool_calls)

            # Execute each tool call and add results back
            for tc in tool_calls:
                tool_name = tc["name"]
                tool_args = tc["arguments"]
                tool_id = tc["id"]

                print(f"   🔧 Tool: {tool_name}({self._format_args(tool_args)})")

                result = dispatch_tool(tool_name, tool_args, self.repo_path)

                # Track files written
                if tool_name == "write_file" and result.get("success"):
                    fpath = tool_args.get("file_path", "")
                    if fpath and fpath not in self.files_written:
                        self.files_written.append(fpath)
                        print(f"      ✍  Written: {fpath}")

                result_str = json.dumps(result, ensure_ascii=False)

                # Truncate very long tool results to avoid context overflow
                if len(result_str) > 8000:
                    result_str = result_str[:8000] + "\n... [truncated]"

                self._add_tool_result(tool_id, tool_name, result_str)

            # Check stop reason
            if stop_reason in ("end_turn", "stop"):
                # The model decided to stop after tool calls (shouldn't happen
                # normally, but handle gracefully)
                if not tool_calls:
                    break

        logger.warning("Max iterations reached — extracting best available summary")
        return self._extract_last_content()

    # ----------------------------------------------------------------------- #
    #  Message management (provider-agnostic)
    # ----------------------------------------------------------------------- #

    def _add_user_message(self, content: str):
        self.messages.append({"role": "user", "content": content})

    def _add_assistant_message(self, content: str):
        self.messages.append({"role": "assistant", "content": content})

    def _add_assistant_message_with_tools(self, content: str, tool_calls: list):
        if self.provider == "openai":
            msg: dict = {
                "role": "assistant",
                "content": content,
                "tool_calls": [tc["_raw"] for tc in tool_calls],
            }
            self.messages.append(msg)
        elif self.provider == "anthropic":
            # Anthropic expects assistant message with tool_use blocks in content
            content_blocks = []
            if content:
                content_blocks.append({"type": "text", "text": content})
            for tc in tool_calls:
                content_blocks.append(tc["_raw"])
            self.messages.append({"role": "assistant", "content": content_blocks})

    def _add_tool_result(self, tool_id: str, tool_name: str, result_str: str):
        if self.provider == "openai":
            self.messages.append({
                "role": "tool",
                "tool_call_id": tool_id,
                "content": result_str,
            })
        elif self.provider == "anthropic":
            # Anthropic tool results go in user messages
            self.messages.append({
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": tool_id,
                        "content": result_str,
                    }
                ],
            })

    def _extract_last_content(self) -> str:
        """Extract the most recent assistant text content from history."""
        for msg in reversed(self.messages):
            role = msg.get("role")
            content = msg.get("content")
            if role == "assistant":
                if isinstance(content, str) and content.strip():
                    return content
                if isinstance(content, list):
                    texts = [b.get("text", "") for b in content if b.get("type") == "text"]
                    combined = "\n".join(texts).strip()
                    if combined:
                        return combined
        return "Agent completed but no summary was generated."

    # ----------------------------------------------------------------------- #
    #  Utilities
    # ----------------------------------------------------------------------- #

    def _format_args(self, args: dict) -> str:
        """Format tool arguments for display (truncate long values)."""
        parts = []
        for k, v in args.items():
            v_str = str(v)
            if len(v_str) > 80:
                v_str = v_str[:80] + "..."
            parts.append(f"{k}={v_str!r}")
        return ", ".join(parts)
