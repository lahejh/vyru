"""Everyday use of pictures and videos (the screen report of 24 Nov 2026), made-up material only:
ComfyUI started by Vyru itself, one job per request, carry-on keeping the people and the original sound, one card per
carry-on, deleting that really deletes everywhere, plain undo, names and covers for videos, a crop, and a change that
came back unchanged."""
from __future__ import annotations

import json
import shutil
import subprocess
import time
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from app import media
from app import video_people as vp
from app.server import route
from tests.test_video_audio import Base

HAS_FFMPEG = bool(shutil.which("ffmpeg"))


def get(app, path, **q):
    return route(app, "GET", "/api/" + path, {k: [str(v)] for k, v in q.items()}, {})


def post(app, path, body=None):
    return route(app, "POST", "/api/" + path, {}, body or {})


def made_up_video(path: Path, seconds: float = 3, sound: bool = True) -> Path:
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size=320x240:rate=24:duration={seconds}"]
    if sound:
        args += ["-f", "lavfi", "-i", f"sine=frequency=330:duration={seconds}", "-shortest"]
    args += ["-pix_fmt", "yuv420p", str(path)]
    subprocess.run(args, check=True)
    return path


def gemma(body):
    text = json.dumps(body.get("messages") or "") + str(body.get("system") or "")
    prompt = body.get("prompt") or ""
    if "help someone edit a video" in text:
        req = json.loads(prompt).get("request", "") if prompt.startswith("{") else ""
        if "five scenes" in req:
            return json.dumps({"reply": "", "steps": [{"op": "build", "description": f"made-up scene {k}", "seconds": 6} for k in range(5)]
                              + [{"op": "sound", "describe": "made-up birds"}]})
        if "carry on" in req:
            return json.dumps({"reply": "", "steps": [{"op": "carry_on", "after": "end", "scenes": [{"what": "they walk on", "seconds": 10}]}]})
        if "more scenes" in req:
            return json.dumps({"reply": "", "steps": [{"op": "build", "description": "the made-up pair walk on", "seconds": 5}]})
        return json.dumps({"steps": []})
    return "{}"


