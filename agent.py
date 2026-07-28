"""
AI Coding Agent - Main Entry Point
Explores a repository and implements product requirements with minimal user guidance.
"""

import os
import sys
import json
import argparse
from pathlib import Path
from dotenv import load_dotenv

from core.agent_runner import AgentRunner
from core.logger import get_logger

load_dotenv()
logger = get_logger(__name__)


def main():
    parser = argparse.ArgumentParser(
        description="AI Coding Agent - Understands a codebase and implements requirements"
    )
    parser.add_argument(
        "--repo",
        type=str,
        required=True,
        help="Path to the target repository (local path or GitHub URL)",
    )
    parser.add_argument(
        "--request",
        type=str,
        required=True,
        help="The product requirement / user request to implement",
    )
    parser.add_argument(
        "--model",
        type=str,
        default="gpt-4o",
        help="LLM model to use (default: gpt-4o)",
    )
    parser.add_argument(
        "--provider",
        type=str,
        default="openai",
        choices=["openai", "anthropic"],
        help="LLM provider (default: openai)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="summary.md",
        help="Output file for the execution summary (default: summary.md)",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose logging",
    )

    args = parser.parse_args()

    print("\n" + "=" * 60)
    print("  AI CODING AGENT")
    print("=" * 60)
    print(f"  Repository : {args.repo}")
    print(f"  Request    : {args.request}")
    print(f"  Model      : {args.provider}/{args.model}")
    print("=" * 60 + "\n")

    runner = AgentRunner(
        repo=args.repo,
        user_request=args.request,
        model=args.model,
        provider=args.provider,
        verbose=args.verbose,
    )

    result = runner.run()

    # Write summary
    output_path = Path(args.output)
    output_path.write_text(result["summary"], encoding="utf-8")
    print(f"\n✅ Summary written to: {output_path.resolve()}")
    print("\n" + "=" * 60)
    print("  EXECUTION COMPLETE")
    print("=" * 60)
    print(result["summary"])


if __name__ == "__main__":
    main()
