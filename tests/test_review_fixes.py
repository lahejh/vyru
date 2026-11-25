"""The fixes from the code reviews of 24 Nov 2026, each with a test that fails on the code before it. Made-up
material only."""
from __future__ import annotations

import json
import threading
import time
import unittest
from unittest import mock

from app.engine.watchdog import PlainError
from app.timeline import Timeline
from tests.helpers import AppTestCase


class TimelineSaves(AppTestCase):
    """The top issue of the review: a job finishing while you edit could wipe out your edits."""

    def new(self):
        return Timeline.new(self.app, "Made-up video")

    def titles(self, tid):
        return [c["text"] for c in Timeline.load(self.app, tid).track("titles")["clips"]]

    def test_a_save_from_an_out_of_date_copy_is_refused_and_the_other_change_is_kept(self):
        tid = self.new().data["id"]
        mine, job = Timeline.load(self.app, tid), Timeline.load(self.app, tid)
        job.add_text("titles", "made-up title the job put in", 0, 2)
        with self.assertRaises(PlainError) as e:
            mine.add_text("titles", "made-up edit on an old copy", 3, 5)
        self.assertEqual(e.exception.code, "timeline_changed")
        self.assertEqual(self.titles(tid), ["made-up title the job put in"])

    def test_one_change_at_a_time(self):
        tid = self.new().data["id"]
        order = []

        def slow():
            with Timeline.change(self.app, tid) as t:
                order.append("slow in")
                time.sleep(0.3)
                t.add_text("titles", "made-up slow", 0, 1)
        th = threading.Thread(target=slow)
        th.start()
        time.sleep(0.05)
        with Timeline.change(self.app, tid) as t:   # waits for the slow one, then sees its change
            order.append("quick in")
            t.add_text("titles", "made-up quick", 2, 3)
        th.join()
        self.assertEqual(order, ["slow in", "quick in"])
        self.assertEqual(sorted(self.titles(tid)), ["made-up quick", "made-up slow"])

    def test_a_save_cut_off_halfway_leaves_the_old_file_whole(self):
        t = self.new()
        t.add_text("titles", "made-up kept title", 0, 2)
        before = t.path.read_text(encoding="utf-8")
        with mock.patch("app.timeline.os.replace", side_effect=OSError("made-up power cut")):
            with self.assertRaises(OSError):
                t.add_text("titles", "made-up lost title", 3, 4)
        self.assertEqual(t.path.read_text(encoding="utf-8"), before)
        self.assertEqual(json.loads(before)["tracks"][-1]["clips"][0]["text"], "made-up kept title")
        self.assertEqual(list(t.path.parent.glob("*.tmp")), [])

    def test_a_file_held_open_for_a_moment_is_saved_on_a_second_try(self):
        t = self.new()
        real, calls = __import__("os").replace, []

        def busy(a, b):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError("made-up: in use")
            return real(a, b)
        with mock.patch("app.timeline.os.replace", side_effect=busy):
            t.add_text("titles", "made-up title", 0, 2)
        self.assertEqual(self.titles(t.data["id"]), ["made-up title"])

    def test_a_job_finishing_while_gemma_reads_the_prompt_bar_keeps_both(self):
        """The real case: you ask for a title; while Gemma reads, a carry-on puts its clip in. Both stay."""
        from app.videos import route
        tid = self.new().data["id"]
        app = self.app

        def gemma(body):
            with Timeline.change(app, tid) as t:   # the job finishing meanwhile
                t.add_text("titles", "made-up title from a finished job", 0, 2)
            return json.dumps({"reply": "Done.", "steps": [{"op": "title", "text": "made-up title you asked for", "at": 4}]})
        self.ollama.responder = gemma
        route(self.app, "POST", ["videos", tid, "ask"], lambda k: None, {"text": "add a made-up title"})
        self.assertEqual(sorted(self.titles(tid)), ["made-up title from a finished job", "made-up title you asked for"])


if __name__ == "__main__":
    unittest.main()


