from __future__ import annotations
import numpy as np
from ..config import replace


def threads(n=0) -> int:
    import psutil
    return n or max(2, min(8, psutil.cpu_count(logical=False) or 4))


def load_wav(path, sr=None, mono=True):
    import soundfile as sf
    a, r = sf.read(path, dtype="float32", always_2d=True)
    if mono:
        a = a.mean(axis=1, keepdims=True)
    if sr and r != sr:
        import soxr
        a = soxr.resample(a, r, sr)
        r = sr
    return (a[:, 0] if mono else a), r


def save_wav(path, a, sr):
    import soundfile as sf
    tmp = f"{path}.part.wav"
    sf.write(tmp, np.clip(a, -1, 1), sr, subtype="PCM_16")
    replace(tmp, path)


def ort_session(path, n=0, accel="auto"):
    import onnxruntime as ort
    o = ort.SessionOptions()
    o.intra_op_num_threads = threads(n)
    o.log_severity_level = 3
    have = ort.get_available_providers()
    prov = []
    if accel != "cpu":
        prov = [p for p in ("CUDAExecutionProvider", "DmlExecutionProvider") if p in have]
        if any("Dml" in p for p in prov):
            o.enable_mem_pattern = False
    return ort.InferenceSession(str(path), o, providers=prov + ["CPUExecutionProvider"])
