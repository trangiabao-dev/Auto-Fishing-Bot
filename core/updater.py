"""Backward-compatible re-export shim for `core.platform.updater`."""
from core.platform.updater import (
    DEFAULT_BRANCH,
    DEFAULT_REPO,
    GitHubUpdater,
    _read_git_head_sha,
    resolve_local_sha,
)

__all__ = [
    "DEFAULT_BRANCH",
    "DEFAULT_REPO",
    "GitHubUpdater",
    "_read_git_head_sha",
    "resolve_local_sha",
]