class PackAway(AppTestCase):
    """A file another project still uses stays when a project is packed away, however its path was written."""

    def setUp(self):
        super().setUp()
        from PIL import Image
        from app.server import route
        self.post = lambda path, body=None: route(self.app, "POST", "/api/" + path, {}, body or {})
        self.pid = self.post("projects", {"name": "Made-up finished"})["id"]
        folder = self.app.project_folder(self.pid) / "results"
        folder.mkdir(parents=True, exist_ok=True)
        self.shared, self.own = folder / "made-up shared.png", folder / "made-up own.png"
        for f in (self.shared, self.own):
            Image.new("RGB", (32, 32), (10, 20, 30)).save(f)
        self.app.library.add("result", "made-up own", files={"image": [str(self.own)]}, project_id=self.pid)
        self.app.library.add("result", "made-up shared", files={"image": [str(self.shared)]}, project_id=self.pid)
        self.other = self.post("projects", {"name": "Made-up other"})["id"]

    def test_a_file_another_project_uses_stays_when_its_path_is_written_another_way(self):
        written_otherwise = str(self.shared.parent / ".." / "results" / self.shared.name)
        self.app.library.add("result", "made-up reuse", files={"image": [written_otherwise]}, project_id=self.other)
        self.post(f"projects/{self.pid}/pack")
        self.assertTrue(self.shared.exists())
        self.assertFalse(self.own.exists())

    def test_a_file_in_another_projects_video_stays(self):
        t = Timeline.new(self.app, "Made-up other video", project_id=self.other)
        t.add_clip("video", str(self.shared), 0, 2, record=False)
        self.post(f"projects/{self.pid}/pack")
        self.assertTrue(self.shared.exists())
        self.assertFalse(self.own.exists())


class Waiting(AppTestCase):
    def test_a_long_wait_keeps_watching_games_and_heat(self):
        """It waited up to 30 minutes without a look at the card; a game started meanwhile went unnoticed."""
        runner = self.app.runner
        with mock.patch.object(runner, "tick") as tick:
            runner._wait_for("made-up-job", lambda: False, "Waiting for a made-up program", limit=0.35, poll=0.05)
        self.assertGreaterEqual(tick.call_count, 3)


class SketchUpAddon(unittest.TestCase):
    """The add-on read a whole line on SketchUp's own timer: a program that connected and said nothing froze
    SketchUp. Now it waits two seconds at most. Run with Ruby where there is one (SketchUp's own Ruby isn't)."""

    @unittest.skipUnless(__import__("shutil").which("ruby"), "needs Ruby")
    def test_a_silent_connection_cant_hold_sketchup_up(self):
        import subprocess
        from pathlib import Path
        main = Path(__file__).resolve().parents[1] / "addons" / "sketchup" / "vyru_addon" / "main.rb"
        script = f"""
def file_loaded?(*) true end
def file_loaded(*) end
require 'socket'
load {json.dumps(str(main))}
srv = TCPServer.new('127.0.0.1', 0); port = srv.addr[1]
c = TCPSocket.new('127.0.0.1', port); s = srv.accept
t0 = Time.now; r = Vyru::SketchUpAddon.read_line(s, 0.4)
puts "silent=#{{r.inspect}} waited=#{{(Time.now - t0).round(1)}}"
c2 = TCPSocket.new('127.0.0.1', port); s2 = srv.accept
Thread.new {{ c2.write('{{"cmd":'); sleep 0.1; c2.write("\\"hello\\"}}\\n") }}
puts "line=#{{Vyru::SketchUpAddon.read_line(s2, 2.0).inspect}}"
"""
        out = subprocess.run(["ruby", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertIn("silent=nil waited=0.4", out.stdout, out.stderr)
        self.assertIn('line="{\\"cmd\\":\\"hello\\"}\\n"', out.stdout, out.stderr)


class Smoothing(AppTestCase):
    @unittest.skipUnless(__import__("shutil").which("ffmpeg"), "needs ffmpeg")
    def test_a_30_fps_video_stays_at_its_own_speed(self):
        """Smoothing was fixed at 48 fps (twice H3's 24): a 30 fps video played slower and its sound drifted."""
        import subprocess
        from tests.test_video_audio import Base
        clip = self.root / "made_up_30fps.mp4"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                        "testsrc2=size=160x120:rate=30:duration=1", "-pix_fmt", "yuv420p", str(clip)], check=True)
        self.app.settings.set("smoothing_model", "film_net_fp16.safetensors")
        Base.run_job(self, "video.smooth", {"video": str(clip)}, "heavy")
        graph = list(self.comfy.prompts.values())[-1]
        create = next(n for n in graph.values() if n["class_type"] == "CreateVideo")
        self.assertAlmostEqual(create["inputs"]["fps"], 60.0, places=1)


