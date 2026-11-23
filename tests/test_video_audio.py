"""Video, audio, timeline and export — made-up material only, with stand-ins for ComfyUI and the audio helper."""
import io
import json
import sys
import unittest
from pathlib import Path

import numpy as np

from PIL import Image

from app import media
from app.standins import sample_video, sample_wav
from app.timeline import Timeline
from app.video_blocks import plan_shots
from app.graphs import h3_length, minimax_i2v
from tests.helpers import AppTestCase


def png_bytes(size=(832, 480), colour=(90, 140, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, "PNG")
    return buf.getvalue()


def shots_gemma(body):
    text = json.dumps(body.get("messages") or "")
    if "Split a video idea" in text:
        return json.dumps({"shots": [
            {"start": "new", "scene": "a made-up kite over a beach", "motion": "the kite climbs", "camera": "zoom_out", "seconds": 4},
            {"start": "continue", "motion": "the kite loops once", "camera": "orbit", "seconds": 4},
            {"start": "new", "scene": "", "motion": "a made-up dog runs after it", "seconds": 3}]})
    return "{}"


class Base(AppTestCase):
    def setUp(self):
        super().setUp()
        self.comfy.image_bytes = png_bytes()
        self.app.audio_command = [sys.executable, str(Path(__file__).resolve().parents[1] / "app" / "standins" / "audio_worker.py")]

    def run_job(self, block, params, weight="standard"):
        jid = self.app.jobs.create("made-up", [{"name": "s", "block": block, "params": {**params, "poll": 0.02}}], weight, start_now=True)
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done", job["error_plain"])
        return job["steps"][0]["result"]

    def still(self, name="still.png") -> str:
        p = self.root / name
        p.write_bytes(png_bytes())
        return str(p)


class VideoTests(Base):
    ollama_responder = staticmethod(shots_gemma)

    def test_frames_formula_and_graph(self):
        """Clip length follows ComfyUI's MiniMax H3 example (24 fps, length % 17 == 5); turbo uses 6 steps"""
        self.assertEqual(h3_length(5), 124)
        self.assertEqual(h3_length(5) % 17, 5)
        g = minimax_i2v(5, 832, 480, turbo=True)
        self.assertEqual(g["14"]["inputs"]["steps"], 6)
        self.assertEqual(g["10"]["inputs"]["length"], 124)

    def test_animate_a_still_keeps_a_checked_clip(self):
        """A still becomes a clip with its own poster; the face check looks at frames over the clip"""
        res = self.run_job("video.animate", {"image": self.still(), "motion": "a made-up kite flutters", "seconds": 5,
                                             "checks": []}, "heavy")
        clip = Path(res["files"][0])
        self.assertEqual(clip.suffix, ".mp4")
        item = self.app.library.get(res["items"][0])
        self.assertIn("video", item["files"])
        self.assertTrue(Path(item["files"]["image"][0]).is_file())
        graph = list(self.comfy.prompts.values())[-1]
        self.assertIn("kite flutters", graph["10"]["inputs"]["prompt"])
        self.assertEqual(len(self.comfy.uploads), 1)   # the still, uploaded as the first frame

    def kinds(self):
        return [next(n["class_type"] for n in g.values() if n["class_type"] in ("TextEncodeMOSSImageEdit", "MiniMaxH3ImageToVideo"))
                for g in self.comfy.prompts.values()]

    def test_carry_on_without_people_is_not_reanchored(self):
        """A reference with nobody in it has no faces to bring back: no re-anchor, so no invented person"""
        from unittest import mock
        prev = self.root / "prev.mp4"
        prev.write_bytes(sample_video())
        with mock.patch("app.video_blocks._people_in", return_value=0):
            res = self.run_job("video.extend", {"video": str(prev), "motion": "the made-up kite lifts away",
                                                "anchor": self.still("original.png"), "checks": []}, "heavy")
        self.assertEqual(self.kinds(), ["MiniMaxH3ImageToVideo"])
        self.assertIn("No people appear", list(self.comfy.prompts.values())[-1]["10"]["inputs"]["prompt"])
        self.assertEqual(len(res["files"]), 2)

    def test_reanchor_that_adds_someone_is_thrown_away(self):
        """If re-anchoring puts an extra person in the frame, the original last frame is used instead"""
        from unittest import mock
        prev = self.root / "prev.mp4"
        prev.write_bytes(sample_video())
        with mock.patch("app.video_blocks._people_in", side_effect=[1, 1, 2]):
            self.run_job("video.extend", {"video": str(prev), "motion": "the made-up pair walks on",
                                          "anchor": self.still("original.png"), "checks": []}, "heavy")
        self.assertEqual(self.kinds(), ["TextEncodeMOSSImageEdit", "MiniMaxH3ImageToVideo"])
        logged = "".join(f.read_text() for f in self.app.paths.logs.glob("vyru-*.log"))
        self.assertIn("reanchor_skipped", logged)

    def test_reanchor_that_looks_less_like_the_reference_is_thrown_away(self):
        """If the re-anchored frame looks less like the original person, the original last frame is used"""
        from unittest import mock
        prev = self.root / "prev.mp4"
        prev.write_bytes(sample_video())
        still = self.still("original.png")
        iid = self.app.library.add("result", "made-up fisherman", files={"image": [still]}, recipe={"asked": {"style": "realistic"}})
        seen = []

        def score(ctx, picture, refs, style):
            seen.append(style)
            return (True, 0.62) if Path(picture).name == "last.png" else (False, 0.12)
        with mock.patch("app.video_blocks._people_in", return_value=1), mock.patch("app.video_blocks._face_score", score):
            self.run_job("video.extend", {"video": str(prev), "motion": "the made-up fisherman stands up",
                                          "anchor": iid, "checks": []}, "heavy")
        first = list(self.comfy.prompts.values())[-1]
        logged = "".join(f.read_text() for f in self.app.paths.logs.glob("vyru-*.log"))
        self.assertIn("\"less_alike\": true", logged)
        self.assertEqual(seen, ["realistic", "realistic"])        # compared with the face model of a photo
        self.assertTrue(any(str(v).endswith("last.png") for n in first.values() for v in n["inputs"].values()))

    def test_a_clip_from_a_still_is_compared_with_the_still_too(self):
        """A character's clip from a still: frames are compared with the sheet and with the still"""
        from unittest import mock
        sheet = self.still("made_up_sheet.png")
        cid = self.app.library.add("character", "Made-up Wren", files={"sheet": [sheet]}, data={"state": "ready", "style": "realistic"})
        still = self.still("made_up_still.png")
        seen = []

        def fake_check(ctx, clip, refs, style, start=None):
            seen.append(refs)
            return {"ok": True, "frames": 5, "judged": 5, "drifting": 0, "scores": [], "extra_people_frames": 0, "why": []}
        with mock.patch("app.video_blocks.check_clip", fake_check):
            self.run_job("video.animate", {"image": still, "characters": [cid], "motion": "she smiles"}, "heavy")
        self.assertEqual(seen[0][0]["references"], [sheet, still])

    def test_carry_on_reanchors_the_last_frame(self):
        """Carrying on: the last frame is brought back to the original first, then animated, then joined"""
        from unittest import mock
        prev = self.root / "prev.mp4"
        prev.write_bytes(sample_video())
        anchor = self.still("original.png")
        with mock.patch("app.video_blocks._people_in", return_value=1):
            res = self.run_job("video.extend", {"video": str(prev), "motion": "the made-up kite dives", "anchor": anchor,
                                                "checks": []}, "heavy")
        kinds = [next(n["class_type"] for n in g.values() if n["class_type"] in ("TextEncodeMOSSImageEdit", "MiniMaxH3ImageToVideo"))
                 for g in self.comfy.prompts.values()]
        self.assertEqual(kinds, ["TextEncodeMOSSImageEdit", "MiniMaxH3ImageToVideo"])   # re-anchor, then animate
        joined = Path(res["files"][1])
        self.assertAlmostEqual(media.probe(self.app, joined)["duration"], 2.0, delta=0.3)

    def test_long_video_from_shots(self):
        """Gemma's shot list: new stills are drawn, carry-ons continue, everything is joined and put on a timeline"""
        res = self.run_job("video.long", {"description": "a made-up kite and dog on a beach", "seconds": 12,
                                          "style": "cartoon", "checks": []}, "heavy")
        self.assertEqual([s["start"] for s in res["shots"]], ["new", "continue", "new"])
        self.assertTrue(res["timeline"])
        t = Timeline.load(self.app, res["timeline"])
        self.assertEqual(len(t.track("video")["clips"]), 3)
        self.assertTrue(Path(res["files"][0]).is_file())

    def test_shot_plan_cleaning(self):
        """The first shot is always new, lengths are kept between 2 and 10 seconds, the total is kept"""
        shots = plan_shots({"shots": [{"start": "continue", "motion": "x", "seconds": 30},
                                      {"start": "new", "motion": "y", "seconds": 1}] + [{"start": "continue", "motion": "z", "seconds": 5}] * 10},
                           total=20)
        self.assertEqual(shots[0]["start"], "new")
        self.assertEqual(shots[0]["seconds"], 10)
        self.assertEqual(shots[1]["seconds"], 2)
        self.assertLessEqual(sum(s["seconds"] for s in shots), 25)

    def test_smoothing_without_a_model_says_so(self):
        """Smoothing needs a model that isn't installed: a plain message pointing to Models and updates"""
        prev = self.root / "prev.mp4"
        prev.write_bytes(sample_video())
        jid = self.app.jobs.create("made-up", [{"name": "s", "block": "video.smooth", "params": {"video": str(prev)}}], "heavy", start_now=True)
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "failed")
        self.assertIn("Models and updates", job["error_plain"])


    def test_smoothing_returns_the_smoothed_clip_not_the_one_put_in(self):
        """ComfyUI also lists the clip that was put in; the result is the smoothed clip with twice the frames"""
        prev = self.root / "prev.mp4"
        prev.write_bytes(sample_video())
        self.app.settings.set("smoothing_model", "film_net_fp16.safetensors")
        res = self.run_job("video.smooth", {"video": str(prev)}, "heavy")
        out = media.probe(self.app, Path(res["files"][0]))
        self.assertEqual(len(res["files"]), 1)
        self.assertAlmostEqual(out["fps"], 48, delta=1)


