"""Fast tests that need no AI models. Run: cd engine && python -m unittest discover -s tests"""
import json, os, tempfile, threading, time, unittest
os.environ.setdefault("DUBSTUDIO_DATA", tempfile.mkdtemp(prefix="dub-test-"))
os.environ["DUBSTUDIO_TOKEN"] = "t"
from pathlib import Path
from unittest import mock
from starlette.testclient import TestClient
from dubstudio import api, config, host as hosting, media, models, pipeline, projects as P, settings as S, subtitles, timing, translate
from dubstudio.db import db, fold

STYLE = S.DEFAULTS["subtitles"]


def sample():
    d = P.new_doc(lang="en", targets=["ar"], media={"duration": 20, "video": True, "audio": True, "width": 1280, "height": 720, "fps": 25})
    P.op_speaker_add(d)
    P.op_speaker_add(d)
    for i, (a, b, t) in enumerate(((0, 2, "Hello there my friend."), (2.5, 4, "How are you?"), (6, 9, "We bought 12 apples."))):
        s = {"id": f"s{i}", "start": a, "end": b, "text": t, "speaker": d["speakers"][i % 2]["id"], "flags": [], "words": []}
        s["words"] = P._respread(s)
        d["segments"].append(s)
        d["tr"].setdefault("ar", {})[s["id"]] = {"text": "مرحبا يا صديقي", "src": P.src_hash(s), "flags": [], "audio": {"file": "x.wav", "dur": 1.5}}
    return d


class Editing(unittest.TestCase):
    def setUp(self):
        self.pid = P.create("Test", "dub", sample())

    def test_edit_marks_only_that_line(self):
        P.apply(self.pid, "segment", {"id": "s0", "text": "Hi."})
        self.assertEqual([s["id"] for s in pipeline.stale(P.load(self.pid), "ar")], ["s0"])

    def test_split_merge_undo(self):
        P.apply(self.pid, "split", {"id": "s0", "word": 2})
        d = P.load(self.pid)
        self.assertEqual([s["text"] for s in d["segments"][:2]], ["Hello there", "my friend."])
        P.apply(self.pid, "merge", {"id": "s0"})
        self.assertEqual(P.load(self.pid)["segments"][0]["text"], "Hello there my friend.")
        self.assertTrue(P.step(self.pid))
        self.assertEqual(len(P.load(self.pid)["segments"]), 4)
        self.assertTrue(P.step(self.pid, back=False))
        self.assertEqual(len(P.load(self.pid)["segments"]), 3)

    def test_speaker_change_drops_audio(self):
        d = P.load(self.pid)
        P.apply(self.pid, "segment", {"id": "s0", "speaker": d["speakers"][1]["id"]})
        t = P.load(self.pid)["tr"]["ar"]
        self.assertNotIn("audio", t["s0"])
        self.assertIn("audio", t["s1"])

    def test_versions_and_search(self):
        P.snapshot(self.pid, "one", auto=False)
        P.apply(self.pid, "delete", {"id": "s2"})
        P.restore(self.pid, db.one("SELECT id FROM versions WHERE project=? AND label='one'", self.pid)["id"])
        self.assertEqual(len(P.load(self.pid)["segments"]), 3)
        self.assertTrue(any(h["project"] == self.pid for h in api.search("apples")))
        self.assertEqual(fold("مَرْحَبًا"), fold("مرحبا"))

    def test_consent_is_separate_and_required(self):
        d = P.load(self.pid)
        self.assertFalse(d["consent"].get("voice"))
        P.apply(self.pid, "consent", {"kind": "voice", "granted": True, "who": "me"})
        self.assertIsNone(P.load(self.pid)["consent"].get("face"))