@unittest.skipUnless(HAS_FFMPEG, "needs ffmpeg")
class Videos(Base):
    ollama_responder = staticmethod(gemma)

    def new(self, name="New video", project="mystuff", add=()):
        return post(self.app, "videos", {"name": name, "project": project, "add": list(add)})

    def clip_item(self, name="made-up clip", project=None, seconds=2):
        f = made_up_video(self.root / f"{name.replace(' ', '_')}.mp4", seconds)
        return self.app.library.add("result", name, files={"video": [str(f)]}, recipe={"uploaded": f.name}, project_id=project)

    def test_a_request_becomes_one_job_and_one_video(self):
        """'Five scenes and a sound': one job with one shot plan, not six jobs"""
        v = self.new()
        r = post(self.app, f"videos/{v['id']}/ask", {"text": "make five scenes of a made-up market"})
        self.assertIn("plan", r)
        before = len(self.app.jobs.list())
        d = post(self.app, f"videos/{v['id']}/do", {"steps": r["steps"], "title": r["title"]})
        self.assertEqual(len(d["jobs"]), 1)
        self.assertEqual(len(self.app.jobs.list()), before + 1)
        job = self.app.jobs.get(d["jobs"][0])
        blocks = [s["block"] for s in job["steps"]]
        self.assertEqual(blocks.count("video.long"), 1)
        self.assertIn("audio.effects", blocks)
        self.assertTrue(job["title"].startswith("Video: make five scenes"))
        long_step = next(s for s in job["steps"] if s["block"] == "video.long")
        self.assertEqual(long_step["params"]["seconds"], 30.0)
        self.assertIn("Scene 5", long_step["params"]["description"])
        self.assertEqual(get(self.app, f"videos/{v['id']}")["pending"][0]["job"], d["jobs"][0])
        self.assertEqual(get(self.app, f"videos/{v['id']}")["name"], "make five scenes of a made-up market")

    def test_more_scenes_after_a_clip_asks_instead_of_making_new_people(self):
        v = self.new(add=[self.clip_item()])
        r = post(self.app, f"videos/{v['id']}/ask", {"text": "add more scenes"})
        self.assertIn("question", r)
        labels = [c["label"] for c in r["question"]["choices"]]
        self.assertEqual(labels, ["Carry on from made-up clip", "A separate new video"])
        carry = r["question"]["choices"][0]["steps"]
        self.assertEqual([x["op"] for x in carry], ["carry_on"])
        self.assertEqual(carry[0]["scenes"][0]["what"], "the made-up pair walk on")

    def test_undo_says_what_it_undoes(self):
        v = self.new(add=[self.clip_item()])
        self.assertEqual(v["undo_label"], "add made-up clip")
        clip = v["tracks"][0]["clips"][0]["id"]
        d = post(self.app, f"videos/{v['id']}/remove", {"clip": clip})
        self.assertEqual(d["undo_label"], "remove made-up clip")
        d = post(self.app, f"videos/{v['id']}/undo")
        self.assertEqual(d["redo_label"], "remove made-up clip")
        self.assertEqual(len(d["tracks"][0]["clips"]), 1)

    def test_a_new_video_takes_its_first_clips_name_and_has_a_cover(self):
        v = self.new()
        iid = self.clip_item("made-up harbour")
        d = post(self.app, f"videos/{v['id']}/add", {"item": iid})
        self.assertEqual(d["name"], "made-up harbour")
        listing = get(self.app, "videos", all=1)["in_progress"]
        row = next(x for x in listing if x["id"] == v["id"])
        self.assertEqual(row["project_name"], "My stuff")
        self.assertTrue(row["cover"].startswith(f"/api/videos/{v['id']}/cover"))
        reply = route(self.app, "GET", f"/api/videos/{v['id']}/cover", {}, {})
        self.assertTrue(Path(reply.path).is_file())

    def test_an_older_untitled_video_takes_its_first_clips_name(self):
        from app.timeline import Timeline
        t = Timeline.new(self.app, "New video", "landscape", "mystuff")
        f = made_up_video(self.root / "made-up-older.mp4", 2)
        iid = self.app.library.add("result", "made-up older clip", files={"video": [str(f)]})
        t.add_clip("video", str(f), item=iid)
        row = next(x for x in get(self.app, "videos", all=1)["in_progress"] if x["id"] == t.data["id"])
        self.assertEqual(row["name"], "made-up older clip")
        self.assertEqual(Timeline.load(self.app, t.data["id"]).data["name"], "made-up older clip")

    def test_gemma_gets_room_when_comfyuis_models_fill_the_card(self):
        """A real check, 24 Nov 2026: right after a carry-on, the Videos bar's Gemma call got "Ollama returned 500";
        ComfyUI's models are freed (when no job is running) and Gemma is asked once more"""
        from app.clients.http import ServiceError
        calls = []
        real_post = self.app.ollama.post

        def post(path, body, timeout=None):
            calls.append(path)
            if len(calls) == 1:
                raise ServiceError("Ollama", 500, "out of memory")
            return real_post(path, body, timeout=timeout)
        with mock.patch.object(self.app.ollama, "post", side_effect=post), mock.patch.object(self.app.comfy, "free") as freed, \
                mock.patch("time.sleep"):
            self.app.ollama.generate(self.app.guide_model(), "hello")
        self.assertEqual(freed.call_count, 1)
        self.assertEqual(len(calls), 2)
        # while a job is running, nothing is freed and the error stands
        jid = self.app.jobs.create("made-up", [{"name": "s", "block": "image.draw", "params": {"prompt": "x"}}], "standard")
        self.app.jobs.set(jid, state="running") if hasattr(self.app.jobs, "set") else self.app.db.execute("UPDATE jobs SET state='running' WHERE id=?", (jid,))
        calls.clear()
        with mock.patch.object(self.app.ollama, "post", side_effect=post), mock.patch.object(self.app.comfy, "free") as freed:
            with self.assertRaises(ServiceError):
                self.app.ollama.generate(self.app.guide_model(), "hello")
        self.assertEqual(freed.call_count, 0)

    def test_picture_edits_stack_under_the_picture(self):
        """A real report, 24 Nov 2026: each change of a picture was one more thumbnail; an edit is now another
        version of the same picture (the original stays, one tile with "2 versions")"""
        pic = self.root / "made-up-face.png"
        Image.new("RGB", (64, 48), (200, 160, 140)).save(pic)
        iid = self.app.library.add("result", "made-up face", files={"image": [str(pic)]})
        for action, body in (("change", {"change": "make it sharper"}), ("fix", {"box": [0.1, 0.1, 0.5, 0.5], "change": "a hat"}),
                             ("upscale", {}), ("restyle", {"style": "anime"})):
            r = post(self.app, f"library/{iid}/{action}", body)
            step = self.app.jobs.get(r["job"])["steps"][0]
            self.assertEqual(step["params"].get("stack_of"), iid, action)
            if action == "change":   # made for real with the stand-ins: it lands in the picture's stack
                self.app.runner.run_next()
                job = self.app.jobs.get(r["job"])
                made = [i for s0 in job["steps"] for i in ((s0.get("result") or {}).get("items") or [])]
                self.assertTrue(made, job.get("error_plain"))
                self.assertEqual(self.app.library.get(made[-1])["stack"], iid)
                for j in self.app.jobs.list():   # the rest are only looked at, not made
                    self.app.runner.stop_job(j["id"])

    def test_an_untouched_new_video_is_not_listed_and_is_discarded_when_left(self):
        v = self.new()
        self.assertNotIn(v["id"], [x["id"] for x in get(self.app, "videos", all=1)["in_progress"]])
        self.assertTrue(post(self.app, f"videos/{v['id']}/discard")["discarded"])
        kept = self.new(add=[self.clip_item()])
        self.assertFalse(post(self.app, f"videos/{kept['id']}/discard")["discarded"])

    def test_private_projects_videos_stay_out_of_the_list_unless_open(self):
        pid = post(self.app, "projects", {"name": "Made-up private", "private": True})["id"]
        v = self.new(name="Made-up secret", project=pid, add=[self.clip_item(project=pid)])
        self.assertNotIn(v["id"], [x["id"] for x in get(self.app, "videos", all=1)["in_progress"]])
        self.assertIn(v["id"], [x["id"] for x in get(self.app, "videos", project=pid)["in_progress"]])

    def test_deleting_a_project_takes_its_videos_and_brings_them_back(self):
        pid = post(self.app, "projects", {"name": "Made-up trip"})["id"]
        v = self.new(name="Made-up trip video", project=pid, add=[self.clip_item(project=pid)])
        post(self.app, f"projects/{pid}/delete", {"name": "Made-up trip"})
        self.assertNotIn(v["id"], [x["id"] for x in get(self.app, "videos", all=1)["in_progress"]])
        rows = get(self.app, "bin")["rows"]
        self.assertFalse([r for r in rows if r["type"] == "video"])        # shown with its project, not on its own
        post(self.app, f"projects/{pid}/restore")
        self.assertIn(v["id"], [x["id"] for x in get(self.app, "videos", all=1)["in_progress"]])

    def test_deleting_a_project_or_a_video_stops_what_was_being_made_for_it(self):
        pid = post(self.app, "projects", {"name": "Made-up fair"})["id"]
        v = self.new(name="Made-up fair video", project=pid, add=[self.clip_item(project=pid)])
        r = post(self.app, f"videos/{v['id']}/do", {"steps": [{"op": "carry_on", "scenes": [{"what": "made-up rides", "seconds": 5}]}], "title": "carry on"})
        other = self.app.jobs.create("made-up", [{"name": "s", "block": "image.draw", "params": {"prompt": "x"}}], "standard", project_id=pid)
        post(self.app, f"projects/{pid}/delete", {"name": "Made-up fair"})
        self.assertEqual(self.app.jobs.get(r["jobs"][0])["state"], "stopped")
        self.assertEqual(self.app.jobs.get(other)["state"], "stopped")
        v2 = self.new(name="Made-up stall", add=[self.clip_item("made-up stall clip")])
        r2 = post(self.app, f"videos/{v2['id']}/do", {"steps": [{"op": "carry_on", "scenes": [{"what": "made-up stall", "seconds": 5}]}], "title": "carry on"})
        post(self.app, f"videos/{v2['id']}/delete")
        self.assertEqual(self.app.jobs.get(r2["jobs"][0])["state"], "stopped")

    def test_carry_on_from_a_clip_before_a_picture_goes_right_after_that_clip(self):
        """A video that ends on a picture: carry on from its last moving clip; the plan says so; the new part goes
        after that clip and the picture moves along (no empty undo step for starting a job)"""
        pic = self.root / "made-up-still.png"
        Image.new("RGB", (64, 48), (20, 90, 160)).save(pic)
        still = self.app.library.add("result", "made-up still", files={"image": [str(pic)]})
        clip = self.clip_item("made-up stroll", seconds=2)
        v = self.new(name="Made-up stroll video", add=[clip, still])
        tid = v["id"]
        r = post(self.app, f"videos/{tid}/ask", {"text": "carry on with them for ten seconds"})
        self.assertEqual(r["plan"]["from"], "made-up stroll")
        self.assertEqual(r["plan"]["where"], "right after made-up stroll")
        self.assertEqual(r["plan"]["sound"], "original")
        from app.timeline import Timeline
        undo_before = len(Timeline.load(self.app, tid).data.get("undo") or [])
        d = post(self.app, f"videos/{tid}/do", {"steps": r["steps"], "title": r["title"]})
        self.assertEqual(len(d["jobs"]), 1)
        self.assertEqual(d["undo_label"], "add 2 clips")   # starting a job isn't an undo step
        job = self.app.jobs.get(d["jobs"][0])
        place = next(s for s in job["steps"] if s["block"] == "timeline.place")
        self.assertEqual(place["params"]["after_clip"], v["tracks"][0]["clips"][0]["id"])
        # putting the made part in: right after the stroll, the still moves along
        from app.timeline import Timeline
        new_part = made_up_video(self.root / "made-up-new.mp4", 3)
        t = Timeline.load(self.app, tid)

        class Ctx:
            app = self.app
            def earlier_files(self_):
                return [str(new_part)]
        from app.videos import _place as place_block
        place_block(Ctx(), {"timeline": tid, "track": "video", "all": True, "after_clip": t.track("video")["clips"][0]["id"]})
        clips = sorted(Timeline.load(self.app, tid).track("video")["clips"], key=lambda c: c["start"])
        self.assertEqual([c["kind"] for c in clips], ["video", "video", "image"])
        self.assertAlmostEqual(clips[1]["start"], 2.0, places=1)
        self.assertAlmostEqual(clips[2]["start"], 5.0, places=1)
        self.assertEqual(len(Timeline.load(self.app, tid).data["undo"]), undo_before + 1)

    def test_the_clip_carried_on_from_stops_where_the_new_part_starts(self):
        """A real walk-through, 24 Nov 2026: a clip ending in a black second was carried on from its last clear frame
        (5 s), but the timeline kept the black second between the clip and the new part"""
        from app.timeline import Timeline
        from app.videos import _place as place_block
        clip = self.clip_item("made-up ending", seconds=3)
        v = self.new(name="Made-up ending video", add=[clip])
        tid, cid = v["id"], v["tracks"][0]["clips"][0]["id"]
        new_part = made_up_video(self.root / "made-up-next.mp4", 2)
        app = self.app

        class Store:
            def get(self_, jid):
                return {"steps": [{"result": {"files": [str(new_part)], "started_at": 2.0}}]}

        class Ctx:
            runner = type("R", (), {"store": Store()})()
            job = {"id": "made-up"}
            def earlier_files(self_):
                return [str(new_part)]
        Ctx.app = app
        place_block(Ctx(), {"timeline": tid, "track": "video", "all": True, "trim_to_start": cid})
        clips = sorted(Timeline.load(app, tid).track("video")["clips"], key=lambda c: c["start"])
        self.assertAlmostEqual(clips[0]["out"], 2.0, places=2)
        self.assertAlmostEqual(clips[1]["start"], 2.0, places=2)

    def test_a_deleted_clip_is_gone_from_the_video_at_once(self):
        iid = self.clip_item()
        v = self.new(add=[iid, self.clip_item("made-up second")])
        post(self.app, "library/delete", {"ids": [iid]})
        d = get(self.app, f"videos/{v['id']}")
        first = d["tracks"][0]["clips"][0]
        self.assertTrue(first["gap"])
        with self.assertRaises(Exception):
            route(self.app, "GET", f"/api/videos/{v['id']}/media/{first['id']}", {}, {})

    def test_jobs_say_which_project_they_belong_to(self):
        pid = post(self.app, "projects", {"name": "Made-up shop"})["id"]
        jid = self.app.jobs.create("made-up", [{"name": "s", "block": "image.draw", "params": {"prompt": "x"}}], "standard", project_id=pid)
        row = next(j for j in get(self.app, "jobs") if j["id"] == jid)
        self.assertEqual(row["project_name"], "Made-up shop")


