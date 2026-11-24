"""Carry on: where it starts (a time you give, never a black frame), how long (pieces of about five seconds, each
starting where the one before stopped), the people and details taken from the video itself, and the check that
makes a piece again when someone changed. Made-up videos only (test patterns and the stand-ins)."""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

from app import media
from app import video_people as vp
from app.server import route
from tests.test_video_audio import Base

HAS_FFMPEG = bool(shutil.which("ffmpeg"))


def pattern_video(path: Path, seconds: float, black: float = 0.0) -> Path:
    """A made-up test pattern (and a black ending, like a film's last frame)."""
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
            "-i", f"testsrc2=size=320x240:rate=24:duration={seconds}"]
    if black:
        args += ["-f", "lavfi", "-i", f"color=black:size=320x240:rate=24:duration={black}",
                 "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]"]
    args += ["-pix_fmt", "yuv420p", str(path)]
    subprocess.run(args, check=True)
    return path


def gemma(body):
    text = json.dumps(body.get("messages") or "") + str(body.get("system") or "")
    if "carry a video on" in text:
        typed = json.loads(body.get("prompt") or "{}").get("typed", "")
        if "cut" in typed:
            return json.dumps({"start_at": "0:02", "seconds": None, "what": ""})
        if "for 12 seconds" in typed:
            return json.dumps({"start_at": None, "seconds": 12, "what": "the made-up kite climbs"})
        return json.dumps({"start_at": None, "seconds": None, "what": typed})
    if "pieces of about" in text:
        return json.dumps({"beats": ["made-up beat one", "made-up beat two", "made-up beat three"]})
    return "{}"


def one_person(root: Path) -> dict:
    """A made-up person as people_of_video gives them (one reference picture, measurements)."""
    root.mkdir(parents=True, exist_ok=True)
    pic = root / "person_1_face.png"
    Image.new("RGB", (320, 320), (180, 140, 120)).save(pic)
    vec = root / "person_1.npy"
    np.save(vec, np.ones((2, 4), np.float32))
    return {"version": vp.VERSION, "style": "realistic", "family": "realistic", "typical": None, "folder": str(root),
            "people": [{"name": "Person 1", "references": [str(pic)], "sheet": str(pic), "vectors": str(vec),
                        "in_scene": True, "seen": 9, "first": 0.0, "last": 2.0}], "group_sheet": None, "frames": []}


def report(ok=True, unsure=False, bad=0, matched=12):
    return {"ok": ok, "unsure": unsure, "frames": 12, "judged": 12, "drifting": bad, "matched_frames": matched,
            "extra_people_frames": 0, "scores": [], "rows": [], "why": [] if ok and not unsure else ["made-up reason"]}


@unittest.skipUnless(HAS_FFMPEG, "needs ffmpeg")
class StartingPoint(Base):
    ollama_responder = staticmethod(gemma)

    def test_a_black_ending_is_skipped(self):
        """The real case: an uploaded film ended on a black frame. The start steps back to the last clear frame."""
        video = pattern_video(self.root / "made_up.mp4", 2, black=1)
        out, t = vp.clear_frame_before(self.app, video, 3.0, self.root / "start" / "start.png")
        self.assertLess(t, 2.0)
        self.assertGreater(t, 1.5)
        self.assertGreater(vp.frame_stats(Image.open(out).convert("RGB"))["mean"], 16)

    def test_carry_on_from_a_time_keeps_only_the_part_before_it(self):
        """'Cut at 0:02': the joined video is the first two seconds plus the new part, from the frame at 0:02"""
        video = pattern_video(self.root / "made_up.mp4", 4)
        iid = self.app.library.add("result", "made-up upload", files={"video": [str(video)]}, recipe={"uploaded": "x.mp4"})
        res = self.run_job("video.extend", {"video": iid, "motion": "the made-up pattern spins", "start_at": 2.0}, "heavy")
        self.assertAlmostEqual(res["started_at"], 2.0, delta=0.1)
        joined = media.probe(self.app, Path(res["files"][1]))["duration"]
        self.assertAlmostEqual(joined, 2.0 + 1.0, delta=0.3)   # the stand-in's new part is one second
        self.assertEqual(len(res["items"]), 1)                       # one card: the whole video, the new part inside
        item = self.app.library.get(res["items"][0])
        self.assertEqual(item["name"], "made-up upload + 5 s")
        self.assertEqual(item["files"]["video"], [res["files"][1]])
        self.assertEqual(item["files"]["new_part"], [res["files"][0]])
        self.assertIn("joined", item["tags"])
        self.assertEqual(item["recipe"]["people_from"]["until"], 2.0)
        self.assertEqual(item["recipe"]["continues"], iid)
        prompt = list(self.comfy.prompts.values())[-1]["10"]["inputs"]["prompt"]
        self.assertIn("the made-up pattern spins", prompt)

    def test_from_the_end_skips_the_black_tail(self):
        video = pattern_video(self.root / "made_up.mp4", 2, black=1)
        res = self.run_job("video.extend", {"video": str(video), "motion": "the made-up pattern spins"}, "heavy")
        self.assertLess(res["started_at"], 2.0)
        joined = media.probe(self.app, Path(res["files"][1]))["duration"]
        self.assertAlmostEqual(joined, res["started_at"] + 1.0, delta=0.3)   # the black second is gone


