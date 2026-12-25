"""Windows floating conversation view. Running this module starts a network-free preview."""

from __future__ import annotations

import io
import math
import sys
import threading
import time
import wave
from array import array
from dataclasses import dataclass, field
from typing import Callable

if __package__:
    from .light_art import orb_image
    from .voice_wave import VoiceWave
else:
    from light_art import orb_image
    from voice_wave import VoiceWave

BG, CARD, EDGE = "#121929", "#1E2940", "#344159"
WHITE, MUTED, AQUA, LILAC, RED = "#F3F6FF", "#A3B1C9", "#62E1C6", "#A6B4FF", "#FF999D"
KEY = "#010203"
FAILURE = "不好意思，我没听清。"
TASK_ERRORS = {
    "model_auth": "模型认证失败（HTTP 401），请在设置中检查接口地址和 API 密钥。",
    "local": "本地指令执行失败，请检查应用是否已安装或操作权限。",
}
ACTIONS = {
    "click": "点击",
    "double_click": "双击",
    "right_click": "右键点击",
    "scroll": "滚动页面",
    "drag": "拖动",
    "type": "输入文字",
    "press": "按键",
    "hotkey": "使用快捷键",
    "move": "移动鼠标",
    "open_app": "打开应用",
    "open_url": "打开网页",
    "wait": "等待页面",
    "paste": "粘贴文字",
    "mouse_down": "按下鼠标",
    "mouse_up": "松开鼠标",
    "key": "按键",
    "select": "选择内容",
    "stroke": "绘制标记",
    "done": "核对结果",
}
PHASES = {
    "working": "执行中",
    "action": "执行中",
    "thinking": "思考中",
    "planning": "规划步骤",
    "search": "查找记录",
    "tool": "使用工具",
    "hearing": "正在听",
    "connecting": "连接中",
    "offline": "未连接",
    "listening": "麦克风已开",
    "paused": "麦克风已关",
    "idle": "就绪",
}