@unittest.skipUnless(HAS_FFMPEG, "needs ffmpeg")
class CarryOnSound(Base):
    def run_carry(self, sound_setting, sound=True):
        self.app.settings.set("carry_on_sound", sound_setting)
        video = made_up_video(self.root / f"made_up_{sound_setting}.mp4", 4, sound=sound)
        iid = self.app.library.add("result", "made-up walk", files={"video": [str(video)]}, recipe={"uploaded": "x.mp4"})
        return self.run_job("video.extend", {"video": iid, "motion": "the made-up pattern spins", "start_at": 3.0}, "heavy")

    def test_the_new_part_carries_the_original_background_sound(self):
        res = self.run_carry("original")
        new = Path(res["files"][0])
        self.assertTrue(media.has_audio(self.app, new))
        logged = "".join(f.read_text() for f in self.app.paths.logs.glob("vyru-*.log"))
        self.assertIn('"event": "background_sound", "found": true', logged)

    def test_silence_and_the_models_own_sound_can_be_chosen(self):
        self.assertFalse(media.has_audio(self.app, Path(self.run_carry("none")["files"][0])))
        self.assertTrue(media.has_audio(self.app, Path(self.run_carry("model")["files"][0])))

    def test_a_video_without_sound_gets_a_silent_new_part(self):
        self.assertFalse(media.has_audio(self.app, Path(self.run_carry("original", sound=False)["files"][0])))

    def test_quiet_parts_leave_speech_out(self):
        self.assertEqual(vp.quiet_parts([[1.0, 2.0], [4.0, 5.0]], 6.0), [(5.25, 6.0), (2.25, 3.75), (0.0, 0.75)])

    def test_carrying_on_again_adds_up(self):
        from app.video_blocks import carried_name
        self.assertEqual(carried_name("Beach walk", 30), "Beach walk + 30 s")
        self.assertEqual(carried_name("Beach walk + 30 s", 15), "Beach walk + 45 s")