class AudioTests(Base):
    def test_voice_lines_each_become_a_clip(self):
        """Each line becomes its own sound file in the library, spoken in the chosen voice"""
        sample = self.root / "made_up_voice.wav"
        sample.write_bytes(sample_wav(12.0, 24000))
        vid = self.run_job("voice.from_sample", {"sample": str(sample), "name": "Made-up narrator", "language": "en"})["voice"]
        res = self.run_job("audio.voice", {"voice": vid, "text": "Hello there.\nThis is made up."})
        self.assertEqual(len(res["files"]), 2)
        self.assertTrue(all(media.probe(self.app, Path(f))["audio"] for f in res["files"]))
        self.assertEqual(self.app.library.get(res["items"][0])["recipe"]["asked"]["language"], "en")

    def test_voice_failure_is_plain(self):
        """A failure inside the audio helper comes back as a plain message"""
        jid = self.app.jobs.create("made-up", [{"name": "s", "block": "audio.voice", "params": {"text": "FAIL"}}], "standard")
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "failed")
        self.assertIn("audio helper", job["error_plain"])

    def test_sound_effect_through_comfyui(self):
        """A sound effect is drawn by Stable Audio 3 small in ComfyUI and kept as sound"""
        res = self.run_job("audio.effects", {"description": "a made-up door creak", "seconds": 3})
        self.assertTrue(res["files"][0].endswith(".flac"))
        graph = list(self.comfy.prompts.values())[-1]
        self.assertEqual(graph["5"]["inputs"]["seconds"], 3.0)

    def test_subtitles_from_speech_onto_a_timeline(self):
        """Speech becomes an .srt file and subtitles on the timeline"""
        speech = self.root / "speech.wav"
        speech.write_bytes(sample_wav(2.0))
        t = Timeline.new(self.app, "made-up")
        res = self.run_job("audio.transcribe", {"audio": str(speech), "timeline": t.data["id"]})
        self.assertIn("Welcome to the made-up harbor.", Path(res["files"][0]).read_text())
        self.assertEqual(len(Timeline.load(self.app, t.data["id"]).track("subtitles")["clips"]), 2)


