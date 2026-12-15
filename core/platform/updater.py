"""
Private GitHub Auto-Updater for Auto Fishing Pro.

Uses a user-provided Read-only Fine-grained Personal Access Token stored locally in
`config/updater_state.json` (gitignored, never bundled) to check and apply code/UI
updates from `trangiabao-dev/Auto-Fishing-Bot` without overwriting user configs,
captured character plates, logs, or corpus data.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import urllib.error
import urllib.request
import zipfile
from typing import Any, Dict, Optional

from core.contracts.interfaces import IErrorReporter

DEFAULT_REPO = "trangiabao-dev/Auto-Fishing-Bot"
DEFAULT_BRANCH = "main"


def _read_git_head_sha(base_dir: str) -> str:
    """Reads the checked-out commit SHA from .git/HEAD without invoking git."""
    git_dir = os.path.join(base_dir, ".git")
    head_path = os.path.join(git_dir, "HEAD")
    if not os.path.isfile(head_path):
        return ""
    try:
        with open(head_path, "r", encoding="utf-8") as fh:
            head = fh.read().strip()
        if not head.startswith("ref:"):
            return head if len(head) >= 7 else ""
        ref = head.split(":", 1)[1].strip()
        ref_path = os.path.join(git_dir, *ref.split("/"))
        if os.path.isfile(ref_path):
            with open(ref_path, "r", encoding="utf-8") as rfh:
                return rfh.read().strip()
        packed = os.path.join(git_dir, "packed-refs")
        if os.path.isfile(packed):
            with open(packed, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or line.startswith("^"):
                        continue
                    parts = line.split(" ", 1)
                    if len(parts) == 2 and parts[1].strip() == ref:
                        return parts[0].strip()
    except Exception:
        pass
    return ""


def resolve_local_sha(base_dir: str) -> str:
    """Resolves baseline commit SHA from config/build_info.json or local .git/HEAD."""
    build_info = os.path.join(base_dir, "config", "build_info.json")
    if os.path.isfile(build_info):
        try:
            with open(build_info, "r", encoding="utf-8") as fh:
                data = json.loads(fh.read())
            sha = str((data or {}).get("build_sha", "")).strip()
            if sha:
                return sha
        except Exception:
            pass
    return _read_git_head_sha(base_dir)


_ALLOWED_ROOT_FILES = {
    "app_gui.py",
    "bot_engine.py",
    "build_exe.py",
    "launcher.py",
    "requirements.txt",
}
_ALLOWED_DIRS = ("core", "ui")
_PRESERVED_ASSET_SUBPATHS = (
    os.path.join("assets", "B2_DangCau", "vat_neo_ten", "archive").replace("\\", "/"),
)
_EXCLUDED_ASSET_DIRS = frozenset({
    "backup_raw",
    "raw_samples",
    "thong bao tui da day",
    "tin nhan tui da day",
    "badges",
    "__pycache__",
})
_EXCLUDED_ASSET_FILE_PREFIXES = ("im1_", "im2_", "user_im", "debug_", "scratch_")
_EXCLUDED_ASSET_FILES = frozenset({"anh_man_hinh_bot_thay.png"})


class GitHubUpdater:
    """Checks and applies code-only updates across modular `core/*` and `ui/*` packages."""

    def __init__(
        self,
        base_dir: str = ".",
        state_path: Optional[str] = None,
        repo: str = DEFAULT_REPO,
        branch: str = DEFAULT_BRANCH,
        error_reporter: Optional[IErrorReporter] = None,
    ):
        self.base_dir = os.path.abspath(base_dir)
        self.state_path = (
            os.path.abspath(state_path)
            if state_path
            else os.path.join(self.base_dir, "config", "updater_state.json")
        )
        self.default_repo = repo
        self.default_branch = branch
        self._errors = error_reporter

    def load_state(self) -> Dict[str, Any]:
        """Loads local updater state (token + installed_sha) without touching config.json."""
        state: Dict[str, Any] = {
            "github_token": "",
            "installed_sha": "",
            "repo": self.default_repo,
            "branch": self.default_branch,
        }
        if os.path.isfile(self.state_path):
            try:
                with open(self.state_path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                if isinstance(raw, dict):
                    state.update(raw)
            except Exception as exc:
                if self._errors is not None:
                    self._errors.report("ERR_CFG_LOAD", "GitHubUpdater", "load_state", exc=exc)
        return state

    def save_state(self, state: Dict[str, Any]) -> None:
        """Persists updater state safely to config/updater_state.json."""
        os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
        with open(self.state_path, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2, ensure_ascii=False)

    def set_token(self, token: str) -> None:
        state = self.load_state()
        state["github_token"] = (token or "").strip()
        self.save_state(state)

    def has_token(self) -> bool:
        return bool(self.load_state().get("github_token", "").strip())

    def masked_token(self) -> str:
        tok = self.load_state().get("github_token", "").strip()
        if not tok:
            return ""
        if len(tok) <= 8:
            return "*" * len(tok)
        return f"{tok[:4]}...{tok[-4:]}"

    def _github_request(
        self,
        url: str,
        token: str,
        accept: str = "application/vnd.github+json",
    ) -> urllib.request.Request:
        headers = {
            "Accept": accept,
            "User-Agent": "AutoFishingBot-Updater",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return urllib.request.Request(url, headers=headers)

    def check_for_update(self) -> Dict[str, Any]:
        """Queries GitHub commits API for the latest commit on the target branch."""
        state = self.load_state()
        token = state.get("github_token", "").strip()

        repo = state.get("repo") or self.default_repo
        branch = state.get("branch") or self.default_branch
        installed_sha = state.get("installed_sha", "").strip() or resolve_local_sha(self.base_dir)

        url = f"https://api.github.com/repos/{repo}/commits/{branch}"
        req = self._github_request(url, token)
        try:
            with urllib.request.urlopen(req, timeout=6.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404):
                hint = (
                    "kiểm tra lại Token hoặc quyền repo"
                    if token
                    else "hết lượt miễn phí theo IP hoặc repo đang riêng tư — có thể nhập Token"
                )
                return {"status": "auth_error", "message": f"GitHub HTTP {e.code} ({hint})."}
            return {"status": "network_error", "message": f"GitHub HTTP {e.code}"}
        except Exception as e:
            if self._errors is not None:
                self._errors.report("ERR_UPDATER_NET", "GitHubUpdater", "check_for_update", exc=e)
            return {"status": "network_error", "message": str(e)}

        remote_sha = str(data.get("sha", "")).strip()
        commit_info = data.get("commit", {}) or {}
        raw_msg = str(commit_info.get("message", "")).splitlines()[0] if commit_info.get("message") else ""
        date = str((commit_info.get("committer") or {}).get("date", ""))

        if not remote_sha:
            return {"status": "network_error", "message": "Không đọc được SHA từ GitHub."}

        if installed_sha and installed_sha == remote_sha:
            return {
                "status": "up_to_date",
                "remote_sha": remote_sha,
                "short_sha": remote_sha[:7],
                "message": raw_msg,
                "date": date,
            }

        return {
            "status": "update_available",
            "remote_sha": remote_sha,
            "short_sha": remote_sha[:7],
            "message": raw_msg,
            "date": date,
        }

    def apply_update(self, target_sha: str = "") -> Dict[str, Any]:
        """Downloads branch zipball and overwrites code/UI/templates while preserving user data."""
        state = self.load_state()
        token = state.get("github_token", "").strip()

        repo = state.get("repo") or self.default_repo
        branch = state.get("branch") or self.default_branch
        url = f"https://api.github.com/repos/{repo}/zipball/{branch}"
        req = self._github_request(url, token, accept="application/vnd.github+json")

        try:
            with urllib.request.urlopen(req, timeout=30.0) as resp:
                zip_bytes = resp.read()
        except urllib.error.HTTPError as e:
            return {"ok": False, "message": f"Tải bản cập nhật thất bại (HTTP {e.code})."}
        except Exception as e:
            if self._errors is not None:
                self._errors.report("ERR_UPDATER_NET", "GitHubUpdater", "download_zipball", exc=e)
            return {"ok": False, "message": f"Lỗi kết nối khi tải bản cập nhật: {e}"}

        staging = os.path.join(self.base_dir, "_update_staging")
        if os.path.exists(staging):
            shutil.rmtree(staging, ignore_errors=True)

        updated_count = 0
        try:
            with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
                zf.extractall(staging)

            entries = [os.path.join(staging, d) for d in os.listdir(staging)]
            roots = [p for p in entries if os.path.isdir(p)]
            src_root = roots[0] if len(roots) == 1 else staging

            for root, dirs, files in os.walk(src_root):
                dirs[:] = [d for d in dirs if d != "__pycache__"]
                rel_dir = os.path.relpath(root, src_root).replace("\\", "/")
                for fn in files:
                    rel_path = fn if rel_dir == "." else f"{rel_dir}/{fn}"
                    if not self._is_updatable_path(rel_path):
                        continue
                    src_fp = os.path.join(root, fn)
                    dst_fp = os.path.join(self.base_dir, rel_path.replace("/", os.sep))
                    os.makedirs(os.path.dirname(dst_fp), exist_ok=True)
                    shutil.copy2(src_fp, dst_fp)
                    updated_count += 1

            if target_sha:
                state["installed_sha"] = target_sha
                self.save_state(state)
        except Exception as e:
            if self._errors is not None:
                self._errors.report("ERR_UPDATER_NET", "GitHubUpdater", "extract_update", exc=e)
            return {"ok": False, "message": f"Lỗi giải nén cập nhật: {e}"}
        finally:
            if os.path.exists(staging):
                shutil.rmtree(staging, ignore_errors=True)

        return {"ok": True, "updated_files": updated_count, "installed_sha": state.get("installed_sha", "")}

    @staticmethod
    def _is_updatable_path(rel_path: str) -> bool:
        norm = rel_path.replace("\\", "/").lstrip("./")
        if norm in _ALLOWED_ROOT_FILES:
            return True
        if any(norm.startswith(d + "/") for d in _ALLOWED_DIRS):
            return True
        if norm.startswith("assets/"):
            if any(norm.startswith(p + "/") for p in _PRESERVED_ASSET_SUBPATHS):
                return False
            parts = norm.split("/")
            if any(seg in _EXCLUDED_ASSET_DIRS for seg in parts[1:-1]):
                return False
            fname = parts[-1]
            if fname in _EXCLUDED_ASSET_FILES or fname.startswith(_EXCLUDED_ASSET_FILE_PREFIXES):
                return False
            return True
        return False