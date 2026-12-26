"""Pipe bridge for the local Liquid window. All Companion callbacks run on Tk's thread."""
from copy import deepcopy
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import time

HOST = Path(__file__).parent / "liquid" / "out" / "LiquidPanel.exe"
MODES = ("auto", "speed", "standard", "deep", "autonomous")
TABS = ("对话", "任务", "设置")
FIELDS = {"model", "url", "dialect", "thinking_mode", "asr_mode", "wake_word", "device_target",
          "virtual_cursor", "capture_max_edge", "capture_jpeg_quality", "auto_update_check"}
ENV = {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA",
       "APPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432",
       "PROCESSOR_ARCHITECTURE", "COMSPEC", "USERNAME"}


def transcript(rows):
    return [dict(prompt=t.prompt, result=t.result, actions=t.actions[-4:], replies=t.replies,
                 stamp=t.stamp, detail=t.detail or (t.latest if t.result and not t.replies else ""))
            for t in rows]


def snapshot(v):
    # Only the current on-screen voice prompt is shared, never stored provider keys.
    plan = {k: v.plan[k] for k in ("task_id", "goal", "steps", "updates", "status", "completed",
                                   "permission", "acceptance", "screenshots") if k in v.plan}
    code = v.plan.get("code") or ""
    plan["pending"] = bool(code)
    if v.chat.active and len(code) == 3 and code.isdecimal():
        plan["voice"] = "语音说「授权 " + " ".join(code) + "」或「拒绝」"
    return dict(preview=v.preview, ready=v.ready, busy=bool(v.chat.active),
                voiceprintBound=v.voice_profile.path.exists() if v.voice_profile and v.mute and not v.preview else None,
                enrollment=v.voice_setup.panel_state() if v.voice_setup else None,
                live=v.live, standby=v.standby, hearing=v.hearing, notice=v.chat.notice,
                turns=transcript(v.visible_turns()[-8:]), phase=v.chat.phase, version=v.version,
                queued=v.queued_tasks, saved=v.saved_tasks, confirm=v.confirm_resume, plan=plan,
                shelf=v.shelf_note, mode=v.reasoning_mode, config={k:v.vars[k].get() for k in FIELDS},
                tint=v.glass_tint, opacity=v.glass_opacity, sound=v.chat.sound, motion=v.motion, appearance=v.appearance, keyboard=v.keyboard,
                usage=v.usage, update=v.update_status, newVersion=v.new_version,
                checking=v.checking, downloaded=bool(v.downloaded), installable=bool(v.install_update),
                restart=bool(v.restart), saving=v.saving, tip=v.tip,
                skills=[dict(id=item.manifest.id, name=item.manifest.name, enabled=item.enabled,
                             desc="、".join(item.manifest.prefixes)) for item in v.skills],
                installing=v.skill_installing, errors=v.skill_errors)