class Text(unittest.TestCase):
    def test_numbers_are_spoken(self):
        f = pipeline.spell_numbers
        self.assertEqual(f("مارك 1", "ar"), "مارك واحد")
        self.assertNotRegex(f("نمت 12.5% في ٢٠٢٤", "ar"), r"[\d%]")
        self.assertIn("mil quinientos", f("1.500 personas", "es"))
        self.assertEqual(f("I have 3", "en"), "I have 3")

    def test_changed_numbers_are_flagged(self):
        s = {"text": "We bought 12 apples.", "start": 0, "end": 3}
        self.assertIn("numbers", pipeline.check_line(s, "اشترينا 13 تفاحة", "ar"))
        self.assertNotIn("numbers", pipeline.check_line(s, "اشترينا ١٢ تفاحة", "ar"))

    def test_subtitles(self):
        d = sample()
        c = subtitles.cues(d, "ar", STYLE)
        self.assertEqual(len(c), 3)
        srt = subtitles.srt(c, STYLE, "ar")
        self.assertIn("00:00:00,000 --> 00:00:02,000", srt)
        self.assertIn("\u200f", srt)
        self.assertTrue(subtitles.vtt(c, STYLE, "ar").startswith("WEBVTT"))
        self.assertIn("PlayResX: 1080", subtitles.ass(c, STYLE, "ar", 1080, 1920))
        clip = subtitles.cues(d, "en", STYLE, start=6, end=9)
        self.assertEqual((len(clip), clip[0]["s"]), (1, 0))

    def test_script_speakers(self):
        d = P.new_doc(lang="en")
        P.op_speaker_add(d, "Narrator")
        api._script(d, "Sara: Hi. Welcome!\nOmar: Thanks.")
        self.assertEqual([s["name"] for s in d["speakers"]], ["Sara", "Omar"])
        self.assertEqual(len(d["segments"]), 3)


class Timing(unittest.TestCase):
    def plan(self, durs):
        d = sample()
        return timing.plan(d["segments"], d["tr"]["ar"], durs, S.DEFAULTS["audio"], {}, 20)

    def test_natural_speed_when_it_fits(self):
        p = self.plan({"s0": 1.9, "s1": 1.4, "s2": 3})
        self.assertTrue(all(.93 <= x["rate"] <= 1.01 and not x["over"] for x in p.values()))

    def test_never_faster_than_the_limit(self):
        p = self.plan({"s0": 9, "s1": 1, "s2": 1})
        self.assertLessEqual(p["s0"]["rate"], S.DEFAULTS["audio"]["max_speed"])
        self.assertGreater(p["s0"]["over"], 0)