class VideosPage(AppTestCase):
    def test_removing_several_clips_is_one_undo(self):
        from app.videos import route
        t = Timeline.new(self.app, "Made-up video")
        ids = [t.add_text("titles", f"made-up title {k}", k * 2, k * 2 + 1)["id"] for k in range(3)]
        tid = t.data["id"]
        route(self.app, "POST", ["videos", tid, "remove-many"], lambda k: None, {"clips": ids[:2]})
        self.assertEqual([c["text"] for c in Timeline.load(self.app, tid).track("titles")["clips"]], ["made-up title 2"])
        route(self.app, "POST", ["videos", tid, "undo"], lambda k: None, {})
        self.assertEqual(len(Timeline.load(self.app, tid).track("titles")["clips"]), 3)


class Voices(AppTestCase):
    def setUp(self):
        super().setUp()
        import sys
        from pathlib import Path
        self.app.audio_command = [sys.executable, str(Path(__file__).resolve().parents[1] / "app" / "standins" / "audio_worker.py")]

    def test_every_line_is_spoken_in_one_go(self):
        """It stopped silently after 50 lines, and started the voice model again for every line."""
        from tests.test_video_audio import Base
        calls = []
        import app.audio_blocks as ab
        real = ab.run_worker

        def counted(ctx, job, timeout=3600):
            calls.append(job["task"])
            return real(ctx, job, timeout)
        lines = "\n".join(f"Made-up line number {k}." for k in range(60))
        with mock.patch.object(ab, "run_worker", counted):
            res = Base.run_job(self, "audio.voice", {"text": lines})
        self.assertEqual(len(res["files"]), 60)
        self.assertEqual(calls, ["voice_lines"])

    def test_the_real_helper_loads_the_voice_model_once_for_all_lines(self):
        """audio_worker.voice_lines with a made-up model (no torch needed): loaded once, one file per line."""
        import sys
        import types
        import numpy as np
        from app import audio_worker as aw

        class T:
            def __init__(self, a):
                self.a = np.asarray(a, dtype=np.float32)
            shape = property(lambda self: self.a.shape)
            def detach(self): return self
            def cpu(self): return self
            def dim(self): return self.a.ndim
            def unsqueeze(self, k): return T(np.expand_dims(self.a, k))
            def __getitem__(self, i): return T(self.a[i])
        saved = []
        torch = types.SimpleNamespace(zeros=lambda *s: T(np.zeros(s)), cat=lambda xs, dim=0: T(np.concatenate([x.a for x in xs], axis=dim)),
                                      cuda=types.SimpleNamespace(is_available=lambda: False))
        torchaudio = types.SimpleNamespace(save=lambda path, audio, sr: saved.append((path, audio.shape)))
        model = types.SimpleNamespace(sr=100, generate=lambda s, **kw: T(np.ones(150)))
        loads = []
        with mock.patch.dict(sys.modules, {"torch": torch, "torchaudio": torchaudio}), \
                mock.patch.object(aw, "load_multilingual", side_effect=lambda d, dev: loads.append(d) or model), \
                mock.patch.object(aw, "_load_whisper", return_value=None):
            res = aw.voice_lines({"model_dir": "made-up", "language": "en",
                                  "lines": [{"text": "Made-up one.", "out": "a.wav"}, {"text": "Made-up two. And three.", "out": "b.wav"}]})
        self.assertEqual(loads, ["made-up"])
        self.assertEqual([r["file"] for r in res["results"]], ["a.wav", "b.wav"])
        self.assertEqual(saved[1][1], (1, 150 + 25 + 150))   # two sentences with a quarter-second gap


class CutOffs(unittest.TestCase):
    def test_a_characters_look_reaches_gemmas_panel_check_whole(self):
        from app.story.prompts import check_messages
        look = "a made-up woman with " + ", ".join(f"made-up detail {k}" for k in range(20)) + ", and a red scarf at the end"
        msgs = check_messages({"setting": "a made-up street", "shot": "wide", "dialogue": []}, [("Mira", look, "left")])
        self.assertIn("a red scarf at the end", json.dumps(msgs))


