"""
Production-grade asynchronous session audit logger for Auto Fishing Pro.

Features:
  - Per-session log files:
      * logs/fishing_YYYYMMDD_HHMMSS.log
      * logs/farm_YYYYMMDD_HHMMSS.log
      * logs/ui_events_YYYYMMDD.log (out-of-session UI/config/pet/vision actions)
  - Structured single-line entries:
      YYYY-MM-DD HH:MM:SS.mmm | LEVEL | module:func:line | STATE | r=<round> | <message> [| k=v]
  - Lazy OpenCV loading for blackbox JPEG snapshots so lightweight modes (`pet_only`) incur zero cv2 overhead.
  - 24-hour retention sweeper deleting expired closed .log and .jpg files safely.
"""
from __future__ import annotations

import os
import platform
import queue
import sys
import threading
import time
import traceback
from datetime import datetime
from typing import Any, Dict, Optional

from core.contracts.models import AppError

_WRAPPER_MODULES = {"audit_logger.py", "error_catalog.py"}
_WRAPPER_FUNCS = {"_log", "on_engine_log", "on_farm_log", "on_log", "report", "log_app_error"}


def _resolve_caller(depth_offset: int = 0) -> str:
    """Finds the first meaningful caller frame outside logger/error-reporter wrappers."""
    try:
        frame = sys._getframe(2 + depth_offset)
        while frame is not None:
            code = frame.f_code
            fname = os.path.basename(code.co_filename)
            func = code.co_name
            if fname not in _WRAPPER_MODULES and func not in _WRAPPER_FUNCS:
                return f"{fname}:{func}:{frame.f_lineno}"
            frame = frame.f_back
    except Exception:
        pass
    return "unknown:0"


def _format_kv(meta: Optional[Dict[str, Any]]) -> str:
    if not meta:
        return ""
    return " | ".join(f"{k}={v}" for k, v in meta.items())