class SpeechCheckTests(unittest.TestCase):
    def test_babble_after_the_line_is_found_and_cut(self):
        """What the voice says is compared with the line; babble after it gets a cut point; spellings agree"""
        from app.audio_worker import match_speech
        said = "Welcome to the made-up harbor. Welk. In the copy and in ya, welg shia."
        heard = [(w, i * 0.4, i * 0.4 + 0.4) for i, w in enumerate(said.split())]
        score, end = match_speech("Welcome to the made-up harbour.", heard)
        self.assertEqual((score, end), (1.0, 2.0))
        score, end = match_speech("Nobody knows why.", [("Something", 0, 1), ("else", 1, 2)])
        self.assertLess(score, 0.5)
        self.assertIsNone(end)

    def test_one_misheard_word_still_passes(self):
        """'lit' heard as 'wet' is one word in fifteen: still a good take, cut after 'quiet'"""
        from app.audio_worker import match_speech
        said = "The lanterns are wet, the boats are in, and tonight the gulls are unusually quiet. Ah!"
        heard = [(w, i * 0.4, i * 0.4 + 0.4) for i, w in enumerate(said.split())]
        score, end = match_speech("The lanterns are lit, the boats are in, and tonight the gulls are unusually quiet.", heard)
        self.assertGreaterEqual(score, 0.85)
        self.assertAlmostEqual(end, 6.0)