class GemmaOnce(AppTestCase):
    """Home, edits and Books' Suggest loaded Gemma again for each question of one request."""

    @staticmethod
    def ollama_responder(body):
        return json.dumps({"template": "scene_from_description", "filled": {}, "idea": "made-up"})

    def asks(self):
        return [r for r in self.ollama.requests if r.get("prompt") or r.get("messages")]

    def test_one_requests_questions_share_one_load_and_it_is_let_go_after(self):
        model = self.app.guide_model()
        with self.app.ollama.held():
            self.app.ollama.generate(model, "made-up question one")
            self.app.ollama.generate(model, "made-up question two")
            self.assertEqual(self.ollama.still_loaded(), [model])
        self.assertEqual([r["keep_alive"] for r in self.asks()], ["10m", "10m"])
        self.assertEqual(self.ollama.still_loaded(), [])
        self.app.ollama.generate(model, "made-up question outside")
        self.assertEqual(self.asks()[-1]["keep_alive"], 0)

    def test_let_go_after_an_error_too(self):
        model = self.app.guide_model()
        with self.assertRaises(RuntimeError):
            with self.app.ollama.held():
                self.app.ollama.generate(model, "made-up question")
                raise RuntimeError("made-up")
        self.assertEqual(self.ollama.still_loaded(), [])

    def test_homes_plan_holds_gemma_for_the_whole_request(self):
        self.app.guide.plan("a made-up lighthouse at dusk")
        self.assertTrue(self.asks())
        self.assertTrue(all(r["keep_alive"] == "10m" for r in self.asks()))
        self.assertEqual(self.ollama.still_loaded(), [])


class BigFiles(AppTestCase):
    """Uploads go up to 500 MB: files are sent, backed up and handed to ComfyUI a megabyte at a time."""

    def big(self, name="made_up_big.mp4", mb=3):
        import os
        f = self.root / "library" / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(os.urandom(mb << 20))
        return f

    def test_a_big_file_is_sent_whole_and_in_parts(self):
        import http.client
        from app.server import serve
        f = self.big()
        iid = self.app.library.add("result", "made-up big clip", files={"video": [str(f)]})
        httpd = serve(self.app, port=0)
        port = httpd.server_address[1]
        try:
            def get(headers):
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
                c.request("GET", f"/api/library/{iid}/file/video/0", headers={"Host": f"127.0.0.1:{port}", **headers})
                r = c.getresponse()
                out = r.status, r.read()
                c.close()
                return out
            with mock.patch("pathlib.Path.read_bytes", side_effect=AssertionError("read whole")):
                status, body = get({})
            data = f.read_bytes()
            self.assertEqual((status, body), (200, data))
            status, part = get({"Range": "bytes=1000-2500999"})
            self.assertEqual((status, part), (206, data[1000:2501000]))
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_a_backup_of_a_big_file_comes_back_the_same(self):
        from app.backup import Store
        store = Store(self.root / "made_up_backups")
        for f in (self.big("made_up_big.mp4"), self.big("made_up_big.wav", 2)):   # kept as is / packed
            with mock.patch("pathlib.Path.read_bytes", side_effect=AssertionError("read whole")):
                digest, _ = store.put(f)
                store.write_to(digest, self.root / f"back_{f.name}")
            self.assertEqual((self.root / f"back_{f.name}").read_bytes(), f.read_bytes())

    def test_comfyui_gets_a_big_file_without_it_being_read_whole(self):
        f = self.big()
        with mock.patch("pathlib.Path.read_bytes", side_effect=AssertionError("read whole")):
            name = self.app.comfy.upload_file(f, "vyru_made_up_big.mp4")
        self.assertEqual(name, "vyru_made_up_big.mp4")
        self.assertIn(f.read_bytes()[:4096], self.comfy.uploads[name])


class RecentlyDeleted(AppTestCase):
    def test_emptying_counts_what_was_really_deleted(self):
        from app import bin as recycle
        from PIL import Image
        ids = []
        for k in range(3):
            f = self.root / "made" / f"made_up_{k}.png"
            f.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (8, 8)).save(f)
            ids.append(self.app.library.add("result", f"made-up {k}", files={"image": [str(f)]}))
        for iid in ids[:2]:
            self.app.library.remove(iid)
        rows = [{"type": "item", "id": i} for i in ids]   # the third was never deleted
        self.assertEqual(recycle.forget(self.app, rows), 2)
        self.assertIsNotNone(self.app.library.get(ids[2]))
        self.assertEqual(recycle.forget(self.app, rows[:2]), 0)   # already gone


