"""In-panel enrollment. Audio is recorded only after a click, never via the network."""

from __future__ import annotations

import os
import queue
import threading
import time

from skydive_agent.audio.voiceprint import (
    Profile,
    Speaker,
    VoiceError,
    prepare_model,
    check_sample,
    resample_pcm16,
    RATE,
    SAMPLES,
)

if __package__:
    from .companion import AQUA, BG, CARD, EDGE, LILAC, MUTED, RED, WHITE
else:
    from companion import AQUA, BG, CARD, EDGE, LILAC, MUTED, RED, WHITE

PHRASES = (
    "今天的天气很好，我想出去散散步。",
    "请帮我整理一下明天的工作安排。",
    "你好奶龙，帮我看看屏幕上的内容。",
)
SECONDS = 6


def record(profile, stop, events):
    import sounddevice as sd

    # Windows removes the marker even on process exit. Other updated clients
    # skip their normal audio path while a sample is being taken.
    profile.recording.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(profile.recording, os.O_CREAT | os.O_EXCL | os.O_TEMPORARY | os.O_RDWR)
    try:
        if stop.wait(0.25):
            return None
        rate = int(sd.query_devices(kind="input")["default_samplerate"])
        step = int(rate * 0.05)
        data = bytearray()
        with sd.RawInputStream(samplerate=rate, channels=1, dtype="int16", blocksize=step) as mic:
            events.put(("recording", time.monotonic()))
            for _ in range(20 * SECONDS):
                if stop.is_set():
                    return None
                block, overflow = mic.read(step)
                if overflow:
                    raise VoiceError("录音中断，请重新录制本句。")
                data.extend(bytes(block))
        events.put(("status", "正在本机比对…"))
        return resample_pcm16(bytes(data), rate, RATE)
    finally:
        os.close(fd)


