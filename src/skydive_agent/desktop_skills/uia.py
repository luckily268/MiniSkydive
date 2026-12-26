"""Bounded Windows UIA discovery and one confirmed, target-bound native action."""
import hashlib
import json
import os
import time

from . import InputError
from .uia_region import CHANGED, normalized, visible_controls
from ..actions.tab_target import foreground_target

SELECT = {"ListItem", "TabItem", "RadioButton", "TreeItem"}
UNKNOWN = "已请求操作，但未能验证结果。请核对当前窗口，勿重复执行。"


def parse(query):
    verb, _, arg = query.strip().partition(" ")
    name, sep, value = arg.partition("|")
    if verb == "查看" and not arg:
        return verb, "", ""
    if (not name.strip() or len(name) > 160 or len(value) > 1000
            or not ((verb == "填写" and sep and value) or (verb == "点击" and not sep))):
        raise InputError("请说「查看控件」「点击控件保存」或输入「填写控件 搜索|天气」。")
    return verb, name.strip(), value


def scan(root, name=""):
    # A truncated list is useful for discovery but cannot prove uniqueness.
    rows = []
    match = None
    try:
        for node, role in visible_controls(root):
            title = " ".join(node.Name.split())
            if title and not name:
                rows.append(f"{role} · {title[:72]}")
                if len(rows) >= 40:
                    rows.append("…仅显示部分控件")
                    break
            elif name and normalized(title) == normalized(name):
                if match:
                    raise InputError("多个同名控件，未操作。请手动指定目标。")
                match = node, role
    except InputError:
        if name or not rows:
            raise
        rows.append("…仅显示部分控件")
    if name and not match:
        raise InputError("未找到可用控件，未操作。请检查名称或改用视觉定位。")
    return match if name else "\n".join(rows) or "未发现具名控件，请改用视觉定位。"


def identity(target, node, role, query, pattern):
    rid = node.GetRuntimeId()
    rect = node.BoundingRectangle
    if (not rid or node.IsPassword or not node.IsEnabled or node.IsOffscreen
            or rect.right <= rect.left or rect.bottom <= rect.top
            or normalized(node.Name) != normalized(parse(query)[1])):
        raise InputError(CHANGED)
    # The current edit value never leaves this process. Changes invalidate consent.
    state = pattern.Value if role == "Edit" else (
        pattern.ToggleState if role == "CheckBox" else pattern.IsSelected if role in SELECT else None)
    data = [target, rid, role, node.Name, query, state, rect.left, rect.top, rect.right, rect.bottom]
    return hashlib.sha256(json.dumps(data).encode()).hexdigest()


def perform(target, node, role, pattern, value):
    if role == "Edit":
        action = lambda: pattern.SetValue(value, waitTime=0)
        verify = lambda: pattern.Value == value
        result = "已核对输入框内容"
    elif role in SELECT:
        action = lambda: pattern.Select(waitTime=0)
        verify = lambda: pattern.IsSelected
        result = "已核对选中状态"
    elif role == "CheckBox":
        before = pattern.ToggleState
        action = lambda: pattern.Toggle(waitTime=0)
        verify = lambda: pattern.ToggleState != before
        result = "已核对复选框状态变化"
    else:
        action = lambda: pattern.Invoke(waitTime=0)
        verify = lambda: foreground_target(browser_only=False) != target or not node.IsEnabled or node.IsOffscreen
        result = "已调用控件，检测到界面变化，请核对任务结果"
    if foreground_target(browser_only=False) != target:
        raise InputError(CHANGED)
    try:
        if action() is not False:
            for _ in range(10):
                if verify():
                    return result
                time.sleep(.08)
    except Exception:
        # The provider can disconnect after accepting Invoke. Never issue a second click.
        pass
    raise InputError(UNKNOWN)


def controls(query):
    verb, name, value = parse(query)
    target = foreground_target(browser_only=False)
    if not target:
        raise InputError("没有可用前台窗口。")
    import uiautomation as auto
    root = auto.ControlFromHandle(target[0])
    if not root or root.ProcessId != target[1]:
        raise InputError(CHANGED)
    found = scan(root, name)
    if foreground_target(browser_only=False) != target:
        raise InputError(CHANGED)
    if verb == "查看":
        return found
    node, role = found
    if (verb == "填写") != (role == "Edit"):
        raise InputError("填写仅适用于可编辑文本框，点击仅适用于可操作控件。")
    kind = ("Value" if role == "Edit" else "Toggle" if role == "CheckBox"
            else "SelectionItem" if role in SELECT else "Invoke")
    pattern = node.GetPattern(getattr(auto.PatternId, kind + "Pattern"))
    if not pattern or (role == "Edit" and pattern.IsReadOnly):
        raise InputError("控件不支持此操作，未执行。")
    token = identity(target, node, role, query, pattern)
    approved = os.environ.get("MINISKYDIVE_UIA_TARGET")
    if not approved:
        return {"target": token, "window": target[3][:120], "role": role}
    if token != approved:
        raise InputError(CHANGED)
    return perform(target, node, role, pattern, value)