@unittest.skipUnless(HAS_FFMPEG, "needs ffmpeg")
class Pieces(Base):
    ollama_responder = staticmethod(gemma)

    def kinds(self):
        return [next(n["class_type"] for n in g.values() if n["class_type"] in ("TextEncodeMOSSImageEdit", "MiniMaxH3ImageToVideo"))
                for g in self.comfy.prompts.values()]

    def test_a_longer_carry_on_is_made_in_pieces_that_follow_each_other(self):
        """12 seconds: three pieces of 4 s, each with its own beat, each starting from the one before's end"""
        video = pattern_video(self.root / "made_up.mp4", 3)
        res = self.run_job("video.extend", {"video": str(video), "motion": "the made-up kite climbs", "seconds": 12}, "heavy")
        graphs = [g for g in self.comfy.prompts.values() if any(n["class_type"] == "MiniMaxH3ImageToVideo" for n in g.values())]
        self.assertEqual(len(graphs), 3)
        prompts = [g["10"]["inputs"]["prompt"] for g in graphs]
        for k, beat in enumerate(["made-up beat one", "made-up beat two", "made-up beat three"]):
            self.assertIn(beat, prompts[k])
        self.assertTrue(any(name.endswith("end_0.png") for name in self.comfy.uploads))   # piece 2 from piece 1's end
        self.assertTrue(any(name.endswith("end_1.png") for name in self.comfy.uploads))
        self.assertEqual(len(res["items"]), 1)                         # one card: the joined video, the new part inside
        new = media.probe(self.app, Path(res["files"][0]))["duration"]
        self.assertAlmostEqual(new, 3.0, delta=0.4)                    # three one-second stand-in pieces
        self.assertEqual(self.app.library.get(res["items"][0])["recipe"]["pieces"], 3)

    def test_a_piece_whose_people_changed_is_made_again(self):
        video = pattern_video(self.root / "made_up.mp4", 3)
        people = one_person(self.root / "people")
        with mock.patch("app.video_people.people_of_video", return_value=people), \
                mock.patch("app.video_people.main_people", return_value=1), \
                mock.patch("app.video_people.check_frames", side_effect=[report(False, bad=3), report(True)]):
            res = self.run_job("video.extend", {"video": str(video), "motion": "the made-up pair talks"}, "heavy")
        self.assertEqual(self.kinds(), ["MiniMaxH3ImageToVideo", "MiniMaxH3ImageToVideo"])
        item = self.app.library.get(res["items"][0])
        self.assertNotIn("review", item["tags"])
        self.assertIn("no one new appears", list(self.comfy.prompts.values())[-1]["10"]["inputs"]["prompt"])

    def test_still_wrong_after_three_tries_waits_for_a_look(self):
        video = pattern_video(self.root / "made_up.mp4", 3)
        people = one_person(self.root / "people")
        with mock.patch("app.video_people.people_of_video", return_value=people), \
                mock.patch("app.video_people.main_people", return_value=1), \
                mock.patch("app.video_people.check_frames", return_value=report(False, bad=4)):
            res = self.run_job("video.extend", {"video": str(video), "motion": "the made-up pair talks"}, "heavy")
        self.assertEqual(len(self.kinds()), 3)
        item = self.app.library.get(res["items"][0])
        self.assertIn("review", item["tags"])
        self.assertEqual(item["data"]["checks"]["why"], ["made-up reason"])

    def test_faces_hard_to_see_twice_are_kept_for_a_look(self):
        video = pattern_video(self.root / "made_up.mp4", 3)
        people = one_person(self.root / "people")
        with mock.patch("app.video_people.people_of_video", return_value=people), \
                mock.patch("app.video_people.main_people", return_value=1), \
                mock.patch("app.video_people.check_frames", return_value=report(True, unsure=True, matched=0)):
            res = self.run_job("video.extend", {"video": str(video), "motion": "the made-up pair walks away"}, "heavy")
        self.assertEqual(len(self.kinds()), 2)
        self.assertIn("review", self.app.library.get(res["items"][0])["tags"])

    def made_clip(self):
        clip = pattern_video(self.root / "made_clip.mp4", 2)
        self.app.library.add("result", "made-up clip", files={"video": [str(clip)]},
                             recipe={"workflow": "minimax_i2v", "people_from": {"video": str(clip), "until": 2.0}})
        return clip

    def test_a_made_clip_whose_faces_still_match_is_not_edited(self):
        clip = self.made_clip()
        people = one_person(self.root / "people")
        still = {"ok": True, "unsure": False, "matched_frames": 1, "drifting": 0,
                 "rows": [{"faces": 1, "matched": 1, "unknown": 0, "scores": {"Person 1": 0.72}, "extra": False}], "why": []}
        with mock.patch("app.video_people.people_of_video", return_value=people), \
                mock.patch("app.video_people.main_people", return_value=1), \
                mock.patch("app.video_people.check_frames", side_effect=lambda app, frames, *a, **k: still if len(frames) == 1 else report()):
            self.run_job("video.extend", {"video": str(clip), "motion": "the made-up pair talks"}, "heavy")
        self.assertEqual(self.kinds(), ["MiniMaxH3ImageToVideo"])

    def test_a_drifted_face_is_brought_back_only_when_that_helps(self):
        clip = self.made_clip()
        people = one_person(self.root / "people")
        drifted = {"ok": False, "rows": [{"faces": 1, "matched": 0, "unknown": 1, "scores": {"someone else": 0.2}, "extra": False}]}
        better = {"ok": True, "rows": [{"faces": 1, "matched": 1, "unknown": 0, "scores": {"Person 1": 0.6}, "extra": False}]}
        worse = {"ok": False, "rows": [{"faces": 2, "matched": 0, "unknown": 2, "scores": {"someone else": 0.1}, "extra": True}]}
        for after, used in ((better, "reanchored"), (worse, "reanchor_skipped")):
            self.comfy.prompts.clear()
            seen = iter([drifted, after])
            with mock.patch("app.video_people.people_of_video", return_value=people), \
                    mock.patch("app.video_people.main_people", return_value=1), \
                    mock.patch("app.video_people.check_frames", side_effect=lambda app, frames, *a, **k: next(seen) if len(frames) == 1 else report()):
                self.run_job("video.extend", {"video": str(clip), "motion": "the made-up pair talks"}, "heavy")
            self.assertEqual(self.kinds(), ["TextEncodeMOSSImageEdit", "MiniMaxH3ImageToVideo"])
            logged = "".join(f.read_text() for f in self.app.paths.logs.glob("vyru-*.log"))
            self.assertIn(used, logged)
        moss = next(g for g in self.comfy.prompts.values() if any(n["class_type"] == "TextEncodeMOSSImageEdit" for n in g.values()))
        self.assertIn("must match the people in Picture 2", json.dumps(moss))

    def test_a_new_place_gets_a_new_picture_of_the_same_people_first(self):
        video = pattern_video(self.root / "made_up.mp4", 3)
        people = one_person(self.root / "people")
        ok_still = {"ok": True, "unsure": False, "matched_frames": 1, "drifting": 0, "why": [],
                    "rows": [{"faces": 1, "matched": 1, "unknown": 0, "scores": {"Person 1": 0.6}, "extra": False}]}
        with mock.patch("app.video_people.people_of_video", return_value=people), \
                mock.patch("app.video_people.main_people", return_value=1), \
                mock.patch("app.video_people.check_frames", side_effect=lambda app, frames, *a, **k: ok_still if len(frames) == 1 else report()):
            res = self.run_job("video.new_place", {"video": str(video), "place": "a made-up beach at sunset",
                                                   "motion": "they walk along the water"}, "heavy")
        self.assertEqual(self.kinds(), ["TextEncodeMOSSImageEdit", "MiniMaxH3ImageToVideo"])
        moss = list(self.comfy.prompts.values())[0]
        self.assertIn("a made-up beach at sunset", json.dumps(moss))
        self.assertIn("exactly the people in Picture 1", json.dumps(moss))
        item = self.app.library.get(res["items"][0])
        self.assertEqual(item["recipe"]["details"]["place"], "a made-up beach at sunset")


