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
        if "waiter" in typed:
            return json.dumps({"start_at": None, "seconds": None, "what": typed, "new_people": True})
        if "zoom out" in typed:
            return json.dumps({"start_at": None, "seconds": None, "what": "", "camera": "zoom out", "show_everyone": True})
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


def two_people(root: Path) -> dict:
    people = one_person(root)
    pic = root / "person_2_face.png"
    Image.new("RGB", (320, 320), (120, 90, 70)).save(pic)
    vec = root / "person_2.npy"
    np.save(vec, np.ones((2, 4), np.float32))
    people["people"].append({"name": "Person 2", "references": [str(pic)], "sheet": str(pic), "vectors": str(vec),
                             "in_scene": True, "seen": 7, "first": 0.0, "last": 1.5})
    return people


def shown(*names, unknown=0):
    """A one-picture check that recognised these people (and saw `unknown` faces of someone else)."""
    return {"ok": not unknown, "unsure": False, "matched_frames": 1 if names else 0, "drifting": int(bool(unknown)),
            "why": [], "rows": [{"faces": len(names) + unknown, "matched": len(names), "unknown": unknown, "turned": 0,
                                 "small": 0, "scores": {n: 0.7 for n in names}, "extra": False, "changed": []}]}


def checks(single, pieces):
    """check_frames for a test: one-picture checks (the start, a new start picture) and piece checks apart; a list
    is used in order, anything else every time."""
    one = iter(single) if isinstance(single, list) else None
    many = iter(pieces) if isinstance(pieces, list) else None

    def check(app, frames, *a, **k):
        if len(frames) == 1:
            return next(one) if one else single
        return next(many) if many else pieces
    return check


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

    def test_each_try_with_the_last_second_carried_in_keeps_its_own_file(self):
        """A real check (25 Nov 2026): ComfyUI names every try the same once its copy is deleted, so the cut tries
        overwrote each other and the kept one was deleted with the others ("ffmpeg couldn't make the file")."""
        from types import SimpleNamespace
        from app.video_blocks import _cut_guide
        ctx = SimpleNamespace(app=self.app)
        outs = []
        for _ in range(3):
            clip = pattern_video(self.root / "vyru_clip_00011_.mp4", 3)
            outs.append(_cut_guide(ctx, clip))
        self.assertEqual(len(set(outs)), 3)
        self.assertTrue(all(o.is_file() for o in outs))

    def kinds(self):
        return [next(n["class_type"] for n in g.values() if n["class_type"] in ("TextEncodeMOSSImageEdit", "MiniMaxH3ImageToVideo",
                                                                                 "MiniMaxH3ReferenceToVideo"))
                for g in self.comfy.prompts.values()]

    def prompt_of(self, kind="MiniMaxH3ReferenceToVideo"):
        g = next(g for g in self.comfy.prompts.values() if any(n["class_type"] == kind for n in g.values()))
        return next(n for n in g.values() if n["class_type"] == kind)["inputs"]["prompt"]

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
                mock.patch("app.video_people.check_frames", side_effect=checks(shown("Person 1"), [report(False, bad=3), report(True)])):
            res = self.run_job("video.extend", {"video": str(video), "motion": "the made-up pair talks"}, "heavy")
        self.assertEqual(self.kinds(), ["MiniMaxH3ImageToVideo", "MiniMaxH3ImageToVideo"])
        item = self.app.library.get(res["items"][0])
        self.assertNotIn("review", item["tags"])
        prompt = list(self.comfy.prompts.values())[-1]["10"]["inputs"]["prompt"]
        self.assertNotIn("no one new", prompt)
        self.assertIn("Everyone keeps the same face", prompt)

    def test_a_zoom_is_made_once_and_a_pan_goes_on(self):
        video = pattern_video(self.root / "made_up.mp4", 3)
        self.run_job("video.extend", {"video": str(video), "motion": "the made-up kite climbs", "seconds": 12,
                                      "camera": "zoom_out"}, "heavy")
        prompts = [g["10"]["inputs"]["prompt"] for g in self.comfy.prompts.values()]
        self.assertEqual([("pulls back" in p) for p in prompts], [True, False, False])
        self.comfy.prompts.clear()
        self.run_job("video.extend", {"video": str(video), "motion": "the made-up kite climbs", "seconds": 12,
                                      "camera": "pan_left"}, "heavy")
        prompts = [g["10"]["inputs"]["prompt"] for g in self.comfy.prompts.values()]
        self.assertTrue(all("pans smoothly to the left" in p for p in prompts))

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
            seen = iter([drifted, drifted, after])   # the start's look, then before and after bringing it back
            with mock.patch("app.video_people.people_of_video", return_value=people), \
                    mock.patch("app.video_people.main_people", return_value=1), \
                    mock.patch("app.video_people.check_frames", side_effect=lambda app, frames, *a, **k: next(seen) if len(frames) == 1 else report()):
                self.run_job("video.extend", {"video": str(clip), "motion": "the made-up pair talks"}, "heavy")
            self.assertEqual(self.kinds(), ["TextEncodeMOSSImageEdit", "MiniMaxH3ImageToVideo"])
            logged = "".join(f.read_text() for f in self.app.paths.logs.glob("vyru-*.log"))
            self.assertIn(used, logged)
        moss = next(g for g in self.comfy.prompts.values() if any(n["class_type"] == "TextEncodeMOSSImageEdit" for n in g.values()))
        self.assertIn("must match the people in Picture 2", json.dumps(moss))

    def test_a_new_place_draws_the_same_people_from_their_own_pictures(self):
        """A real check (25 Nov 2026): MOSS drew new, generic people from the words; H3's reference model, given each
        person's own pictures from the video, kept them in a new place."""
        video = pattern_video(self.root / "made_up.mp4", 3)
        people = two_people(self.root / "people")
        with mock.patch("app.video_people.people_of_video", return_value=people), \
                mock.patch("app.video_people.main_people", return_value=2), \
                mock.patch("app.video_people.check_frames", return_value=report()):
            res = self.run_job("video.new_place", {"video": str(video), "place": "on a made-up beach at sunset",
                                                   "motion": "they walk along the water"}, "heavy")
        self.assertEqual(self.kinds(), ["MiniMaxH3ReferenceToVideo"])
        words = self.prompt_of()
        self.assertIn("They are now on a made-up beach at sunset", words)
        self.assertIn("<Subject 1> (Person 1) is the person in <Picture 1>", words)
        self.assertIn("<Subject 2> (Person 2) is the person in <Picture 2>", words)
        item = self.app.library.get(res["items"][0])
        self.assertEqual(item["recipe"]["details"]["place"], "on a made-up beach at sunset")
        self.assertTrue(item["recipe"]["keep_faces"])

    def test_a_new_place_needs_the_reference_model(self):
        video = pattern_video(self.root / "made_up.mp4", 3)
        with mock.patch("app.video_blocks.reference_ready", return_value=False):
            jid = self.app.jobs.create("made-up", [{"name": "s", "block": "video.new_place", "params": {
                "video": str(video), "place": "a made-up beach", "poll": 0.02}}], "heavy", start_now=True)
            self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "failed")
        self.assertIn("reference model", job["error_plain"])

    def carry_two(self, single, bodies=2, **more):
        video = pattern_video(self.root / "made_up.mp4", 3)
        people = two_people(self.root / "people")
        with mock.patch("app.video_people.people_of_video", return_value=people), \
                mock.patch("app.video_people.main_people", return_value=bodies), \
                mock.patch("app.video_people.check_frames", side_effect=checks(single, report())):
            return self.run_job("video.extend", {"video": str(video), "motion": "the made-up pair talks", **more}, "heavy")

    def test_someone_in_the_frame_without_a_face_is_drawn_from_their_own_pictures(self):
        """The real case of 24 Nov 2026: one face showed, the other person only as a body; zooming out made up
        someone else. The MOSS start picture tried first never matched (a real check: generic people every time);
        now the clip is made from their own pictures (keep faces), ending on a shot with both of them."""
        res = self.carry_two([shown("Person 1")])
        self.assertEqual(self.kinds(), ["MiniMaxH3ReferenceToVideo"])
        words = self.prompt_of()
        self.assertIn("<Subject 2> (Person 2)", words)
        self.assertIn("ends on a wider shot with everyone fully in view", words)
        g = next(iter(self.comfy.prompts.values()))
        self.assertEqual(g["31"]["inputs"]["image"], ["33", 0])            # the last second carried in
        self.assertEqual(g["31"]["inputs"]["frame_idx"], 0)
        self.assertTrue(any(n.startswith("vyru_guide_0") for n in self.comfy.uploads))
        item = self.app.library.get(res["items"][0])
        self.assertEqual(item["recipe"]["faces"], {"kept": True, "why": "someone to show isn't in the frame"})

    def test_a_longer_carry_on_keeps_faces_and_a_short_one_with_faces_showing_is_fast(self):
        self.carry_two(shown("Person 1", "Person 2"), seconds=10)
        self.assertEqual(self.kinds(), ["MiniMaxH3ReferenceToVideo"] * 2)
        self.assertIn("One continuous shot with no cuts, framed as in <Picture 3>", self.prompt_of())
        self.comfy.prompts.clear()
        self.carry_two(shown("Person 1", "Person 2"), seconds=5)
        self.assertEqual(self.kinds(), ["MiniMaxH3ImageToVideo"])

    def test_the_faces_chip_wins(self):
        self.carry_two(shown("Person 1", "Person 2"), seconds=10, keep_faces=False)
        self.assertEqual(self.kinds(), ["MiniMaxH3ImageToVideo"] * 2)
        self.comfy.prompts.clear()
        self.carry_two(shown("Person 1", "Person 2"), seconds=5, keep_faces=True)
        self.assertEqual(self.kinds(), ["MiniMaxH3ReferenceToVideo"])

    def test_without_the_reference_model_it_carries_on_fast(self):
        with mock.patch("app.video_blocks.reference_ready", return_value=False):
            res = self.carry_two(shown("Person 1", "Person 2"), seconds=10)
        self.assertEqual(self.kinds(), ["MiniMaxH3ImageToVideo"] * 2)
        self.assertEqual(self.app.library.get(res["items"][0])["recipe"]["faces"]["why"], "the reference model isn't installed")

    def test_everyone_shown_needs_no_new_picture(self):
        self.carry_two(shown("Person 1", "Person 2"))
        self.assertEqual(self.kinds(), ["MiniMaxH3ImageToVideo"])

    def test_a_drifted_face_is_not_a_missing_person(self):
        """A face that's there but measures as someone else is brought back in the same framing, not redrawn."""
        self.carry_two(shown("Person 1", unknown=1))
        self.assertNotIn("TextEncodeMOSSImageEdit", self.kinds()[:1])

    def test_someone_who_stepped_out_of_the_frame_stays_out(self):
        self.carry_two(shown("Person 1"), bodies=1)
        self.assertEqual(self.kinds(), ["MiniMaxH3ImageToVideo"])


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

    def test_the_cast_at_the_start_fills_up_from_the_people_seen_last(self):
        people = {"people": [{"name": "Person 1", "in_scene": True, "last": 9.0},
                             {"name": "Person 2", "in_scene": False, "last": 4.0},
                             {"name": "Person 3", "in_scene": False, "last": 7.0}]}
        self.assertEqual([p["name"] for p in vp.cast_at(people, 1)], ["Person 1"])
        self.assertEqual([p["name"] for p in vp.cast_at(people, 2)], ["Person 1", "Person 3"])
        self.assertEqual([p["name"] for p in vp.cast_at(people, None)], ["Person 1"])

    def test_skin_colour_reads_the_cheeks(self):
        img = Image.new("RGB", (200, 200), (0, 0, 255))
        img.paste((200, 150, 120), (60, 60, 140, 140))               # a made-up face, skin-coloured
        kps = [[80, 80], [120, 80], [100, 100], [85, 120], [115, 120]]
        got = vp.skin_colour(img, kps)
        want = vp.lab(np.array([200, 150, 120]))
        self.assertLess(vp.skin_distance(got, want), 1.0)
        self.assertAlmostEqual(float(vp.lab(np.array([255, 255, 255]))[0]), 100.0, delta=0.5)
        self.assertIsNone(vp.skin_colour(img, [[80, 80], [85, 80], [82, 90], [80, 95], [85, 95]]))   # too small

    def test_the_upper_body_is_measured_in_faces(self):
        box, inside = vp.torso_box([100, 50, 140, 100], (640, 480))
        self.assertEqual(box, [72, 100, 168, 200])
        self.assertEqual(inside, 1.0)
        _, low = vp.torso_box([100, 400, 140, 450], (640, 480))
        self.assertLess(low, vp.TORSO_INSIDE)                         # a face at the bottom: no body to compare

    def test_a_persons_look_is_measured_against_their_own_video(self):
        """Skin colour and upper body from the video itself, with how much they moved there (the limits)."""
        from types import SimpleNamespace
        import tempfile
        folder = Path(tempfile.mkdtemp())
        members = []
        for k, skin in enumerate([(200, 150, 120), (205, 152, 121), (196, 148, 118), (201, 151, 119)]):
            img = Image.new("RGB", (320, 480), (30, 60, 90))
            img.paste(skin, (120, 60, 200, 140))                     # a made-up face
            img.paste((40, 120, 60), (90, 140, 230, 300))            # a made-up green top
            p = folder / f"f{k}.png"
            img.save(p)
            members.append({"frame": str(p), "t": 2.0 * k, "box": [120, 60, 200, 140], "side": 80, "front": 1.0,
                            "quality": 80.0, "kps": [[140, 90], [180, 90], [160, 105], [145, 125], [175, 125]]})
        store = SimpleNamespace(has=lambda *names: True)
        vecs = np.array([[1, 0, 0], [0.9, 0.436, 0], [0.95, 0.312, 0], [0.92, 0.39, 0]], np.float32)
        with mock.patch("app.checks.measures.image_vectors", return_value=vecs):
            look = vp._person_look(1, members, folder, store)
        self.assertEqual(look["skin_seen"], 4)
        self.assertEqual(look["skin_limit"], vp.SKIN_FLOOR)        # it hardly moved: the floor
        self.assertEqual(look["torso_seen"], 4)
        self.assertTrue(Path(look["torso"]).is_file())
        self.assertAlmostEqual(look["torso_floor"], vp.TORSO_MOST, places=3)   # they agree too well: capped
        self.assertLess(vp.skin_distance(look["skin"], vp.lab(np.array([200, 150, 120]))), 2.0)

    def test_moss_gets_no_more_than_it_can_draw_on_the_card(self):
        """A real check, 25 Nov 2026: a new start picture for two people (the frame and two sheets, each 1 MP, and a
        1 MP result) sat on step 2 of 30 for over half an hour; one sheet fewer took 48 s. The pictures MOSS is given
        now stay within 3 MP with the result, and a lighter retry makes them smaller still."""
        from app.graphs import MOSS_BUDGET_MP, moss_edit

        def total(g, result):
            return result + sum(n["inputs"]["megapixels"] for n in g.values()
                                if n["class_type"] == "ImageScaleToTotalPixels")
        for n in (1, 2, 3):
            g = moss_edit(n, size_from_image=True)
            first = g["30"]["inputs"]["megapixels"]
            self.assertEqual(first, 1.0)                                # an edit keeps its picture's size
            self.assertLessEqual(total(g, first), MOSS_BUDGET_MP + 0.01)
            self.assertLessEqual(total(moss_edit(n, size_from_image=False), 1.0), MOSS_BUDGET_MP + 0.01)
        self.assertEqual([moss_edit(3)[f"3{i}"]["inputs"]["megapixels"] for i in range(3)], [1.0, 0.5, 0.5])
        self.assertEqual([moss_edit(2)[f"3{i}"]["inputs"]["megapixels"] for i in range(2)], [1.0, 1.0])   # as before
        self.assertEqual([moss_edit(3, megapixels=0.6)[f"3{i}"]["inputs"]["megapixels"] for i in range(3)],
                         [0.6, 0.6, 0.6])                               # bringing a piece's end back: as before

    def test_something_asked_for_coming_in_is_not_a_colour_change(self):
        """A real check (25 Nov 2026): a red umbrella the request asked for opened and the clip failed for colours."""
        start = Image.new("RGB", (256, 160), (90, 140, 200))
        umbrella = start.copy()
        umbrella.paste((220, 20, 30), (150, 10, 230, 90))          # a red thing over a corner of the picture
        warmer = Image.new("RGB", (256, 160), (150, 130, 150))     # the whole picture turned warmer
        s0 = vp.cell_casts(start)
        self.assertLess(vp.colour_shift(vp.cell_casts(umbrella), s0), 1.0)
        self.assertGreater(vp.colour_shift(vp.cell_casts(warmer), s0), 10.0)

    def test_a_slow_drift_fails_the_piece(self):
        """A real check (25 Nov 2026): faces drifted 0.89 -> 0.55 over three carry-ons and every frame passed the
        face limit. A piece now fails when a person looks clearly less like them than in the video itself."""
        rng = np.random.default_rng(5)
        base = rng.normal(size=16)
        vs = np.stack([(base + rng.normal(scale=0.25, size=16)) for _ in range(6)])
        vs /= np.linalg.norm(vs, axis=1, keepdims=True)
        own = float(((lambda s: (np.fill_diagonal(s, -1), s)[1])(vs @ vs.T)).max(axis=1).mean())
        rows = lambda like: [{"scores": {"Person 1": like}} for _ in range(12)]   # noqa: E731
        self.assertEqual(vp.drifted([("Person 1", vs)], rows(own - 0.05)), [])
        got = vp.drifted([("Person 1", vs)], rows(own - 0.3))
        self.assertEqual([g[0] for g in got], ["Person 1"])
        self.assertEqual(vp.drifted([("Person 1", vs)], rows(own - 0.3)[:2]), [])   # too few frames to say

    def test_guests_far_behind_are_known_but_not_in_the_scene(self):
        """A real check, 25 Nov 2026: a guest at the back (faces about 40 px beside the pair's 110 px) was drawn into the
        new start picture as a third person."""
        from types import SimpleNamespace
        rng = np.random.default_rng(11)
        a, b, g = rng.normal(size=64), rng.normal(size=64), rng.normal(size=64)
        sightings = []
        for k in range(8):
            for vec, side in ((a, 110), (b, 105), (g, 42)):
                v = vec + rng.normal(scale=0.05, size=64)
                sightings.append({"vec": v / np.linalg.norm(v), "frame": f"f{k}", "t": k * 0.5, "side": side, "score": 0.9,
                                  "front": 0.2, "quality": side * 0.9, "box": [0, 0, side, side], "kps": None})
        frames = [(k * 0.5, Path(f"f{k}")) for k in range(8)]
        app = SimpleNamespace(paths=SimpleNamespace(cache=Path(self.tmp)), check_models=SimpleNamespace(has=lambda *n: True),
                              log=SimpleNamespace(write=lambda *a, **k: None))
        with mock.patch("app.media.probe", return_value={"duration": 4.0}), \
                mock.patch("app.video_people._frames", side_effect=lambda app, video, until, folder: (folder.mkdir(parents=True, exist_ok=True), frames)[1]), \
                mock.patch("app.checks.measures.load_rgb", return_value=Image.new("RGB", (64, 64), (90, 90, 90))), \
                mock.patch("app.video_people._face_sightings", return_value=sightings), \
                mock.patch("app.video_people._references", return_value=[str(self.pic)]), \
                mock.patch("app.video_people.sheet_of", return_value=self.pic), \
                mock.patch("app.video_people._person_look", return_value={}), \
                mock.patch("app.video_people._colour_limit", return_value=8.0):
            got = vp.people_of_video(app, self.pic, 4.0, "realistic")
        self.assertEqual(len(got["people"]), 3)
        self.assertEqual(sorted(p["size"] for p in got["people"] if p["in_scene"]), [105.0, 110.0])
        self.assertEqual(len(vp.scene_people(got)), 2)

    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp()
        self.pic = Path(self.tmp) / "made_up.png"
        Image.new("RGB", (32, 32)).save(self.pic)

    def test_guests_far_behind_are_not_main_people(self):
        """A real check, 25 Nov 2026: in a made-up cafe the pair stood 410-460 px tall in 512, guests behind 84-158 px."""
        boxes = [[375, 35, 767, 445], [0, 43, 386, 504], [307, 131, 382, 230], [359, 147, 449, 231], [706, 119, 767, 265]]
        self.assertEqual(len(vp._main_boxes(boxes, 512)), 2)
        self.assertEqual(len(vp._main_boxes([[0, 0, 100, 150], [200, 0, 300, 140]], 512)), 2)   # a wide shot: both

    def test_a_body_without_a_face_is_found(self):
        from types import SimpleNamespace
        app = SimpleNamespace(check_models=SimpleNamespace(has=lambda *n: True))
        img = Image.new("RGB", (768, 512))
        persons = [{"label": "person", "box": [0, 40, 380, 500], "score": 0.9},
                   {"label": "person", "box": [380, 30, 767, 450], "score": 0.9}]
        faces = [{"box": [160, 80, 260, 220], "kps": [[0, 0]] * 5, "score": 0.9}]   # only the left one's face
        with mock.patch("app.checks.measures.objects", return_value=persons), \
                mock.patch("app.checks.measures.faces", return_value=faces):
            self.assertEqual(vp.faceless_bodies(app, img, "realistic"), (2, 1))
            self.assertIsNone(vp.faceless_bodies(app, img, "drawn"))

    def test_times_from_gemma(self):
        self.assertEqual(vp._seconds_value("3:15"), 195)
        self.assertEqual(vp._seconds_value(195), 195)
        self.assertEqual(vp._seconds_value("1:02:03"), 3723)
        self.assertIsNone(vp._seconds_value("soon"))
        self.assertEqual(vp.clock(195), "3:15")


