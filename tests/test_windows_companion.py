"""Exercise the conversation model without Tk, and the real preview on Windows."""

import io
import queue
import sys
import wave

import pytest

from windows.companion import Conversation, FAILURE, Preview, chime_wav, preview_root


def test_panel_save_keeps_blank_secrets_and_updates_runtime(tmp_path, monkeypatch):
    from windows import miniskydive_win as win

    monkeypatch.setattr(win, "_win_settings_path", lambda: tmp_path / "settings.json")
    win._save_win_settings({"token": "existing", "asr_api_key": "existing-audio"})
    client = object.__new__(win.MiniSkydiveWindowsClient)
    client.ui_queue = queue.Queue()
    applied = []

    def apply(payload, device):
        applied.append((payload, device))
        return True, ""

    client._push_settings_to_backend = apply
    client._save_panel_settings(
        {
            "url": "https://example.com/v1",
            "model": "test-model",
            "token": "",
            "asr_api_key": "",
            "asr_mode": "local",
            "virtual_cursor": True,
            "device_target": "windows",
            "completion_sound": False,
            "thinking_mode": "off",
            "capture_max_edge": 1920,
            "capture_jpeg_quality": 85,
        }
    )
    assert client.ui_queue.get(timeout=3) == ("saved", "已保存并应用")
    saved = win._load_saved_win_settings()
    assert saved["token"] == "existing" and saved["asr_api_key"] == "existing-audio"
    assert not saved["completion_sound"]
    data, target = applied[0]
    assert target == "windows" and data["model"] == "test-model"
    assert "token" not in data and "asr_api_key" not in data
    assert data["thinking_mode"] == saved["thinking_mode"] == "off"
    assert data["capture"] == {"max_edge": 1920, "jpeg_quality": 85}
    assert client.max_edge == saved["capture_max_edge"] == 1920
    assert client.jpeg_quality == saved["capture_jpeg_quality"] == 85


def test_typed_request_and_server_echo_make_one_turn():
    tones = []
    chat = Conversation(lambda: tones.append(True))
    chat.begin("整理今天的待办")
    chat.receive("task.updated", {"task_id": "1", "title": "整理今天的待办", "state": "active"})
    chat.receive("action", "type")
    chat.receive("say", "已完成第一项")
    chat.receive("say", "已经整理好了。")
    for _ in range(2):
        chat.receive("task.outcome", {"task_id": "1", "outcome": "completed"})
    assert len(chat.turns) == 1
    assert chat.turns[0].actions == ["输入文字"]
    assert chat.summary()[:2] == ("已完成", "已经整理好了。")
    assert tones == [True]


@pytest.mark.parametrize(("code", "hint"), [("model_auth", "HTTP 401"), ("local", "本地指令")])
def test_panel_keeps_actionable_error_on_task_outcome(code, hint):
    chat = Conversation(lambda: None)
    chat.begin("执行任务", "12")
    chat.receive("error", code)
    chat.receive("task.outcome", {"task_id": "12", "outcome": "error"})
    assert hint in chat.summary()[1]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop companion")