class People(unittest.TestCase):
    """Grouping faces into people, and the rules of the check, with made-up measurements."""

    def sighting(self, vec, frame, t, side=100):
        return {"vec": vec / np.linalg.norm(vec), "frame": frame, "t": t, "side": side, "score": 0.9, "front": 1.0,
                "quality": side * 0.9, "box": [0, 0, side, side]}

    def test_faces_group_into_people_and_one_frame_never_holds_one_person_twice(self):
        rng = np.random.default_rng(7)
        a, b = rng.normal(size=64), rng.normal(size=64)
        s = []
        for k in range(6):
            s.append(self.sighting(a + rng.normal(scale=0.3, size=64), f"f{k}", k))
            s.append(self.sighting(b + rng.normal(scale=0.3, size=64), f"f{k}", k))
        twin = self.sighting(a + rng.normal(scale=0.01, size=64), "f0", 0)   # a look-alike in the same frame as A
        s.append(twin)
        v = np.stack([x["vec"] for x in s])
        groups = vp.group_people(s, v @ v.T, "realistic")
        big = sorted((g for g in groups if len(g) >= 6), key=len)
        self.assertEqual(len(big), 2)
        for g in groups:
            frames = [s[i]["frame"] for i in g]
            self.assertEqual(len(frames), len(set(frames)))

    def test_a_turned_head_is_followed_from_one_picture_to_the_next(self):
        """Side views measure far from front views; the face staying in place half a second apart joins them"""
        rng = np.random.default_rng(3)
        front, b = rng.normal(size=512), rng.normal(size=512)
        side = 0.35 * front + rng.normal(size=512)                    # the same woman turned away: about 0.3
        s = []
        for k in range(8):
            t = k * 0.5
            vec = front if k < 4 else side
            s.append({**self.sighting(vec + rng.normal(scale=0.05, size=512), f"f{k}", t), "box": [100 + k, 100, 200 + k, 200]})
            s.append({**self.sighting(b + rng.normal(scale=0.05, size=512), f"f{k}", t), "box": [400, 100, 500, 200]})
        v = np.stack([x["vec"] for x in s])
        self.assertLess(float(v[0] @ v[14]), vp.SAME_FACE)            # front and side alone: two people
        groups = vp.group_people(s, v @ v.T, "realistic")
        self.assertEqual(len(groups), 2)

    def test_a_cut_to_someone_else_in_the_same_place_is_not_followed(self):
        rng = np.random.default_rng(5)
        a, b = rng.normal(size=512), rng.normal(size=512)
        s = [{**self.sighting(a + rng.normal(scale=0.05, size=512), f"f{k}", k * 0.5), "box": [100, 100, 200, 200]} for k in range(4)]
        s += [{**self.sighting(b + rng.normal(scale=0.05, size=512), f"g{k}", 2 + k * 0.5), "box": [100, 100, 200, 200]} for k in range(4)]
        v = np.stack([x["vec"] for x in s])
        self.assertEqual(len(vp.group_people(s, v @ v.T, "realistic")), 2)

    def test_times_from_gemma(self):
        self.assertEqual(vp._seconds_value("3:15"), 195)
        self.assertEqual(vp._seconds_value(195), 195)
        self.assertEqual(vp._seconds_value("1:02:03"), 3723)
        self.assertIsNone(vp._seconds_value("soon"))
        self.assertEqual(vp.clock(195), "3:15")


