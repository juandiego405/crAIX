"""Dictado del chat: sin red, sin microfono y sin el modelo real."""

import hashlib
import time
import types

import pytest

from craix.chat import voz

from test_agent import env, model_dir  # noqa: F401

API = "/api/agent/chat"


@pytest.fixture(autouse=True)
def place(tmp_path, monkeypatch):
    monkeypatch.setattr(voz, "ROOT", tmp_path / "whisper")
    monkeypatch.setattr(voz, "_gpu", lambda: True)
    return tmp_path / "whisper"


class Fake:
    def __init__(self, fail=False):
        self.fail, self.seen = fail, {}

    def transcribe(self, audio, **kw):
        if self.fail:
            raise RuntimeError("CUDA out of memory")
        self.seen = {**kw, "audio": audio.read()}
        return [types.SimpleNamespace(text=" Muestre la"), types.SimpleNamespace(text=" guagua. ")], None


def _install(place, name="turbo"):
    (place / name).mkdir(parents=True)
    (place / name / "model.bin").write_bytes(b"x")


def test_the_voice_becomes_text_with_our_words(env, place, monkeypatch):  # noqa: F811
    assert "Falta descargar" in env.http.post(f"{API}/voz", content=b"a").json()["detail"]
    _install(place)
    ai, s = Fake(), env.svc.chat.speech
    monkeypatch.setattr(s, "_load", lambda device="": ai)
    r = env.http.post(f"{API}/voz", params={"carpeta": str(env.data)}, content=b"audio")
    assert r.json()["datos"] == {"texto": "Muestre la guagua."}
    assert ai.seen["audio"] == b"audio" and ai.seen["language"] == "es"
    assert all(w in ai.seen["hotwords"] for w in ("CAM1", "tatabro", "paujil", "MegaDetector"))
    assert env.http.post(f"{API}/voz", params={"carpeta": "C:/no/existe"}, content=b"a").status_code == 200
    monkeypatch.setattr(voz, "MAX_AUDIO", 3)
    assert env.http.post(f"{API}/voz", content=b"largo").status_code == 413
    assert env.http.post(f"{API}/voz", content=b"a", headers={"origin": "http://otra.com"}).status_code == 403


def test_without_graphics_memory_it_uses_the_processor(place, monkeypatch):
    _install(place)
    s, used = voz.Voice(), []
    monkeypatch.setattr(s, "_load", lambda device="": used.append(device) or Fake(fail=device != "cpu" and "cpu" not in used))
    assert s.text(b"a") == "Muestre la guagua." and "cpu" in used
    s._timer.cancel()


def test_noise_that_is_not_audio(place):
    pytest.importorskip("av")
    from faster_whisper.audio import decode_audio
    _install(place)
    s = voz.Voice()
    s._model = types.SimpleNamespace(transcribe=lambda audio, **k: decode_audio(audio))
    for bad in (b"", b"esto no es audio"):
        with pytest.raises(voz.VoiceError):
            s.text(bad)
    s._timer.cancel()


@pytest.mark.parametrize("good", [True, False])
def test_download_checks_what_arrived(place, monkeypatch, good):
    import huggingface_hub

    def fetch(repo, revision, local_dir):
        local_dir.mkdir(parents=True, exist_ok=True)
        (local_dir / "model.bin").write_bytes(b"modelo" if good else b"otra cosa")
    monkeypatch.setattr(huggingface_hub, "snapshot_download", fetch)
    monkeypatch.setitem(voz.MODELS, "turbo", ("r", "v", 6, hashlib.sha256(b"modelo").hexdigest()))
    s = voz.Voice()
    assert not s.ready()
    s.download()
    for _ in range(200):
        if not s.state()["bajando"]:
            break
        time.sleep(0.02)
    assert s.ready() is good and bool(s.state()["error"]) is not good
