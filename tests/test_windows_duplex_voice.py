"""Duplex voice regression tests; no real microphone, LLM or GUI actions."""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from skydive_agent.actions.executor import DryRunExecutor
from skydive_agent.actions.local_windows import match_windows_command
from skydive_agent.actions.voice_interaction import preparation_commands, voice_control
from skydive_agent.agent.runtime import SkyDiveRuntime
from skydive_agent.api.skydive_session import SkydiveAppSession
from skydive_agent.audio.asr import MockASR
from skydive_agent.config import AppConfig, VADConfig


def make_runtime(tmp_path, executor):
    cfg = AppConfig(vad=VADConfig(backend="energy"))
    cfg.agent.device_target = "windows"
    cfg.context.runs_dir = str(tmp_path)
    cfg.context.persistent_desktop_memory = False
    return SkyDiveRuntime(cfg, executor=executor, asr=MockASR("打开记事本"), llm=object())


def test_pet_pause_is_bound_to_active_task_and_respects_speech(tmp_path):
    async def run():
        base = make_runtime(tmp_path, DryRunExecutor())
        session = SkydiveAppSession(AsyncMock(), base)
        session._skills_allowed = lambda: True
        session._active_task_id = "new"
        rt = session.runtime
        async def pause(task, value):
            await session.handle_json(json.dumps({"type":"task.pause","data":{"task_id":task,"paused":value}}))
        await pause("old", True)
        assert rt._resume_event.is_set()
        await pause("new", True)
        assert rt._voice_paused and not rt._resume_event.is_set()
        session._asr_in_flight = 1
        await pause("new", False)
        assert not rt._resume_event.is_set()
        session._asr_in_flight = 0
        await pause("new", False)
        assert rt._resume_event.is_set()
        await rt.aclose()
        await base.aclose()
    asyncio.run(run())


def test_preparation_is_allowlisted_and_can_parse_multiple_clauses():
    assert [c.raw for c in preparation_commands("打开浏览器，然后打开计算器，再帮我查")] == [
        'open_app "Microsoft Edge"', 'open_app "Calculator"'
    ]
    for text in ("打开", "删除文件", "调高音量", "打开记事本，不对", "不要打开记事本", "打开 https://example.com"):
        assert not preparation_commands(text)
    assert voice_control("暂停一下") == "pause"
    assert voice_control("暂停") == "pause"
    assert voice_control("嗯，继续") == "resume"
    assert voice_control("不要停止播放") is None
    assert not preparation_commands("在记事本里输入，打开计算器")
    assert len(preparation_commands("打开浏览器，然后搜索资料，打开计算器")) == 1


def test_preparation_executes_before_final_and_deduplicates(tmp_path):
    async def run():
        executor = DryRunExecutor()
        rt = make_runtime(tmp_path, executor)
        cmd = match_windows_command("打开记事本")
        assert await rt.prepare_voice_command(cmd)
        assert await rt.prepare_voice_command(cmd)
        assert len(executor.executed) == 1
        assert (await rt.submit_text("打开记事本", source="voice"))["status"] == "completed"
        assert len(executor.executed) == 1
        rt.begin_voice_utterance()
        assert await rt.prepare_voice_command(cmd)
        assert len(executor.executed) == 2
        await rt.aclose()
    asyncio.run(run())


def test_session_early_action_and_final_asr(tmp_path):
    async def run():
        base = make_runtime(tmp_path, DryRunExecutor())
        session = SkydiveAppSession(AsyncMock(), base)
        rt = session.runtime
        fake = DryRunExecutor()
        session._wire_executor._local_executor = Mock(return_value=fake)
        await session.handle_json('{"type":"session.create","data":{"mode":"drive","drive_consent":true}}')
        rt.vad = SimpleNamespace(in_speech=True)
        session._spawn_partial_asr_job(b"\x00\x00", session._utterance_gen)
        await session._partial_asr_task
        assert [c.raw for c in fake.executed] == ['open_app "Notepad"']
        rt.vad.in_speech = False
        session._spawn_asr_job(b"\x00\x00")
        await asyncio.gather(*session._asr_tasks)
        await rt._active_task
        assert len(fake.executed) == 1
        await rt.aclose()
        await base.aclose()
    asyncio.run(run())


def test_active_task_revisions_preserve_history_and_cancel_old_work(tmp_path):
    async def run():
        rt = make_runtime(tmp_path, DryRunExecutor())
        goals = []
        cancelled = []
        async def plan(goal, *, source):
            goals.append((goal, source))
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.append(goal)
                raise
        rt._run_goal = plan
        await rt.submit_text("打开浏览器搜索vLLM", source="voice", wait=False)
        await asyncio.sleep(0)
        rt.set_soft_pause(True)
        assert await rt.revise_voice_task("顺便打开README")
        await asyncio.sleep(0)
        assert cancelled == ["打开浏览器搜索vLLM"]
        assert "打开浏览器搜索vLLM" in goals[1][0]
        assert "顺便打开README" in goals[1][0]
        assert goals[1][1] == "voice_revision"
        assert rt._resume_event.is_set()
        assert await rt.revise_voice_task("不对，改为搜索SGLang")
        await asyncio.sleep(0)
        assert "不对，改为搜索SGLang" in goals[2][0]
        assert len(cancelled) == 2
        await rt.aclose()
    asyncio.run(run())


def test_pause_resume_cancel_does_not_submit_fake_tasks(tmp_path):
    async def run():
        base = make_runtime(tmp_path, DryRunExecutor())
        session = SkydiveAppSession(AsyncMock(), base)
        rt = session.runtime
        session._start_task = AsyncMock()
        await session._route_final_voice("暂停")
        assert rt._voice_paused and not rt._resume_event.is_set()
        rt.set_soft_pause(False)
        assert not rt._resume_event.is_set()
        await session._route_final_voice("继续")
        assert not rt._voice_paused and rt._resume_event.is_set()
        await session._route_final_voice("取消任务")
        assert rt.is_idle
        session._start_task.assert_not_called()
        await rt.aclose()
        await base.aclose()
    asyncio.run(run())


def test_session_revision_keeps_task_identity(tmp_path):
    async def run():
        base = make_runtime(tmp_path, DryRunExecutor())
        session = SkydiveAppSession(AsyncMock(), base)
        rt = session.runtime
        goals = []
        async def plan(goal, *, source):
            goals.append(goal)
            await asyncio.Event().wait()
        rt._run_goal = plan
        await session._start_task("搜索 vLLM GitHub 仓库", source="voice")
        await asyncio.sleep(0)
        original_id = session._active_task_id
        assert original_id
        session.emit = AsyncMock(wraps=session.emit)
        await session._route_final_voice("顺便打开 README")
        session.emit.assert_any_await("task.voice_update", task_id=original_id, text="顺便打开 README")
        await asyncio.sleep(0)
        assert session._active_task_id == original_id
        assert session._tasks[original_id]["state"] == "active"
        assert "顺便打开 README" in goals[-1]
        await session._route_final_voice("不对，换成 SGLang")
        await asyncio.sleep(0)
        assert session._active_task_id == original_id
        assert "不对，换成 SGLang" in goals[-1]
        await session._route_final_voice("取消任务")
        assert session._active_task_id is None
        await rt.aclose()
        await base.aclose()
    asyncio.run(run())