class Prompts(unittest.TestCase):
    """Decided 24 Nov 2026: the video model runs without a negative side, so the words say only what happens."""

    def test_no_negative_words_go_to_the_video_model(self):
        import re
        from app.video_blocks import CAMERAS, motion_prompt
        for people in (True, False):
            for camera in ("",) + CAMERAS:
                p = motion_prompt("the made-up pair talks", camera, people)
                self.assertIsNone(re.search(r"\b(no|not|never|without|nobody)\b", p.lower()), p)
        self.assertNotIn("people", motion_prompt("a made-up kite flutters", "", False).lower())

    def test_each_persons_action_is_tied_to_them_even_in_one_piece(self):
        from types import SimpleNamespace
        from app.video_blocks import _beats
        asked = []

        class FakeGemma:
            def __init__(self, ctx):
                pass

            def json(self, messages, *a, **k):
                asked.append(messages)
                return {"beats": ["the made-up man on the left in a blue shirt lifts his cup; the woman on the right "
                                  "laughs"]}
        details = {"people": ["a made-up man in a blue shirt", "a made-up woman in a green dress"]}
        with mock.patch("app.story.writer.Gemma", FakeGemma):
            got = _beats(SimpleNamespace(), "they have coffee", details, 1, 5.0)
            self.assertEqual(_beats(SimpleNamespace(), "the kite climbs", {}, 1, 5.0), ["the kite climbs"])
        self.assertIn("on the left", got[0])
        self.assertEqual(len(asked), 1)
        self.assertIn("name each one by where they are", asked[0][0]["content"])
        self.assertIn('never what doesn\'t happen', asked[0][0]["content"])