class CheckRules(Base):
    """check_frames with made-up faces: a face that isn't one of the people, or someone new, fails the piece."""

    def run_check(self, faces_per_frame, main_per_frame, start_count=1):
        people = one_person(self.root / "people")
        np.save(people["people"][0]["vectors"], np.array([[1, 0, 0, 0]], np.float32))
        frames = []
        for k in range(len(faces_per_frame)):
            f = self.root / "frames" / f"frame_{k:02d}.png"
            f.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (320, 240), (100, 100, 100)).save(f)
            frames.append(f)
        lookup = {str(f): faces for f, faces in zip(frames, faces_per_frame)}
        mains = iter(main_per_frame)
        current = {}

        def faces(img, store, conf=0.5, size=640):
            return [{"box": [0, 0, 120, 120], "score": 0.9, "kps": [[0, 0]] * 5, "vec": v} for v in current["faces"]]

        def face_vector(img, kps, store):
            return np.array(current["vecs"].pop(0), np.float32)

        def load(p):
            current["faces"] = lookup[str(p)]
            current["vecs"] = list(lookup[str(p)])
            return Image.new("RGB", (320, 240))
        with mock.patch.object(self.app.check_models, "has", return_value=True), \
                mock.patch("app.checks.measures.faces", faces), mock.patch("app.checks.measures.face_vector", face_vector), \
                mock.patch("app.checks.measures.load_rgb", load), \
                mock.patch("app.video_people.main_people", side_effect=lambda app, img, fam: next(mains)):
            return vp.check_frames(self.app, frames, people, start_count, "realistic")

    same, other = [1, 0, 0, 0], [0, 1, 0, 0]

    def test_all_the_same_people_pass(self):
        r = self.run_check([[self.same]] * 12, [1] * 12)
        self.assertTrue(r["ok"])
        self.assertFalse(r["unsure"])

    def test_one_odd_frame_in_the_middle_is_tolerated_but_not_at_the_end(self):
        faces = [[self.same]] * 12
        self.assertTrue(self.run_check(faces[:5] + [[self.other]] + faces[6:], [1] * 12)["ok"])
        r = self.run_check(faces[:11] + [[self.other]], [1] * 12)
        self.assertFalse(r["ok"])

    def test_a_face_that_changed_fails(self):
        faces = [[self.same]] * 12
        r = self.run_check(faces[:3] + [[self.other]] * 2 + faces[5:], [1] * 12)
        self.assertFalse(r["ok"])
        self.assertIn("isn't one of the people in your video", r["why"][0])

    def test_someone_new_joining_fails(self):
        r = self.run_check([[self.same]] * 12, [1] * 6 + [2] * 6)
        self.assertFalse(r["ok"])
        self.assertIn("someone new joins", r["why"][0])

    def test_no_faces_seen_is_unsure(self):
        r = self.run_check([[]] * 12, [1] * 12)
        self.assertTrue(r["ok"])
        self.assertTrue(r["unsure"])


