import asyncio
from unittest.mock import AsyncMock, Mock

import pytest
from PIL import Image

from skydive_agent.actions.local_windows import match_windows_command
from skydive_agent.actions.parser import parse_action_line
from skydive_agent.agent.planner import desktop_guidance, visible_steps
from skydive_agent.agent.runtime import SkyDiveRuntime
from skydive_agent.attachments import document, messages
from windows.companion import Conversation
from windows.liquid_panel import transcript


def test_voice_revision_in_history():
    chat = Conversation()
    chat.begin("帮我搜索电脑", "a")
    more = "五千元以内，逐个截图并插入 Excel。" * 15
    chat.receive("task.voice_update", dict(task_id="b", text="另一项任务"))
    chat.receive("task.voice_update", dict(task_id="a", text=more))
    assert transcript(chat.turns)[0]["prompt"] == "帮我搜索电脑\n" + more


def test_screenshot_shortcut_only_for_simple_requests():
    assert match_windows_command("帮我截图").args["keys"] == ["win", "shift", "s"]
    assert match_windows_command("不要截图") is None
    assert match_windows_command("帮我截图然后保存到桌面") is None


def test_visible_research():
    goal = "网上搜索五款5000元以内的大学生电脑，汇总到桌面的excel表格，填入价格、理由、对应界面截图，每一步点击/滑动/操作都要在电脑上展示出来"
    assert visible_steps(goal)
    hints = desktop_guidance(goal)
    for word in ["Edge", "整页", "前台"]:
        assert word in hints
    assert not desktop_guidance("生成一个 Excel 工作簿")
    assert not desktop_guidance("打开记事本")


def test_rect_as_closed_overlay():
    cmd = parse_action_line("rect 10 20 360 60 color=sky width=4")
    assert cmd.verb == "pen"
    assert cmd.args["points"] == [[10,20],[360,20],[360,60],[10,60],[10,20]]
    assert parse_action_line("rect 2 5 2 8") is None


def test_text_and_image(tmp_path):
    path = tmp_path / "a.txt"
    path.write_text("中文文本", encoding="utf8")
    image = tmp_path / "a.png"
    Image.new("RGB", (150, 80), "blue").save(image)
    parts = messages("分析", [document(path), document(image)])[1]["content"]
    assert parts[-1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert "中文文本" in str(parts)
    assert str(tmp_path) not in str(parts)
    with pytest.raises(ValueError):
        messages("分析", [{"name":"x", "jpeg":"https://example.org/a.jpg"}])
    with pytest.raises(ValueError):
        messages("分析", [{"name":"x", "text":"a"*40001}])


def test_office_files(tmp_path):
    docx = pytest.importorskip("docx")
    xl = pytest.importorskip("openpyxl")
    doc = docx.Document()
    doc.add_paragraph("产品规格")
    doc.add_table(rows=1, cols=1).cell(0,0).text = "轻薄本"
    doc.save(tmp_path / "a.docx")
    book = xl.Workbook()
    book.active.append(["价格", 4899])
    book.save(tmp_path / "b.xlsx")
    content = messages("核对", [document(tmp_path / f) for f in ("a.docx","b.xlsx")])[1]["content"]
    assert "产品规格" in content and "轻薄本" in content and "价格\t4899" in content


def test_pdf(tmp_path):
    pdf = pytest.importorskip("pypdf")
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    writer = pdf.PdfWriter()
    page = writer.add_blank_page(width=144, height=144)
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 10 Tf 10 10 Td (Price 4899) Tj ET")
    font = DictionaryObject({NameObject("/Type"):NameObject("/Font"),
        NameObject("/Subtype"):NameObject("/Type1"), NameObject("/BaseFont"):NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
    page[NameObject("/Contents")] = stream
    writer.write(tmp_path / "a.pdf")
    assert "Price 4899" in document(tmp_path / "a.pdf")["text"]


def test_answer_never_executes_commands():
    async def stream(data):
        yield "click 100 100"
    rt = Mock()
    rt._emit = AsyncMock()
    rt.llm.stream_fast_action = stream
    result = asyncio.run(SkyDiveRuntime._analyze_files(rt, "分析", []))
    assert result["status"] == "completed"
    rt.executor.execute.assert_not_called()
    rt._emit.assert_any_await("skill.result", text="click 100 100", notes=[])


def test_step_visibility(tmp_path):
    from skydive_agent.actions.executor import DryRunExecutor
    from skydive_agent.audio.asr import MockASR
    from skydive_agent.config import AppConfig, VADConfig
    from skydive_agent.llm.client import LLMCallResult

    class Model:
        last_usage = {}
        last_ttft_ms = 0
        calls = 0

        async def stream_fast_action(self, data):
            self.calls += 1
            if self.calls == 1:
                yield 'click 10 20\nclick 90 90\ndone "ok"\n'
            else:
                yield 'done "ok"\n'

        async def reflect_low_thinking(self, messages):
            return LLMCallResult('{"task_completed":true,"should_continue":false,"next_action_plan":""}')

        async def aclose(self):
            pass

    async def run():
        cfg = AppConfig(vad=VADConfig(backend="energy"))
        cfg.context.runs_dir = str(tmp_path)
        cfg.agent.device_target = "windows"
        cfg.agent.auto_capture_screen = False
        cfg.agent.dry_run = True
        executor = DryRunExecutor()
        executor.execute = AsyncMock(wraps=executor.execute)
        rt = SkyDiveRuntime(cfg, llm=Model(), asr=MockASR(), executor=executor)
        try:
            await asyncio.wait_for(rt.submit_text("每一步点击都要展示出来", wait=True), 10)
            assert [c.args[0].raw for c in executor.execute.await_args_list
                    if c.args[0].verb == "click"] == ["click 10 20"]
        finally:
            await rt.aclose()
    asyncio.run(run())


def test_attachment_session(tmp_path):
    from skydive_agent.actions.executor import DryRunExecutor
    from skydive_agent.audio.asr import MockASR
    from skydive_agent.config import AppConfig, VADConfig
    from skydive_agent.api.skydive_session import SkydiveAppSession
    import json
    async def run():
        cfg = AppConfig(vad=VADConfig(backend="energy"))
        cfg.context.runs_dir = str(tmp_path)
        cfg.agent.device_target = "windows"
        cfg.agent.dry_run = True
        from types import SimpleNamespace
        base = SkyDiveRuntime(cfg, llm=SimpleNamespace(aclose=AsyncMock()), asr=MockASR(), executor=DryRunExecutor())
        ws = AsyncMock()
        session = SkydiveAppSession(ws, base)
        async def stream(data):
            assert "4899" in data[-1]["content"]
            yield "低于预算"
        session.runtime.llm.stream_fast_action = stream
        try:
            await session.handle_json(json.dumps({"type":"input.attachments",
                "data":{"text":"价格如何","files":[{"name":"test.txt","text":"4899"}]}}))
            await session.runtime._active_task
            events = [json.loads(c.args[0]) for c in ws.send_text.await_args_list]
            assert any(e["type"]=="say" and e["data"]["text"]=="低于预算" for e in events)
            assert any(e["type"]=="task.outcome" and e["data"]["outcome"]=="completed" for e in events)
        finally:
            await session.runtime.aclose()
            await base.aclose()
    asyncio.run(run())
