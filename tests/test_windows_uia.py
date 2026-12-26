import asyncio
import json
import subprocess
import sys
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest

from skydive_agent import windows_skills as skills
from skydive_agent.agent.planner import Plan
from skydive_agent.desktop_skills import InputError, uia


def node(*children, role="Button", name="Save", **kw):
    props = dict(Name=name, IsPassword=False, IsOffscreen=False, IsEnabled=True,
                 ControlTypeName=role+"Control", GetChildren=lambda: children,
                 BoundingRectangle=NS(left=1, top=1, right=50, bottom=30), GetRuntimeId=lambda: [1,2])
    return NS(**{**props, **kw})


def test_scan_and_consent():
    private = node(name="secret", IsPassword=True, GetChildren=Mock(side_effect=AssertionError))
    root = node(private, node(name="hide", IsOffscreen=True), node(), role="Window")
    assert uia.scan(root) == "Button · Save"
    with pytest.raises(InputError, match="多个"):
        uia.scan(node(node()), "Save")
    with pytest.raises(InputError, match="未找到"):
        uia.scan(root, "secret")
    edit = node(role="Edit")
    args = ((1,2), edit, "Edit", "填写 Save|new")
    token = uia.identity(*args, NS(Value="old"))
    assert token != uia.identity(*args, NS(Value="changed"))
    edit.BoundingRectangle.left += 1
    assert token != uia.identity(*args, NS(Value="old"))


def test_no_double_dispatch(monkeypatch):
    monkeypatch.setattr(uia, "foreground_target", lambda **kw: (1,2))
    monkeypatch.setattr(uia.time, "sleep", lambda t: None)
    pattern = Mock()
    with pytest.raises(InputError, match="变化"):
        uia.perform((1,3), node(), "Button", pattern, "")
    pattern.Invoke.assert_not_called()
    with pytest.raises(InputError, match="勿重复"):
        uia.perform((1,2), node(), "Button", pattern, "")
    pattern.Invoke.assert_called_once()
    pattern.IsSelected = True
    assert "选中" in uia.perform((1,2), node(), "TabItem", pattern, "")
    pattern.Select.assert_called_once()


@pytest.fixture
def skill(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    item = next(i for i in skills.discover()[0] if i.manifest.id == "uia")
    skills.toggle(item)
    return skills.match("查看控件")[0]


def test_controls_require_binding(skill):
    assert skills.match("查看控件")[1] == "查看"
    assert skills.match("点击控件保存。")[1] == "点击 保存"
    assert skills.match("填写控件 搜索|天气")[1] == "填写 搜索|天气"
    with pytest.raises(skills.SkillError, match="单独确认"):
        asyncio.run(skills.run_skill((skill, "点击 Save"), None, confirmed=True))


@pytest.mark.parametrize("consent", [True, False])
def test_planner_uses_live_controls(skill, monkeypatch, consent):
    async def run():
        plan = Plan("点击保存按钮")
        plan.confirm = AsyncMock(return_value=consent)
        replies = [NS(content=json.dumps(dict(steps=["检查"], completed=0, tool=i, query="点击 Save")))
                   for i in [1,0]]
        llm = NS(reflect_low_thinking=AsyncMock(side_effect=replies))
        rt = NS(_resume_event=asyncio.Event(), llm=llm, _emit=AsyncMock())
        rt._resume_event.set()
        monkeypatch.setattr(skills, "discover", lambda: ([skill], []))
        probe = AsyncMock(return_value=dict(target="bound", window="Demo", role="Button"))
        monkeypatch.setattr(skills, "probe_control", probe)
        perform = AsyncMock(side_effect=[("Button · Save", []), ("ok", [])])
        monkeypatch.setattr(skills, "run_skill", perform)
        await plan.advance(rt)
        assert "Button · Save" in str(llm.reflect_low_thinking.await_args_list[0])
        assert "Demo" in plan.confirm.await_args.args[1]
        assert plan.denied != consent
        assert perform.await_count == 1 + consent
        if consent:
            assert perform.await_args.kwargs["confirmed"] == skills.ControlApproval("bound")
            assert "Button · Save" not in plan.context()
    asyncio.run(run())


def test_read_failure_hands_off_without_invoking(skill, monkeypatch):
    async def run():
        plan = Plan("点击保存按钮")
        llm = NS(reflect_low_thinking=AsyncMock(return_value=NS(
            content=json.dumps(dict(steps=["识别目标"], completed=0, tool=0)))))
        rt = NS(_resume_event=asyncio.Event(), llm=llm, _emit=AsyncMock())
        rt._resume_event.set()
        monkeypatch.setattr(skills, "discover", lambda: ([skill], []))
        run_skill = AsyncMock(side_effect=TimeoutError)
        monkeypatch.setattr(skills, "run_skill", run_skill)
        await plan.advance(rt)
        assert not plan.denied and "视觉定位" in plan.context()
        run_skill.assert_awaited_once_with((skill, "查看"), llm)
    asyncio.run(run())


@pytest.mark.skipif(sys.platform != "win32", reason="Windows UIA")
def test_native_mcp_roundtrip(monkeypatch, tmp_path):
    # Constrain every provider lookup, including the child processes, to our test window.
    script = """
Add-Type -AssemblyName System.Windows.Forms
$f=New-Object Windows.Forms.Form
$f.Text='MiniSkydive UIA synthetic'
$b=New-Object Windows.Forms.Button
$b.Text='Sample Save'
$b.Width=120
$f.Controls.Add($b)
$e=New-Object Windows.Forms.TextBox
$e.AccessibleName='Test Search'
$e.Top=50
$f.Controls.Add($e)
$c=New-Object Windows.Forms.CheckBox
$c.Text='Local test'
$c.Top=100
$f.Controls.Add($c)
$b.Add_Click({$b.Enabled=$false})
$f.Add_Shown({[Console]::WriteLine($f.Handle.ToInt64()); [Console]::Out.Flush()})
[Windows.Forms.Application]::Run($f)
"""
    proc = subprocess.Popen(["powershell.exe", "-NoProfile", "-Command", script],
                            stdout=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        hwnd = int(proc.stdout.readline())
        source = skills.bundled() / "uia"
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        monkeypatch.setattr(skills, "bundled", lambda: tmp_path)
        folder = tmp_path / "uia"
        folder.mkdir()
        (folder / "skill.json").write_bytes((source / "skill.json").read_bytes())
        (folder / "server.py").write_text(
            "from skydive_agent.desktop_skills import uia\n"
            f"uia.foreground_target = lambda **kw: ({hwnd}, {proc.pid}, 1, 'Test')\n"
            + (source / "server.py").read_text("utf8"), encoding="utf8")
        skills.toggle(skills.discover()[0][0])
        item = skills.match("查看控件")[0]

        async def run():
            listing, _ = await skills.run_skill((item, "查看"), None)
            assert "Sample Save" in listing
            for q, expected in [("填写 Test Search|hello", "输入框"), ("点击 Local test", "复选框"),
                                ("点击 Sample Save", "界面变化")]:
                preview = await skills.probe_control(item, q)
                bound = skills.ControlApproval(preview["target"])
                result, _ = await skills.run_skill((item, q), None, confirmed=bound)
                assert expected in result
                if "Local test" in q:
                    with pytest.raises(skills.SkillError, match="变化"):
                        await skills.run_skill((item, q), None, confirmed=bound)
        asyncio.run(run())
    finally:
        proc.terminate()
        proc.wait(5)
