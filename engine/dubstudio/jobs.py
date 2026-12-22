"""Persistent processing queue: priorities, schedules, pause and resume, retry, crash recovery."""
from __future__ import annotations
import datetime as dt, json, threading, time, traceback
from . import hw, models, pipeline, projects as P
from .config import now, uid
from .db import db
from .host import Cancelled, host

ACTIVE = ("queued", "running", "paused", "scheduled", "review")


class Paused(Exception):
    pass


class Queue:
    def __init__(self):
        self.wake, self.signal, self.current = threading.Event(), {}, None
        self.lock = threading.RLock()

    def start(self):
        # Anything still marked as running was interrupted by a crash or shutdown. Finished work is cached, so simply queue it again.
        db.x("UPDATE jobs SET status='queued', detail='Recovered after an interruption' WHERE status='running'")
        threading.Thread(target=self._loop, daemon=True, name="queue").start()

    # ---- commands -------------------------------------------------------------
    def add(self, pid, kind, params=None, priority=0, at=None, title="") -> str:
        with self.lock:
            if kind in ("dub", "subtitles", "shorts", "voiceover"):
                old = db.one("SELECT id FROM jobs WHERE project=? AND type=? AND status IN ('queued','running','paused','scheduled')", pid, kind)
                if old:
                    self.resume(old["id"])
                    return old["id"]
            jid = uid("j_")
            pos = (db.one("SELECT MAX(position) m FROM jobs")["m"] or 0) + 1
            db.insert("jobs", {"id": jid, "project": pid, "type": kind, "title": title, "params": json.dumps(params or {}), "status": "scheduled" if at else "queued",
                               "stages": "[]", "progress": 0, "priority": priority, "position": pos, "scheduled": at, "created": now(), "active": 0})
        self.changed()
        return jid

    def pause(self, jid):
        self._signal(jid, "pause", "paused")

    def cancel(self, jid):
        self._signal(jid, "cancel", "cancelled")

    def _signal(self, jid, sig, status):
        with self.lock:
            j = db.one("SELECT status, project FROM jobs WHERE id=?", jid)
            if j and j["status"] == "running":
                self.signal[jid] = sig
                db.x("UPDATE jobs SET detail=? WHERE id=?", "Pausing" if sig == "pause" else "Stopping", jid)
            elif j and j["status"] in ACTIVE:
                db.x("UPDATE jobs SET status=?, finished=? WHERE id=?", status, now() if sig == "cancel" else None, jid)
                if sig == "cancel":
                    self._settle(j["project"])
        self.changed()

    @staticmethod
    def _settle(pid):
        """A project must not keep saying Paused or Failed when the job behind that is gone."""
        p = db.one("SELECT status FROM projects WHERE id=?", pid)
        if p and p["status"] not in ("ready", "new") and not db.one("SELECT id FROM jobs WHERE project=? AND status IN ('running','paused','review','failed')", pid):
            P.meta(pid, status="ready" if P.load(pid)["segments"] else "new")

    def resume(self, jid, reviewed=False):
        with self.lock:
            j = db.one("SELECT * FROM jobs WHERE id=?", jid)
            if j["status"] == "running":
                self.signal.pop(jid, None)
                return
            p = json.loads(j["params"])
            if reviewed:
                p["reviewed"] = True
            db.x("UPDATE jobs SET status='queued', error=NULL, detail='', scheduled=NULL, params=?, finished=NULL WHERE id=?", json.dumps(p), jid)
        self.changed()

    def reorder(self, ids):
        for i, j in enumerate(ids):
            db.x("UPDATE jobs SET position=? WHERE id=?", i, j)
        self.changed()

    def priority(self, jid, value):
        db.x("UPDATE jobs SET priority=? WHERE id=?", int(value), jid)
        self.changed()

    def schedule(self, jid, at):
        db.x("UPDATE jobs SET status='scheduled', scheduled=? WHERE id=? AND status IN ('queued','paused','scheduled','failed')", at, jid)
        self.changed()

    def clear(self):
        failed = db.q("SELECT DISTINCT project FROM jobs WHERE status='failed'")
        db.x("DELETE FROM jobs WHERE status IN ('done','cancelled','failed')")
        for j in failed:
            self._settle(j["project"])
        self.changed()

    def remove(self, jid):
        j = db.one("SELECT project FROM jobs WHERE id=?", jid)
        db.x("DELETE FROM jobs WHERE id=? AND status NOT IN ('running')", jid)
        if j:
            self._settle(j["project"])
        self.changed()

    def changed(self):
        self.wake.set()
        P.notify("jobs")

    def listing(self):
        rows = db.q("SELECT j.*, p.name AS project_name, p.thumb, p.kind FROM jobs j LEFT JOIN projects p ON p.id=j.project "
                    "ORDER BY CASE j.status WHEN 'running' THEN 0 WHEN 'review' THEN 1 WHEN 'queued' THEN 2 WHEN 'scheduled' THEN 3 WHEN 'paused' THEN 4 ELSE 5 END, "
                    "j.priority DESC, CASE WHEN j.finished IS NULL THEN j.position ELSE -j.finished END LIMIT 200")
        for r in rows:
            for k in ("params", "stages", "stats"):
                r[k] = json.loads(r[k]) if r[k] else None
        return rows

    # ---- execution --------------------------------------------------------------
    def _next(self):
        db.x("UPDATE jobs SET status='queued' WHERE status='scheduled' AND scheduled<=?", now())
        return db.one("SELECT * FROM jobs WHERE status='queued' ORDER BY priority DESC, position LIMIT 1")

    def _loop(self):
        idle = time.time()
        while True:
            try:
                j = self._next()
                if not j:
                    self.wake.wait(5)
                    self.wake.clear()
                    if time.time() - idle > 600 and host.items:
                        host.unload()  # give memory back after ten quiet minutes
                    continue
                self._run(j)
                idle = time.time()
            except Exception:  # noqa: BLE001 - the queue itself must never stop
                traceback.print_exc()
                time.sleep(2)

    def _run(self, j):
        jid, pid, params = j["id"], j["project"], json.loads(j["params"])
        self.current = jid
        P.forget_undo(pid)
        t_start, before = time.time(), j["active"] or 0
        db.x("UPDATE jobs SET status='running', started=COALESCE(started,?), detail='', error=NULL WHERE id=?", now(), jid)

        def check():
            s = self.signal.get(jid)
            if s == "pause":
                raise Paused()
            if s == "cancel":
                raise Cancelled()
        state = {"stage": 0, "at": 0.0}
        stages: list[dict] = []
        times: dict = {}

        def progress(p, detail=None):
            s = stages[state["stage"]]
            s["p"] = round(max(0, min(1, p)), 3)
            if time.time() - state["at"] < .3 and p < 1:
                return
            state["at"] = time.time()
            done = sum(x["w"] * (1 if x["s"] == "done" else x["p"]) for x in stages)
            total = sum(x["w"] for x in stages) or 1
            el = time.time() - s["t0"]
            left = el / p * (1 - p) if p > .08 and el > 4 else s["w"] * (1 - p)
            eta = left + sum(x["w"] for x in stages[state["stage"] + 1:])
            db.x("UPDATE jobs SET progress=?, eta=?, stages=?, detail=COALESCE(?,detail), active=? WHERE id=?", done / total, eta, json.dumps(stages),
                 (detail or {}).get("text"), before + time.time() - t_start, jid)
            P.notify("job", id=jid, project=pid, progress=done / total, eta=eta, stages=stages, detail=(detail or {}).get("text"))
        try:
            c = pipeline.Ctx(pid, params, progress, check)
            plan = [(s, lang) for s in pipeline.PLANS[j["type"]] for lang in (c.langs if s in pipeline.PER_LANG else [None])]
            # Finish one language completely before starting the next, so the first result is ready as early as possible.
            if j["type"] == "export":
                # The original language needs no speech; subtitles on their own need only a translation.
                original = lambda x: x == c.doc["lang"] and c.kind != "voiceover"  # noqa: E731
                silent = params.get("subs_only") or params.get("what") == "subtitles"
                plan = [(s, x) for s, x in plan if s == "render" or not (original(x) or (silent and s != "translate"))]
                plan = [x for x in plan if x[1] is None] + [x for lang in c.langs for x in plan if x[1] == lang]
            elif j["type"] == "dub":
                tail = [(s, lang) for lang in c.langs for s in ("speak", "mix")]
                plan = [x for x in plan if x[0] not in ("speak", "mix")] + tail
            est = hw.estimate(max(10, c.doc["media"].get("duration") or 60), [s for s, _ in plan if s != "review"], 1)["stages"]
            stages += [{"name": s, "label": pipeline.LABELS[s], "lang": lang, "p": 0, "s": "wait", "w": round(max(.5, est.get(s, 1)), 1), "t0": 0} for s, lang in plan]
            P.meta(pid, status="working")
            for i, (s, lang) in enumerate(plan):
                state["stage"] = i
                stages[i].update(s="run", t0=time.time())
                check()
                progress(0, {"text": ""})
                c.refresh()
                fn, t0 = pipeline.STAGES[s], time.time()
                fn(c, lang) if lang else fn(c)
                el = time.time() - t0
                stages[i].update(s="done", p=1, secs=round(el, 1))
                times[f"{s}{':' + lang if lang else ''}"] = round(el, 1)
                if el > 1 and s not in ("speak", "review", "import"):
                    hw.record(s, "", c.doc["media"].get("duration") or 0, el)
                state["at"] = 0
                progress(1)
            total = round(before + time.time() - t_start, 1)
            dur = c.doc["media"].get("duration") or 0
            db.x("UPDATE jobs SET status='done', progress=1, eta=0, finished=?, detail='', stages=?, stats=? WHERE id=?", now(), json.dumps(stages),
                 json.dumps({"seconds": total, "stages": times, "duration": dur, "langs": sorted(set(c.langs_done)), "speed": round(dur / total, 2) if total else 0}), jid)
            if j["type"] in pipeline.PLANS and j["type"] != "speech":
                P.snapshot(pid, {"dub": "Dub finished", "subtitles": "Subtitles finished", "shorts": "Clips found", "voiceover": "Voiceover finished", "export": "Exported"}.get(j["type"], "Processed"))
            P.meta(pid, status="ready")
            P.notify("done", id=jid, project=pid, job=j["type"], name=P.row(pid)["name"])
        except Paused:
            self._end(jid, pid, "paused", stages, before + time.time() - t_start)
        except Cancelled:
            self._end(jid, pid, "cancelled", stages, before + time.time() - t_start)
        except pipeline.NeedsReview:
            stages[state["stage"]]["s"] = "wait"
            self._end(jid, pid, "review", stages, before + time.time() - t_start)
            P.meta(pid, status="review")
            P.notify("review", id=jid, project=pid, name=P.row(pid)["name"])
        except Exception as e:  # noqa: BLE001 - reported on the job card with a retry button
            traceback.print_exc()
            db.x("UPDATE jobs SET status='failed', error=?, finished=?, stages=? WHERE id=?", str(e)[:600], now(), json.dumps(stages), jid)
            if db.one("SELECT id FROM projects WHERE id=?", pid):
                P.meta(pid, status="failed")
            P.notify("failed", id=jid, project=pid, error=str(e)[:600])
        finally:
            self.signal.pop(jid, None)
            self.current = None
            self.changed()

    def _end(self, jid, pid, status, stages, active):
        db.x("UPDATE jobs SET status=?, detail='', stages=?, active=?, finished=? WHERE id=?", status, json.dumps(stages), active, now() if status == "cancelled" else None, jid)
        P.meta(pid, status=status if status != "cancelled" else "ready" if P.load(pid)["segments"] else "new")


jobs = Queue()


def tonight(hhmm: str) -> float:
    h, m = map(int, hhmm.split(":"))
    t = dt.datetime.now().replace(hour=h, minute=m, second=0, microsecond=0)
    return (t if t > dt.datetime.now() else t + dt.timedelta(days=1)).timestamp()