class SetupRunner(unittest.TestCase):
    """Setup stopped a stuck install only when a new line came; pip's progress bar prints none for minutes."""

    def run_cmd(self, code, **kw):
        import sys
        from app.setup_pc import Runner
        log = []
        with mock.patch("builtins.print"):
            rc = Runner(log)([sys.executable, "-c", code], **kw)
        return rc, log

    def test_a_progress_bar_without_new_lines_is_not_taken_for_stuck(self):
        code = ("import sys, time\n"
                "for k in range(8):\n"
                "    sys.stdout.write('\\rmade-up download %d%%' % (k * 12)); sys.stdout.flush(); time.sleep(0.25)\n"
                "print('\\ndone')")
        rc, log = self.run_cmd(code, quiet=1.0)
        self.assertEqual(rc, 0)
        self.assertIn("  done", log)
        self.assertFalse(any("stopped" in x for x in log))

    def test_windows_line_endings_keep_their_lines(self):
        """The Windows self-check (run 146): every line ending in \\r\\n came out empty."""
        code = ("import sys\n"
                "sys.stdout.buffer.write(b'made-up 50%\\rmade-up 100%\\r\\nmade-up line two\\r\\n'); sys.stdout.flush()")
        rc, log = self.run_cmd(code, quiet=5.0)
        self.assertEqual(rc, 0)
        self.assertEqual(log[1:], ["  made-up 100%", "  made-up line two"])

    def test_a_silent_command_is_stopped(self):
        t0 = time.monotonic()
        rc, log = self.run_cmd("import time; time.sleep(30)", quiet=0.8)
        self.assertLess(time.monotonic() - t0, 10)
        self.assertNotEqual(rc, 0)
        self.assertIn("  (stopped: nothing printed for 0 s)", log)


class Templates(unittest.TestCase):
    def test_lora_takes_style_kits_and_video_templates_only_videos(self):
        from pathlib import Path
        from app.guide.templates import load_templates
        t = load_templates(Path(__file__).resolve().parents[1] / "templates")
        lora = next(n for n in t["lora_training_set"].needs if n.kind == "item")
        self.assertEqual(lora.item_kind.split("|"), ["character", "style_kit"])
        for tid in ("landscape_video", "vertical_social_video"):
            need = next(n for n in t[tid].needs if n.kind == "item")
            self.assertEqual((need.item_kind, need.item_type), ("result", "Video"))


class Transactions(AppTestCase):
    def test_a_transaction_inside_another_is_a_savepoint(self):
        db = self.app.db
        db.execute("CREATE TABLE made_up (v TEXT)")
        with db.transaction() as outer:
            outer.execute("INSERT INTO made_up VALUES ('outer')")
            with self.assertRaises(RuntimeError):
                with db.transaction() as inner:
                    inner.execute("INSERT INTO made_up VALUES ('inner, undone')")
                    raise RuntimeError("made-up")
            with db.transaction() as inner:
                inner.execute("INSERT INTO made_up VALUES ('inner, kept')")
        self.assertEqual([r["v"] for r in db.query("SELECT v FROM made_up ORDER BY v")], ["inner, kept", "outer"])


class PageScript(unittest.TestCase):
    """web/js/core.js run in Node with a made-up page around it (the browser click-throughs need Chrome)."""

    @unittest.skipUnless(__import__("shutil").which("node"), "needs Node")
    def test_screens_dont_jump_back_remembers_and_attachments_stay(self):
        import subprocess
        from pathlib import Path
        script = Path(__file__).resolve().parent / "js" / "core_checks.js"
        out = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(out.stdout.count("ok "), 4, out.stdout)

    def test_enter_in_a_name_box_doesnt_open_it_again(self):
        """A click-through (25 Nov 2026): Enter closed the name box, focus went back to Rename, and Enter's own click
        opened it again."""
        import re
        from pathlib import Path
        core = (Path(__file__).resolve().parents[1] / "web" / "js" / "core.js").read_text(encoding="utf-8")
        body = core[core.index("function askText"):core.index("function railOn")]
        self.assertRegex(body, re.compile(r'e\.key === "Enter"\) \{ e\.preventDefault\(\);'))
        box = core[core.index("function dialog"):core.index("function confirmRow")]
        self.assertIn("if (openDialogs[openDialogs.length - 1] !== back) return;", box)   # Escape closes the top one only