def chime_wav() -> bytes:
    """Short two-note completion sound, with soft attack and decay."""
    rate = 22050
    samples = array("h")
    for i in range(rate // 2):
        t = i / rate
        value = 0.0
        for start, freq in ((0, 659.26), (0.105, 987.77)):
            dt = t - start
            if dt > 0:
                value += min(1, dt * 95) * math.exp(-12 * dt) * math.sin(2 * math.pi * freq * dt)
        samples.append(round(5200 * value))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", ""))
        w.writeframes(samples.tobytes())
    return buf.getvalue()


def play_chime() -> None:
    def worker():
        try:
            import winsound

            winsound.PlaySound(chime_wav(), winsound.SND_MEMORY)
        except (ImportError, RuntimeError, OSError):
            pass

    threading.Thread(target=worker, daemon=True).start()


@dataclass
class Turn:
    prompt: str
    task: str = ""
    stamp: str = field(default_factory=lambda: time.strftime("%H:%M"))
    actions: list[str] = field(default_factory=list)
    replies: list[str] = field(default_factory=list)
    result: str = ""
    detail: str = ""

    @property
    def latest(self):
        if self.result == "已停止":
            return "已停止，可以再次提交。"
        if self.result == "未完成":
            return self.detail if self.detail in TASK_ERRORS.values() else FAILURE
        if self.replies:
            return self.replies[-1]
        return "操作已完成。" if self.result else self.prompt


class Conversation:
    """One foreground task. Keep only this session's last 50 turns in memory."""

    def __init__(self, chime=play_chime):
        self.turns: list[Turn] = []
        self.active: Turn | None = None
        self.chime = chime
        self.sound = True
        self.phase = "连接中"
        self.notice = ""

    def begin(self, prompt, task=""):
        if self.active:
            if task and not self.active.task and self.active.prompt == prompt:
                self.active.task = task
                return
            if task and self.active.task == task:
                return
            self.finish("cancelled")
        self.notice = ""
        self.phase = "思考中"
        self.active = Turn(prompt, task)
        self.turns.append(self.active)
        del self.turns[:-50]

    def finish(self, outcome, task="", detail=""):
        turn = self.active
        if not turn or (task and turn.task and turn.task != task):
            return
        self.active = None
        if outcome in ("cancelled", "superseded", "paused", "stopped"):
            turn.result = "已停止"
        elif outcome == "completed":
            turn.result = "已完成"
        else:
            turn.result = "未完成"
            turn.detail = detail or "请重新提交，或检查模型配置与网络连接。"
        if self.sound and turn.result != "已停止":
            self.chime()

    def receive(self, kind, value):
        if kind == "task.updated" and value.get("state") == "active":
            self.begin(value.get("title") or "屏幕任务", str(value["task_id"]))
        elif kind == "task.outcome":
            self.finish(value.get("outcome"), str(value["task_id"]))
        elif kind == "status":
            self.phase = PHASES.get(value.lower(), value)
            if value == "Offline":
                self.finish("error", detail="与本机服务的连接已断开，请重新连接。")
        elif kind == "action" and self.active:
            label = ACTIONS.get(value, "执行操作" if value.isascii() else value)
            if self.active.actions[-1:] != [label]:
                self.active.actions.append(label)
            self.phase = label
        elif kind == "say" and value.strip():
            if self.active and value.startswith("Opening "):
                self.receive("action", "open_url" if "://" in value else "open_app")
                return
            if self.active:
                if self.active.replies[-1:] != [value]:
                    self.active.replies.append(value.strip())
            else:
                self.notice = value.strip()
        elif kind == "error":
            detail = TASK_ERRORS.get(value, "")
            if self.active and value != "audio":
                self.finish("error", detail=detail)
            else:
                self.notice = detail or FAILURE

    def summary(self):
        if self.active:
            return self.phase, self.active.latest, AQUA
        if self.notice:
            return self.phase, self.notice, MUTED
        if self.turns:
            t = self.turns[-1]
            return t.result, t.latest, {"已完成": AQUA, "未完成": RED}.get(t.result, MUTED)
        return self.phase, "MiniSkydive", AQUA


class Companion:
    """One anchored window, with a compact and an expanded layout."""

    def __init__(
        self,
        root,
        *,
        send: Callable,
        stop: Callable,
        close: Callable,
        settings=None,
        microphone=None,
        mute=None,
        voice_profile=None,
        live=False,
        preview=False,
        initial=None,
        restart=None,
        mirror=None,
        version="",
        check_updates=None,
        download_update=None,
        install_update=None,
    ):
        import tkinter as tk
        import tkinter.font as tkfont

        self.root, self.send, self.stop, self.close = root, send, stop, close
        self.settings, self.microphone, self.live = settings, microphone, live
        self.mute = mute
        self.voice_profile = voice_profile
        self.voice_setup = None
        self.standby = False
        self.restart, self.mirror = restart, mirror
        self.version, self.update_callback = version, check_updates
        self.download_update, self.install_update = download_update, install_update
        self.downloaded = None
        self.checking = False
        self.update_status, self.new_version = "", None
        self.page = "模型"
        self.skills, self.skill_errors, self.skill_page = [], [], 0
        self.tip, self.saving = "", False
        self.show_reply = False
        self.hide_timer = None
        self.orb_timer = None
        self.hearing = False
        self.side = "left"
        self.preview = preview
        self.ready = preview
        self.chat = Conversation()
        self.chat.sound = (initial or {}).get("completion_sound", True)
        if preview:
            self.chat.phase = "离线预览"
        self.tab, self.selected = "", None
        self.scale = min(3.0, max(1.0, root.winfo_fpixels("1i") / 96))
        self.sw, self.sh = root.winfo_screenwidth(), root.winfo_screenheight()
        self.scale = min(self.scale, self.sw / 388, self.sh / 510)
        self.anchor = self.sw - self.p(22), self.sh - self.p(66)
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg=KEY)
        if sys.platform == "win32":
            root.wm_attributes("-transparentcolor", KEY)
        self.fonts = {}
        for size in (11, 12, 13, 14, 15, 16, 18):
            for bold in (False, True):
                self.fonts[size, bold] = tkfont.Font(
                    root=root,
                    family="Microsoft YaHei UI",
                    size=-self.p(size),
                    weight="bold" if bold else "normal",
                )
        self.canvas = tk.Canvas(root, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.body = tk.Text(
            root,
            bg=BG,
            fg=WHITE,
            selectbackground="#41549B",
            font=self.fonts[14, False],
            bd=0,
            highlightthickness=0,
            wrap="char",
            cursor="arrow",
            state="disabled",
            spacing2=self.p(3),
        )
        for tag, color, size in (
            ("user", LILAC, 12),
            ("ai", AQUA, 12),
            ("time", MUTED, 11),
            ("detail", MUTED, 12),
            ("failed", RED, 12),
            ("heading", WHITE, 15),
        ):
            self.body.tag_configure(
                tag, foreground=color, font=self.fonts[size, tag in ("user", "ai", "heading")]
            )
        self.body.tag_configure("space", spacing3=self.p(11))
        self.body.tag_configure("gap", spacing3=self.p(4))
        self.body.tag_configure("usertext", foreground="#D8DFF4")
        self.entry = tk.Entry(
            root, bg=CARD, fg=WHITE, insertbackground=AQUA, relief="flat", font=self.fonts[14, False], bd=0
        )
        self.entry.bind("<Return>", self.submit)
        self.vars = {
            k: tk.StringVar(root, value=v)
            for k, v in {
                "dialect": "deepseek",
                "thinking_mode": "auto",
                "wake_word": "1",
                "auto_update_check": "1",
                "capture_max_edge": "1280",
                "capture_jpeg_quality": "58",
                "url": "http://127.0.0.1:8000/v1",
                "model": "your-vision-model",
                "token": "",
                "asr_mode": "local",
                "asr_api_key": "",
                "device_target": "windows",
                "virtual_cursor": "1",
            }.items()
        }
        self.fields = {}
        for name in ("url", "model", "token", "asr_api_key", "capture_max_edge", "capture_jpeg_quality"):
            self.fields[name] = tk.Entry(
                root,
                bg=CARD,
                fg=WHITE,
                insertbackground=AQUA,
                textvariable=self.vars[name],
                font=self.fonts[13, False],
                relief="flat",
                bd=0,
                show="•" if name in ("token", "asr_api_key") else "",
            )
        self.set_config(initial or {})
        root.bind("<Escape>", self.escape)
        root.protocol("WM_DELETE_WINDOW", close)
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<Motion>", self.hover)
        self.canvas.bind("<Enter>", self.recall)
        self.canvas.bind("<Button-3>", lambda _e: self.open_panel())
        self.wave = VoiceWave(
            root, self.scale, self.close_wave, self.open_panel, self.stop, self.restore_orb, preview=preview
        )
        self.drag_from = None
        self.layout()

    def p(self, n):
        return round(n * self.scale)

    def open_panel(self):
        if not self.tab:
            self.layout("对话")
        self.root.deiconify()
        self.root.lift()

    def check_updates(self):
        if self.checking or not self.update_callback or self.preview:
            return
        self.checking = True
        self.update_status = "正在检查…"
        self.update_callback()
        self.draw()

    def show_updates(self):
        self.page = "通用"
        self.layout("设置")
        if not self.new_version:
            self.check_updates()

    def start_update(self):
        if self.checking or not self.new_version or self.preview:
            return
        if self.downloaded:
            if self.install_update:
                self.install_update(self.downloaded)
            else:
                import os
                os.startfile(self.downloaded[0].parent)
            return
        self.checking = True
        self.update_status = "正在连接…"
        self.draw()
        self.download_update(self.new_version)

    def open_mic(self):
        if self.live:
            return
        if not self.ready:
            self.receive("say", "本机服务尚未连接，请稍后重试。")
        elif self.preview:
            self.set_live(True)
        else:
            self.microphone()

    def close_wave(self):
        if not self.live:
            return
        if self.tab:
            self.layout()
        if self.preview:
            self.set_live(False)
        else:
            self.microphone()

    def set_live(self, enabled, *, standby=False):
        changed = self.standby != standby
        self.standby = standby
        if self.live == enabled:
            if changed:
                self.draw()
            return
        self.live = enabled
        self.hearing = False
        self.show_reply = False
        if self.hide_timer is not None:
            self.root.after_cancel(self.hide_timer)
            self.hide_timer = None
        x, y = self.orb_anchor if self.tab else self.orb_location()
        if not self.tab:
            self.root.withdraw()
        self.wave.show(enabled, (x - self.p(29), y - self.p(29)))
        self.draw()

    def restore_orb(self):
        if not self.tab:
            self.layout()
            self.root.deiconify()
            self.root.lift()

    def layout(self, tab=""):
        if self.voice_setup:
            self.voice_setup.close()
        if self.tab == "设置" and tab != self.tab:
            self.vars["token"].set("")
            self.vars["asr_api_key"].set("")
        if tab and not self.tab:
            self.orb_anchor = self.orb_location()
        if not tab and self.tab:
            self.anchor = self.orb_anchor
            if self.live or self.wave.moving:
                self.root.withdraw()
        if tab:
            self.show_reply = False
        self.tab = tab
        self.selected = None
        self.resize()
        self.draw()
        if tab == "对话":
            self.entry.focus_set()

    def orb_location(self):
        x, y = self.anchor
        if self.side == "right" and not self.tab:
            x -= self.p(self.w - 58)
        return x, y

    def resize(self):
        if self.tab:
            self.w, self.h = 368, 430
        else:
            if hasattr(self, "w") and self.w != 368:
                self.anchor = self.orb_location()
            self.side = "left" if self.anchor[0] >= self.p(282) else "right"
            self.w = 282 if self.chat.active or self.show_reply else 58
            self.h = 58
            if self.side == "right":
                self.anchor = self.anchor[0] + self.p(self.w - 58), self.anchor[1]
        x, y = self.anchor
        self.position(x - self.p(self.w), y - self.p(self.h))

    def position(self, x, y):
        w, h = self.p(self.w), self.p(self.h)
        x, y = max(0, min(self.sw - w, x)), max(0, min(self.sh - h, y))
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self.anchor = x + w, y + h

    def hit(self, e):
        for x, y, w, h, callback in reversed(self.targets):
            if self.p(x) <= e.x < self.p(x + w) and self.p(y) <= e.y < self.p(y + h):
                return callback
        return None

    def hover(self, e):
        self.canvas.configure(cursor="hand2" if self.hit(e) else ("fleur" if e.y < self.p(52) else "arrow"))

    def recall(self, _event):
        if not self.tab and not self.hearing and self.w == 58 and (self.chat.turns or self.chat.notice):
            self.show_reply = True
            if self.hide_timer:
                self.root.after_cancel(self.hide_timer)
            self.hide_timer = self.root.after(6500, self.hide_reply)
            self.resize()
            self.draw()

    def press(self, e):
        self.drag_from = e.x_root, e.y_root, self.root.winfo_x(), self.root.winfo_y()
        self.dragged = False
        self.can_drag = not self.tab or (e.y < self.p(50) and not self.hit(e))

    def drag(self, e):
        if not self.drag_from or not self.can_drag:
            return
        x, y, left, top = self.drag_from
        dx, dy = e.x_root - x, e.y_root - y
        if abs(dx) + abs(dy) > self.p(4):
            self.dragged = True
            self.position(left + dx, top + dy)
            if self.tab:
                self.orb_anchor = self.anchor

    def release(self, e):
        if self.drag_from and not self.dragged:
            callback = self.hit(e)
            if callback:
                callback()
        self.drag_from = None

    def escape(self, _event=None):
        if self.voice_setup:
            self.voice_setup.back()
        elif self.chat.active:
            self.stop()
        else:
            self.layout()

    def submit(self, _event=None):
        text = self.entry.get().strip()
        if not text or self.chat.active:
            return
        if not self.ready:
            self.chat.notice = "本机服务未连接，请稍后重试。"
        elif not self.preview and self.send(text) is False:
            # The socket may close between the last UI update and Enter.
            self.ready = False
            self.chat.notice = "连接已断开，文字已保留，请重连后发送。"
        else:
            self.chat.begin(text)
            self.entry.delete(0, "end")
            if self.preview:
                self.send(text)
        self.draw()

    def receive(self, kind, value):
        if kind == "update_progress":
            self.update_status = value
            if self.tab == "设置" and self.page == "通用":
                self.draw()
            return
        if kind == "update_download":
            self.checking = False
            self.update_status, self.downloaded = value
            self.draw()
            return
        if kind == "update_result":
            self.checking = False
            self.update_status, tag = value
            if tag or self.update_status == "已是最新版本":
                if tag != self.new_version:
                    self.downloaded = None
                self.new_version = tag
            self.draw()
            return
        if kind == "level":
            if self.live:
                self.wave.envelope.update(value, time.monotonic())
            return
        if kind == "hearing":
            self.set_hearing(bool(value))
            return
        if self.hearing and (
            kind == "error"
            or (kind == "task.updated" and value.get("state") == "active")
            or (kind == "status" and value in ("Offline", "Paused"))
        ):
            self.set_hearing(False)
        if kind == "config":
            if self.tab != "设置":
                self.set_config(value)
            return
        if kind == "saved":
            self.saving = False
            self.tip = value
            for key in ("token", "asr_api_key"):
                self.vars[key].set("")
        if kind == "connected":
            self.ready = True
            self.chat.notice = ""
        elif kind == "status" and value == "Offline":
            self.ready = False
            self.standby = False
            self.set_live(False)
        was_busy = bool(self.chat.active)
        self.chat.receive(kind, value)
        if self.tab == "设置" and kind not in ("saved", "connected") and was_busy == bool(self.chat.active):
            return
        if not self.tab and (was_busy != bool(self.chat.active) or kind in ("say", "error")):
            self.show_reply = True
            if self.hide_timer:
                self.root.after_cancel(self.hide_timer)
            self.hide_timer = self.root.after(6500, self.hide_reply)
            if not self.live:
                self.resize()
        self.draw()

    def set_hearing(self, active):
        active = active and self.live and self.ready
        if self.hearing != active:
            self.hearing = active
            if self.tab == "对话":
                self.draw()

    def hide_reply(self):
        self.hide_timer = None
        self.show_reply = False
        if not self.tab and not self.chat.active:
            self.resize()
            self.draw()

    def box(self, x, y, w, h, color, r=10, border=""):
        a, b = x + w, y + h
        pts = (
            x + r,
            y,
            a - r,
            y,
            a,
            y,
            a,
            y + r,
            a,
            b - r,
            a,
            b,
            a - r,
            b,
            x + r,
            b,
            x,
            b,
            x,
            b - r,
            x,
            y + r,
            x,
            y,
        )
        self.canvas.create_polygon(
            *map(self.p, pts),
            smooth=True,
            splinesteps=18,
            fill=color,
            outline=border,
            width=max(1, self.p(1)),
        )

    def text(self, x, y, msg, color=WHITE, size=13, bold=False, anchor="w", limit=None):
        font = self.fonts[size, bold]
        if limit:
            msg = " ".join(msg.split())[:300]
            if font.measure(msg) > self.p(limit):
                lo, hi = 0, len(msg)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if font.measure(msg[:mid] + "…") <= self.p(limit):
                        lo = mid
                    else:
                        hi = mid - 1
                msg = msg[:lo] + "…"
        self.canvas.create_text(self.p(x), self.p(y), text=msg, fill=color, anchor=anchor, font=font)

    def logo(self, x, y):
        for points, color in [
            ((0, 11, 31, 0, 13, 16), "#B6C5FF"),
            ((13, 16, 31, 0, 19, 28), AQUA),
            ((9, 16, 11, 23, 14, 19), "#7289ED"),
        ]:
            self.canvas.create_polygon(
                *[self.p(n + (x if i % 2 == 0 else y)) for i, n in enumerate(points)], fill=color
            )

    def orb(self, x):
        from PIL import ImageTk

        p = self.p
        item = self.canvas.create_image(p(x + 29), p(29))

        def flow():
            if self.live or self.tab or self.wave.moving:
                return
            frame = orb_image(min(116, p(58)), time.monotonic())
            if frame.width != p(58):
                frame = frame.resize((p(58), p(58)))
            self.orb_photo = ImageTk.PhotoImage(frame, master=self.root)
            self.canvas.itemconfigure(item, image=self.orb_photo)
            self.orb_timer = self.root.after(48, flow)

        flow()
        if not self.ready or self.preview or self.standby:
            self.canvas.create_oval(
                p(x + 43),
                p(42),
                p(x + 54),
                p(53),
                fill=LILAC if self.preview else AQUA if self.standby else RED,
                outline=BG,
                width=p(1),
            )

    def button(self, x, y, w, h, title, fn, color=WHITE, bg=CARD):
        self.box(x, y, w, h, bg, min(10, h // 2))
        self.text(x + w / 2, y + h / 2, title, color, 13, True, "center")
        self.targets.append((x, y, w, h, fn))

    def draw(self):
        c, p = self.canvas, self.p
        if self.orb_timer is not None:
            self.root.after_cancel(self.orb_timer)
            self.orb_timer = None
        stage, latest, color = self.chat.summary()
        busy = bool(self.chat.active)
        if self.live:
            notice = (stage if busy else latest) if not self.tab and (busy or self.show_reply) else ""
            self.wave.message(notice, busy)
        if not self.tab and (self.live or self.wave.moving):
            return
        c.delete("all")
        self.targets = []
        for control in self.fields.values():
            control.place_forget()
        if not self.tab:
            self.entry.place_forget()
            self.body.place_forget()
            orb_x = self.w - 58 if self.side == "left" else 0
            self.orb(orb_x)
            self.targets.append((orb_x, 0, 58, 58, self.open_mic))
            if self.w > 58:
                x = 1 if self.side == "left" else 65
                self.box(x, 2, 215, 54, BG, 16, EDGE)
                edge = x + 214 if self.side == "left" else x + 1
                tip = edge + (7 if self.side == "left" else -7)
                c.create_polygon(p(edge), p(23), p(tip), p(30), p(edge), p(37), fill=BG)
                self.text(x + 14, 17, stage, color, 11, True, limit=145)
                self.text(x + 14, 37, latest, WHITE, 14, True, limit=140 if busy else 188)
                if busy:
                    self.button(x + 161, 12, 45, 34, "停止", self.stop, RED, "#402836")
            return
        self.box(1, 1, self.w - 2, self.h - 2, BG, 21, EDGE)
        self.logo(17, 15)
        self.text(58, 27, "MiniSkydive", WHITE, 16, True)
        status = (
            "离线预览"
            if self.preview
            else ("未连接" if not self.ready else ("麦克风已开" if self.live else "麦克风已关"))
        )
        if self.voice_setup:
            status = "正在录音" if self.voice_setup.started is not None else "语音指令已暂停"
            self.text(304, 27, status, AQUA, 12, False, "e")
        elif self.ready and self.mute and (self.standby or self.live):
            self.text(227, 27, "唤醒待机" if self.standby else "对话中", AQUA, 12, False, "e")
            self.button(235, 12, 76, 30, "关麦", self.mute, RED)
        else:
            self.text(304, 27, status, AQUA if self.preview or self.live else MUTED, 12, False, "e")
        self.button(319, 12, 34, 30, "—", self.layout, MUTED)
        for i, name in enumerate(("对话", "历史", "设置")):
            x = 17 + i * 68
            self.text(x + 22, 72, name, WHITE if self.tab == name else MUTED, 14, True, "center")
            self.targets.append((x - 6, 52, 60, 38, lambda n=name: self.layout(n)))
            if name == self.tab:
                self.box(x + 6, 89, 32, 3, AQUA, 1)
        if busy and self.tab != "对话":
            self.button(286, 56, 66, 29, "停止", self.stop, RED, "#402836")
        elif self.update_callback and not self.preview and not self.voice_setup:
            self.button(244, 56, 108, 29, "发现新版本" if self.new_version else "检查更新",
                        self.show_updates, AQUA if self.new_version else LILAC)
        if self.tab == "设置":
            self.body.place_forget()
            self.entry.place_forget()
            self.draw_settings()
            return
        self.body.place(x=p(20), y=p(108), width=p(328), height=p(228 if self.tab == "对话" else 260))
        self.fill_body()
        if self.tab == "历史":
            self.entry.place_forget()
            if self.selected:
                self.button(18, 381, 84, 32, "返回列表", self.back, MUTED)
                self.button(234, 381, 116, 32, "填入对话框", self.reuse, BG, AQUA)
            else:
                self.text(20, 398, "仅保留本次打开后的最近 50 轮", MUTED, 12)
            return
        if self.hearing:
            self.text(20, 353, "正在听", AQUA, 13, True)
        else:
            self.text(
                20,
                353,
                ("●  " + stage) if self.chat.turns or self.chat.notice else "Enter 发送",
                color,
                12,
                limit=224,
            )
        self.box(15, 374, 338, 42, CARD, 13, EDGE)
        self.entry.place(x=p(27), y=p(381), width=p(245), height=p(28))
        if busy:
            self.button(280, 379, 67, 32, "停止", self.stop, RED, "#492C39")
        else:
            self.button(280, 379, 67, 32, "发送", self.submit, BG, AQUA)

    def set_config(self, data):
        for key in ("url", "model", "dialect", "asr_mode", "device_target", "virtual_cursor",
                    "thinking_mode", "capture_max_edge", "capture_jpeg_quality", "wake_word", "auto_update_check"):
            if key in data:
                value = data[key]
                self.vars[key].set(str(int(value)) if isinstance(value, bool) else value)

    def choose(self, key, value):
        self.tip = ""
        if key == "page":
            self.page = value
            if value == "技能":
                self.reload_skills()
                return
        elif key == "sound":
            self.chat.sound = value == "1"
        else:
            if key == "dialect" and self.vars[key].get() != value:
                defaults = {
                    "deepseek": ("http://127.0.0.1:8000/v1", "your-vision-model"),
                    "openai_realtime": ("wss://api.openai.com/v1/realtime", "gpt-4o-realtime-preview"),
                    "gemini_live": (
                        "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent",
                        "gemini-2.0-flash-live-001",
                    ),
                }
                for i, name in enumerate(("url", "model")):
                    if self.vars[name].get() in ("", *(pair[i] for pair in defaults.values())):
                        self.vars[name].set(defaults[value][i])
            self.vars[key].set(value)
        self.draw()

    def options(self, y, key, choices, x=18, width=332):
        current = (
            self.page
            if key == "page"
            else str(int(self.chat.sound))
            if key == "sound"
            else self.vars[key].get()
        )
        segment = (width + 4) / len(choices)
        for i, (value, title) in enumerate(choices):
            active = current == value
            self.button(
                x + i * segment,
                y,
                segment - 4,
                30,
                title,
                lambda v=value: self.choose(key, v),
                AQUA if active else MUTED,
                "#203F49" if active else CARD,
            )

    def save(self):
        if self.saving:
            return
        data = {k: v.get().strip() for k, v in self.vars.items()}
        data["virtual_cursor"] = data["virtual_cursor"] == "1"
        data["wake_word"] = data["wake_word"] == "1" and self.wake_supported()
        data["auto_update_check"] = data["auto_update_check"] == "1"
        data["completion_sound"] = self.chat.sound
        for key, low, high, label in (
            ("capture_max_edge", 640, 3840, "截图长边"),
            ("capture_jpeg_quality", 30, 95, "JPEG 质量"),
        ):
            try:
                value = int(data[key])
                if not low <= value <= high:
                    raise ValueError
                data[key] = value
            except ValueError:
                self.page = "画面"
                self.tip = f"{label}请填 {low}–{high} 的整数"
                self.draw()
                return
        if data["asr_mode"] == "local":
            data["asr_api_key"] = ""
        if not data["url"] or not data["model"]:
            self.page = "模型"
            self.tip = "请填写接口地址和模型名称"
        elif self.preview:
            self.receive("saved", "仅本次预览生效")
        else:
            self.saving = True
            self.tip = "正在保存…"
            self.settings(data)
        self.draw()

    def wake_supported(self):
        return (self.vars["asr_mode"].get() == "local"
                and self.vars["dialect"].get() not in ("openai_realtime", "gemini_live"))

    def reload_skills(self):
        from skydive_agent.windows_skills import discover
        self.skills, self.skill_errors = discover()
        self.skill_page = min(self.skill_page, max(0, (len(self.skills) - 1) // 3))
        self.draw()

    def open_skills(self, examples=False):
        import os
        from skydive_agent.windows_skills import bundled, home
        try:
            folder = bundled() if examples else home() / "skills"
            if not examples:
                folder.mkdir(exist_ok=True, parents=True)
            os.startfile(folder)
        except OSError:
            self.tip = "无法打开技能目录"
            self.draw()

    def toggle_skill(self, skill):
        from tkinter import messagebox
        from skydive_agent.windows_skills import toggle
        spec = skill.manifest
        if not skill.enabled:
            inputs = []
            if "$input" in spec.arguments.values():
                inputs.append("指令文本")
            if spec.screen:
                inputs.append("主屏幕截图")
            notice = "、".join(inputs) or "固定参数"
            extra = "会将候选段落和请求发送给已配置的模型，可能产生费用。\n" if spec.output == "translate" else ""
            if not messagebox.askyesno(
                "启用本地 MCP 技能", f"{spec.name} · {spec.tool}\n{skill.folder / spec.command}\n"
                f"触发词：{'、'.join(spec.prefixes)}\n传入：{notice}\n{extra}\n"
                "技能是以当前用户权限运行的本地程序，可自行读写文件和联网。请仅启用已审查且可信的代码。",
                parent=self.root, default="no",
            ):
                return
        try:
            toggle(skill)
            self.tip = "已停用" if skill.enabled else "已启用，可在对话中使用"
        except OSError:
            self.tip = "未能保存技能状态"
        self.reload_skills()

    def draw_skills(self):
        def move(delta):
            self.skill_page += delta
            self.draw()

        first = 3 * self.skill_page
        self.text(19, 158, "MCP 技能", WHITE, 14, True)
        self.button(112, 144, 64, 28, "示例", lambda: self.open_skills(True), LILAC)
        self.button(183, 144, 102, 28, "技能目录", self.open_skills, LILAC)
        self.button(292, 144, 58, 28, "刷新", self.reload_skills, AQUA)
        for index, item in enumerate(self.skills[first:first + 3]):
            y = 182 + 57 * index
            spec = item.manifest
            self.box(18, y, 332, 51, CARD, 10)
            self.text(29, y + 15, spec.name, WHITE, 13, True, limit=226)
            mode = "截图 + 模型" if spec.output == "translate" and spec.screen else (
                "含截图" if spec.screen else "文本")
            self.text(29, y + 35, f"{spec.prefixes[0]}  ·  {mode}", MUTED, 12, limit=223)
            self.button(264, y + 11, 77, 29, "停用" if item.enabled else "启用",
                        lambda s=item: self.toggle_skill(s), BG, LILAC if item.enabled else AQUA)
        if self.skill_errors:
            self.text(19, 367, "清单无效 · " + self.skill_errors[0], RED, 12, limit=214)
        else:
            self.text(19, 367, f"共 {len(self.skills)} 项 · 点启用前核对来源", MUTED, 12)
        if first:
            self.button(240, 353, 51, 28, "上页", lambda: move(-1))
        if first + 3 < len(self.skills):
            self.button(299, 353, 51, 28, "下页", lambda: move(1))
        self.text(19, 399, self.tip or "按触发词调用，开关即时生效", MUTED, 12, limit=324)

    def open_voice_setup(self):
        if __package__:
            from .voiceprint_setup import VoiceSetup
        else:
            from voiceprint_setup import VoiceSetup
        self.voice_setup = VoiceSetup(self, self.voice_profile)
        self.mute()
        self.draw()

    def draw_settings(self):
        if self.voice_setup:
            self.voice_setup.draw()
            return
        if self.preview:
            self.options(105, "page", [(n, n) for n in ("模型", "语音与控制", "画面", "通用")])
        else:
            x = 18
            for name, width in (("模型", 56), ("语音与控制", 92), ("画面", 56), ("技能", 56), ("通用", 56)):
                active = self.page == name
                self.button(x, 105, width, 30, name, lambda n=name: self.choose("page", n),
                            AQUA if active else MUTED, "#203F49" if active else CARD)
                x += width + 4
        if self.page == "技能":
            self.draw_skills()
            return

        def field(y, label, key):
            self.text(20, y, label, MUTED, 12)
            height = 29 if self.page == "模型" else 33
            self.box(18, y + 12, 332, height, CARD, 9, EDGE)
            self.fields[key].place(x=self.p(27), y=self.p(y + 15), width=self.p(313), height=self.p(height - 6))

        if self.page == "模型":
            self.options(
                141,
                "dialect",
                [
                    ("deepseek", "视觉 HTTP"),
                    ("openai_realtime", "OpenAI 实时"),
                    ("gemini_live", "Gemini 实时"),
                ],
            )
            self.text(20, 193, "思考模式", WHITE, 13)
            if self.vars["dialect"].get() in ("openai_realtime", "gemini_live"):
                self.text(105, 193, "实时协议不支持此设置", MUTED, 12)
            else:
                self.options(178, "thinking_mode", [("auto", "自动"), ("on", "开启"), ("off", "关闭")], 101, 249)
            field(221, "接口地址（HTTP 或 WebSocket）", "url")
            field(276, "模型名称 / ID", "model")
            field(
                331, "预览请勿填写真实密钥" if self.preview else "API 密钥（留空沿用，本机明文保存）", "token"
            )
        elif self.page == "画面":
            field(166, "截图长边（640–3840 像素）", "capture_max_edge")
            field(237, "JPEG 质量（30–95）", "capture_jpeg_quality")
            self.text(20, 318, "降低分辨率或画质可减少传输量。", MUTED, 13)
        elif self.page == "语音与控制":
            self.text(20, 160, "语音识别", MUTED, 12)
            if self.voice_profile:
                bound = self.voice_profile.path.exists()
                self.button(173, 141, 177, 31, "只听我的声音 · 已启用" if bound else "只听我的声音 · 绑定",
                            self.open_voice_setup, AQUA if bound else LILAC)
            self.options(175, "asr_mode", [("local", "本地识别"), ("http", "远程接口")])
            if self.vars["asr_mode"].get() == "http":
                field(
                    226, "远程识别密钥（可选）" if not self.preview else "预览请勿填写真实密钥", "asr_api_key"
                )
            elif self.wake_supported():
                self.text(20, 232, "唤醒词「你好，奶龙」", WHITE, 13)
                self.options(217, "wake_word", [("1", "开启"), ("0", "关闭")], 181, 169)
                self.text(20, 262, "开启后悬浮球会用麦克风本地待机，唤醒后可连续说。", MUTED, 12)
            else:
                self.text(20, 236, "实时语音协议不支持本地唤醒词。", MUTED, 13)
            self.text(20, 299, "控制目标", WHITE, 13)
            self.options(284, "device_target", [("windows", "Windows"), ("android", "安卓 ADB")], 126, 224)
            self.text(20, 345, "虚拟光标", WHITE, 13)
            self.options(330, "virtual_cursor", [("1", "开启"), ("0", "关闭")], 126, 224)
        else:
            self.text(20, 169, "完成提示音", WHITE, 13)
            self.options(154, "sound", [("1", "开启"), ("0", "关闭")], 126, 224)
            if self.preview:
                self.text(20, 220, "离线预览不会操作电脑或保存密钥。", MUTED, 13)
                self.text(20, 247, "发送「失败」可查看失败提示。", MUTED, 13)
            else:
                self.text(20, 206, "启动时检查更新", WHITE, 13)
                self.options(191, "auto_update_check", [("1", "开启"), ("0", "关闭")], 150, 200)
                status = self.update_status if self.new_version else f"v{self.version}  {self.update_status}"
                self.text(20, 244, status, MUTED, 12, limit=208)
                if self.new_version:
                    title = "安装并重启" if self.install_update else "打开下载目录"
                    if self.checking:
                        self.text(291, 244, self.new_version, AQUA, 13, True, "center")
                    else:
                        self.button(232, 229, 118, 30, title if self.downloaded else "下载更新",
                                    self.start_update, BG, AQUA)
                else:
                    self.button(232, 229, 118, 30, "检查更新", self.check_updates, AQUA)
                self.button(18, 273, 158, 34, "打开网页控制台", self.mirror, LILAC)
                if self.restart:
                    self.button(186, 273, 164, 34, "以管理员身份重启", self.restart, LILAC)
            self.button(18, 319, 332, 38, "退出预览" if self.preview else "退出 MiniSkydive", self.close, RED)
        self.text(
            19,
            394,
            self.tip or ("离线预览，不写入配置" if self.preview else "修改后请保存"),
            MUTED,
            12,
            limit=200,
        )
        self.button(227, 377, 123, 34, "保存并应用", self.save, BG, AQUA)

    def back(self):
        self.selected = None
        self.draw()

    def show_turn(self, turn):
        self.selected = turn
        self.draw()

    def reuse(self):
        prompt = self.selected.prompt
        self.layout("对话")
        self.entry.delete(0, "end")
        self.entry.insert(0, prompt)

    def fill_body(self):
        b = self.body
        b.configure(state="normal")
        b.delete("1.0", "end")

        def line(msg, *tags):
            b.insert("end", msg + "\n", tags)

        if self.tab == "历史" and not self.selected:
            if not self.chat.turns:
                line("暂无历史记录", "heading", "space")
                line("提交第一条指令后，可以在这里回看。", "detail")
            for i, t in enumerate(reversed(self.chat.turns)):
                tag = f"turn{i}"
                line(f"{t.stamp}    {t.result or '执行中'}", "time", tag)
                line(" ".join(t.prompt.split())[:60] + "   ›", "heading", tag, "space")
                b.tag_bind(tag, "<Button-1>", lambda e, turn=t: self.show_turn(turn))
                b.tag_bind(tag, "<Enter>", lambda e: b.configure(cursor="hand2"))
                b.tag_bind(tag, "<Leave>", lambda e: b.configure(cursor="arrow"))
            b.yview_moveto(0)
        else:
            if not self.chat.turns and not self.chat.notice:
                line("今天想做什么？", "heading", "space")
                line("输入中文指令，按 Enter 发送。", "detail", "gap")
                if self.preview:
                    line("试试「整理今天的待办」", "ai", "space")
                    line("仅演示交互，不会操作你的电脑。", "detail")
            for t in [self.selected] if self.selected else self.chat.turns[-8:]:
                line(f"你   {t.stamp}", "user", "gap")
                line(t.prompt, "usertext", "space")
                if t.actions:
                    line(" → ".join(t.actions[-4:]), "detail", "gap")
                line(
                    "MiniSkydive   " + (t.result or self.chat.phase),
                    "failed" if t.result == "未完成" else "ai",
                    "gap",
                )
                for reply in t.replies:
                    line(reply, "space")
                if t.result and (not t.replies or t.result != "已完成"):
                    line(t.latest, "space")
                if t.detail:
                    line(t.detail, "detail", "space")
            if self.chat.notice and not self.selected:
                line(self.chat.notice, "ai", "space")
            b.yview_moveto(0 if self.selected else 1)
        b.configure(state="disabled")


class Preview:
    """Scripted UI events only. No backend, credentials, screen or input devices."""

    def __init__(self, root):
        self.root = root
        self.pending = []
        self.view = Companion(root, send=self.submit, stop=self.stop, close=root.destroy, preview=True)

    def submit(self, text):
        failed = text in ("失败", "没听清", "错误")
        self.view.receive("action", "分析指令")
        self.pending = [
            self.root.after(1150, lambda: self.view.receive("action", "整理内容")),
            self.root.after(2550, lambda: self.complete(failed)),
        ]

    def complete(self, failed):
        self.pending.clear()
        if not failed:
            text = self.view.chat.active.prompt
            if "待办" in text:
                reply = "建议先处理今天到期的事项。"
            else:
                reply = "收到，已完成演示。"
            self.view.receive("say", reply)
        self.view.receive("task.outcome", {"task_id": "", "outcome": "error" if failed else "completed"})

    def stop(self):
        for handle in self.pending:
            self.root.after_cancel(handle)
        self.pending.clear()
        self.view.receive("task.outcome", {"task_id": "", "outcome": "cancelled"})


def preview_root():
    import tkinter as tk

    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    root.title("MiniSkydive Preview")
    return root


if __name__ == "__main__":
    window = preview_root()
    Preview(window)
    window.mainloop()