class Media(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f = config.TMP / "clip.mp4"
        media.to_file(["-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=3", "-f", "lavfi", "-i", "sine=f=300:d=3", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"], cls.f)

    def test_probe_and_encoders(self):
        i = media.probe(self.f)
        self.assertEqual((i["width"], i["height"], i["audio"]), (640, 360, True))
        for codec in ("h264", "hevc"):
            out = config.TMP / f"o-{codec}.mp4"
            media.to_file(["-i", self.f, "-t", 1, *media.video_args(codec, "standard", "auto")], out)
            self.assertGreater(out.stat().st_size, 1000)

    def test_stretch(self):
        a, b = config.TMP / "a.wav", config.TMP / "b.wav"
        media.to_file(["-i", self.f, "-vn", "-c:a", "pcm_s16le"], a)
        media.stretch(a, b, 1.25)
        self.assertAlmostEqual(media.probe(b)["duration"], media.probe(a)["duration"] / 1.25, delta=.15)

    def test_two_tasks_can_render_the_same_file(self):
        """Importing a video and starting its dub both make the thumbnail, at the same moment."""
        out, both, errors = Path(tempfile.mkdtemp()) / "thumb.jpg", threading.Barrier(2, timeout=10), []
        first_is_done = threading.Event()

        def render(args, **kw):
            Path(args[-1]).write_bytes(b"picture")
            both.wait()
            if threading.current_thread().name == "slow":
                first_is_done.wait(10)

        def task():
            try:
                media.to_file([], out)
            except Exception as e:
                errors.append(e)
            first_is_done.set()
        with mock.patch.object(media, "run", render):
            tasks = [threading.Thread(target=task, name=n) for n in ("fast", "slow")]
            [t.start() for t in tasks]
            [t.join() for t in tasks]
        self.assertEqual(errors, [])
        self.assertEqual([f.name for f in out.parent.iterdir()], ["thumb.jpg"])
        self.assertEqual(out.read_bytes(), b"picture")

    def test_a_missing_thumbnail_never_stops_a_dub(self):
        pid = P.create("No picture", "dub", sample())
        with mock.patch.object(media, "thumbnail", side_effect=PermissionError("in use")):
            pipeline.ready(pid, "x.mp4", {"video": True, "duration": 5})

    def test_portable_project(self):
        d = sample()
        d["source"], d["media"] = {"path": str(self.f)}, media.probe(self.f)
        pid = P.create("Portable", "dub", d)
        out = config.TMP / "p.dubstudio"
        P.pack(pid, out)
        new = P.unpack(out)
        self.assertTrue(P.source_path(new, P.load(new)).exists())
        self.assertEqual(len(P.load(new)["segments"]), 3)


class FakeModel:
    """Stands in for a loaded model: a call lasts until the test lets it finish."""
    def __init__(self, kind="asr", path=None):
        self.kind, self.path, self.port, self.used, self.up = kind, path, 1, time.time(), True
        self.started, self.finish = threading.Event(), threading.Event()

    def alive(self):
        return self.up

    def stop(self):
        self.up = False
        self.finish.set()

    def call(self, method, params, progress=None, check=None):
        if method == "ping":
            return True
        self.started.set()
        self.finish.wait(10)
        if not self.up:
            raise hosting.WorkerDied("unloaded in the middle of a call")
        return "text"


class ModelsInUse(unittest.TestCase):
    """Nothing the user presses while a dub is running may take away the model it is using."""
    def setUp(self):
        self.h, self.asr, self.idle, self.got = hosting.Host(), FakeModel(), FakeModel("audio"), []
        self.h.items = {"asr": self.asr, "audio": self.idle}
        for m in (mock.patch.object(hosting, "Worker", FakeModel), mock.patch.object(api, "host", self.h), mock.patch.object(translate, "host", self.h)):
            m.start()
            self.addCleanup(m.stop)

    def during(self, act):
        def dub():
            try:
                self.got.append(self.h.call("asr", "transcribe", {}))
            except Exception as e:  # noqa: BLE001
                self.got.append(e)
        t = threading.Thread(target=dub)
        t.start()
        self.assertTrue(self.asr.started.wait(5))
        act()
        self.assertTrue(self.asr.up, "the model was taken away while in use")
        self.asr.finish.set()
        t.join(10)
        self.assertEqual(self.got, ["text"])

    def test_freeing_memory_waits_for_the_model_in_use(self):
        self.during(lambda: api.unload())
        self.assertFalse(self.idle.up)  # idle models go at once
        self.assertFalse(self.asr.up)  # and the busy one as soon as it is done
        self.assertEqual(self.h.loaded(), [])

    def test_the_check_leaves_the_model_in_use(self):
        out = []
        self.during(lambda: out.extend(api.verify()))
        self.assertTrue(next(x for x in out if x["name"] == "Speech recognition engine")["ok"])

    def test_making_room_skips_the_model_in_use(self):
        with mock.patch.object(hosting.psutil, "virtual_memory", return_value=mock.Mock(available=0)):
            self.during(lambda: self.h.make_room("tts"))
        self.assertFalse(self.idle.up)

    def test_translation_keeps_its_model(self):
        llm = FakeModel("llm", Path("m.gguf"))
        self.h.items["llm"] = llm

        def answer(*_):
            self.h.unload()
            self.assertTrue(llm.up, "the translation model was taken away while in use")
            return {"choices": [{"message": {"content": "{}"}}]}
        with mock.patch.object(translate, "_post", answer), mock.patch.object(translate, "model_id", return_value="x"), \
                mock.patch.object(translate.models, "path", return_value=mock.Mock(glob=lambda _: iter([Path("m.gguf")]))):
            self.assertEqual(translate.chat({}, "s", "u", {}), {})
        self.assertFalse(llm.up)

    def test_closing_the_app_stops_everything(self):
        self.h.busy["asr"] = 1
        self.h.unload(force=True)
        self.assertEqual((self.asr.up, self.idle.up), (False, False))


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = TestClient(api.build(None), base_url="http://127.0.0.1", headers={"x-token": "t"})

    def test_token_and_host_are_required(self):
        self.assertEqual(self.c.get("/api/projects", headers={"x-token": "no"}).status_code, 403)
        self.assertEqual(self.c.get("/api/projects", headers={"host": "evil.example"}).status_code, 403)
        self.assertEqual(self.c.get("/api/projects").status_code, 200)

    def test_files_stay_inside_projects(self):
        self.assertEqual(self.c.get("/files/voices/..%2f..%2fstudio.db").status_code, 404)
        self.assertEqual(self.c.get("/files/x/..%2f..%2fstudio.db").status_code, 404)

    def test_noncommercial_model_needs_acceptance(self):
        r = self.c.post("/api/models/omnivoice/download", json={})
        self.assertEqual(r.status_code, 400)
        self.assertIn("licence", r.json()["error"])

    def test_cloning_needs_permission(self):
        self.assertEqual(self.c.post("/api/voices", json={"name": "x", "path": "x.wav"}).status_code, 400)

    def test_queue_survives_restart(self):
        pid = P.create("Queued", "dub", sample())
        db.x("INSERT INTO jobs(id,project,type,params,status,stages,position,created) VALUES('jx',?,'dub','{}','running','[]',1,?)", pid, time.time())
        q = type(api.jobs)()
        q._loop = lambda: None
        q.start()
        self.assertEqual(db.one("SELECT status FROM jobs WHERE id='jx'")["status"], "queued")
        db.x("DELETE FROM jobs WHERE id='jx'")

    def test_cancelling_a_held_job_clears_the_project_status(self):
        from dubstudio.jobs import Queue
        q = Queue()
        for end in (q.cancel, q.remove, lambda _: q.clear()):
            pid = P.create("Held", "dub", sample())
            db.insert("jobs", {"id": "j_" + pid, "project": pid, "type": "speech", "title": "", "params": "{}", "status": "failed" if end not in (q.cancel, q.remove) else "paused",
                               "stages": "[]", "progress": 0, "priority": 0, "position": 1, "scheduled": None, "created": 1, "active": 0})
            P.meta(pid, status="paused")
            end("j_" + pid)
            self.assertEqual(P.row(pid)["status"], "ready")

    def test_settings_roundtrip(self):
        r = self.c.post("/api/settings", json={"patch": {"audio": {"duck": 7}}}).json()
        self.assertEqual((r["audio"]["duck"], r["audio"]["loudness"]), (7, -16.0))

    def test_recommendations_cover_every_core_role(self):
        for ram, v in ((8, 0), (16, 2), (32, 12)):
            self.assertEqual({models.CATALOG[m]["role"] for m in models.recommended(ram, v)}, models.CORE)

    def test_shared_mac_memory_is_counted_once(self):
        from unittest import mock
        from dubstudio import hw
        for ram, llm, tier in ((8, "qwen35-2b", "light"), (16, "qwen35-4b", "balanced"), (32, "gemma4-e4b", "studio")):
            memory = mock.Mock(total=ram * 2**30)
            with mock.patch.object(hw, "APPLE_SILICON", True), mock.patch.object(hw.psutil, "virtual_memory", return_value=memory), mock.patch.object(hw.subprocess, "run", return_value=mock.Mock(returncode=1, stdout="")):
                h = hw.hardware.__wrapped__()
            self.assertIn(llm, models.recommended(h["ram"], h["vram"]))
            self.assertEqual(h["tier"], tier)


if __name__ == "__main__":
    unittest.main()
