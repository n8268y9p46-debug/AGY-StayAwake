"""Antigravity (AGY) Fake Runner + Windows Anti-Shutdown / Stay-Awake Guard."""
import ctypes
from ctypes import wintypes
import os
import sys
import threading
import time
import webview


# --- Windows Power & Shutdown Protection ---
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002
ES_AWAYMODE_REQUIRED = 0x00000040

INPUT_MOUSE = 0
MOUSEEVENTF_MOVE = 0x0001


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG)),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


class AntiShutdownGuard:
    """Prevents Windows sleep, display-off, idle lock, and registers a shutdown block reason."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.keep_awake = True
        self.block_shutdown = True
        self.anti_idle = True
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._hwnd = None
        self._window = None
        self._shutdown_blocked = False
        self._icon_handles: list[int] = []
        self._kernel32 = ctypes.windll.kernel32
        self._user32 = ctypes.windll.user32
        self._thread = threading.Thread(target=self._loop, name="KeepAwakeWorker", daemon=True)

    def start(self) -> None:
        self._wake_event.set()
        self._thread.start()

    def bind_window(self, window) -> None:
        self._window = window

    def attach_hwnd(self, hwnd: int) -> None:
        if not hwnd:
            return
        self._hwnd = hwnd
        self._apply_dark_titlebar(hwnd)
        self._dispatch_ui_thread(self._apply_shutdown_block)

    def register_icons(self, handles: list[int]) -> None:
        with self._lock:
            self._icon_handles.extend(h for h in handles if h)

    def update(self, settings: dict) -> None:
        with self._lock:
            self.keep_awake = bool(settings.get("keep_awake", self.keep_awake))
            self.block_shutdown = bool(settings.get("block_shutdown", self.block_shutdown))
            self.anti_idle = bool(settings.get("anti_idle", self.anti_idle))
        # Wake the dedicated keep-awake thread so SetThreadExecutionState runs on the same thread
        self._wake_event.set()
        self._dispatch_ui_thread(self._apply_shutdown_block)

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=2.0)
        self._dispatch_ui_thread(self._clear_shutdown_block)
        self._destroy_icons()

    def _destroy_icons(self) -> None:
        with self._lock:
            handles = list(self._icon_handles)
            self._icon_handles.clear()
        for h in handles:
            try:
                self._user32.DestroyIcon(wintypes.HICON(h))
            except Exception:
                pass

    def _dispatch_ui_thread(self, fn) -> None:
        """Dispatch Win32 HWND-owned calls (ShutdownBlockReason*) to the WinForms UI thread."""
        hwnd = self._hwnd
        if not hwnd:
            return
        try:
            import System  # type: ignore
            from System.Windows.Forms import Control  # type: ignore

            ctrl = Control.FromHandle(System.IntPtr(int(hwnd)))
            if ctrl is not None and not ctrl.IsDisposed:
                if ctrl.InvokeRequired:
                    ctrl.Invoke(System.Action(fn))
                else:
                    fn()
                return
        except Exception:
            pass
        try:
            fn()
        except Exception:
            pass

    def _apply_execution_state(self, keep_awake: bool) -> None:
        """Must only be called from the dedicated KeepAwakeWorker thread."""
        try:
            if keep_awake:
                flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
                self._kernel32.SetThreadExecutionState(flags)
            else:
                self._kernel32.SetThreadExecutionState(ES_CONTINUOUS)
        except Exception:
            pass

    def _apply_shutdown_block(self) -> None:
        if not self._hwnd:
            return
        with self._lock:
            want_block = self.block_shutdown
        try:
            if want_block and not self._shutdown_blocked:
                reason = "Antigravity (Gemini 4 Neon) 正在执行关键构建与推理任务，请勿关闭计算机"
                ok = self._user32.ShutdownBlockReasonCreate(
                    wintypes.HWND(self._hwnd), ctypes.c_wchar_p(reason)
                )
                self._shutdown_blocked = bool(ok)
            elif not want_block and self._shutdown_blocked:
                self._user32.ShutdownBlockReasonDestroy(wintypes.HWND(self._hwnd))
                self._shutdown_blocked = False
        except Exception:
            pass

    def _clear_shutdown_block(self) -> None:
        if self._hwnd and self._shutdown_blocked:
            try:
                self._user32.ShutdownBlockReasonDestroy(wintypes.HWND(self._hwnd))
            except Exception:
                pass
            self._shutdown_blocked = False

    @staticmethod
    def _apply_dark_titlebar(hwnd: int) -> None:
        try:
            dwmapi = ctypes.windll.dwmapi
            val = ctypes.c_int(1)
            # DWMWA_USE_IMMERSIVE_DARK_MODE = 20
            dwmapi.DwmSetWindowAttribute(
                wintypes.HWND(hwnd), 20, ctypes.byref(val), ctypes.sizeof(val)
            )
        except Exception:
            pass

    def _nudge_idle_timer(self) -> None:
        """Send a zero-pixel relative mouse move to reset Windows idle/screensaver timer invisibly."""
        try:
            inp = INPUT()
            inp.type = INPUT_MOUSE
            inp.union.mi = MOUSEINPUT(0, 0, 0, MOUSEEVENTF_MOVE, 0, None)
            self._user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
        except Exception:
            pass

    def _loop(self) -> None:
        ticks = 0
        try:
            while True:
                with self._lock:
                    keep_awake = self.keep_awake
                    anti_idle = self.anti_idle
                self._apply_execution_state(keep_awake)
                if self._stop_event.is_set():
                    break
                woken = self._wake_event.wait(15.0)
                self._wake_event.clear()
                if self._stop_event.is_set():
                    break
                if not woken:
                    ticks += 1
                    if anti_idle and ticks % 3 == 0:  # every ~45s
                        self._nudge_idle_timer()
        finally:
            # Always release execution state on the exact same thread that acquired it
            self._apply_execution_state(False)


class BridgeApi:
    """JS <-> Python bridge for frameless window controls & guard settings."""

    def __init__(self, guard: AntiShutdownGuard) -> None:
        self._guard = guard
        self._window = None

    def bind_window(self, window) -> None:
        self._window = window

    def minimize(self) -> None:
        if self._window:
            self._window.minimize()

    def toggle_maximize(self) -> None:
        if not self._window:
            return
        hwnd = self._guard._hwnd or find_own_hwnd("Antigravity")
        is_max = bool(ctypes.windll.user32.IsZoomed(wintypes.HWND(hwnd))) if hwnd else False
        if is_max:
            self._window.restore()
        else:
            self._window.maximize()

    def toggle_fullscreen(self) -> None:
        if self._window:
            self._window.toggle_fullscreen()

    def close(self) -> None:
        if self._window:
            self._window.destroy()

    def update_settings(self, settings: dict) -> dict:
        self._guard.update(settings)
        return {"ok": True}


def resource_path(rel_path: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel_path)


def find_own_hwnd(title: str) -> int:
    user32 = ctypes.windll.user32
    pid = os.getpid()
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def enum_cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            proc_id = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(proc_id))
            if proc_id.value == pid:
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(enum_cb, 0)
    if found:
        return found[0]
    return user32.FindWindowW(None, title) or 0


def set_window_icon(hwnd: int, ico_path: str) -> list[int]:
    handles: list[int] = []
    if not hwnd or not os.path.exists(ico_path):
        return handles
    try:
        user32 = ctypes.windll.user32
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        WM_SETICON = 0x0080
        hicon_big = user32.LoadImageW(0, ico_path, IMAGE_ICON, 48, 48, LR_LOADFROMFILE)
        hicon_small = user32.LoadImageW(0, ico_path, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        if hicon_big:
            user32.SendMessageW(hwnd, WM_SETICON, 1, hicon_big)
            handles.append(hicon_big)
        if hicon_small:
            user32.SendMessageW(hwnd, WM_SETICON, 0, hicon_small)
            handles.append(hicon_small)
    except Exception:
        pass
    return handles


def main() -> None:
    guard = AntiShutdownGuard()
    guard.start()

    api = BridgeApi(guard)
    html_file = resource_path(os.path.join("ui", "index.html"))
    ico_file = resource_path("agy.ico")

    window = webview.create_window(
        title="Antigravity",
        url=html_file,
        js_api=api,
        width=1360,
        height=840,
        min_size=(960, 620),
        frameless=True,
        easy_drag=False,
        background_color="#121213",
    )
    api.bind_window(window)
    guard.bind_window(window)

    def on_shown():
        # Small delay so WinForms/EdgeWebView2 HWND is fully created
        for _ in range(20):
            hwnd = find_own_hwnd("Antigravity")
            if hwnd:
                guard.attach_hwnd(hwnd)
                guard.register_icons(set_window_icon(hwnd, ico_file))
                break
            time.sleep(0.15)

    def on_closed():
        guard.stop()

    window.events.shown += on_shown
    window.events.closed += on_closed

    try:
        webview.start(gui="edgechromium", debug=False)
    finally:
        guard.stop()


if __name__ == "__main__":
    main()
