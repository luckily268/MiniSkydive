"""Read only the requested named control in the active Windows application."""
import time

from . import InputError
from ..actions.tab_target import foreground_target

ROLES = {"Button", "CheckBox", "ComboBox", "Hyperlink", "ListItem", "MenuItem",
         "RadioButton", "SplitButton", "TabItem", "TreeItem", "Edit"}
CHANGED = "窗口或控件已变化，请重新标注。"
LIMIT = "控件树过大或响应超时，请用「标注区域 手选」。"


def normalized(name):
    return " ".join(name.casefold().split())


def bounds(node, width, height):
    rect = node.BoundingRectangle
    left, top = max(0, rect.left), max(0, rect.top)
    right, bottom = min(width, rect.right), min(height, rect.bottom)
    if right > left and bottom > top:
        return [left/width, top/height, right/width, bottom/height]


def visible_controls(root):
    deadline = time.monotonic() + 2
    stack = [(root, 0)]
    seen = 0
    while stack:
        node, depth = stack.pop()
        seen += 1
        if seen > 1000 or depth > 32 or time.monotonic() > deadline:
            raise InputError(LIMIT)
        if node.IsPassword:
            continue
        role = node.ControlTypeName.removesuffix("Control")
        if role in ROLES and not node.IsOffscreen and node.IsEnabled:
            yield node, role
        if role != "Edit":
            children = node.GetChildren()
            if len(children) + seen + len(stack) > 1000:
                raise InputError(LIMIT)
            stack.extend((child, depth + 1) for child in reversed(children))


def locate(root, name, width, height):
    needle = normalized(name)
    match = None
    for node, _ in visible_controls(root):
        if normalized(node.Name) == needle:
            box = bounds(node, width, height)
            if box:
                if match:
                    raise InputError("有多个同名控件，请用「标注区域 手选」指定目标。")
                match = node, box
    if not match:
        raise InputError("未找到可见控件，请核对名称或改用「框选文字」。")
    node, box = match
    if (node.IsPassword or node.IsOffscreen or not node.IsEnabled or normalized(node.Name) != needle
            or bounds(node, width, height) != box):
        raise InputError(CHANGED)
    return box


def annotate_control(query):
    name, _, label = query.partition("|")
    name = name.strip()
    if not name or len(name) > 160:
        raise InputError("请指定控件名称，例如「标注区域 控件 保存」。")
    from ..actions.windows_executor import get_windows_primary_bounds
    _, _, width, height = get_windows_primary_bounds()
    import uiautomation as auto

    target = foreground_target(browser_only=False)
    if not target:
        raise InputError("请将目标窗口切到前台。")
    root = auto.ControlFromHandle(target[0])
    if not root or root.ProcessId != target[1]:
        raise InputError(CHANGED)
    box = locate(root, name, width, height)
    if foreground_target(browser_only=False) != target:
        raise InputError(CHANGED)
    return {"regions": [{"box": box, "text": label.strip() or name}]}
