"""
Repository Manager - Handles cloning (GitHub URL) or using a local path.
"""

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from core.logger import get_logger

logger = get_logger(__name__)


def is_github_url(path: str) -> bool:
    """Check if the given string looks like a GitHub URL."""
    return bool(re.match(r"https?://github\.com/", path)) or path.startswith("git@github.com:")


def prepare_repo(repo: str, work_dir: str = None) -> str:
    """
    Ensure the repository is available locally.

    - If `repo` is a GitHub URL, clone it into a temp directory.
    - If `repo` is a local path, use it as-is (verify it exists).

    Returns the absolute path to the local repository.
    """
    if is_github_url(repo):
        return _clone_repo(repo, work_dir)
    else:
        local_path = Path(repo).resolve()
        if not local_path.exists():
            raise FileNotFoundError(f"Repository path does not exist: {local_path}")
        logger.info(f"Using local repository at: {local_path}")
        return str(local_path)


def _clone_repo(url: str, work_dir: str = None) -> str:
    """Clone a GitHub repository to a temporary (or specified) directory."""
    if work_dir:
        dest = Path(work_dir)
        dest.mkdir(parents=True, exist_ok=True)
    else:
        dest = Path(tempfile.mkdtemp(prefix="ai_agent_repo_"))

    # Extract repo name from URL for the clone target folder
    repo_name = url.rstrip("/").split("/")[-1].replace(".git", "")
    clone_path = dest / repo_name

    if clone_path.exists():
        logger.info(f"Repository already cloned at: {clone_path}")
        return str(clone_path)

    logger.info(f"Cloning {url} → {clone_path}")
    result = subprocess.run(
        ["git", "clone", "--depth", "1", url, str(clone_path)],
        capture_output=True,
        text=True,
        timeout=120,
    )

    if result.returncode != 0:
        raise RuntimeError(
            f"git clone failed:\n{result.stderr}"
        )

    logger.info(f"Clone successful: {clone_path}")
    return str(clone_path)