class TimelineTests(Base):
    def make(self):
        t = Timeline.new(self.app, "made-up")
        v = self.root / "clip.mp4"
        v.write_bytes(sample_video())
        a = self.root / "voice.wav"
        a.write_bytes(sample_wav(1.0, 48000, 300))
        m = self.root / "music.wav"
        m.write_bytes(sample_wav(3.0, 48000, 600))
        return t, t.add_clip("video", str(v)), t.add_clip("video", self.still(), seconds=2), \
            t.add_clip("voice", str(a), start=0.5), t.add_clip("music", str(m), start=0)

    def test_fill_setting_renders_without_bars(self):
        """A timeline set to fill crops other shapes to the frame; undo brings bars back"""
        t, *_ = self.make()
        t.set_shape("vertical")
        t.set_fit("fill")
        out = t.render(self.root / "fill.mp4", preview=True)
        frame = media.last_frame(self.app, out, self.root / "fill.png")
        with Image.open(frame) as im:
            self.assertGreater(int(np.asarray(im.convert("L").crop((0, 0, im.width, 20))).max()), 30)
        t.undo()
        self.assertNotEqual(t.data.get("fit"), "fill")

    def test_edits_and_undo(self):
        """Trim, split, move and remove; every step can be undone"""
        t, c1, c2, *_ = self.make()
        self.assertEqual(t.duration(), 3.0)
        a, b = t.split(c2["id"], 2.0)
        self.assertEqual((a["out"], b["start"], b["in"]), (1.0, 2.0, 1.0))
        t.trim(c1["id"], out_s=0.5)
        t.move(b["id"], 5.0)
        self.assertEqual(t.duration(), 6.0)
        for _ in range(3):
            self.assertTrue(t.undo())
        self.assertEqual(len(t.track("video")["clips"]), 2)
        self.assertEqual(t.duration(), 3.0)

    def test_wrong_track_and_tiny_clips_are_refused(self):
        """Sound can't go on the video track; a clip can't be trimmed to nothing"""
        from app.engine.watchdog import PlainError
        t, c1, *_ = self.make()
        with self.assertRaises(PlainError):
            t.add_clip("video", str(self.root / "voice.wav"))
        with self.assertRaises(PlainError):
            t.trim(c1["id"], in_s=0.0, out_s=0.05)

    def test_render_with_music_dipping_under_voice(self):
        """The render has sound and picture for the whole length; music dips while the voice speaks"""
        t, *_ = self.make()
        t.add_text("titles", "A made-up title", 0, 1, "middle")
        t.subtitles_from_text("Made-up words. Spoken here.", 0.5)
        res = self.run_job("timeline.render", {"timeline": t.data["id"], "preset": "vertical"}, "heavy")
        info = media.probe(self.app, Path(res["files"][0]))
        self.assertEqual((info["width"], info["height"]), (1080, 1920))
        self.assertAlmostEqual(info["duration"], 3.0, delta=0.15)
        self.assertTrue(res["files"][1].endswith(".srt"))
        graph = sorted(self.app.paths.data.rglob("filter.txt"))   # work files are cleaned up after the render
        self.assertEqual(graph, [])

    def test_srt_times(self):
        """Subtitles from the script are timed by reading speed and written as .srt"""
        t = Timeline.new(self.app, "made-up")
        t.subtitles_from_text("One made-up line. Another one here.", 1.0)
        srt = t.srt()
        self.assertIn("00:00:01,000 -->", srt)
        self.assertIn("Another one here.", srt)


