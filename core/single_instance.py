"""
Win32 Single-Instance lock and cross-process wake signaling for Auto Fishing Pro.

Uses a session-scoped Named Mutex (`Local\\...`) to prevent duplicate instances
(including Windows Startup delay races) and a Named Auto-Reset Event to wake
the running instance when the user launches the app manually.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import threading
import time
from typing import Any, Callable, Optional

DEFAULT_MUTEX_NAME = r"Local\AutoFishingPro_SingleInstance_v1"
DEFAULT_WAKE_EVENT_NAME = r"Local\AutoFishingPro_WakeEvent_v1"

ERROR_ACCESS_DENIED = 5
ERROR_ALREADY_EXISTS = 183
EVENT_MODIFY_STATE = 0x0002
WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102
_ASFW_ANY = -1


class _SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("nLength", wintypes.DWORD),
        ("lpSecurityDescriptor", ctypes.c_void_p),
        ("bInheritHandle", wintypes.BOOL),
    ]


class _Win32SyncBackend:
    """64-bit safe ctypes wrapper over Win32 Mutex & Event kernel APIs."""

    def __init__(self) -> None:
        self.supported = os.name == "nt" and hasattr(ctypes, "WinDLL")
        if not self.supported:
            return

        self._k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._u32 = ctypes.WinDLL("user32", use_last_error=True)
        self._adv = ctypes.WinDLL("advapi32", use_last_error=True)

        self._k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        self._k32.CreateMutexW.restype = wintypes.HANDLE

        self._k32.CreateEventW.argtypes = [
            ctypes.c_void_p,
            wintypes.BOOL,
            wintypes.BOOL,
            wintypes.LPCWSTR,
        ]
        self._k32.CreateEventW.restype = wintypes.HANDLE

        self._k32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        self._k32.OpenEventW.restype = wintypes.HANDLE

        self._k32.SetEvent.argtypes = [wintypes.HANDLE]
        self._k32.SetEvent.restype = wintypes.BOOL

        self._k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self._k32.WaitForSingleObject.restype = wintypes.DWORD

        self._k32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._k32.CloseHandle.restype = wintypes.BOOL

        self._u32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
        self._u32.AllowSetForegroundWindow.restype = wintypes.BOOL

        self._adv.InitializeSecurityDescriptor.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        self._adv.InitializeSecurityDescriptor.restype = wintypes.BOOL

        self._adv.SetSecurityDescriptorDacl.argtypes = [
            ctypes.c_void_p,
            wintypes.BOOL,
            ctypes.c_void_p,
            wintypes.BOOL,
        ]
        self._adv.SetSecurityDescriptorDacl.restype = wintypes.BOOL

    def _build_session_sa(self) -> Tuple_SA:
        """Builds a NULL-DACL SECURITY_ATTRIBUTES so standard users can wake an elevated instance in Local\\."""
        try:
            sd_buf = ctypes.create_string_buffer(64)
            if not self._adv.InitializeSecurityDescriptor(sd_buf, 1):
                return (None, None)
            if not self._adv.SetSecurityDescriptorDacl(sd_buf, True, None, False):
                return (None, None)
            sa = _SECURITY_ATTRIBUTES()
            sa.nLength = ctypes.sizeof(_SECURITY_ATTRIBUTES)
            sa.lpSecurityDescriptor = ctypes.addressof(sd_buf)
            sa.bInheritHandle = False
            return (sa, sd_buf)
        except Exception:
            return (None, None)

    def create_mutex(self, name: str) -> tuple[int, int]:
        if not self.supported:
            return (1, 0)
        ctypes.set_last_error(0)
        handle = self._k32.CreateMutexW(None, False, name)
        err = ctypes.get_last_error()
        return (int(handle or 0), int(err))

    def create_event(self, name: str) -> int:
        if not self.supported:
            return 0
        sa, _sd_buf = self._build_session_sa()
        sa_ptr = ctypes.byref(sa) if sa is not None else None
        handle = self._k32.CreateEventW(sa_ptr, False, False, name)
        return int(handle or 0)

    def open_event(self, name: str) -> int:
        if not self.supported:
            return 0
        handle = self._k32.OpenEventW(EVENT_MODIFY_STATE, False, name)
        return int(handle or 0)

    def set_event(self, handle: int) -> bool:
        if not self.supported or not handle:
            return False
        return bool(self._k32.SetEvent(wintypes.HANDLE(handle)))

    def wait_for_single_object(self, handle: int, timeout_ms: int) -> int:
        if not self.supported or not handle:
            return WAIT_TIMEOUT
        return int(self._k32.WaitForSingleObject(wintypes.HANDLE(handle), int(timeout_ms)))

    def close_handle(self, handle: int) -> None:
        if not self.supported or not handle:
            return
        try:
            self._k32.CloseHandle(wintypes.HANDLE(handle))
        except Exception:
            pass

    def allow_set_foreground(self) -> None:
        if not self.supported:
            return
        try:
            self._u32.AllowSetForegroundWindow(wintypes.DWORD(_ASFW_ANY & 0xFFFFFFFF))
        except Exception:
            pass


Tuple_SA = tuple[Optional[_SECURITY_ATTRIBUTES], Optional[Any]]


class SingleInstanceGuard:
    """
    Coordinates single-instance ownership and wake-on-relaunch signaling.

    - Primary process calls `acquire()` at startup, then `start_wake_listener(callback)`.
    - Secondary manual launch calls `acquire()` -> False, then `signal_existing_instance()` and exits.
    - Secondary `--tray` startup launch calls `acquire()` -> False and exits silently.
    """

    def __init__(
        self,
        mutex_name: str = DEFAULT_MUTEX_NAME,
        wake_event_name: str = DEFAULT_WAKE_EVENT_NAME,
        backend: Optional[Any] = None,
    ) -> None:
        self.mutex_name = mutex_name
        self.wake_event_name = wake_event_name
        self._backend = backend if backend is not None else _Win32SyncBackend()
        self._lock = threading.Lock()
        self._mutex_handle: int = 0
        self._wake_handle: int = 0
        self._acquired: bool = False
        self._stop_event = threading.Event()
        self._listener_thread: Optional[threading.Thread] = None

    @property
    def is_acquired(self) -> bool:
        return self._acquired

    def acquire(self, wait_timeout_s: float = 0.0, poll_interval_s: float = 0.1) -> bool:
        """
        Attempts to acquire the global single-instance mutex.

        When `wait_timeout_s > 0` (e.g. `--relaunch` during UAC/auto-update), polls
        until the previous instance releases the mutex or the timeout expires.
        """
        if not getattr(self._backend, "supported", True):
            self._acquired = True
            return True

        deadline = time.monotonic() + max(0.0, float(wait_timeout_s))
        step = max(0.02, float(poll_interval_s))

        while True:
            handle, err = self._backend.create_mutex(self.mutex_name)

            if handle and err != ERROR_ALREADY_EXISTS:
                wake_handle = self._backend.create_event(self.wake_event_name)
                with self._lock:
                    self._mutex_handle = handle
                    self._wake_handle = wake_handle
                    self._acquired = True
                    self._stop_event.clear()
                return True

            if handle:
                self._backend.close_handle(handle)

            already_owned = (err == ERROR_ALREADY_EXISTS) or (handle == 0 and err == ERROR_ACCESS_DENIED)
            if not already_owned:
                # Unexpected OS failure unrelated to duplicate instance: fail-open so app still works.
                with self._lock:
                    self._acquired = True
                return True

            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                return False
            time.sleep(min(step, remaining))

    def signal_existing_instance(self) -> bool:
        """Signals the running instance's Named Event so it restores/focuses its main window."""
        if not getattr(self._backend, "supported", True):
            return False
        self._backend.allow_set_foreground()
        ev = self._backend.open_event(self.wake_event_name)
        if not ev:
            return False
        try:
            return bool(self._backend.set_event(ev))
        finally:
            self._backend.close_handle(ev)

    def start_wake_listener(self, on_wake: Callable[[], None]) -> bool:
        """Starts a zero-CPU daemon thread waiting on the Named Wake Event."""
        with self._lock:
            if not self._acquired or not self._wake_handle:
                return False
            if self._listener_thread is not None and self._listener_thread.is_alive():
                return True
            ev_handle = self._wake_handle
            self._stop_event.clear()

            def _listen() -> None:
                while not self._stop_event.is_set():
                    res = self._backend.wait_for_single_object(ev_handle, 250)
                    if self._stop_event.is_set():
                        break
                    if res == WAIT_OBJECT_0:
                        try:
                            on_wake()
                        except Exception:
                            pass

            t = threading.Thread(target=_listen, name="SingleInstanceWakeListener", daemon=True)
            self._listener_thread = t
            t.start()
            return True

    def release(self) -> None:
        """Stops the wake listener and releases all kernel handles idempotently."""
        with self._lock:
            self._stop_event.set()
            wake_handle = self._wake_handle
            mutex_handle = self._mutex_handle
            listener = self._listener_thread
            self._wake_handle = 0
            self._mutex_handle = 0
            self._listener_thread = None
            self._acquired = False

        if wake_handle:
            # Unblock WaitForSingleObject immediately before closing the handle.
            self._backend.set_event(wake_handle)
        if listener is not None and listener.is_alive() and listener is not threading.current_thread():
            listener.join(timeout=0.6)
        if wake_handle:
            self._backend.close_handle(wake_handle)
        if mutex_handle:
            self._backend.close_handle(mutex_handle)