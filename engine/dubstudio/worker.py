"""Isolated AI worker. Speaks JSON lines on stdin/stdout so a native crash or an
out-of-memory error can never take the engine, the queue or the project down."""
from __future__ import annotations
import importlib, json, os, sys, traceback


def main():
    out = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)
    os.dup2(2, 1)  # library prints go to the log, never into the protocol
    module = importlib.import_module(f"dubstudio.ai.{sys.argv[1]}")

    def send(o):
        out.write(json.dumps(o, ensure_ascii=False) + "\n")
        out.flush()

    send({"ready": True})
    for line in sys.stdin:
        if not line.strip():
            continue
        m = json.loads(line)
        try:
            fn = getattr(module, "do_" + m["method"])
            r = fn(progress=lambda p, d=None: send({"id": m["id"], "progress": p, "detail": d}), **m["params"])
            send({"id": m["id"], "result": r})
        except Exception as e:  # noqa: BLE001 - reported to the engine
            traceback.print_exc()
            send({"id": m["id"], "error": f"{type(e).__name__}: {e}"})


if __name__ == "__main__":
    main()