class ExportTests(Base):
    def test_comic_page_and_pdf(self):
        """Four panels become a print-size strip; pages become one PDF"""
        pics = [self.still(f"p{k}.png") for k in range(4)]
        res = self.run_job("comic.page", {"images": pics})
        with Image.open(res["files"][0]) as page:
            self.assertEqual(page.size, (2480, 3508))
        res = self.run_job("export.pdf", {"images": pics[:2], "name": "made-up"})
        self.assertTrue(Path(res["files"][0]).read_bytes().startswith(b"%PDF"))

    def test_platform_preset(self):
        """A clip fitted to vertical 1080×1920"""
        v = self.root / "clip.mp4"
        v.write_bytes(sample_video())
        res = self.run_job("export.video_preset", {"video": str(v), "preset": "vertical"})
        info = media.probe(self.app, Path(res["files"][0]))
        self.assertEqual((info["width"], info["height"]), (1080, 1920))

    def test_fill_crops_instead_of_bars(self):
        """Fill the frame: a landscape clip fills a vertical frame (no black bars left or right)"""
        v = self.root / "clip.mp4"
        v.write_bytes(sample_video())
        res = self.run_job("export.video_preset", {"video": str(v), "preset": "vertical", "fit": "fill"})
        out = Path(res["files"][0])
        frame = media.last_frame(self.app, out, self.root / "f.png")
        with Image.open(frame) as im:
            top = im.convert("L").crop((0, 0, im.width, 40))
            self.assertGreater(int(np.asarray(top).max()), 30)   # picture right up to the top edge, no bar
        self.assertIn("crop=1080:1920", media.fit_filter(1080, 1920, "fill"))
        self.assertIn("pad=1080:1920", media.fit_filter(1080, 1920, "bars"))