def post(app, path, body=None):
    return route(app, "POST", "/api/" + path, {}, body or {})


@unittest.skipUnless(HAS_FFMPEG, "needs ffmpeg")
class TheBox(Base):
    """The Carry on box on a video's page: Gemma reads it; a time with nothing else gets a question."""
    ollama_responder = staticmethod(gemma)

    def setUp(self):
        super().setUp()
        video = pattern_video(self.root / "made_up.mp4", 4)
        self.iid = self.app.library.add("result", "made-up upload", files={"video": [str(video)]}, recipe={"uploaded": "x.mp4"})

    def test_only_a_time_asks_what_happens_next(self):
        r = post(self.app, f"library/{self.iid}/carry_on", {"motion": "cut the video at 0:02", "seconds": 20})
        self.assertNotIn("job", r)
        self.assertTrue(r["question"]["text"].startswith("What happens next, from 0:0"))
        self.assertTrue(r["question"]["picture"].startswith("data:image/jpeg;base64,"))
        self.assertEqual((r["at"], r["seconds"]), (2.0, 20.0))
        r = post(self.app, f"library/{self.iid}/carry_on", {"what": "the made-up kite climbs", "at": r["at"], "seconds": r["seconds"]})
        params = self.app.jobs.get(r["job"])["steps"][0]["params"]
        self.assertEqual((params["start_at"], params["seconds"], params["motion"]), (2.0, 20.0, "the made-up kite climbs"))
        self.assertEqual(r["note"], "Carrying on from 0:02 for 20 seconds")

    def test_a_length_in_the_words_counts(self):
        r = post(self.app, f"library/{self.iid}/carry_on", {"motion": "carry on for 12 seconds, the made-up kite climbs", "seconds": 5})
        params = self.app.jobs.get(r["job"])["steps"][0]["params"]
        self.assertEqual((params["seconds"], params["motion"], params["start_at"]), (12.0, "the made-up kite climbs", None))


class PromptBar(unittest.TestCase):
    def test_scenes_follow_each_other_and_a_new_place_starts_from_a_new_picture(self):
        from app.videos import _scenes
        got = _scenes({"scenes": ["she waves", {"what": "they walk out", "place": "a made-up beach", "seconds": 300}]})
        self.assertEqual(got[0], {"what": "she waves", "place": "", "seconds": 5.0})
        self.assertEqual(got[1], {"what": "they walk out", "place": "a made-up beach", "seconds": vp.MAX_CARRY})


if __name__ == "__main__":
    unittest.main()
