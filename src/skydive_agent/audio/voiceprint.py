"""Opt-in speaker verification at the Windows microphone boundary, before transport."""

from __future__ import annotations

import asyncio
import ctypes as ct
import hashlib
import os
from pathlib import Path
import tempfile
import http.client
import urllib.request

import numpy as np

from skydive_agent.api.skydive_session import resample_pcm16
from skydive_agent.audio.vad import SileroVAD
from skydive_agent.config import VADConfig

MODEL = "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"
URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/" + MODEL
SHA256 = "f1ee61be04000b50392a63442e5dd9feaea7e81dddd494d3647cf1c3d88a1498"
MODEL_SIZE = 39593762
RATE = 16000
THRESHOLD = 0.48
SAMPLES = 3
ENDPOINT_MS = 512


class VoiceError(Exception):
    """Safe, localised message suitable for the panel."""


def checked(path):
    if not path.is_file() or path.stat().st_size != MODEL_SIZE:
        return False
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == SHA256


def _download(cancel, out):
    try:
        response = urllib.request.urlopen(URL, timeout=30)
    except (OSError, http.client.HTTPException) as exc:
        raise VoiceError("无法连接模型下载站，请检查网络或放入离线模型。") from exc
    with response:
        while not cancel.is_set():
            try:
                chunk = response.read(128 * 1024)
            except (OSError, http.client.HTTPException) as exc:
                raise VoiceError("模型下载中断，请重试。") from exc
            if not chunk:
                break
            out.write(chunk)
            if out.tell() > MODEL_SIZE:
                break


def prepare_model(path, cancel):
    if checked(path) or cancel.is_set():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
    try:
        with temp.open("wb") as out:
            _download(cancel, out)
        if cancel.is_set():
            return
        if not checked(temp):
            raise VoiceError("模型校验失败，请重新下载。")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _protect(data: bytes, *, decrypt=False) -> bytes:
    """Use the current Windows account's DPAPI key. Never fall back to plaintext."""

    class Blob(ct.Structure):
        _fields_ = [("size", ct.c_uint32), ("ptr", ct.c_void_p)]

    crypt = ct.WinDLL("crypt32", use_last_error=True)
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    buf = ct.create_string_buffer(data)
    source = Blob(len(data), ct.addressof(buf))
    result = Blob()
    if not fn(ct.byref(source), None, None, None, None, 1, ct.byref(result)):
        raise ct.WinError(ct.get_last_error())
    try:
        return ct.string_at(result.ptr, result.size)
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(result.ptr))


def unit(values):
    v = np.asarray(values, dtype="<f4")
    norm = np.linalg.norm(v)
    if v.shape != (512,) or not np.isfinite(norm) or norm < 1e-6:
        raise VoiceError("无法读取声纹，请重新录入。")
    return v / norm


class Profile:
    def __init__(self, directory: Path, offline_dir: Path | None = None):
        self.path = directory / "voiceprint.dat"
        self.model = directory / "models" / MODEL
        self.offline = offline_dir / MODEL if offline_dir else None
        self.recording = directory / "voiceprint.recording"

    def model_path(self):
        """Prefer a verified offline copy for both enrollment and live verification."""
        if self.offline is not None:
            try:
                if checked(self.offline):
                    return self.offline
            except OSError as exc:
                if not checked(self.model):
                    raise VoiceError("无法读取离线模型，请检查文件权限。") from exc
        return self.model

    def revision(self):
        try:
            stat = self.path.stat()
        except FileNotFoundError:
            return None
        return stat.st_ino, stat.st_mtime_ns

    def load(self):
        data = _protect(self.path.read_bytes(), decrypt=True)
        if not data.startswith(b"MSVP1"):
            raise VoiceError("声纹版本不匹配，请重新录入。")
        return unit(np.frombuffer(data[5:], dtype="<f4"))

    def save(self, vectors):
        if len(vectors) != SAMPLES:
            raise VoiceError("请完成三次录入。")
        vectors = [unit(v) for v in vectors]
        for i, v in enumerate(vectors):
            check_sample(vectors[:i], v)
        center = unit(np.mean(vectors, axis=0))
        encrypted = _protect(b"MSVP1" + center.tobytes())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as f:
            temp = Path(f.name)
        try:
            temp.write_bytes(encrypted)
            os.replace(temp, self.path)
        finally:
            temp.unlink(missing_ok=True)