class CheckRules(Base):
    """check_frames with made-up faces: a face that isn't one of the people, or someone new, fails the piece."""

    FRONT = [[40, 50], [80, 50], [60, 70], [45, 90], [75, 90]]
    TURNED_AWAY = [[40, 50], [80, 50], [79, 70], [45, 90], [75, 90]]

    def run_check(self, faces_per_frame, main_per_frame, start_count=1, kps=None, look=None, **more):
        people = one_person(self.root / "people")
        if look:
            people["people"][0]["look"] = look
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
            return [{"box": [0, 0, 120, 120], "score": 0.9, "kps": kps or self.FRONT, "vec": v} for v in current["faces"]]

        def face_vector(img, kps, store):
            return np.array(current["vecs"].pop(0), np.float32)

        def load(p):
            current["faces"] = lookup.get(str(p), [])
            current["vecs"] = list(lookup.get(str(p), []))
            return Image.new("RGB", (320, 240))
        with mock.patch.object(self.app.check_models, "has", return_value=True), \
                mock.patch("app.checks.measures.faces", faces), mock.patch("app.checks.measures.face_vector", face_vector), \
                mock.patch("app.checks.measures.load_rgb", load), \
                mock.patch("app.video_people.main_people", side_effect=lambda app, img, fam: next(mains)), \
                mock.patch("app.video_people.frozen", return_value=False):   # made-up frames are all alike
            return vp.check_frames(self.app, frames, people, start_count, "realistic", **more)

    same, other = [1, 0, 0, 0], [0, 1, 0, 0]

    def test_all_the_same_people_pass(self):
        r = self.run_check([[self.same]] * 12, [1] * 12)
        self.assertTrue(r["ok"])
        self.assertFalse(r["unsure"])

    def test_one_odd_frame_anywhere_fails(self):
        """Decided 24 Nov 2026: one wrong frame or a stranger fails a clip (it used to pass one in the middle)."""
        faces = [[self.same]] * 12
        self.assertFalse(self.run_check(faces[:5] + [[self.other]] + faces[6:], [1] * 12)["ok"])
        self.assertFalse(self.run_check(faces[:11] + [[self.other]], [1] * 12)["ok"])
        self.assertFalse(self.run_check(faces, [1] * 5 + [2] + [1] * 6)["ok"])

    def test_a_face_turned_away_is_not_taken_for_someone_else(self):
        r = self.run_check([[self.same]] * 5 + [[self.other]] + [[self.same]] * 6, [1] * 12)
        self.assertFalse(r["ok"])
        faces = [[self.same]] * 12
        with mock.patch("app.video_people._frontal", side_effect=lambda k: 0.1 if k[2][0] > 70 else 1.0):
            r = self.run_check(faces[:5] + [[self.other]] + faces[6:], [1] * 12, kps=self.TURNED_AWAY)
        self.assertEqual(r["rows"][5]["turned"], 1)
        self.assertEqual(r["rows"][5]["unknown"], 0)

    def test_side_on_faces_are_judged_when_the_video_showed_its_people_side_on(self):
        faces = [[self.same]] * 12
        with mock.patch("app.video_people._frontal", side_effect=lambda k: 0.1 if k[2][0] > 70 else 1.0):
            r = self.run_check(faces[:5] + [[self.other]] + faces[6:], [1] * 12, kps=self.TURNED_AWAY,
                               look={"least_front": 0.05})
        self.assertEqual((r["rows"][5]["turned"], r["rows"][5]["unknown"]), (0, 1))
        self.assertFalse(r["ok"])

    def test_someone_new_you_asked_for_doesnt_fail(self):
        faces = [[self.same]] * 6 + [[self.same, self.other]] * 6
        self.assertFalse(self.run_check(faces, [1] * 6 + [2] * 6)["ok"])
        self.assertTrue(self.run_check(faces, [1] * 6 + [2] * 6, allow_new=True)["ok"])

    def test_a_changed_skin_tone_fails(self):
        look = {"skin": [60.0, 15.0, 18.0], "skin_limit": 10.0}
        skins = iter([np.array([61.0, 16.0, 18.0])] * 6 + [np.array([60.0, 33.0, 18.0])] * 6)
        with mock.patch("app.video_people.skin_colour", side_effect=lambda img, kps: next(skins)):
            r = self.run_check([[self.same]] * 12, [1] * 12, look=look)
        self.assertFalse(r["ok"])
        self.assertEqual(r["changed_frames"], 6)
        self.assertIn("Person 1's skin tone changed in 6 of 12 frames", r["why"][0])
        self.assertEqual(r["rows"][0]["measures"]["Person 1"]["skin"], 1.12)

    def test_changed_colours_fail(self):
        start = self.root / "start.png"
        Image.new("RGB", (32, 32), (90, 90, 90)).save(start)
        cells = lambda a, b: np.tile(np.array([a, b]), (16, 1))   # noqa: E731 - every part of the picture alike
        casts = iter([cells(0.0, 0.0)] + [cells(1.0, 1.0)] * 11 + [cells(12.0, 3.0)])
        with mock.patch("app.video_people.cell_casts", side_effect=lambda img: next(casts)):
            r = self.run_check([[self.same]] * 12, [1] * 12, start=start)
        self.assertFalse(r["ok"])
        self.assertTrue(r["rows"][11]["colours"])
        self.assertEqual(r["why"], ["The colours changed in 1 of 12 frames."])

    def test_a_zoom_out_is_compared_with_the_videos_own_wider_pictures(self):
        """A real check (25 Nov 2026): a good zoom out failed on colours in 7 of 12 frames, because the man coming
        into the picture filled parts the start frame showed as the window."""
        start, wide = self.root / "start.png", self.root / "wide.png"
        Image.new("RGB", (32, 32), (90, 90, 90)).save(start)
        Image.new("RGB", (32, 32), (90, 90, 90)).save(wide)
        cells = lambda a, b: np.tile(np.array([a, b]), (16, 1))   # noqa: E731

        def check(frames, also):
            casts = iter([cells(0.0, 0.0)] + ([cells(10.0, 0.0)] if also else []) + frames)
            with mock.patch("app.video_people.cell_casts", side_effect=lambda img: next(casts)):
                return self.run_check([[self.same]] * 12, [1] * 12, start=start, also=also)
        zoom = [cells(1.0, 1.0)] * 4 + [cells(5.0, 9.0)] * 4 + [cells(10.0, 1.0)] * 4   # in between, then the wide shot
        self.assertFalse(check(zoom, None)["ok"])
        got = check(zoom, [wide])
        self.assertTrue(got["ok"], got["why"])
        self.assertEqual(got["rows"][11]["colour_shift"], 1.0)
        warmer = zoom[:11] + [cells(10.0, 12.0)]   # the end of the zoom warmer than anything in the video
        self.assertFalse(check(warmer, [wide])["ok"])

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