class VoiceSetup:
    def __init__(self, view, profile: Profile):
        self.view, self.profile = view, profile
        self.cancel = threading.Event()
        self.events = queue.Queue()
        self.vectors = []
        self.speaker = None
        self.busy = self.confirm = self.testing = False
        self.started = None
        self.message = ""
        self.bound = profile.path.exists()

    def close(self):
        self.cancel.set()
        self.vectors.clear()
        self.view.voice_setup = None

    def back(self):
        self.close()
        self.view.draw()

    def delete(self):
        if not self.confirm:
            self.confirm = True
            self.message = "删除后将接受所有人的语音指令。"
        else:
            try:
                self.profile.path.unlink(missing_ok=True)
                self.bound = self.confirm = False
                self.message = "声纹已删除。"
            except OSError:
                self.message = "无法删除声纹，请检查文件权限。"
        self.view.draw()

    def start(self, test=False):
        if self.busy:
            return
        self.confirm = False
        self.busy = True
        self.testing = test
        self.message = "正在准备模型…"
        self.view.draw()
        threading.Thread(target=self._worker, args=(test,), daemon=True).start()
        self.view.root.after(50, self.poll)

    def _worker(self, test):
        try:
            if self.speaker is None:
                try:
                    model = self.profile.model_path()
                    if model == self.profile.model:
                        if not model.is_file():
                            self.events.put(("status", "正在下载声纹模型（约 38 MB）…"))
                        prepare_model(model, self.cancel)
                except OSError as exc:
                    raise VoiceError("声纹模型读写失败，请检查本地权限和磁盘空间。") from exc
                if self.cancel.is_set():
                    return
                try:
                    self.speaker = Speaker(model)
                except Exception as exc:
                    raise VoiceError("无法加载声纹模型，请检查本地模型和运行环境。") from exc
            self.events.put(("status", "正在准备麦克风…"))
            try:
                pcm = record(self.profile, self.cancel, self.events)
            except FileExistsError:
                raise VoiceError("另一个窗口正在录入，请稍后重试。") from None
            except VoiceError:
                raise
            except Exception:
                raise VoiceError("录音失败，请检查麦克风和权限。") from None
            if not pcm or self.cancel.is_set():
                return
            if test:
                passed = self.speaker.matches(self.speaker.sample(pcm), self.profile.load())
                self.events.put(("done", "声纹匹配成功。" if passed else "未匹配，请靠近麦克风再试。"))
            else:
                self.events.put(("sample", self.speaker.enroll(pcm)))
        except VoiceError as exc:
            self.events.put(("done", str(exc)))
        except Exception:
            self.events.put(("done", "声纹处理失败，请检查模型或重新录入。"))

    def poll(self):
        if self.cancel.is_set():
            return
        while not self.events.empty():
            kind, value = self.events.get_nowait()
            self.started = None
            if kind == "sample":
                self.busy = False
                try:
                    check_sample(self.vectors, value)
                    if len(self.vectors) + 1 == SAMPLES:
                        self.profile.save([*self.vectors, value])
                        self.vectors.clear()
                        self.bound = True
                        self.message = "绑定成功，已启用只听我的声音。"
                    else:
                        self.vectors.append(value)
                        self.message = "录入成功，继续下一句。"
                except VoiceError as exc:
                    self.message = str(exc)
                except OSError:
                    self.message = "无法保存声纹，请检查本地权限。"
            elif kind == "recording":
                self.started = value
            else:
                self.message = value
                self.busy = kind != "done"
        if self.started is not None:
            remaining = max(0, SECONDS - int(time.monotonic() - self.started))
            self.message = f"正在录音，请朗读上方句子  ·  {remaining} 秒"
        self.view.draw()
        if self.busy:
            self.view.root.after(100, self.poll)

    def panel_state(self):
        """Share only display text and controls with the local WebView."""
        n = len(self.vectors)
        ready = self.bound and not n and (not self.busy or self.testing)
        hint = "点击试说验证，检查声纹是否匹配。" if ready else "点击录入，看到录音提示后自然朗读。"
        return dict(ready=ready, busy=self.busy, confirm=self.confirm, phrase=PHRASES[n],
                    title="试说验证  ·  不执行指令" if ready else f"朗读第 {n + 1} 句  /  共 {SAMPLES} 句",
                    message=self.message or hint, record=f"录入第 {n + 1} 句  ·  {SECONDS} 秒")

    def draw(self):
        v = self.view
        n = len(self.vectors)
        state = self.panel_state()
        v.button(18, 105, 64, 30, "取消" if self.busy or n else "返回", self.back, MUTED)
        v.text(94, 120, "只听我的声音", WHITE, 15, True)
        v.text(348, 120, "已启用" if self.bound else "未绑定", AQUA if self.bound else MUTED, 12, True, "e")
        v.box(18, 151, 332, 108, CARD, 15, EDGE)
        v.text(34, 173, state["title"], LILAC, 12, True)
        v.text(184, 208, state["phrase"], WHITE, 14, True, "center")
        for i in range(SAMPLES):
            v.box(34 + i * 102, 236, 94, 4, AQUA if state["ready"] or i < n else LILAC if i == n else EDGE, 2)
        v.text(184, 281, state["message"], AQUA, 13, False, "center")
        if not self.busy:
            if self.bound and not n:
                v.button(18, 304, 102, 36, "试说验证", lambda: self.start(True), BG, AQUA)
                v.button(126, 304, 108, 36, "重新录入", self.start, LILAC)
                v.button(240, 304, 110, 36, "确认删除" if self.confirm else "删除声纹", self.delete, RED)
            else:
                v.button(18, 304, 332, 36, state["record"], self.start, BG, AQUA)
        else:
            v.button(18, 304, 332, 36, "取消并返回", self.back, RED)
        v.text(19, 364, "仅在本机比对，保存加密声纹，不保存录音。", MUTED, 12)
        v.text(19, 386, "返回后点球开麦，说完一句再识别。", MUTED, 12)
        v.text(19, 407, "录音回放或多人同时说话可能误触发。", MUTED, 12)
