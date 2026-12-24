"""Owns the AI worker processes and the local language model, and keeps them inside available memory."""
from __future__ import annotations
import json, queue, socket, subprocess, sys, threading, time, urllib.request
from collections import Counter
from contextlib import contextmanager
import psutil
from .config import DATA, LLAMA, LOGS, POPEN_FLAGS
from .settings import global_settings

# Working memory each kind of model needs, in MB.
NEED = {"asr": 1300, "audio": 700, "tts": 2300, "llm": 2200, "vision": 900}


class Cancelled(Exception):
    pass


class WorkerDied(RuntimeError):
    pass


class Worker:
    def __init__(self, kind):
        self.kind, self.n, self.used = kind, 0, time.time()
        self.lock = threading.Lock()
        self.log = open(LOGS / f"worker-{kind}.log", "a", encoding="utf-8")
        self.p = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "dubstudio.worker", kind], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=self.log, encoding="utf-8", bufsize=1, **POPEN_FLAGS)
        self.q: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.p.stdout:
            try:
                self.q.put(json.loads(line))
            except ValueError:
                pass
        self.q.put(None)

    def alive(self):
        return self.p.poll() is None

    def stop(self):
        try:
            self.p.kill()
            self.p.wait(5)
        except (OSError, subprocess.TimeoutExpired):
            pass
        self.log.close()

    def call(self, method, params, progress=None, check=None):
        with self.lock:
            self.n += 1
            i = self.n
            self.p.stdin.write(json.dumps({"id": i, "method": method, "params": params}, ensure_ascii=False) + "\n")
            self.p.stdin.flush()
            while True:
                try:
                    m = self.q.get(timeout=0.4)
                except queue.Empty:
                    if check:
                        check()
                    continue
                if m is None:
                    raise WorkerDied(f"The {self.kind} model stopped unexpectedly, usually because the computer ran out of memory.")
                if m.get("id") != i:
                    continue
                if "error" in m:
                    raise RuntimeError(m["error"])
                if "result" in m:
                    self.used = time.time()
                    return m["result"]
                if check:
                    check()
                if progress:
                    progress(m["progress"], m.get("detail"))


class LLM:
    def __init__(self, model_path):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        perf = global_settings()["performance"]
        self.path, self.used = model_path, time.time()
        cmd = [LLAMA, "-m", str(model_path), "--host", "127.0.0.1", "--port", str(self.port), "-c", "8192", "-np", "1",
               "--no-webui", "--jinja", "--reasoning-budget", "0"]
        if perf["accel"] == "cpu":
            cmd += ["-ngl", "0", "--device", "none"]
        if perf["threads"]:
            cmd += ["-t", str(perf["threads"])]
        self.log = open(LOGS / "llm.log", "w", encoding="utf-8")
        self.p = subprocess.Popen(cmd, stdout=self.log, stderr=self.log, **POPEN_FLAGS)
        end = time.time() + 240
        while time.time() < end:
            if self.p.poll() is not None:
                raise WorkerDied("The translation model could not start. Try Repair in Settings, or choose a smaller model.")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2) as r:
                    if r.status == 200:
                        return
            except OSError:
                time.sleep(0.4)
        self.stop()
        raise WorkerDied("The translation model took too long to load.")

    def alive(self):
        return self.p.poll() is None

    def stop(self):
        try:
            self.p.kill()
            self.p.wait(5)
        except (OSError, subprocess.TimeoutExpired):
            pass
        self.log.close()


class Host:
    def __init__(self):
        self.lock = threading.RLock()
        self.items: dict = {}
        self.busy: Counter = Counter()  # calls in progress; a model in use is never taken away
        self.late: set = set()  # asked to unload while in use, so it goes as soon as it is done

    @contextmanager
    def using(self, kind):
        with self.lock:
            self.busy[kind] += 1
        try:
            yield
        finally:
            with self.lock:
                self.busy[kind] -= 1
                if not self.busy[kind] and kind in self.late:
                    self.drop(kind)

    def loaded(self):
        return [k for k, v in self.items.items() if v.alive()]

    def make_room(self, kind):
        """Unload the least recently used models until this one fits."""
        perf = global_settings()["performance"]
        others = sorted((k for k in self.items if k != kind and not self.busy[k]), key=lambda k: self.items[k].used)
        for k in others:
            free = psutil.virtual_memory().available / 1e6
            if perf["memory_limit"]:
                mine = sum(NEED[x] for x in self.items if x != k)
                free = min(free, perf["memory_limit"] * 1000 - mine)
            if perf["keep_models"] and free > NEED[kind] + 1200:
                return
            self.items.pop(k).stop()

    def call(self, kind, method, params, progress=None, check=None):
        with self.using(kind):
            return self._call(kind, method, params, progress, check)

    def _call(self, kind, method, params, progress, check):
        for attempt in (0, 1):
            with self.lock:
                w = self.items.get(kind)
                if not w or not w.alive():
                    self.make_room(kind)
                    w = self.items[kind] = Worker(kind)
            try:
                return w.call(method, params, progress, check)
            except Cancelled:
                self.drop(kind)
                raise
            except (WorkerDied, OSError) as e:
                self.drop(kind)
                if attempt:
                    raise WorkerDied(str(e)) from e
                self.unload()  # free everything, then try once more

    def llm(self, model_path) -> int:
        with self.lock:
            m = self.items.get("llm")
            if m and m.alive() and m.path == model_path:
                m.used = time.time()
                return m.port
            self.drop("llm")
            self.make_room("llm")
            self.items["llm"] = LLM(model_path)
            return self.items["llm"].port

    def drop(self, kind):
        with self.lock:
            self.late.discard(kind)
            m = self.items.pop(kind, None)
            if m:
                m.stop()

    def unload(self, force=False):
        """Free every model. One that is in use finishes its work first, unless the app is closing."""
        for k in list(self.items):
            with self.lock:
                if self.busy[k] and not force:
                    self.late.add(k)
                else:
                    self.drop(k)


host = Host()
