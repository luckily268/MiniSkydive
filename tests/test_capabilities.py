"""Offline end-to-end MCP checks with synthetic data only."""
import asyncio
import json
from io import BytesIO
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from PIL import Image

from skydive_agent import windows_skills as skills
from skydive_agent.agent.planner import Plan
from skydive_agent.agent.tasks import TaskShelf
from skydive_agent.desktop_skills import InputError, workbook_check
from skydive_agent.desktop_skills.browser_view import visible_controls


def control(role, name="", children=(), private=False, hidden=False):
    return NS(ControlTypeName=role+"Control", Name=name, IsPassword=private, IsOffscreen=hidden,
              GetChildren=lambda:children, BoundingRectangle=NS(left=-500, top=30, right=-320, bottom=90))


def test_visible_only_no_secrets():
    doc = control("Document", children=[
        control("Edit", "secret", [control("Text", "nested secret")]),
        control("Text", "hidden", hidden=True), control("Button", "secret", private=True),
        control("Hyperlink","笔记本电脑"), control("Text","价格 4899")])
    root = control("Window", children=[control("Text","other tab"), doc])
    rows = visible_controls(root, "")
    assert len(rows) == 2 and "-500" in rows[0] and "价格" in rows[1]
    assert visible_controls(root, "电脑") == rows[:1]


def workbook(broken=False, third_column="推荐理由"):
    xl = pytest.importorskip("openpyxl")
    from openpyxl.drawing.image import Image as Drawing
    book = xl.Workbook()
    sheet = book.active
    sheet.append(["型号","价格",third_column,"截图"])
    for i in range(5):
        sheet.append([f"电脑{i}", 5100 if broken and i == 0 else 4800+i, "轻便", None])
        if broken and i == 3:
            continue
        image = BytesIO()
        Image.new("RGB", (64,40), (10 if broken else 20*i, 80, 90)).save(image,"PNG")
        sheet.add_image(Drawing(image), f"D{i+2}")
    data = BytesIO()
    book.save(data)
    return data.getvalue()


def test_no_implicit_recommendation_column():
    report = workbook_check.audit(workbook(third_column="备注"), 5, 5000, True)
    assert report["通过"] and not report["理由完整"]
    checks = {"目录.xlsx|5|5000|配图": report}
    goal = "生成Excel，五条记录，单价不超过5000，配图"
    assert not workbook_check.verify(workbook_check.requirements(goal), checks, [])
    assert "理由" in workbook_check.verify(workbook_check.requirements(goal + "，包含理由"), checks, [])


def test_bad_sheet():
    report = workbook_check.audit(workbook(True), 5, 5000, True)
    errors = "".join(report["问题"])
    assert not report["通过"]
    assert all(s in errors for s in ("第2行价格","第5行缺少","图片重复"))


@pytest.mark.parametrize("bad",["../file.xlsx","C:\\test.xlsx","a.xlsx:secret.xlsx","NUL.xlsx","f.csv"])
def test_file_boundary(bad):
    with pytest.raises(InputError):
        workbook_check.locate(bad)


def test_mcp_and_checkpoint(tmp_path, monkeypatch):
    import sys
    if sys.platform != "win32":
        pytest.skip("Windows MCP process")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    path = skills.home()/"workbooks"/"synthetic.xlsx"
    path.parent.mkdir(parents=True)
    path.write_bytes(workbook(True))
    item = next(s for s in skills.discover()[0] if s.manifest.id=="workbook_check")
    skills.toggle(item)
    item, query = skills.match("/checkxlsx synthetic.xlsx|5|5000|配图")
    assert skills.capability(item) == "verify"
    assert skills.capability(NS(folder=tmp_path/"workbook_check", manifest=item.manifest))=="act"
    with pytest.raises(skills.SkillError, match="授权"):
        asyncio.run(skills.run_skill((item,query), None))
    def run():
        return asyncio.run(skills.run_skill((item,query),None,confirmed=True))[0]
    plan = Plan("生成电脑.xlsx")
    plan.bind_verifier(skills.verification_skill(skills.discover()[0]))
    assert plan.verifier is workbook_check
    plan.record_check(query,run())
    assert plan.failed_check()
    plan.results = [{"result":str(i)} for i in range(12)]
    shelf = TaskShelf(tmp_path/"tasks.db")
    try:
        shelf.make(plan.goal, "deep")
        shelf.snapshot(plan,None)
        shelf.finish(False,"test")
        back = Plan(plan.goal)
        back.restore(shelf.available()[0])
        back.bind_verifier(skills.verification_skill(skills.discover()[0]))
        assert back.failed_check()==plan.failed_check()
        assert len(back.results)==6
        path.write_bytes(workbook())
        back.record_check(query,run())
        assert not back.failed_check() and back.checks[query]["配图行"]==5
        back.supplement("预算改为 4900")
        assert back.failed_check()
        back.record_check(query.replace("5000", "4900"), json.dumps(workbook_check.audit(path.read_bytes(), 5, 4900, True)))
        assert not back.failed_check()
    finally:
        shelf.close()


def test_visible_work_limits_tools_to_reviewed_readers(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    for item in skills.discover()[0]:
        if item.manifest.id in {"browser_view","workbook_check","clipboard"}:
            skills.toggle(item)
    llm = NS(reflect_low_thinking=AsyncMock(return_value=NS(content='{"steps":["核对"],"completed":0}')))
    runtime = NS(llm=llm, _emit=AsyncMock())
    asyncio.run(Plan("每一步都要展示").advance(runtime))
    data = llm.reflect_low_thinking.await_args.args[0][-1]["content"]
    catalog = json.loads(data.split("\nMCP: ")[-1])
    assert {t["role"] for t in catalog} == {"observe","verify"}


def test_failed_check_blocks_model_success(tmp_path):
    from skydive_agent.actions.executor import DryRunExecutor
    from skydive_agent.audio.asr import MockASR
    from skydive_agent.config import AppConfig, VADConfig
    from skydive_agent.llm.client import LLMCallResult
    from skydive_agent.agent.runtime import SkyDiveRuntime

    class Model:
        last_usage = {}
        last_ttft_ms = 0

        async def stream_fast_action(self, messages):
            yield 'done "all good"\n'

        async def reflect_low_thinking(self, messages):
            return LLMCallResult('{"task_completed":true,"should_continue":false,"next_action_plan":""}')

        async def aclose(self):
            pass

    async def run():
        cfg = AppConfig(vad=VADConfig(backend="energy"))
        cfg.context.runs_dir = str(tmp_path)
        cfg.agent.auto_capture_screen = False
        cfg.agent.dry_run = True
        cfg.agent.device_target = "windows"
        runtime = SkyDiveRuntime(cfg, llm=Model(), asr=MockASR(), executor=DryRunExecutor())
        plan = runtime.plan = Plan("交付表格")
        plan.advance = AsyncMock()
        plan.record_check("电脑.xlsx|5", '{"通过":false,"问题":["只有四行"]}')
        try:
            result = await runtime.submit_text(plan.goal)
            assert result["status"] == "paused"
            assert "只有四行" in result["last_reflection"]["next_action_plan"]
        finally:
            await runtime.aclose()
    asyncio.run(run())