class ComfyStart(Base):
    def test_vyru_starts_comfyui_itself_when_a_job_needs_it(self):
        """A real case: two video jobs each waited 10 minutes for a ComfyUI nobody had opened"""
        calls = []
        self.comfy.close()   # ComfyUI isn't running

        def start(app, name):
            calls.append(name)
            return {"started": True}
        self.app.runner.wait_service_s = 0.2
        with mock.patch("app.api3.start_service", start):
            jid = self.app.jobs.create("made-up", [{"name": "s", "block": "image.draw", "params": {"prompt": "a made-up kite", "poll": 0.02}}],
                                       "standard", start_now=True)
            self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(calls, ["comfyui"])
        self.assertEqual(job["state"], "failed")
        self.assertIn("didn't answer for", job["error_plain"])


class Pictures(Base):
    def picture(self, colour=(90, 140, 200)):
        f = self.root / f"made_up_{colour[0]}.png"
        Image.new("RGB", (400, 300), colour).save(f)
        return self.app.library.add("result", "made-up picture", files={"image": [str(f)]})

    def test_a_crop_is_a_new_version_and_the_original_stays(self):
        iid = self.picture()
        r = post(self.app, f"library/{iid}/crop", {"box": [0.25, 0.0, 0.75, 1.0]})
        crop = self.app.library.get(r["id"])
        with Image.open(crop["files"]["image"][0]) as im:
            self.assertEqual(im.size, (200, 300))
        self.assertTrue(self.app.library.get(iid))
        self.assertEqual(crop["stack"], iid)

    def test_an_unchanged_change_is_noticed(self):
        from app.edit_blocks import UNCHANGED, how_different
        a = self.root / "a.png"
        Image.new("RGB", (400, 300), (90, 140, 200)).save(a)
        same = self.root / "same.png"
        Image.new("RGB", (400, 300), (92, 141, 198)).save(same)   # redrawn, a little different everywhere
        changed = self.root / "changed.png"
        im = Image.new("RGB", (400, 300), (90, 140, 200))
        im.paste((240, 60, 40), (150, 100, 250, 200))               # a real change in one place
        im.save(changed)
        self.assertLess(how_different(a, same), UNCHANGED)
        self.assertGreater(how_different(a, changed), UNCHANGED)

    def test_draw_it_again_on_a_change_redoes_the_change_with_your_reason(self):
        iid = self.picture()
        res = self.app.library.add("result", "Changed: made-up sky", files={"image": [str(self.root / "made_up_90.png")]},
                                   recipe={"edit": "change", "asked": {"change": "make the made-up sky stormy", "image": iid}})
        r = post(self.app, f"library/{res}/not_right", {"reason": "darker clouds"})
        step = self.app.jobs.get(r["job"])["steps"][0]
        self.assertEqual(step["block"], "edit.change")
        self.assertEqual(step["params"]["change"], "make the made-up sky stormy. This time: darker clouds")


if __name__ == "__main__":
    unittest.main()