class LipSyncTests(Base):
    """A made-up cartoon picture speaks a made-up voice line with mouth shapes: Rhubarb (a stand-in here) hears
    the shapes, MOSS (stand-in) draws the mouth once per shape, the clip has the voice and the right length"""

    def fake_rhubarb(self):
        """Rhubarb stand-in: the program file is there, and running it writes made-up cues (works on Windows too,
        where a script can't stand in for rhubarb.exe)"""
        from unittest import mock
        from app import lipsync
        exe = self.app.paths.tools / "rhubarb" / "Rhubarb-Lip-Sync-1.14.0-Windows" / "rhubarb"
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_text("stand-in", encoding="utf-8")
        cues = {"mouthCues": [{"start": 0.0, "end": 0.2, "value": "X"}, {"start": 0.2, "end": 0.45, "value": "D"},
                              {"start": 0.45, "end": 0.6, "value": "A"}, {"start": 0.6, "end": 0.9, "value": "E"},
                              {"start": 0.9, "end": 1.0, "value": "X"}]}
        real = lipsync.mouth_cues

        def run(args, **kw):
            Path(args[args.index("-o") + 1]).write_text(json.dumps(cues), encoding="utf-8")

        patch = mock.patch.object(lipsync, "mouth_cues", lambda app, audio, text="", runner=None: real(app, audio, text, runner=run))
        patch.start()
        self.addCleanup(patch.stop)

    def test_mouth_shapes_clip(self):
        from unittest import mock
        from app import lipsync
        self.fake_rhubarb()
        voice = self.root / "made_up_voice.wav"
        voice.write_bytes(sample_wav(1.0))
        with mock.patch.object(lipsync, "find_mouth", return_value=(380, 260, 460, 300)):
            res = self.run_job("video.lipsync", {"image": self.still(), "audio": str(voice), "method": "mouths"}, "heavy")
        self.assertEqual(res["method"], "mouths")
        self.assertEqual(res["shapes"], ["X", "D", "A", "E"])
        self.assertEqual(len(self.comfy.prompts), 4)                    # one MOSS edit per mouth shape
        self.assertTrue(all("Change only the mouth" in json.dumps(p) for p in self.comfy.prompts.values()))
        info = media.probe(self.app, Path(res["files"][0]))
        self.assertTrue(info["audio"] and info["video"])
        self.assertAlmostEqual(info["duration"], 1.0, delta=0.2)

    def test_no_mouth_found_says_so(self):
        from unittest import mock
        from app import lipsync
        self.fake_rhubarb()
        voice = self.root / "made_up_voice.wav"
        voice.write_bytes(sample_wav(1.0))
        with mock.patch.object(lipsync, "find_mouth", return_value=None):
            jid = self.app.jobs.create("made-up", [{"name": "s", "block": "video.lipsync", "params": {
                "image": self.still(), "audio": str(voice), "poll": 0.02}}], "heavy", start_now=True)
            self.app.runner.run_next()
        self.assertIn("couldn't find a mouth", self.app.jobs.get(jid)["error_plain"])