def test_panel_submit_after_disconnect_and_restore_settings(tk_host):
    import tkinter as tk
    from windows.companion import Companion

    root = tk.Toplevel(tk_host)
    sent, settings = [], []
    try:
        def send(text):
            sent.append(text)
            return len(sent) > 1

        updates = []
        muted = []
        view = Companion(root, send=send, stop=lambda: None, close=root.destroy, settings=settings.append,
                         mute=lambda: muted.append(True),
                         check_updates=lambda: updates.append("check"), download_update=updates.append,
                         install_update=updates.append,
                         version="0.3.0")
        view.receive("connected", True)
        view.open_panel()
        view.set_live(False, standby=True)
        assert view.standby and not view.live
        from types import SimpleNamespace
        view.hit(SimpleNamespace(x=view.p(265), y=view.p(27)))()
        assert muted == [True]
        view.set_live(False)
        assert not view.standby
        view.show_updates()
        view.check_updates()
        assert updates == ["check"] and view.page == "通用"
        view.receive("update_result", ("发现新版 v0.4.0", "v0.4.0"))
        assert view.new_version == "v0.4.0" and not view.checking
        update_button = SimpleNamespace(x=view.p(291), y=view.p(244))
        view.hit(update_button)()
        view.start_update()
        assert updates == ["check", "v0.4.0"]
        view.receive("update_progress", "下载中 50%")
        assert view.checking
        view.receive("update_download", ("已校验", ("test.exe", "digest")))
        assert len(updates) == 2
        view.hit(update_button)()
        assert updates[-1] == ("test.exe", "digest")
        view.choose("auto_update_check", "0")
        view.choose("page", "语音与控制")
        assert view.vars["wake_word"].get() == "1" and view.wake_supported()
        view.choose("wake_word", "0")
        view.layout("对话")
        view.receive("config", {"thinking_mode": "on", "capture_max_edge": 1920})
        view.layout("设置")
        assert view.vars["thinking_mode"].get() == "on"
        view.choose("thinking_mode", "off")
        view.save()
        assert settings[0]["thinking_mode"] == "off" and settings[0]["capture_max_edge"] == 1920
        assert not settings[0]["auto_update_check"] and not settings[0]["wake_word"]
        view.receive("saved", "已保存并应用")
        view.layout("对话")
        view.entry.insert("end", "打开记事本")
        view.submit()
        assert not view.chat.active and view.entry.get() == "打开记事本"
        view.receive("connected", True)
        view.submit()
        assert view.entry.get() == "" and len(view.chat.turns) == 1
        view.chat.sound = False
        view.receive("task.updated", {"task_id": "1", "title": sent[-1], "state": "active"})
        view.receive("say", "本地执行 · 记事本")
        view.receive("task.outcome", {"task_id": "1", "outcome": "completed"})
        assert len(view.chat.turns) == 1 and view.chat.summary()[1] == "本地执行 · 记事本"
    finally:
        root.destroy()


def test_voice_events_only_queue_activity_flags():
    from windows.miniskydive_win import MiniSkydiveWindowsClient

    client = object.__new__(MiniSkydiveWindowsClient)
    client.ui_queue = queue.Queue()
    client.panel = object()
    client._voice_event("live.activity", {"who": "user", "active": True})
    for text in ("帮我", "帮我看看"):
        client._voice_event("live.transcript", {"text": text, "final": False})
    client._voice_event("live.activity", {"who": "user", "active": False})
    client._voice_event("live.transcript", {"text": "帮我看看日程", "final": True})
    assert list(client.ui_queue.queue) == [("hearing", flag) for flag in (True, True, True, False, False)]
    client._voice_event("live.transcript", {"text": "", "final": True})
    assert client.ui_queue.queue[-1] == ("error", "audio")


def test_pcm_meter_distinguishes_quiet_and_loud_and_decays():
    from windows.miniskydive_win import _mic_rms
    from windows.voice_wave import Envelope

    meter = Envelope()
    for block in range(20):
        meter.update(_mic_rms(b"\x00\x00" * 960), block * 0.04)
    assert meter.sample(0.5) == 0
    # PCM16 full-scale negative samples must not overflow when squared.
    assert _mic_rms(b"\x00\x80" * 960) == 32768
    meter.update(_mic_rms(b"\x00\x20\x00\xe0" * 480), 1)
    loud = meter.sample(0.5)
    assert 0.6 < loud < 1 and meter.sample(0) == 0
    for block in range(20):
        meter.update(0, 1.1 + block * 0.04)
    assert meter.sample(0.5) < 0.01


@pytest.fixture(scope="module")
def tk_host():
    # One Tcl interpreter per process, independent toplevels per preview.
    import gc

    root = preview_root()
    root.withdraw()
    yield root
    root.destroy()
    gc.collect()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop preview")
def test_voice_setup_in_settings(tk_host, tmp_path):
    import tkinter as tk
    from unittest.mock import Mock
    import numpy as np
    from skydive_agent.audio.voiceprint import Profile
    from windows.companion import Companion

    root = tk.Toplevel(tk_host)
    profile = Profile(tmp_path)
    mute = Mock()
    try:
        view = Companion(root, send=Mock(), stop=Mock(), close=root.destroy,
                         mute=mute, voice_profile=profile)
        view.layout("设置")
        view.choose("page", "语音与控制")
        view.open_voice_setup()
        mute.assert_called_once()
        setup = view.voice_setup
        for i in range(3):
            setup.events.put(("sample", np.ones(512)))
            setup.poll()
            assert profile.path.exists() == (i == 2)
        assert setup.bound
        setup.delete()
        assert profile.path.exists()
        setup.delete()
        assert not profile.path.exists()
        view.layout("对话")
        assert setup.cancel.is_set() and view.voice_setup is None
        view.send.assert_not_called()
    finally:
        root.destroy()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop preview")