class LiquidPanel:
    def __init__(self, view):
        self.view = view
        self.attachment_epoch = 0
        self.files = []
        self.reading_files = False
        self.inbox = queue.SimpleQueue()
        self.outbox = queue.SimpleQueue()
        self.started = time.monotonic()
        self.loaded = self.ready = self.closed = False
        self.last = self.permission = None
        self.generation = 0
        self.route = None
        self.dirty = True
        self.process = subprocess.Popen(
            [str(HOST), *map(str, view.anchor)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
            env={k:v for k,v in os.environ.items() if k.upper() in ENV})
        threading.Thread(target=self.read, daemon=True).start()
        threading.Thread(target=self.write, daemon=True).start()
        self.timer = view.root.after(20, self.tick)

    def open(self, anchor):
        self.started = time.monotonic()
        self.dirty = True
        self.view.root.after_cancel(self.timer)
        self.timer = self.view.root.after_idle(self.tick)
        x, y = map(int, anchor)
        self.outbox.put(f"open {x} {y}\n".encode())

    def park(self):
        self.outbox.put(b"hide\n")
        # Ignore any parse result from a previous opening, even after a rapid reopen.
        self.attachment_epoch += 1
        self.files = []
        self.reading_files = False
        self.ready = False
        self.last = self.permission = self.route = None
        self.generation += 1

    def read(self):
        try:
            with self.process.stdout as stream:
                for line in stream:
                    self.inbox.put(json.loads(line))
        except (OSError, ValueError):
            pass

    def write(self):
        try:
            with self.process.stdin as stream:
                while True:
                    data = self.outbox.get()
                    if data is None:
                        break
                    stream.write(data)
                    stream.flush()
        except OSError:
            pass

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.view.root.after_cancel(self.timer)
        self.outbox.put(None)
        def reap():
            try:
                self.process.wait(3)
            except subprocess.TimeoutExpired:
                self.process.terminate()
        threading.Thread(target=reap, daemon=True).start()

    def send(self, **data):
        self.outbox.put(json.dumps(data, ensure_ascii=False).encode("utf-8")+b"\n")

    def tick(self):
        if self.closed:
            return
        v = self.view
        try:
            while not self.inbox.empty():
                msg = self.inbox.get()
                if msg == "loaded":
                    self.loaded = True
                elif v.liquid is not self:
                    continue
                elif isinstance(msg, tuple) and msg[0] == "attachments":
                    if msg[3] != self.attachment_epoch:
                        continue
                    self.reading_files = False
                    self.files = msg[1]
                    self.send(files=[f["name"] for f in self.files], reading=False, message=msg[2])
                elif msg == "painted":
                    self.ready = True
                elif self.ready and isinstance(msg, dict):
                    self.dispatch(msg)
                    self.dirty = True
                if self.closed:
                    return
            active = v.liquid is self
            if self.process.poll() is not None or ((not self.loaded or (active and not self.ready)) and time.monotonic()-self.started > 10):
                self.fallback()
                return
            if active and self.dirty:
                data = snapshot(v)
                permission = (v.plan.get("task_id"), v.plan.get("code"))
                if permission != self.permission:
                    self.permission = permission
                    self.generation += 1
                data["generation"] = self.generation
                if self.route or data != self.last:
                    self.send(state=data, route=self.route, draft=v.web_draft if not self.ready else "")
                    self.last, self.route = deepcopy(data), None
                self.dirty = False
            self.timer = v.root.after(12 if active else 350, self.tick)
        except Exception as exc:
            print("[Liquid] Falling back:", type(exc).__name__)
            self.fallback()

    def fallback(self):
        self.close()
        v = self.view
        if v.cached_panel is self:
            v.cached_panel = None
            return
        if v.voice_setup:
            v.voice_setup.close()
        v.liquid = None
        v.web_panel = False
        if v.tab:
            v.resize()
            v.draw()
            v.root.deiconify()
            v.root.lift()

    def select_files(self):
        from tkinter import filedialog
        from skydive_agent.attachments import document, messages
        paths = filedialog.askopenfilenames(title="选择附件（点击发送后交给当前模型分析）",
            filetypes=[("图片、文档和表格", "*.png *.jpg *.jpeg *.webp *.pdf *.docx *.xlsx *.txt *.md *.csv")])
        if not paths:
            return
        if len(self.files) + len(paths) > 5:
            self.send(message="每次最多 5 个附件")
            return
        self.reading_files = True
        self.send(reading=True)
        epoch = self.attachment_epoch
        existing = list(self.files)

        def parse():
            try:
                items = existing + [document(path) for path in paths]
                messages("", items)
                self.inbox.put(("attachments", items, "", epoch))
            except Exception as exc:
                self.inbox.put(("attachments", existing, str(exc) if type(exc) is ValueError
                                else "无法解析附件，请检查格式、加密状态和文件权限。", epoch))
        threading.Thread(target=parse, daemon=True).start()

    def dispatch(self, event):
        v = self.view
        a, val = event.get("action"), event.get("value")
        if a == "attach" and not self.reading_files:
            self.select_files()
        elif a == "removeFile" and not self.reading_files and type(val) is int and 0 <= val < len(self.files):
            self.files.pop(val)
            self.send(files=[f["name"] for f in self.files])
        elif a == "fold":
            v.usage_visible = False
            if isinstance(val, str):
                v.web_draft = val[:16000]
            v.layout()
        elif a == "tab" and val in TABS:
            v.tab = val
        elif a == "submit" and isinstance(val, str) and val.strip():
            if self.reading_files:
                return
            if self.files:
                if v.chat.active or not v.ready or not v.task_control or not v.task_control(
                        "input.attachments", {"text": val, "files": self.files}):
                    self.send(message="请在服务已连接且任务空闲时发送附件")
                    return
                self.files = []
                v.web_draft = ""
                self.send(files=[], submitted=True)
                return
            v.tab = "对话"
            v.entry_text.set(val)
            v.submit()
            if not v.entry_text.get():
                v.web_draft = ""
            self.send(submitted=not v.entry_text.get())
        elif a == "reset" and not v.chat.active and not self.reading_files:
            self.files = []
            self.send(files=[])
            v.new_view()
        elif a == "voice" and not v.voice_setup:
            if v.live or v.standby:
                if v.mute:
                    v.mute()
                else:
                    v.close_wave()
            else:
                v.start_voice()
        elif a == "stop" and v.chat.active:
            v.stop()
        elif a == "mode" and val in MODES:
            v.choose_reasoning(val)
        elif a == "usage" and not v.preview:
            v.usage_visible = True
            v.refresh_usage()
        elif a == "history":
            self.send(history=transcript(v.chat.turns))
        elif a == "clear" and not v.chat.active:
            v.chat.turns.clear()
            v.chat_start = None
            v.chat.notice = ""
        elif a in ("resume", "discard") and any(
                x["id"] == val for x in v.saved_tasks+v.queued_tasks):
            v.manage_task(val, a == "discard")
        elif a in ("amend", "pause", "permission") and v.chat.active and v.task_control:
            task = v.plan.get("task_id")
            if not task or task != event.get("task"):
                return
            if a == "permission" and type(val) is bool and self.generation == event.get("generation"):
                if self.permission == (task, v.plan.get("code")):
                    v.reply_permission(val)
            elif a == "amend" and isinstance(val, str) and val.strip():
                if v.task_control("task.amend", {"task_id":task, "text":val}):
                    self.send(amended=True)
            elif a == "pause" and not v.plan.get("code"):
                v.task_control("task.checkpoint", {"task_id":task})
        elif a == "save" and isinstance(val, dict) and not v.saving:
            if not v.preview and val.get("url", v.vars["url"].get()).strip() != v.vars["url"].get().strip():
                if not val.get("token", "").strip():
                    self.send(message="更换接口地址时请同时填写对应的新密钥")
                    return
            for key, text in val.items():
                if key in FIELDS | {"token", "asr_api_key"} and isinstance(text, str):
                    v.vars[key].set(text)
            if type(val.get("sound")) is bool:
                v.chat.sound = val["sound"]
            v.save()
            for key in ("token", "asr_api_key"):
                v.vars[key].set("")
            self.send(message=v.tip)
        elif a == "style" and isinstance(val, dict):
            tint, opacity = val.get("tint"), val.get("opacity")
            if tint in (0, 1, 2) and type(opacity) is int and 48 <= opacity <= 100:
                if not v.save_menu or v.save_menu({"glass_tint": tint, "glass_opacity": opacity}):
                    v.glass_tint, v.glass_opacity = tint, opacity
        elif a == "motion" and type(val) is bool:
            v.menu_option("menu_motion", val)
        elif a == "classic":
            v.menu_option("classic_menu", True)
        elif a == "exit":
            self.close()
            v.close()
        elif not v.preview:
            self.live_action(a, val)

    def live_action(self, a, val):
        v = self.view
        if a == "voiceprint" and v.voice_profile and v.mute and v.tab == "设置":
            setup = v.voice_setup
            if val == "open" and not setup:
                v.page = "语音与控制"
                v.open_voice_setup()
            elif setup and val == "back":
                setup.back()
            elif setup and not setup.busy:
                if val == "record":
                    setup.start()
                elif setup.bound and not setup.vectors:
                    if val == "test":
                        setup.start(test=True)
                    elif val == ("confirm" if setup.confirm else "delete"):
                        setup.delete()
        elif a == "skills":
            v.reload_skills()
        elif a == "skill":
            for item in v.skills:
                if item.manifest.id == val:
                    v.toggle_skill(item)
                    break
        elif a == "directory":
            v.open_skills(val == "examples")
        elif a == "pet":
            v.switch_appearance(val)
        elif a == "keyboard":
            v.choose_keyboard(val)
        elif a == "check":
            v.check_updates()
        elif a == "update":
            v.start_update()
        elif a == "console" and v.mirror:
            v.mirror()
        elif a == "restart" and v.restart:
            v.restart()
        elif a == "repository":
            v.open_repository()
