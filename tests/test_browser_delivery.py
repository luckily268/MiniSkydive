"""Opt-in integration test with real Chrome and synthetic, loopback-only pages."""
import asyncio
from contextlib import AsyncExitStack
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from threading import Thread

import pytest

from skydive_agent.agent.browser import Browser
from skydive_agent.windows_skills import SkillError
from skydive_agent.agent.planner import Plan
from skydive_agent.desktop_skills import workbook_check
from skydive_agent.agent.tasks import TaskShelf, review
from skydive_agent import windows_skills as skills


def verified_plan(goal):
    plan = Plan(goal)
    plan.bind_verifier(workbook_check)
    return plan


def test_no_implicit_task_policy():
    plan = Plan("生成带截图的 Excel，预算 800 元")
    plan.bind_verifier(skills.verification_skill([]))
    assert not plan.criteria and not plan.failed_check()
    assert not verified_plan("打开网页看价格").criteria


@pytest.mark.parametrize("phrase, expected", [
    ("预算 5,000 元", "5000"), ("5,000元以内", "5000"),
    ("预算：￥4,999.99", "4999.99"), ("预算 5,00元以内", ""),
])
def test_budget_formats(phrase, expected):
    assert verified_plan(f"生成 Excel，{phrase}").criteria["budget"] == expected


def test_latest_picture_instruction_wins():
    plan = verified_plan("汇总五款电脑到Excel，预算5000元，附截图")
    plan.supplement("不需要截图，预算改为 4,900 元")
    assert not plan.criteria["pictures"] and plan.criteria["budget"] == "4900"
    plan.supplement("还是要截图")
    assert plan.criteria["pictures"] and plan.criteria["budget"] == "4900"


def test_replay_and_changed_requirements(tmp_path):
    plan = verified_plan("汇总五款5000元以内的电脑到Excel，含理由和截图")
    assert "缺少" in plan.failed_check()
    report = json.dumps({"通过": True, "理由完整": True, "数据行": 5, "配图行": 5})
    plan.record_check("电脑.xlsx|4|6000", report)
    assert plan.failed_check()
    plan.record_check("电脑.xlsx|5|5000|配图", report)
    assert not plan.failed_check()
    desktop = verified_plan("帮我去网上搜索五款5000元以内的适合大学生的电脑，汇总到桌面的excel表格，并填入价格、理由、以及对应界面截图")
    desktop.record_check("电脑.xlsx|5|5000|配图", report)
    assert "桌面" in desktop.failed_check()
    plan.supplement("预算改为 4900")
    assert plan.failed_check()
    plan.record_check("电脑.xlsx|5|4900|配图", report)
    assert not plan.failed_check()
    shelf = TaskShelf(tmp_path / "tasks.db")
    try:
        shelf.make(plan.goal, "deep")
        shelf.after("保存 · click 成功")
        plan.evidence.append({"source": "https://example.org", "url_digest": "1"*64,
                              "file": "sample.png", "sha256": "2"*64})
        shelf.snapshot(plan, None)
        shelf.finish(False, "暂停")
        job = shelf.available()[0]
        assert review(job) == ["保存 · click 成功", "逐行图片证据不完整"]
        restored = verified_plan(plan.goal)
        restored.restore(job)
        assert restored.evidence == plan.evidence
        assert restored.failed_check() and restored.criteria["budget"] == "4900"
    finally:
        shelf.close()


@pytest.mark.parametrize("tool,approve", [("playwright", True), ("playwright", False), ("browser_view", True)])
def test_planner_boundary(tmp_path, monkeypatch, tool, approve):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    item = next(s for s in skills.discover()[0] if s.manifest.id == tool)
    skills.toggle(item)
    plan = Plan("使用技能查看页面")
    plan.confirm = AsyncMock(return_value=approve)
    frame = object()
    browser = SimpleNamespace(revision="", run=AsyncMock(return_value="成功"))
    replies = [SimpleNamespace(content=json.dumps(dict(steps=["查看"], completed=0, tool=n, query="快照")))
               for n in (1, 0)]
    runtime = SimpleNamespace(_resume_event=asyncio.Event(), _emit=AsyncMock(), _task_browser=browser,
        _latest_frame=object(), memory=SimpleNamespace(_format_message=Mock(return_value={})),
        llm=SimpleNamespace(reflect_low_thinking=AsyncMock(side_effect=replies)),
        _capture_post_action_frame=AsyncMock(return_value=(frame, True)))
    runtime._resume_event.set()
    monkeypatch.setattr(skills, "run_skill", AsyncMock(return_value=("无可见控件", [])))
    asyncio.run(plan.advance(runtime))
    plan.confirm.assert_awaited_once()
    assert browser.run.await_count == int(tool == "playwright" and approve)
    assert plan.denied == (not approve)
    if tool == "browser_view":
        assert runtime.memory._format_message.call_args.args[-1] is frame


@pytest.mark.skipif(os.getenv("MINISKYDIVE_BROWSER_TEST") != "1", reason="requires headed Chrome and official MCP")
def test_local_delivery(tmp_path):
    from openpyxl import Workbook
    from openpyxl.drawing.image import Image
    from skydive_agent.desktop_skills.workbook_check import audit
    from skydive_agent.desktop_skills.workbook_check import requirements, verify

    site = tmp_path / "site"
    site.mkdir()
    for i in range(6):
        (site / f"{i}.html").write_text(f'<h1>Model {i} &yen;{4000+i}</h1><a href="{i+1}.html">Next</a>')
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(site)))
    Thread(target=server.serve_forever, daemon=True).start()
    evidence = []
    async def collect():
        async with AsyncExitStack() as stack:
            browser = Browser(stack, tmp_path / "shots")
            view = await browser.run(f"打开 http://127.0.0.1:{server.server_port}/0.html", evidence)
            for i in range(1, 6):
                ref = next(line.split()[0] for line in view.splitlines() if 'link "Next"' in line)
                view = await browser.run("点击 " + ref, evidence)
                assert f"Model {i} " in view, view
                with pytest.raises(SkillError):
                    await browser.run("点击 " + ref, evidence)
                await browser.run("截图", evidence, workbook_check.observe)
                assert evidence[-1]["source"].endswith(f"/{i}.html")
                view = await browser.run("快照", evidence)
    try:
        asyncio.run(collect())
    finally:
        server.shutdown()
        server.server_close()
    book = Workbook()
    ws = book.active
    ws.append(["型号", "价格", "理由", "来源", "截图"])
    for i, item in enumerate(evidence, 1):
        ws.append([f"Model {i}", 4000+i, "test", item["source"]])
        ws.add_image(Image(tmp_path / "shots" / item["file"]), f"E{i+1}")
    file = tmp_path / "demo.xlsx"
    book.save(file)
    criteria = requirements("汇总五款5000元以内的电脑到Excel，含理由和对应截图")
    def check():
        return verify(criteria, {"demo.xlsx|5|5000|配图": audit(file.read_bytes(),5,5000,True)}, evidence)
    assert not check()
    first, second = ws._images[:2]
    first.anchor, second.anchor = second.anchor, first.anchor
    book.save(file)
    assert "不匹配" in check()
    first.anchor, second.anchor = second.anchor, first.anchor
    ws["B2"] = 3999
    book.save(file)
    assert "报价" in check()
    ws["B2"] = 4001
    ws["D2"].value, ws["D3"].value = ws["D3"].value, ws["D2"].value
    book.save(file)
    assert "不匹配" in check()
    ws["B2"] = 5001
    book.save(file)
    assert "重新核验" in check()
