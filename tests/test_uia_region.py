import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest

from skydive_agent import windows_skills as skills
from skydive_agent.actions import tab_target, windows_executor
from skydive_agent.desktop_skills import InputError, uia_region as uia


def control(*children, name="Save", role="Button", **kw):
    props = dict(IsOffscreen=False, IsEnabled=True, IsPassword=False, Name=name,
                 BoundingRectangle=NS(left=-5, top=20, right=60, bottom=40),
                 ControlTypeName=role+"Control", GetChildren=lambda: children)
    return NS(**{**props, **kw})


def test_only_matching_visible_control():
    private = control(IsPassword=True, GetChildren=Mock(side_effect=AssertionError))
    root = control(private, control(IsOffscreen=True), control(IsEnabled=False),
                   control(name="Save As"), control(), role="Window")
    assert uia.locate(root, " SAVE ", 200, 100) == [0, .2, .3, .4]
    with pytest.raises(InputError, match="多个"):
        uia.locate(control(control(), control(), role="Pane"), "save", 200, 100)
    with pytest.raises(InputError, match="未找到"):
        uia.locate(private, "save", 200, 100)


def test_stale_and_oversized_trees():
    node = control()
    def move():
        node.BoundingRectangle.left = 10
        return []
    node.GetChildren = move
    with pytest.raises(InputError, match="变化"):
        uia.locate(node, "Save", 200, 100)
    with pytest.raises(InputError, match="过大"):
        uia.locate(control(*([control()]*1000)), "Save", 200, 100)


def test_skip_only_own_panel():
    assert tab_target.is_companion("liquidpanel.exe", "MiniSkydive Liquid")
    assert not tab_target.is_companion("chrome.exe", "MiniSkydive Liquid")
    assert not tab_target.is_companion("notepad.exe", "MiniSkydive")


def test_control_mcp_requires_approval_but_no_pixels(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(windows_executor, "capture_windows_screen", Mock(side_effect=AssertionError))
    item = next(s for s in skills.discover()[0] if s.manifest.id == "annotate")
    skills.toggle(item)
    match = skills.match("标注区域 控件 保存|确认")
    assert skills.match("标注控件保存|确认")[1] == match[1]
    assert skills.match("标注控件：保存。")[1] == "控件 保存"
    assert "请指定" in skills.match("标注控件")
    rpc = AsyncMock(return_value={"structuredContent":{"regions":[{"box":[0,0,.1,.1],"text":"确认"}]}})
    monkeypatch.setattr(skills,"_exchange",rpc)
    assert asyncio.run(skills.run_skill(match,None))[0] == "确认"
    assert rpc.await_args.args[1] == {"query":"控件 保存|确认","jpeg":""}
    skills.toggle(match[0])
    with pytest.raises(skills.SkillError):
        asyncio.run(skills.run_skill(match,None))
    assert rpc.await_count == 1
