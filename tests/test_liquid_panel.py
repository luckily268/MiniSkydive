"""Offline Liquid UI checks. No credentials, installed skills or network requests."""
import json
from pathlib import Path
import shutil
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from windows import liquid_panel
from windows.companion import Companion, Preview, preview_root


def test_confirmation_bound_to_displayed_request():
    view = SimpleNamespace(chat=SimpleNamespace(active=True), task_control=Mock(),
                           plan={"task_id":"one","code":"765"}, reply_permission=Mock())
    panel = object.__new__(liquid_panel.LiquidPanel)
    panel.view, panel.permission, panel.generation = view, ("one","765"), 3
    event = dict(action="permission", value=True, task="one", generation=3)
    panel.dispatch(dict(event, generation=2))
    panel.dispatch(dict(event, task="other"))
    panel.dispatch(dict(event, value="yes"))
    view.plan["code"] = "892"
    panel.dispatch(event)
    view.reply_permission.assert_not_called()
    view.plan["code"] = "765"
    panel.dispatch(event)
    view.reply_permission.assert_called_once_with(True)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows GUI")
def test_private_state_and_fallback(monkeypatch, tmp_path):
    monkeypatch.setattr(liquid_panel,"HOST",tmp_path / "missing.exe")
    root = preview_root()
    try:
        view = Preview(root, web_panel=True).view
        view.vars["token"].set("private-test-value")
        view.vars["asr_api_key"].set("private-test-value")
        view.plan["code"] = "private-test-value"
        assert "private-test-value" not in json.dumps(liquid_panel.snapshot(view))
        view.open_panel()
        root.update()
        assert not view.liquid and view.tab=="对话" and root.winfo_ismapped()
    finally:
        root.destroy()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows GUI")
def test_desktop_controls_use_real_callbacks():
    root = preview_root()
    calls, saved = [], []
    try:
        v = Companion(root, send=lambda text: calls.append(text) or True, stop=lambda: None,
                      close=root.destroy, settings=saved.append, task_control=lambda a,d: calls.append((a,d)) or True)
        v.receive("connected", True)
        v.open_panel()
        bridge = object.__new__(liquid_panel.LiquidPanel)
        bridge.view, bridge.send = v, Mock()
        bridge.dispatch(dict(action="submit", value="一条测试消息"))
        assert calls == ["一条测试消息"]
        v.receive("task.plan", dict(task_id="t", goal="test", code="123", permission="需要确认"))
        assert "1 2 3" in liquid_panel.snapshot(v)["plan"]["voice"]
        bridge.dispatch(dict(action="amend", task="other", value="不应提交"))
        bridge.dispatch(dict(action="amend", task="t", value="补充"))
        assert calls[1:] == [("task.amend", {"task_id":"t","text":"补充"})]
        bridge.dispatch(dict(action="save", value={"url":"https://example.invalid"}))
        assert not saved
        bridge.dispatch(dict(action="save", value={"model":"test-model", "token":"test-only"}))
        assert saved[0]["model"]=="test-model" and saved[0]["token"]=="test-only"
        assert not v.vars["token"].get()
    finally:
        root.destroy()


@pytest.mark.skipif(sys.platform != "win32" or not liquid_panel.HOST.exists(), reason="Build LiquidPanel first")
def test_webview2_roundtrip(tmp_path, monkeypatch):
    # Add scripted UI gestures only to a temporary, isolated copy of the host.
    base = liquid_panel.HOST.parents[3]
    folder = tmp_path / "windows/liquid"
    (folder / "out").mkdir(parents=True)
    (tmp_path / "preview").mkdir()
    for f in liquid_panel.HOST.parent.iterdir():
        if f.suffix in (".dll", ".exe"):
            shutil.copy(f,folder / "out")
    shutil.copy(base / "preview/liquid.html", tmp_path / "preview")
    shutil.copy(base / "windows/liquid/desktop.css",folder)
    gestures = r"""
    ;(()=>{
      let phase=0
      chrome.webview.addEventListener('message',({data})=>{
        if(!data.state)return
        if(phase===0){
          phase++
          const tab=i=>all('nav button')[i].click()
          tab(2)
          for(let i=0;i<9;i++){
            all('.pref')[i].click()
            if(!$('#back')||!$('#detail').children[1])throw Error('page '+i)
            $('#back').click()
          }
          all('.pref')[0].click()
          all('#detail input')[1].value='demo-custom'
          $('#detail .primary').click()
          tab(0)
          $('#mode').click()
          all('dialog .row')[3].click()
          $('#ideas button').click()
          $('#send').click()
        }else if(phase===1 && data.state.turns[0]?.result){
          phase++
          $('#msg').value='draft'
          $('#fold').click()
        }else if(phase===2 && data.route){
          phase++
          if($('#msg').value==='draft' && !$('#detail input'))setTimeout(()=>$('#fold').click(),400)
        }
      })
    })()
    """
    (folder / "desktop.js").write_text((base / "windows/liquid/desktop.js").read_text("utf8")+gestures,"utf8")
    monkeypatch.setattr(liquid_panel, "HOST", folder / "out/LiquidPanel.exe")
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    root = preview_root()
    try:
        demo = Preview(root,web_panel=True)
        v = demo.view
        v.chat.sound = False
        root.update()
        deadline = time.monotonic() + 12
        while not (v.cached_panel and v.cached_panel.loaded) and time.monotonic() < deadline:
            root.update()
            time.sleep(.01)
        cached = v.cached_panel
        assert cached and not v.liquid and not v.tab
        v.canvas.event_generate("<Button-3>", x=v.p(28), y=v.p(28))
        host = v.liquid
        assert host is cached
        deadline=time.monotonic()+18
        while v.liquid and time.monotonic()<deadline:
            root.update()
            time.sleep(.01)
        assert host.loaded and not host.closed and v.cached_panel is host
        assert not v.tab and v.web_draft=="draft"
        assert v.reasoning_mode=="deep" and v.vars["model"].get()=="demo-custom"
        assert v.chat.turns[-1].prompt=="框选翻译第一段"
        assert v.chat.turns[-1].result=="已完成"
        start = time.monotonic()
        v.open_panel()
        while not host.ready and time.monotonic()-start < 4:
            root.update()
            time.sleep(.005)
        assert host.ready and v.liquid is host
        print("Warm reopen (ms)", round((time.monotonic()-start)*1000))
        deadline = time.monotonic() + 3
        while v.liquid and time.monotonic() < deadline:
            root.update()
            time.sleep(.005)
        assert v.cached_panel is host and v.web_draft == "draft"
        host.close()
        assert host.process.wait(5)==0
    finally:
        root.destroy()
