"""
LLM Client abstraction layer.
Supports OpenAI (GPT-4o, GPT-4-turbo) and Anthropic (Claude 3.5 Sonnet).
Handles tool/function calling in a unified interface.
"""

import json
import os
from typing import Any, Generator

from core.logger import get_logger
from core.tools import TOOL_SCHEMAS

logger = get_logger(__name__)


# --------------------------------------------------------------------------- #
#  Message helpers
# --------------------------------------------------------------------------- #

class Message:
    """Represents a single conversation message."""

    def __init__(self, role: str, content: str, tool_calls: list = None,
                 tool_call_id: str = None, name: str = None):
        self.role = role
        self.content = content
        self.tool_calls = tool_calls or []
        self.tool_call_id = tool_call_id
        self.name = name

    def to_openai(self) -> dict:
        msg: dict = {"role": self.role, "content": self.content}
        if self.tool_calls:
            msg["tool_calls"] = self.tool_calls
        if self.tool_call_id:
            msg["tool_call_id"] = self.tool_call_id
        if self.name:
            msg["name"] = self.name
        return msg

    def to_anthropic(self) -> dict:
        """Convert to Anthropic message format."""
        if self.role == "tool":
            return {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": self.tool_call_id,
                        "content": self.content,
                    }
                ],
            }
        return {"role": self.role, "content": self.content}


# --------------------------------------------------------------------------- #
#  OpenAI Client
# --------------------------------------------------------------------------- #

class OpenAIClient:
    def __init__(self, model: str = "gpt-4o"):
        try:
            from openai import OpenAI
        except ImportError:
            raise ImportError("openai package not installed. Run: pip install openai")

        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY environment variable not set.")

        self.client = OpenAI(api_key=api_key)
        self.model = model
        logger.info(f"OpenAI client initialised with model: {model}")

    def _build_tools(self) -> list[dict]:
        """Convert our tool schemas to OpenAI's function-calling format."""
        return [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": t["parameters"],
                },
            }
            for t in TOOL_SCHEMAS
        ]

    def chat(self, messages: list[dict], system: str = "") -> dict:
        """
        Send messages to the LLM and return the response.

        Returns:
            {
                "content": str,          # text content (may be empty if only tool calls)
                "tool_calls": list,       # list of tool call dicts
                "stop_reason": str,
            }
        """
        full_messages = []
        if system:
            full_messages.append({"role": "system", "content": system})
        full_messages.extend(messages)

        logger.debug(f"Sending {len(full_messages)} messages to OpenAI ({self.model})")

        response = self.client.chat.completions.create(
            model=self.model,
            messages=full_messages,
            tools=self._build_tools(),
            tool_choice="auto",
            temperature=0.2,
        )

        choice = response.choices[0]
        msg = choice.message

        tool_calls = []
        if msg.tool_calls:
            for tc in msg.tool_calls:
                tool_calls.append({
                    "id": tc.id,
                    "name": tc.function.name,
                    "arguments": json.loads(tc.function.arguments),
                    # Keep raw for adding back to message history
                    "_raw": {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    },
                })

        return {
            "content": msg.content or "",
            "tool_calls": tool_calls,
            "stop_reason": choice.finish_reason,
        }


# --------------------------------------------------------------------------- #
#  Anthropic Client
# --------------------------------------------------------------------------- #

class AnthropicClient:
    def __init__(self, model: str = "claude-3-5-sonnet-20241022"):
        try:
            import anthropic
        except ImportError:
            raise ImportError("anthropic package not installed. Run: pip install anthropic")

        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY environment variable not set.")

        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model
        logger.info(f"Anthropic client initialised with model: {model}")

    def _build_tools(self) -> list[dict]:
        """Convert our tool schemas to Anthropic's tool format."""
        return [
            {
                "name": t["name"],
                "description": t["description"],
                "input_schema": t["parameters"],
            }
            for t in TOOL_SCHEMAS
        ]

    def chat(self, messages: list[dict], system: str = "") -> dict:
        """Send messages to Anthropic and return unified response dict."""
        # Anthropic expects alternating user/assistant. We need to merge
        # consecutive same-role messages.
        clean_messages = self._clean_messages(messages)

        logger.debug(f"Sending {len(clean_messages)} messages to Anthropic ({self.model})")

        response = self.client.messages.create(
            model=self.model,
            max_tokens=8192,
            system=system,
            messages=clean_messages,
            tools=self._build_tools(),
            temperature=0.2,
        )

        content_text = ""
        tool_calls = []

        for block in response.content:
            if block.type == "text":
                content_text += block.text
            elif block.type == "tool_use":
                tool_calls.append({
                    "id": block.id,
                    "name": block.name,
                    "arguments": block.input,
                    "_raw": {
                        "type": "tool_use",
                        "id": block.id,
                        "name": block.name,
                        "input": block.input,
                    },
                })

        return {
            "content": content_text,
            "tool_calls": tool_calls,
            "stop_reason": response.stop_reason,
        }

    def _clean_messages(self, messages: list[dict]) -> list[dict]:
        """
        Anthropic requires strictly alternating user/assistant messages.
        Merge consecutive same-role messages into one.
        """
        if not messages:
            return messages

        cleaned = []
        for msg in messages:
            if cleaned and cleaned[-1]["role"] == msg["role"]:
                # Merge content
                prev = cleaned[-1]
                if isinstance(prev["content"], str) and isinstance(msg["content"], str):
                    prev["content"] = prev["content"] + "\n\n" + msg["content"]
                elif isinstance(prev["content"], list) and isinstance(msg["content"], list):
                    prev["content"].extend(msg["content"])
                elif isinstance(prev["content"], str) and isinstance(msg["content"], list):
                    prev["content"] = [{"type": "text", "text": prev["content"]}] + msg["content"]
                else:
                    cleaned.append(msg)
            else:
                cleaned.append(dict(msg))

        return cleaned


# --------------------------------------------------------------------------- #
#  Factory
# --------------------------------------------------------------------------- #

def get_llm_client(provider: str, model: str):
    """Return the appropriate LLM client based on provider."""
    if provider == "openai":
        return OpenAIClient(model=model)
    elif provider == "anthropic":
        return AnthropicClient(model=model)
    else:
        raise ValueError(f"Unknown provider: {provider}. Choose 'openai' or 'anthropic'.")