def test_skill_page_and_annotation(tk_host, monkeypatch, tmp_path):
    import tkinter as tk
    from windows.companion import Companion
    from windows.miniskydive_win import MiniSkydiveWindowsClient

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = tk.Toplevel(tk_host)
    try:
        view = Companion(root, send=lambda _: True, stop=lambda: None, close=root.destroy)
        view.layout("设置")
        view.choose("page", "技能")
        assert len(view.skills) == 2 and not view.skill_errors
        monkeypatch.setattr("tkinter.messagebox.askyesno", lambda *a, **kw: False)
        view.toggle_skill(view.skills[0])
        assert not view.skills[0].enabled
        monkeypatch.setattr("tkinter.messagebox.askyesno", lambda *a, **kw: True)
        view.toggle_skill(view.skills[0])
        assert view.skills[0].enabled
        view.toggle_skill(view.skills[0])
        assert not view.skills[0].enabled
        client = object.__new__(MiniSkydiveWindowsClient)
        client.screen_w, client.screen_h = 1440, 840
        client.dpi_scale = 1.5
        client.canvas = c = tk.Canvas(root)
        client._ink_items = []
        for box in ([.05,.1,.55,.3], [.6,.8,.99,.97], [.1,.1,.95,.25]):
            client._apply_ink({"shape":"annotation", "params":{"box":box, "text":"测试旁注和换行。" * 50}})
            ids, _ = client._ink_items[-1]
            x,y,r,b = c.coords(ids[0])
            l,t,right,bottom = c.coords(ids[2])
            assert 0 <= l < right <= 1440 and 0 <= t < bottom <= 840
            assert r < l or x > right or y > bottom or b < t
            assert c.bbox(ids[-1])[3] <= bottom
    finally:
        root.destroy()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop preview")