class StillToClip(Base):
    """A still brought to life (decided 24 Nov 2026: a made-up photo of a baby blinking got a woman added and its
    colours changed, and passed because most frames were fine): one wrong frame fails the clip."""

    def check(self, stranger_at=None, red_at=None, **more):
        from types import SimpleNamespace
        from app.video_blocks import check_clip
        start = self.root / "start.png"
        Image.new("RGB", (64, 64), (120, 110, 100)).save(start)
        frames = []
        for k in range(8):
            f = self.root / f"frame_{k}.png"
            Image.new("RGB", (64, 64), (200, 40, 40) if k == red_at else (120, 110, 100)).save(f)
            frames.append(f)

        def fake_check(path, req):
            out = [{"check": "character_match", "ok": True, "score": {"the person": 0.7}},
                   {"check": "blur", "ok": True}]
            if req.people is not None:
                out.append({"check": "count", "ok": path != str(frames[stranger_at]) if stranger_at is not None else True})
            return {"ok": all(x["ok"] for x in out), "results": out}
        ctx = SimpleNamespace(app=self.app)
        with mock.patch("app.media.sample_frames", return_value=frames), mock.patch.object(self.app, "check", fake_check), \
                mock.patch("app.video_blocks._people_in", return_value=1), \
                mock.patch("app.video_people.frozen", return_value=more.pop("frozen", False)):
            return check_clip(ctx, self.root / "made_up_clip.mp4", [{"name": "the person", "references": [str(start)]}],
                              "realistic", start, **more)

    def test_a_clean_clip_passes(self):
        self.assertTrue(self.check()["ok"])

    def test_one_frame_with_someone_new_fails(self):
        r = self.check(stranger_at=4)
        self.assertFalse(r["ok"])
        self.assertEqual(r["why"], ["Someone appears who isn't in the picture in 1 of 8 frames."])
        self.assertTrue(self.check(stranger_at=4, allow_new=True)["ok"])

    def test_a_clip_that_doesnt_move_fails(self):
        r = self.check(frozen=True)
        self.assertFalse(r["ok"])
        self.assertIn("froze", r["why"][0])

    def test_frozen_means_no_pixel_really_changes(self):
        import numpy as np
        rng = np.random.default_rng(3)
        base = rng.integers(0, 255, (96, 128, 3), dtype=np.uint8)
        noisy = [Image.fromarray(np.clip(base.astype(int) + rng.integers(-1, 2, base.shape), 0, 255).astype(np.uint8))
                 for _ in range(6)]
        self.assertTrue(vp.frozen(noisy))                               # compression noise only
        blink = [im.copy() for im in noisy]
        blink[3].paste((0, 0, 0), (60, 40, 72, 44))                      # a made-up eye closes for one frame
        self.assertFalse(vp.frozen(blink))

    def test_one_frame_with_other_colours_fails(self):
        r = self.check(red_at=2)
        self.assertFalse(r["ok"])
        self.assertEqual(r["colour_frames"], 1)
        self.assertIn("the colours change in 1 of 8 frames", r["why"][0].lower())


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

    def test_the_faces_chip_goes_with_the_request(self):
        for chip, want in (("on", True), ("off", False), (None, "absent")):
            body = {"motion": "the made-up kite climbs", "seconds": 10, **({"keep_faces": chip} if chip else {})}
            params = self.app.jobs.get(post(self.app, f"library/{self.iid}/carry_on", body)["job"])["steps"][0]["params"]
            self.assertEqual(params.get("keep_faces", "absent"), want)
        from app.server import route
        item = route(self.app, "GET", f"/api/library/{self.iid}", {}, {})
        self.assertTrue(item["keep_faces_ready"])

    def test_a_video_keeps_its_faces_choice(self):
        from app.server import route
        v = post(self.app, "videos", {"name": "Made-up", "add": [self.iid]})
        got = post(self.app, f"videos/{v['id']}/faces", {"keep_faces": "on"})
        self.assertEqual(got["keep_faces"], "on")
        self.assertEqual(route(self.app, "GET", f"/api/videos/{v['id']}", {}, {})["keep_faces"], "on")
        self.assertEqual(post(self.app, f"videos/{v['id']}/faces", {"keep_faces": "sideways"})["keep_faces"], "auto")

    def test_asking_for_someone_new_lets_new_faces_pass(self):
        r = post(self.app, f"library/{self.iid}/carry_on", {"motion": "a waiter comes over with the menu", "seconds": 5})
        self.assertTrue(self.app.jobs.get(r["job"])["steps"][0]["params"]["new_people"])
        r = post(self.app, f"library/{self.iid}/carry_on", {"motion": "the made-up kite climbs", "seconds": 5})
        self.assertNotIn("new_people", self.app.jobs.get(r["job"])["steps"][0]["params"])

    def test_zoom_out_is_a_camera_move_that_shows_everyone(self):
        """The real case of 24 Nov 2026: "zoom out, show the two people" went in as plain words."""
        r = post(self.app, f"library/{self.iid}/carry_on", {"motion": "just zoom out, show the two people", "seconds": 5})
        params = self.app.jobs.get(r["job"])["steps"][0]["params"]
        self.assertEqual((params["camera"], params["show_everyone"]), ("zoom_out", True))
        self.assertEqual(params["motion"], "The scene carries on naturally")

    def test_a_length_in_the_words_counts(self):
        r = post(self.app, f"library/{self.iid}/carry_on", {"motion": "carry on for 12 seconds, the made-up kite climbs", "seconds": 5})
        params = self.app.jobs.get(r["job"])["steps"][0]["params"]
        self.assertEqual((params["seconds"], params["motion"], params["start_at"]), (12.0, "the made-up kite climbs", None))