class MouthMotionTests(Base):
    """Is the mouth really moving? A clip where only the mouth opens and shuts passes; one where the whole head
    sways but the mouth stays shut (what an LTX-2.3 clip did in the real check) does not"""

    def clip(self, name, talking):
        from PIL import ImageDraw
        folder = self.root / name
        folder.mkdir()
        for k in range(36):
            im = Image.new("RGB", (640, 480), (200, 220, 240))
            d = ImageDraw.Draw(im)
            dx = 0 if talking else int(12 * np.sin(k / 3))
            d.ellipse((200 + dx, 100, 440 + dx, 400), fill=(230, 120, 40))           # the head
            d.ellipse((260 + dx, 180, 300 + dx, 220), fill=(20, 20, 20))             # eyes
            d.ellipse((340 + dx, 180, 380 + dx, 220), fill=(20, 20, 20))
            open_ = (k % 6) * 6 if talking else 0
            d.ellipse((290 + dx, 300 - open_ // 2, 350 + dx, 306 + open_), fill=(60, 10, 10))   # the mouth
            im.save(folder / f"{k:03d}.png")
        out = self.root / f"{name}.mp4"
        media.run_ffmpeg(self.app, ["-framerate", "24", "-i", str(folder / "%03d.png"), "-pix_fmt", "yuv420p", str(out)])
        return out

    def test_mouth_motion(self):
        from unittest import mock
        from app import lipsync
        with mock.patch.object(lipsync, "find_mouth", return_value=(290, 296, 350, 312)):
            talking = lipsync.mouth_motion(self.app, self.clip("talking", True))
            swaying = lipsync.mouth_motion(self.app, self.clip("swaying", False))
        self.assertTrue(talking["moves"], talking)
        self.assertFalse(swaying["moves"], swaying)

    def test_a_box_over_the_whole_character_is_not_the_mouth(self):
        """Grounding DINO's best 'mouth' on a cartoon fox was the whole fox: that box is passed over"""
        from unittest import mock
        from app import lipsync
        from app.checks import measures
        img = Image.new("RGB", (768, 512))
        whole = {"box": [155, 0, 637, 509], "score": 0.44}
        mouth = {"box": [351, 339, 452, 387], "score": 0.3}
        with mock.patch.object(self.app.check_models, "has", side_effect=lambda k: k == "things"), \
                mock.patch.object(measures, "find_things", return_value=[whole, mouth]):
            self.assertEqual(lipsync.find_mouth(self.app, img), (351, 339, 452, 387))
        with mock.patch.object(self.app.check_models, "has", side_effect=lambda k: k == "things"), \
                mock.patch.object(measures, "find_things", return_value=[whole]):
            self.assertIsNone(lipsync.find_mouth(self.app, img))


class TimelineLipSyncTests(LipSyncTests):
    """On the timeline: "Make the mouth follow the voice" uses the voice under the picture (only the overlapping
    part), and the talking clip takes the place of that part of the picture; one undo puts the picture back"""

    def test_from_the_timeline(self):
        from unittest import mock
        from app import lipsync
        from app.server import route
        self.fake_rhubarb()
        t = Timeline.new(self.app, "made-up")
        pic = t.add_clip("video", self.still(), start=0, seconds=4)
        a = self.root / "made_up_line.wav"
        a.write_bytes(sample_wav(3.0, 48000, 300))
        t.add_clip("voice", str(a), start=1.0)
        res = route(self.app, "POST", f"/api/timelines/{t.data['id']}/lipsync", {}, {"clip": pic["id"]})
        params = self.app.jobs.get(res["job"])["steps"][0]["params"]
        self.assertEqual((params["audio_from"], params["audio_to"], params["at"]), (0.0, 3.0, 1.0))
        params["poll"] = 0.02
        with mock.patch.object(lipsync, "find_mouth", return_value=(380, 260, 460, 300)):
            self.app.runner.run_next()
        job = self.app.jobs.get(res["job"])
        self.assertEqual(job["state"], "done", job["error_plain"])
        t = Timeline.load(self.app, t.data["id"])
        video = sorted(t.track("video")["clips"], key=lambda c: c["start"])
        self.assertEqual([c["kind"] for c in video], ["image", "video"], video)     # picture until 1 s, then it talks
        self.assertEqual(video[0]["out"], 1.0)
        self.assertAlmostEqual(video[1]["out"], 3.0, delta=0.2)
        self.assertEqual(video[1]["volume_db"], -40.0)                       # the voice track plays, not twice
        t.undo()
        self.assertEqual([c["id"] for c in t.track("video")["clips"]], [pic["id"]])

    def test_needs_a_voice_under_it(self):
        from app.server import ApiError, route
        t = Timeline.new(self.app, "made-up")
        pic = t.add_clip("video", self.still(), start=0, seconds=4)
        with self.assertRaises(ApiError) as e:
            route(self.app, "POST", f"/api/timelines/{t.data['id']}/lipsync", {}, {"clip": pic["id"]})
        self.assertIn("voice under this clip", str(e.exception))


class LtxGraphTests(unittest.TestCase):
    def test_ltx_lipsync_graph(self):
        """LTX-2.3 lip sync: the GGUF model, the given voice kept (noise mask 0), 8k+1 frames, the voice in the clip"""
        from app.graphs import ltx_frames, ltx_lipsync
        from app.clients.comfy import read_workflow
        g = ltx_lipsync(seconds=5)
        types = {n["class_type"] for n in g.values()}
        self.assertTrue({"UnetLoaderGGUF", "DualCLIPLoaderGGUF", "LTXVAudioVAEEncode", "LTXVConcatAVLatent",
                         "SamplerCustomAdvanced", "CreateVideo", "SaveVideo", "LoadAudio"} <= types)
        self.assertEqual(ltx_frames(5), 121)
        self.assertEqual(next(n for n in g.values() if n["class_type"] == "EmptyLTXVLatentVideo")["inputs"]["length"], 121)
        self.assertEqual(next(n for n in g.values() if n["class_type"] == "SolidMask")["inputs"]["value"], 0.0)
        info = read_workflow(g)
        self.assertTrue(info.positive and info.seeds and info.outputs)
        self.assertIn("ltx-2.3-22b-distilled-Q4_K_S.gguf", info.models)