class AuditLogger:
    """Asynchronous per-session audit logger with 24h retention and blackbox snapshots."""

    def __init__(
        self,
        logs_dir: str = "logs",
        max_age_seconds: float = 86400.0,
        queue_size: int = 2000,
    ):
        self.logs_dir = os.path.abspath(logs_dir)
        self.snapshots_dir = os.path.join(self.logs_dir, "snapshots")
        self.max_age_seconds = float(max_age_seconds)

        os.makedirs(self.logs_dir, exist_ok=True)
        os.makedirs(self.snapshots_dir, exist_ok=True)

        self._lock = threading.Lock()
        self._sessions: Dict[str, Dict[str, Any]] = {}
        self._context: Dict[str, Dict[str, Any]] = {
            "fishing": {"state": "IDLE", "round": 0},
            "farm": {"state": "STOPPED", "round": 0},
            "pet": {"state": "ACTIVE", "round": 0},
        }
        self._last_snapshot_ts: Dict[str, float] = {}
        self._last_cleanup_ts: float = time.time()
        self._last_writer_error: str = ""

        self._q: "queue.Queue[Optional[tuple]]" = queue.Queue(maxsize=queue_size)
        self._closed = False
        self._writer = threading.Thread(
            target=self._writer_loop,
            name="audit-log-writer",
            daemon=True,
        )
        self._writer.start()
        self._enqueue(("cleanup", None))

    @property
    def last_writer_error(self) -> str:
        return self._last_writer_error

    def _enqueue(self, item: tuple) -> None:
        if self._closed:
            return
        try:
            self._q.put_nowait(item)
        except queue.Full:
            pass

    def _unique_log_path(self, channel: str, now: datetime) -> str:
        stamp = now.strftime("%Y%m%d_%H%M%S")
        base = os.path.join(self.logs_dir, f"{channel}_{stamp}.log")
        if not os.path.exists(base):
            return base
        for idx in range(1, 100):
            cand = os.path.join(self.logs_dir, f"{channel}_{stamp}_{idx:02d}.log")
            if not os.path.exists(cand):
                return cand
        return os.path.join(self.logs_dir, f"{channel}_{stamp}_{int(time.time() * 1000)}.log")

    def start_session(self, channel: str, header_meta: Optional[Dict[str, Any]] = None) -> str:
        """Starts a new session log file for `channel` and writes session header."""
        now = datetime.now()
        session_id = f"{channel}_{now.strftime('%Y%m%d_%H%M%S')}"
        path = self._unique_log_path(channel, now)
        with self._lock:
            self._sessions[channel] = {
                "id": session_id,
                "path": path,
                "start_ts": time.time(),
                "snapshots": 0,
            }
            self._context[channel] = {"state": "STARTED", "round": 0}

        sys_info: Dict[str, Any] = {
            "os": f"{platform.system()} {platform.release()}",
            "python": platform.python_version(),
            "pid": os.getpid(),
        }
        if header_meta:
            sys_info.update(header_meta)

        header_lines = [
            f"==================== [SESSION START] {channel.upper()} ====================",
            f"timestamp={now.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]} | session_id={session_id}",
            _format_kv(sys_info),
            "==========================================================================",
        ]
        self._enqueue(("open_session", channel, path, "\n".join(header_lines) + "\n"))
        self._enqueue(("cleanup", None))
        return path

    def end_session(self, channel: str, summary_meta: Optional[Dict[str, Any]] = None) -> None:
        """Ends the active session for `channel`, writing summary footer and closing its handle."""
        now = datetime.now()
        with self._lock:
            sess = self._sessions.get(channel)
            if not sess:
                return
            duration_s = round(time.time() - sess["start_ts"], 2)
            snaps = sess["snapshots"]
            session_id = sess["id"]

        footer_meta: Dict[str, Any] = {"duration_s": duration_s, "snapshots": snaps}
        if summary_meta:
            footer_meta.update(summary_meta)

        footer = (
            f"-------------------- [SESSION END] {channel.upper()} --------------------\n"
            f"timestamp={now.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]} | session_id={session_id} | {_format_kv(footer_meta)}\n"
            f"-------------------------------------------------------------------------\n"
        )
        self._enqueue(("close_session", channel, footer))

    def set_context(
        self,
        channel: str,
        state: Optional[str] = None,
        round_num: Optional[int] = None,
    ) -> None:
        """Updates current state / round metadata attached to subsequent log entries."""
        with self._lock:
            ctx = self._context.setdefault(channel, {"state": "IDLE", "round": 0})
            if state is not None:
                ctx["state"] = str(state)
            if round_num is not None:
                ctx["round"] = int(round_num)

    def log(
        self,
        channel: str,
        message: str,
        level: str = "INFO",
        extra: Optional[Dict[str, Any]] = None,
        caller_offset: int = 0,
    ) -> None:
        """Enqueues a structured single-line log record."""
        now = datetime.now()
        caller = _resolve_caller(depth_offset=caller_offset)
        with self._lock:
            ctx = self._context.get(channel, {"state": "IDLE", "round": 0})
            state = ctx.get("state", "IDLE")
            rnd = ctx.get("round", 0)

        clean_msg = str(message).replace("\r", " ").replace("\n", " | ").strip()
        ts = now.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        line = f"{ts} | {level.upper():<5} | {caller} | {state} | r={rnd} | {clean_msg}"
        if extra:
            line += f" | {_format_kv(extra)}"
        self._enqueue(("write", channel, line + "\n"))

    def log_app_error(self, error: AppError, frame: Optional[Any] = None, channel: str = "ui") -> None:
        """Logs a standardized `AppError` DTO with optional blackbox snapshot."""
        snap_rel = self.capture_snapshot(channel, frame, reason=error.code.lower(), cooldown_s=5.0)
        extra = dict(error.meta)
        extra["err_code"] = error.code
        if snap_rel:
            extra["snapshot"] = snap_rel
        self.log(channel, error.format_log(), level=error.severity.value, extra=extra, caller_offset=1)

    def capture_snapshot(
        self,
        channel: str,
        frame: Optional[Any],
        reason: str = "error",
        cooldown_s: float = 10.0,
        extra: Optional[Dict[str, Any]] = None,
    ) -> Optional[str]:
        """Saves a compressed JPEG blackbox snapshot on ERROR/TIMEOUT/STUCK and logs its relative path."""
        if frame is None or getattr(frame, "size", 0) == 0 or not hasattr(frame, "copy"):
            return None

        now_mono = time.time()
        with self._lock:
            last_ts = self._last_snapshot_ts.get(channel, 0.0)
            if cooldown_s > 0 and (now_mono - last_ts) < cooldown_s:
                return None
            self._last_snapshot_ts[channel] = now_mono
            if channel in self._sessions:
                self._sessions[channel]["snapshots"] += 1

        now = datetime.now()
        safe_reason = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in reason)[:32]
        filename = f"{channel}_{now.strftime('%Y%m%d_%H%M%S_%f')[:-3]}_{safe_reason}.jpg"
        abs_path = os.path.join(self.snapshots_dir, filename)
        rel_path = os.path.join("logs", "snapshots", filename).replace("\\", "/")

        frame_copy = frame.copy()
        self._enqueue(("snapshot", abs_path, frame_copy))

        snap_extra = dict(extra or {})
        snap_extra["snapshot"] = rel_path
        self.log(channel, f"[BLACKBOX SNAPSHOT] {reason}", level="WARN", extra=snap_extra, caller_offset=1)
        return rel_path

    def log_exception(
        self,
        channel: str,
        context_msg: str,
        exc: BaseException,
        frame: Optional[Any] = None,
        cooldown_s: float = 5.0,
    ) -> None:
        """Logs an ERROR line + full Python traceback and optional blackbox snapshot."""
        snap_rel = self.capture_snapshot(channel, frame, reason="exception", cooldown_s=cooldown_s)
        tb_str = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)).rstrip()
        extra: Dict[str, Any] = {"error_type": type(exc).__name__}
        if snap_rel:
            extra["snapshot"] = snap_rel
        self.log(channel, f"{context_msg}: {exc}", level="ERROR", extra=extra, caller_offset=1)
        self._enqueue(("write", channel, tb_str + "\n"))

    def cleanup_expired(self, now: Optional[float] = None) -> int:
        """Deletes closed .log and .jpg files older than `max_age_seconds` (default 24h)."""
        ref_now = time.time() if now is None else float(now)
        cutoff = ref_now - self.max_age_seconds
        deleted = 0

        with self._lock:
            active_paths = {os.path.abspath(s["path"]) for s in self._sessions.values() if s.get("path")}

        for folder, ext in ((self.logs_dir, ".log"), (self.snapshots_dir, ".jpg")):
            if not os.path.isdir(folder):
                continue
            for name in os.listdir(folder):
                if not name.lower().endswith(ext):
                    continue
                fp = os.path.abspath(os.path.join(folder, name))
                if fp in active_paths:
                    continue
                try:
                    if os.path.getmtime(fp) < cutoff:
                        os.remove(fp)
                        deleted += 1
                except OSError:
                    pass
        return deleted

    def flush(self, timeout: float = 2.0) -> None:
        """Waits until all queued log writes and snapshots are persisted to disk."""
        if self._closed:
            return
        done = threading.Event()
        self._enqueue(("flush", done))
        done.wait(timeout=timeout)

    def shutdown(self) -> None:
        """Flushes pending logs, closes active session files, and stops writer thread."""
        if self._closed:
            return
        for ch in list(self._sessions.keys()):
            self.end_session(ch)
        self.flush(timeout=2.0)
        self._closed = True
        try:
            self._q.put_nowait(None)
        except queue.Full:
            pass
        if self._writer.is_alive():
            self._writer.join(timeout=1.5)

    def _writer_loop(self) -> None:
        handles: Dict[str, Any] = {}
        ui_handle = None
        ui_date = ""

        def _get_ui_handle():
            nonlocal ui_handle, ui_date
            today = datetime.now().strftime("%Y%m%d")
            if ui_handle is not None and ui_date == today:
                return ui_handle
            if ui_handle is not None:
                try:
                    ui_handle.close()
                except Exception:
                    pass
            ui_date = today
            ui_path = os.path.join(self.logs_dir, f"ui_events_{today}.log")
            ui_handle = open(ui_path, "a", encoding="utf-8")
            return ui_handle

        while True:
            try:
                item = self._q.get(timeout=5.0)
            except queue.Empty:
                if time.time() - self._last_cleanup_ts >= 1800.0:
                    self._last_cleanup_ts = time.time()
                    self.cleanup_expired()
                continue

            if item is None:
                break

            try:
                op = item[0]
                if op == "open_session":
                    _, ch, path, header = item
                    if ch in handles and handles[ch] is not None:
                        try:
                            handles[ch].close()
                        except Exception:
                            pass
                    fh = open(path, "a", encoding="utf-8")
                    fh.write(header)
                    fh.flush()
                    handles[ch] = fh

                elif op == "write":
                    _, ch, text = item
                    fh = handles.get(ch)
                    if fh is not None:
                        fh.write(text)
                        fh.flush()
                    else:
                        ufh = _get_ui_handle()
                        ufh.write(text)
                        ufh.flush()

                elif op == "close_session":
                    _, ch, footer = item
                    fh = handles.pop(ch, None)
                    if fh is not None:
                        try:
                            fh.write(footer)
                            fh.flush()
                            fh.close()
                        except Exception:
                            pass
                    with self._lock:
                        self._sessions.pop(ch, None)

                elif op == "snapshot":
                    _, abs_path, frame = item
                    import cv2

                    h, w = frame.shape[:2]
                    if w > 1280:
                        scale = 1280.0 / float(w)
                        frame = cv2.resize(frame, (1280, max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
                    cv2.imwrite(abs_path, frame, [cv2.IMWRITE_JPEG_QUALITY, 82])

                elif op == "cleanup":
                    self._last_cleanup_ts = time.time()
                    self.cleanup_expired()

                elif op == "flush":
                    _, evt = item
                    for fh in handles.values():
                        if fh is not None:
                            fh.flush()
                    if ui_handle is not None:
                        ui_handle.flush()
                    evt.set()
            except Exception as writer_exc:
                self._last_writer_error = f"{type(writer_exc).__name__}: {writer_exc}"

        for fh in handles.values():
            if fh is not None:
                try:
                    fh.close()
                except Exception:
                    pass
        if ui_handle is not None:
            try:
                ui_handle.close()
            except Exception:
                pass