def test_orb_opens_wave_and_wave_closes_mic(tk_host):
    import tkinter as tk

    root = tk.Toplevel(tk_host)
    try:
        view = Preview(root).view
        wave = view.wave

        def settle():
            root.after(950, root.quit)
            root.mainloop()
            assert not wave.moving

        root.update()
        view.position(40, 70)
        original = view.anchor
        for event in ("<ButtonPress-1>", "<ButtonRelease-1>"):
            view.canvas.event_generate(event, x=view.p(29), y=view.p(29))
        assert view.live and not view.tab and wave.moving
        settle()
        assert wave.active and wave.timer and wave.win.winfo_ismapped()
        assert wave.canvas.winfo_width() == wave.width
        assert not root.winfo_ismapped() and wave.cy > view.sh * 0.7
        wave.preview = False
        # Start the loud/quiet comparison without samples from the timed preview animation.
        from windows.voice_wave import Envelope
        wave.envelope = Envelope()
        wave.render(1)
        before = wave.frame.getchannel("A").point(lambda a: 255 if a > 160 else 0).getbbox()
        for _ in range(20):
            view.receive("level", 6500)
        wave.render(1)
        after = wave.frame.getchannel("A").point(lambda a: 255 if a > 160 else 0).getbbox()
        assert (after[3] - after[1]) > (before[3] - before[1])
        view.receive("hearing", True)
        assert not view.chat.notice and not view.chat.turns
        wave.canvas.event_generate("<Button-3>", x=wave.width // 2, y=wave.mid)
        root.update()
        assert view.tab == "对话" and view.live and root.winfo_ismapped()
        view.receive("hearing", False)
        view.receive("task.updated", {"state": "active", "task_id": "7", "title": "帮我看看日程"})
        assert view.body.get("1.0", "end").count("帮我看看日程") == 1
        view.chat.sound = False
        view.receive("task.outcome", {"outcome": "completed", "task_id": "7"})
        wave.canvas.event_generate("<Button-1>", x=wave.width // 2, y=wave.mid)
        assert not view.live and not view.tab
        settle()
        assert wave.timer is None and not wave.win.winfo_ismapped()
        assert root.winfo_ismapped() and view.anchor == original and view.w == view.h == 58
        view.open_mic()
        root.after(175, root.quit)
        root.mainloop()
        width = wave.frame.width
        view.receive("status", "Offline")
        assert wave.frame.width <= width
        settle()
        assert not view.live and root.winfo_ismapped()
    finally:
        root.destroy()


def test_cancel_and_expired_outcome_do_not_complete_new_turn():
    tones = []
    chat = Conversation(lambda: tones.append(True))
    chat.begin("第一次", "1")
    chat.receive("task.outcome", {"task_id": "1", "outcome": "cancelled"})
    assert chat.turns[0].result == "已停止" and not tones
    chat.begin("第二次", "2")
    chat.receive("task.outcome", {"task_id": "1", "outcome": "completed"})
    assert chat.active and chat.active.prompt == "第二次"
    chat.receive("error", "runtime")
    chat.receive("task.outcome", {"task_id": "2", "outcome": "error"})
    assert chat.summary()[1] == FAILURE and tones == [True]
    chat.receive("error", "audio")
    assert chat.notice == FAILURE


def test_limited_history_and_muted_alerts():
    chat = Conversation(lambda: pytest.fail("muted"))
    chat.sound = False
    for i in range(60):
        chat.begin(str(i))
        chat.finish("completed")
    assert len(chat.turns) == 50 and chat.turns[0].prompt == "10"
    with wave.open(io.BytesIO(chime_wav())) as sound:
        assert sound.getnframes() / sound.getframerate() == 0.5


@pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop preview")
def test_preview_ball_stop_resubmit_and_settings(monkeypatch, tk_host):
    import socket
    import tkinter as tk

    monkeypatch.setattr(socket, "create_connection", lambda *a, **kw: pytest.fail("network"))
    root = tk.Toplevel(tk_host)
    try:
        demo = Preview(root)
        view = demo.view
        view.chat.sound = False
        root.update()

        def tap(x, y):
            for event in ("<ButtonPress-1>", "<ButtonRelease-1>"):
                view.canvas.event_generate(event, x=view.p(x), y=view.p(y))
                root.update()

        assert view.w == view.h == 58
        view.canvas.event_generate("<Button-3>", x=view.p(29), y=view.p(29))
        root.update()
        assert view.tab == "对话"
        view.entry.insert("end", "第一次")
        tap(312, 395)
        assert view.chat.active.prompt == "第一次"
        tap(312, 395)
        assert not demo.pending and view.chat.active is None
        view.entry.insert("end", "第二次")
        tap(312, 395)
        assert view.chat.active.prompt == "第二次"
        tap(336, 27)
        assert view.w > view.h and not view.entry.winfo_ismapped()
        tap(180, 28)
        assert not demo.pending
        view.hide_reply()
        assert view.w == view.h == 58
        view.canvas.event_generate("<Button-3>", x=view.p(29), y=view.p(29))
        root.update()
        tap(175, 72)
        assert view.tab == "设置" and view.fields["model"].winfo_ismapped()
        assert view.fields["token"].cget("show")
        assert view.vars["thinking_mode"].get() == "auto"
        tap(220, 193)
        assert view.vars["thinking_mode"].get() == "on"
        tap(310, 193)
        assert view.vars["thinking_mode"].get() == "off"
        tap(170, 156)
        tap(220, 193)
        assert view.vars["thinking_mode"].get() == "off"
        tap(65, 156)
        tap(225, 120)
        assert view.page == "画面" and view.fields["capture_max_edge"].winfo_ismapped()
        view.vars["capture_jpeg_quality"].set("110")
        tap(285, 393)
        assert "30–95" in view.tip
        view.vars["capture_jpeg_quality"].set("85")
        tap(145, 120)
        tap(254, 190)
        assert view.fields["asr_api_key"].winfo_ismapped()
        tap(285, 393)
        assert "预览" in view.tip
        tap(107, 72)
        assert "第二次" in view.body.get("1.0", "end")
        assert "第一次" in view.body.get("1.0", "end")
    finally:
        root.destroy()