class PromptBar(unittest.TestCase):
    def test_scenes_follow_each_other_and_a_new_place_starts_from_a_new_picture(self):
        from app.videos import _scenes
        got = _scenes({"scenes": ["she waves", {"what": "they walk out", "place": "a made-up beach", "seconds": 300}]})
        same = {"new_people": False, "camera": "", "show_everyone": False}
        self.assertEqual(got[0], {"what": "she waves", "place": "", "seconds": 5.0, **same})
        self.assertEqual(got[1], {"what": "they walk out", "place": "a made-up beach", "seconds": vp.MAX_CARRY, **same})
        moved = _scenes({"scenes": [{"what": "", "camera": "zoom out", "show_everyone": True}]})[0]
        self.assertEqual((moved["camera"], moved["show_everyone"]), ("zoom_out", True))
        self.assertTrue(_scenes({"scenes": [{"what": "a friend joins them", "new_people": True}]})[0]["new_people"])


if __name__ == "__main__":
    unittest.main()


class CharactersRealCheck(Base):
    """The characters build's real check (made-up only) runs its own pieces through Vyru's job runner: its blocks and
    measures are tried here with the stand-ins, so the real run doesn't stop on a slip."""

    def test_whole_body_measures_compare_with_the_upload(self):
        from PIL import Image
        from app import realcheck5
        rng = np.random.default_rng(3)
        ref = [Image.new("RGB", (40, 60), (200, 120, 40)) for _ in range(4)]
        new = [Image.new("RGB", (40, 60), (200, 120, 40)), None]
        vec = rng.normal(size=8)
        vecs = lambda crops, store: np.stack([vec + rng.normal(scale=0.01, size=8) for _ in crops])   # noqa: E731
        with mock.patch("app.checks.measures.image_vectors", side_effect=lambda crops, store: (lambda v: v / np.linalg.norm(v, axis=1, keepdims=True))(vecs(crops, store))), \
                mock.patch("app.checks.measures.character_vectors", side_effect=vecs), \
                mock.patch("app.checks.measures.character_differences",
                           side_effect=lambda v, store: np.linalg.norm(v[:, None] - v[None], axis=2)):
            self.app.check_models.has = lambda *names: True
            got = realcheck5.compare_crops(self.app, ref, {"new": new, "lookalike_b": [ref[0]]})
        self.assertEqual(got["refs"], 4)
        self.assertEqual(got["new"]["n"], 1)
        self.assertGreater(got["upload"]["siglip"][0], 0.9)
        self.assertEqual(len(got["lookalike_b"]["ccip"]), 3)
        with mock.patch("app.checks.measures.find_things", side_effect=[[{"box": [0, 0, 10, 10], "score": 0.8}], []]):
            crops, scores = realcheck5.thing_crops(self.app, [self.still("x.png"), self.still("y.png")], "dog",
                                                   Path(self.root) / "crops")
        self.assertIsNone(crops[1])
        self.assertEqual(scores, [0.8, 0.0])

    def test_a_subject_check_runs_from_stills_to_measures(self):
        from app import realcheck5
        clip = self.run_job("video.animate", {"image": self.still(), "motion": "made-up dog", "seconds": 5,
                                              "checks": []}, "heavy")["files"][0]
        pic = self.still("dog.png")
        item = self.app.library.add("result", "made-up", files={"video": [clip]}, tags=["made", "video"])
        jobs = {}

        def make(state, files, items):
            jid = self.app.jobs.create("made-up", [{"name": "s", "block": "test.wait", "params": {}}], "light")
            self.app.jobs.set(jid, state=state)
            self.app.jobs.set_step(jid, 0, state="done", result={"files": files, "items": items})
            return jid
        draws = iter([make("done", [pic], ["a"]), make("done", [pic], ["b"]), make("done", [clip], [item])])
        carry = make("done", [clip, clip], [item])
        self.app.jobs.create = lambda *a, **k: next(draws)
        run = lambda jid, limit=3600: (self.app.jobs.get(jid), 60.0)   # noqa: E731
        files_of = lambda job: [f for s in job["steps"] for f in ((s.get("result") or {}).get("files") or [])]  # noqa: E731
        items_of = lambda job: [i for s in job["steps"] for i in ((s.get("result") or {}).get("items") or [])]  # noqa: E731
        out = Path(self.root) / "out"
        out.mkdir()
        reports, said = [], []
        found = [{"box": [0, 0, 20, 20], "score": 0.7}]
        with mock.patch("app.video_people.people_of_video", return_value={"people": [], "style": "realistic", "family": "realistic"}), \
                mock.patch("app.checks.measures.find_things", return_value=found), \
                mock.patch("app.realcheck5.compare_crops", return_value={"refs": 8}):
            realcheck5.characters_test(self.app, lambda m, p, b=None: {"job": carry}, run, files_of, items_of,
                                       lambda ok, t: reports.append((ok, t)), said.append, out, None, scenes=("dog",))
        self.assertEqual(len(reports), 1, reports)
        self.assertTrue(reports[0][0], reports[0][1])
        self.assertIn("'dog' found in 8/8 upload frames", reports[0][1])
        self.assertTrue((out / "ch_dog_crops.jpg").is_file())
        self.assertTrue((out / "ch_dog_b.png").is_file())

    def test_a_look_check_drops_armour_on_a_card_and_carries_on(self):
        from app import realcheck5
        clip = self.run_job("video.animate", {"image": self.still(), "motion": "made-up pair", "seconds": 5,
                                              "checks": []}, "heavy")["files"][0]
        logs = self.app.paths.root / "logs" / "small-tests-20990101-0000"
        logs.mkdir(parents=True)
        shutil.copyfile(clip, logs / "carry_upload.mp4")
        pic = self.still("armour.png")
        armour = self.app.library.add("result", "made-up armour", files={"image": [pic]})
        result = self.app.library.add("result", "made-up", files={"video": [clip]}, recipe={"looks": {"Mona": "x"}})

        def make(files, items):
            jid = self.app.jobs.create("made-up", [{"name": "s", "block": "test.wait", "params": {}}], "light")
            self.app.jobs.set(jid, state="done")
            self.app.jobs.set_step(jid, 0, state="done", result={"files": files, "items": items})
            return jid
        draw, carry = make([pic], [armour]), make([clip, clip], [result])
        self.app.jobs.create = lambda *a, **k: draw
        run = lambda jid, limit=3600: (self.app.jobs.get(jid), 60.0)   # noqa: E731
        files_of = lambda job: [f for s in job["steps"] for f in ((s.get("result") or {}).get("files") or [])]  # noqa: E731
        items_of = lambda job: [i for s in job["steps"] for i in ((s.get("result") or {}).get("items") or [])]  # noqa: E731
        asked = []

        def api(method, path, body=None):
            asked.append((path, body))
            return {"job": carry} if path.endswith("/carry_on") else post(self.app, path, body or {})
        out = Path(self.root) / "out"
        out.mkdir()
        reports, said = [], []
        with mock.patch("app.video_people.people_of_video", return_value=two_people(self.root / "people")):
            realcheck5.characters_test(self.app, api, run, files_of, items_of, lambda ok, t: reports.append((ok, t)),
                                       said.append, out, None, scenes=("look",))
        self.assertEqual(len(reports), 1, reports)
        self.assertTrue(reports[0][0], reports[0][1])
        self.assertIn("Mona's looks ['Mona – made-up armour'], wearing 0", " ".join(said))
        self.assertEqual(asked[-1][1]["keep_faces"], "on")
        self.assertTrue((out / "look_new_part.jpg").is_file())

    def test_reference_clips_follow_comfyuis_example(self):
        from app import realcheck5
        from app.graphs import minimax_r2v
        slow = minimax_r2v(6, 5, 832, 480, "clip", turbo=False)
        self.assertEqual(slow["14"]["inputs"]["steps"], 20)
        self.assertEqual(slow["12"]["inputs"]["model"], ["1", 0])
        self.assertNotIn("2", slow)
        g = minimax_r2v(6, 5, 832, 480, "clip")   # keep faces' speed-up (26 Nov): LoRA, shift, 8 steps, euler
        self.assertEqual(g["2"]["inputs"]["lora_name"], "minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors")
        self.assertEqual(g["3"]["class_type"], "MiniMaxH3SigmaShift")
        self.assertEqual((g["3"]["inputs"]["shift_video"], g["3"]["inputs"]["shift_audio"]), (6.0, 3.0))
        self.assertEqual(g["12"]["inputs"]["model"], ["3", 0])
        self.assertEqual(g["14"]["inputs"]["model"], ["3", 0])
        self.assertEqual(g["14"]["inputs"]["steps"], 8)
        self.assertEqual(g["13"]["inputs"]["sampler_name"], "euler")
        self.assertEqual(g["1"]["inputs"]["unet_name"], "minimax_h3_ref2va_pruned_int8_convrot.safetensors")
        self.assertEqual([k for k in g["10"]["inputs"] if k.startswith("ref_images.")],
                         [f"ref_images.ref_image_{i}" for i in range(6)])
        self.assertEqual(g["31"]["inputs"]["image"], ["33", 0])
        self.assertEqual(g["12"]["inputs"]["conditioning"], ["31", 0])
        self.assertNotIn("31", minimax_r2v(2, 5, 832, 480, None))
        realcheck5._register_ref_block()
        refs = [self.still(f"ref{i}.png") for i in range(3)]
        start = self.still("start.png")
        with mock.patch("app.modelcheck.check_graph"):
            res = self.run_job("test.h3_ref", {"refs": refs, "guide": "image", "start": start, "clip": None,
                                               "prompt": "<Subject 1> is the person in <Picture 1>", "seed": 101,
                                               "w": 832, "h": 480}, "heavy")
        self.assertTrue(Path(res["files"][0]).is_file())
        graph = list(self.comfy.prompts.values())[-1]
        loads = [graph[k]["inputs"]["image"] for k in ("40", "41", "42", "30")]
        self.assertEqual(len(set(loads)), 4)          # three references and the start picture, each its own
        self.assertEqual(graph["31"]["inputs"]["frame_idx"], 0)

    def test_the_reference_chain_check_runs_six_pieces_with_the_stand_ins(self):
        import shutil as _sh
        from app import realcheck5
        logs = Path(self.app.paths.root) / "logs" / "small-tests-20261125-0001"
        logs.mkdir(parents=True, exist_ok=True)
        res = self.run_job("video.animate", {"image": self.still(), "motion": "made-up pair talk", "seconds": 5,
                                             "checks": []}, "heavy")
        _sh.copyfile(res["files"][0], logs / "carry_upload.mp4")
        out = Path(self.root) / "out"
        out.mkdir()
        folder = Path(self.root) / "people"
        folder.mkdir()
        refs = [self.still(f"r{i}.png") for i in range(4)]
        people = {"people": [{"name": "Person 1", "in_scene": True, "sheet": refs[0], "references": refs[:2]},
                             {"name": "Person 2", "in_scene": True, "sheet": refs[2], "references": refs[2:]}],
                  "folder": str(folder), "family": "realistic"}
        reports, said = [], []

        def run(jid, limit=3600):
            self.app.runner.run_next()
            return self.app.jobs.get(jid), 60.0
        row = {"rows": [{"scores": {"Person 1": 0.8, "Person 2": 0.7}, "unknown": 0}]}
        with mock.patch("app.video_people.people_of_video", return_value=people), \
                mock.patch("app.video_people.check_frames", return_value=row), \
                mock.patch("app.video_people.main_people", return_value=2), \
                mock.patch("app.video_people.contact_sheet"), mock.patch("app.modelcheck.check_graph"):
            realcheck5.characters_test(self.app, None, run, None, None, lambda ok, t: reports.append((ok, t)),
                                       said.append, out, None, scenes=("ref2va_chain",))
        self.assertEqual(len(reports), 1, reports)
        self.assertTrue(reports[0][0], reports[0][1])
        self.assertIn("Person 1 0.8 → 0.8 → 0.8 → 0.8", reports[0][1])
        self.assertTrue((out / "rc_chain_joined.mp4").is_file())
        r2v = [g for g in self.comfy.prompts.values() if "10" in g and g["10"]["class_type"] == "MiniMaxH3ReferenceToVideo"]
        self.assertEqual(len(r2v), 6)
        self.assertEqual(len([k for k in r2v[0]["10"]["inputs"] if k.startswith("ref_images.")]), 5)   # 4 views + place
        self.assertIn("One continuous shot", r2v[0]["10"]["inputs"]["prompt"])
        self.assertTrue(all(g["31"]["inputs"]["image"] == ["33", 0] for g in r2v))   # the last second each time
