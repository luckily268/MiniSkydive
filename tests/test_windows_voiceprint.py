import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from skydive_agent.audio import voiceprint as vp


def vector(index):
    v = np.zeros(512, dtype="<f4")
    v[index] = 1.0
    return v


def test_enrollment_requires_three_consistent_samples(tmp_path):
    profile = vp.Profile(tmp_path)
    with pytest.raises(vp.VoiceError):
        profile.save([vector(0)])
    with pytest.raises(vp.VoiceError):
        profile.save([vector(0), vector(1), vector(0)])
    for invalid in (np.zeros(512), np.repeat(np.nan, 512), np.ones(16)):
        with pytest.raises(vp.VoiceError):
            vp.unit(invalid)
    assert not profile.path.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI")
def test_encrypted_profile_survives_reopen_and_rejects_corruption(tmp_path):
    profile = vp.Profile(tmp_path)
    profile.save([vector(0)] * 3)
    assert vector(0).tobytes() not in profile.path.read_bytes()
    assert np.allclose(vp.Profile(tmp_path).load(), vector(0))
    profile.path.write_bytes(b"invalid")
    with pytest.raises(OSError):
        asyncio.run(vp.VoiceGate(profile).feed(bytes(1920)))


def test_short_and_mixed_utterances_never_pass():
    speaker = object.__new__(vp.Speaker)
    speaker.embed = Mock(side_effect=[vector(0), vector(1)])
    assert not speaker.matches(bytes(4000), vector(0))
    speaker.embed.assert_not_called()
    assert not speaker.matches(bytes(16000 * 2 * 4), vector(0))
    assert speaker.embed.call_count == 2


def test_no_partial_or_unverified_audio_reaches_transport(tmp_path, monkeypatch):
    profile = vp.Profile(tmp_path)
    pcm = bytes(1920)
    gate = vp.VoiceGate(profile)
    detector = Mock()
    speech = b"\x12\x01" * 16000
    event = SimpleNamespace(kind="speech_end", pcm=speech + bytes(16384))
    detector.feed.side_effect = [
        [SimpleNamespace(kind="speech_start", duration_ms=64)],
        [SimpleNamespace(kind="speech_chunk", duration_ms=32)],
        [event],
        [event],
        [event],
    ]
    speaker = Mock()
    speaker.matches.side_effect = [False, True, True]
    monkeypatch.setattr(vp, "detector", lambda: detector)
    monkeypatch.setattr(vp, "Speaker", lambda path: speaker)
    monkeypatch.setattr(profile, "load", lambda: vector(0))

    async def run():
        assert await gate.feed(pcm) == pcm
        profile.recording.touch()
        assert await gate.feed(pcm) == b""
        profile.recording.unlink()
        profile.path.touch()
        for _ in range(3):
            assert not await gate.feed(pcm)
        assert speaker.matches.call_count == 1
        out = await gate.feed(pcm)
        assert out.startswith(b"\x12\x01") and len(out) == 86400

        def changed(*args):
            profile.path.unlink()
            return True

        speaker.matches.side_effect = changed
        assert not await gate.feed(pcm)
        assert await gate.feed(pcm) == pcm

    asyncio.run(run())


def test_missing_model_fails_closed(tmp_path, monkeypatch):
    profile = vp.Profile(tmp_path)
    profile.path.touch()
    monkeypatch.setattr(profile, "load", lambda: vector(0))
    with pytest.raises(vp.VoiceError):
        asyncio.run(vp.VoiceGate(profile).feed(bytes(1920)))


def test_download_rejects_invalid_model(tmp_path, monkeypatch):
    import io
    import threading

    profile = vp.Profile(tmp_path)
    monkeypatch.setattr(vp.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(b"bad download"))
    with pytest.raises(vp.VoiceError):
        vp.prepare_model(profile.model, threading.Event())
    assert not profile.model.exists()


def test_offline_copy_used_for_both_enrollment_and_live_verification(tmp_path, monkeypatch):
    from windows import voiceprint_setup as setup

    profile = vp.Profile(tmp_path / "user", tmp_path / "offline")
    monkeypatch.setattr(vp, "checked", lambda path: path == profile.offline)
    monkeypatch.setattr(setup, "prepare_model", Mock(side_effect=AssertionError("not needed")))
    monkeypatch.setattr(setup, "record", Mock(return_value=None))
    speaker = Mock()
    monkeypatch.setattr(setup, "Speaker", speaker)
    monkeypatch.setattr(vp, "Speaker", speaker)
    monkeypatch.setattr(vp, "detector", Mock())
    monkeypatch.setattr(profile, "load", lambda: vector(0))
    screen = setup.VoiceSetup(Mock(), profile)
    screen._worker(False)
    setup.prepare_model.assert_not_called()
    setup.record.assert_called_once()
    vp.VoiceGate(profile)._load()
    assert [call.args[0] for call in speaker.call_args_list] == [profile.offline, profile.offline]


def test_offline_copy_invalid_uses_valid_cache_without_network(tmp_path, monkeypatch):
    import threading

    profile = vp.Profile(tmp_path / "user", tmp_path / "offline")
    monkeypatch.setattr(vp, "checked", lambda path: path == profile.model)
    monkeypatch.setattr(vp.urllib.request, "urlopen", Mock(side_effect=AssertionError("offline")))
    assert profile.model_path() == profile.model
    vp.prepare_model(profile.model_path(), threading.Event())


def test_local_permission_error_is_not_a_download_failure(tmp_path, monkeypatch):
    from windows import voiceprint_setup as setup

    screen = setup.VoiceSetup(Mock(), vp.Profile(tmp_path))
    monkeypatch.setattr(setup, "prepare_model", Mock(side_effect=PermissionError()))
    monkeypatch.setattr(setup, "record", Mock())
    screen._worker(False)
    screen.poll()
    assert "读写失败" in screen.message
    setup.record.assert_not_called()


def test_network_failure_cleans_temporary_download(tmp_path, monkeypatch):
    import threading

    profile = vp.Profile(tmp_path)
    monkeypatch.setattr(vp.urllib.request, "urlopen", Mock(side_effect=TimeoutError()))
    with pytest.raises(vp.VoiceError, match="下载站"):
        vp.prepare_model(profile.model, threading.Event())
    assert not list(profile.model.parent.iterdir())


def test_cancel_reenrollment_discards_pending_sample_and_keeps_profile(tmp_path):
    from windows.voiceprint_setup import VoiceSetup

    profile = vp.Profile(tmp_path)
    profile.path.write_bytes(b"old profile")
    view = Mock()
    setup = view.voice_setup = VoiceSetup(view, profile)
    setup.vectors.extend([vector(0), vector(0)])
    setup.events.put(("sample", vector(0)))
    setup.back()
    setup.poll()
    assert view.voice_setup is None and setup.cancel.is_set() and not setup.vectors
    assert profile.path.read_bytes() == b"old profile"
