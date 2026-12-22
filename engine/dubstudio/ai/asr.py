"""Speech recognition with word timestamps. MLX on Apple Silicon, CTranslate2 elsewhere."""
from __future__ import annotations
import numpy as np
from .common import load_wav, threads as _threads

_m: dict = {}


def _load(root, accel, n):
    key = (root, accel)
    if key not in _m:
        _m.clear()
        from faster_whisper import WhisperModel
        model = None
        if accel != "cpu":
            try:
                import ctranslate2
                if ctranslate2.get_cuda_device_count():
                    model = WhisperModel(root, device="cuda", compute_type="int8_float16")
                    list(model.transcribe(np.zeros(16000, "float32"))[0])  # proves the CUDA libraries load
            except Exception:  # noqa: BLE001 - missing CUDA libraries: fall back to the processor
                model = None
        _m[key] = model or WhisperModel(root, device="cpu", compute_type="int8", cpu_threads=_threads(n))
    return _m[key]


def _mlx(path, root, lang, prompt):
    import sys
    from ..config import PACKS
    sys.path.append(str(PACKS / "whisper-mlx"))
    import mlx_whisper
    r = mlx_whisper.transcribe(path, path_or_hf_repo=root, word_timestamps=True, language=lang, initial_prompt=prompt or None)
    segs = [{"start": s["start"], "end": s["end"], "text": s["text"].strip(), "logprob": s["avg_logprob"],
             "nospeech": s["no_speech_prob"],
             "words": [{"s": w["start"], "e": w["end"], "w": w["word"], "p": w["probability"]} for w in s.get("words", [])]}
            for s in r["segments"]]
    return {"language": r["language"], "probability": 1.0, "segments": segs}


def do_transcribe(progress, path, root, lang=None, vocabulary="", accel="auto", threads=0, backend="ct2", beam=5):
    if backend == "mlx":
        return _mlx(path, root, lang, vocabulary)
    model = _load(root, accel, threads)
    audio, _ = load_wav(path, 16000)
    segs, info = model.transcribe(audio, language=lang, word_timestamps=True, vad_filter=True, beam_size=beam,
                                  vad_parameters={"min_silence_duration_ms": 350}, initial_prompt=vocabulary or None,
                                  condition_on_previous_text=False)
    out = []
    for s in segs:
        out.append({"start": s.start, "end": s.end, "text": s.text.strip(), "logprob": s.avg_logprob, "nospeech": s.no_speech_prob,
                    "words": [{"s": round(w.start, 3), "e": round(w.end, 3), "w": w.word, "p": round(w.probability, 3)}
                              for w in s.words or []]})
        progress(min(0.99, s.end / max(info.duration, 0.1)), {"text": s.text.strip()})
    return {"language": info.language, "probability": info.language_probability, "segments": out}


def do_ping(progress):
    return True
