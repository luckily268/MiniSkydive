"""Close one specific browser tab by UI Automation, never global keyboard input."""
from __future__ import annotations

import asyncio
import ctypes
from ctypes import wintypes
import re
import threading

_BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe"}
_CLOSE = re.compile(r"(?:关闭(?:此|当前)?(?:标签页?|选项卡)?|close(?: (?:this )?tab)?)(?:\s*\(ctrl\+w\))?", re.I)


def foreground_target(*, browser_only=True):
    """Resolve only the foreground app or the visible window behind our panel."""
    import psutil
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindow.restype = wintypes.HWND
    user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    hwnd = user.GetForegroundWindow()
    for _ in range(64):
        if not hwnd:
            break
        h = wintypes.HWND(hwnd)
        title = ctypes.create_unicode_buffer(1024)
        user.GetWindowTextW(h, title, len(title))
        if user.IsWindowVisible(h) and not user.IsIconic(h) and title.value:
            pid = wintypes.DWORD()
            user.GetWindowThreadProcessId(h, ctypes.byref(pid))
            try:
                proc = psutil.Process(pid.value)
                name, created = proc.name().lower(), proc.create_time()
            except (psutil.Error, OSError):
                return None
            if is_companion(name, title.value):
                hwnd = user.GetWindow(h, 2)
                continue
            if not browser_only or name in _BROWSERS:
                return hwnd, pid.value, created, title.value
            return None
        hwnd = user.GetWindow(h, 2)  # GW_HWNDNEXT
    return None


def is_companion(name, title):
    if name == "liquidpanel.exe":
        return title == "MiniSkydive Liquid"
    if name == "miniskydivekuro.exe":
        return title == "MiniSkydive Pet"
    return name in {"python.exe", "pythonw.exe", "miniskydive.exe"} and title in {
        "MiniSkydive", "MiniSkydive Voice", "MiniSkydive Pet", "MiniSkydive Preview",
    }


def descendants(root, depth=12):
    stack = [(root, 0)]
    for _ in range(1200):
        if not stack:
            return
        item, level = stack.pop()
        if item.ControlTypeName == "DocumentControl":
            continue  # Skip web content, including ARIA tabs.
        yield item
        if level < depth:
            stack.extend((child, level + 1) for child in item.GetChildren())
    raise RuntimeError("Ambiguous browser UI")


def selected_tab(root):
    tabs = [item for item in descendants(root)
            if item.ControlTypeName == "TabItemControl" and item.IsEnabled
            and not item.IsOffscreen and item.GetSelectionItemPattern().IsSelected]
    if len(tabs) != 1:
        return None
    tab = tabs[0]
    buttons = [item for item in descendants(tab, 4) if item.ControlTypeName == "ButtonControl"
               and item.IsEnabled and not item.IsOffscreen and _CLOSE.fullmatch(item.Name.strip())]
    if len(buttons) != 1:
        return None
    return (tuple(tab.GetRuntimeId()), tab.Name, tuple(buttons[0].GetRuntimeId())), buttons[0]


def close_bound_tab(target, root, cancelled):
    if not target or root.ProcessId != target[1] or foreground_target() != target:
        return False
    initial = selected_tab(root)
    if not initial or not initial[0][0] or not initial[0][2]:
        return False
    identity, button = initial
    invoke = button.GetInvokePattern()
    current = selected_tab(root)
    if not current or current[0] != identity or foreground_target() != target or cancelled.is_set():
        return False
    # The pattern belongs to the original button. Never redispatch to a new tab.
    invoke.Invoke(waitTime=0)
    for _ in range(10):
        if cancelled.wait(.12):
            return False
        if not ctypes.windll.user32.IsWindow(wintypes.HWND(target[0])):
            return True
        if root.ProcessId != target[1]:
            return False
        if not any(tuple(item.GetRuntimeId()) == identity[0] for item in descendants(root)
                   if item.ControlTypeName == "TabItemControl"):
            return True
    return False


def _worker(target, cancelled):
    import uiautomation as auto
    with auto.UIAutomationInitializerInThread():
        root = auto.ControlFromHandle(target[0])
        return bool(root and close_bound_tab(target, root, cancelled))


async def close_selected_tab():
    target = foreground_target()
    if not target:
        return False
    cancelled = threading.Event()
    try:
        return await asyncio.wait_for(asyncio.to_thread(_worker, target, cancelled), 6)
    finally:
        cancelled.set()