def check_sample(previous, vector):
    if any(float(v @ vector) < 0.40 for v in previous):
        raise VoiceError("声音与前面不一致，请独自重读本句。")


def detector():
    return SileroVAD(
        VADConfig(speech_dbfs=-50, start_ms=64, hangover_ms=ENDPOINT_MS, streaming_partial=False)
    )


class Speaker:
    def __init__(self, path):
        import sherpa_onnx as sherpa

        if not checked(path):
            raise VoiceError("声纹模型缺失或损坏，请在设置中重新录入。")
        cfg = sherpa.SpeakerEmbeddingExtractorConfig(model=str(path), num_threads=2, provider="cpu")
        if not cfg.validate():
            raise VoiceError("声纹模型无法加载。")
        self.extractor = sherpa.SpeakerEmbeddingExtractor(cfg)

    def embed(self, pcm):
        stream = self.extractor.create_stream()
        stream.accept_waveform(RATE, np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768)
        stream.input_finished()
        if not self.extractor.is_ready(stream):
            raise VoiceError("语音太短，请再说一遍。")
        return unit(self.extractor.compute(stream))

    def sample(self, pcm):
        vad = detector()
        events = vad.feed(pcm + bytes(RATE * 2))
        speech = b"".join(trim(e.pcm) for e in events if e.kind == "speech_end")
        if len(speech) < RATE * 2 * 1.5:
            raise VoiceError("没听清，请靠近麦克风完整读出句子。")
        return speech

    def enroll(self, pcm):
        return self.embed(self.sample(pcm))

    def matches(self, pcm, center):
        # Check overlapping portions so a longer utterance cannot rely solely on
        # the first speaker. This is not source separation or replay detection.
        if len(pcm) < RATE * 2 * 0.55:
            return False
        width = min(len(pcm), RATE * 2 * 2)
        starts = list(range(0, len(pcm) - width, width // 2)) + [len(pcm) - width]
        return all(float(self.embed(pcm[i : i + width]) @ center) >= THRESHOLD for i in starts)


def trim(pcm):
    return pcm[: -(ENDPOINT_MS * RATE * 2 // 1000)]


class VoiceGate:
    """One instance per input stream. Discard pending speech on any mode change."""

    def __init__(self, profile):
        self.profile = profile
        self.revision = None
        self.speaker = self.vad = None
        self.elapsed = 0

    def _load(self):
        self.center = self.profile.load()
        self.speaker = Speaker(self.profile.model_path())
        self.vad = detector()

    async def feed(self, pcm24):
        if self.profile.recording.exists():
            if self.vad is not None:
                self.vad.reset()
            return b""
        revision = self.profile.revision()
        if revision != self.revision:
            if revision is not None:
                await asyncio.to_thread(self._load)
            self.revision = revision
            self.elapsed = 0
        if revision is None:
            return pcm24
        for event in self.vad.feed(resample_pcm16(pcm24, 24000, RATE)):
            if event.kind == "speech_start":
                self.elapsed = event.duration_ms
            elif event.kind == "speech_chunk":
                # Bound memory for continuous noise and reject overlong segments.
                self.elapsed += event.duration_ms
                if self.elapsed > 30000:
                    self.vad.reset()
            elif event.kind == "speech_end":
                speech = trim(event.pcm)
                if await asyncio.to_thread(self.speaker.matches, speech, self.center):
                    if self.profile.revision() == revision and not self.profile.recording.exists():
                        # Use fresh silence for server-side endpointing.
                        return resample_pcm16(speech, RATE, 24000) + bytes(24000 * 2 * 4 // 5)
        return b""
