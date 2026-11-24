"""Wan 2.2 TI2V 5B beside MiniMax H3 (the user's choice, 24 Nov 2026): ComfyUI's own example settings, which model a
job uses (the one picked, the one that made the clip, the video's own, your usual one), the chip, long videos keeping
their length with 5-second clips, and the card freed when the model changes. Made-up material only."""
from __future__ import annotations

import shutil
import unittest
from pathlib import Path
from unittest import mock

from app import graphs
from app import modelcards as mc
from app import video_blocks as vb
from app.engine.watchdog import PlainError
import tests.test_everyday as te
from tests.test_everyday import get, made_up_video, post

HAS_FFMPEG = bool(shutil.which("ffmpeg"))
WAN_FILES = {f.lower() for f in mc.card("wan22").files + mc.card("h3").files}   # both on this made-up PC


class WanGraph(unittest.TestCase):
    def test_settings_are_comfyuis_example(self):
        """video_wan2_2_5B_ti2v: 1280×704, 121 frames, shift 8, 20 steps, cfg 5, uni_pc / simple, 24 fps"""
        g = graphs.wan22_i2v(5)
        self.assertEqual(g["1"]["inputs"]["unet_name"], "wan2.2_ti2v_5B_fp16.safetensors")
        self.assertEqual(g["3"]["inputs"]["type"], "wan")
        self.assertEqual(g["4"]["inputs"]["vae_name"], "wan2.2_vae.safetensors")
        self.assertEqual(g["2"]["inputs"]["shift"], 8.0)
        lat = g["7"]["inputs"]
        self.assertEqual((lat["width"], lat["height"], lat["length"]), (1280, 704, 121))
        k = g["8"]["inputs"]
        self.assertEqual((k["steps"], k["cfg"], k["sampler_name"], k["scheduler"]), (20, 5.0, "uni_pc", "simple"))
        self.assertEqual(g["10"]["inputs"]["fps"], 24.0)
        self.assertNotIn("audio", g["10"]["inputs"])
        self.assertIn("静态", g["6"]["inputs"]["text"])   # the example's own negative
        self.assertEqual([graphs.wan22_length(s) for s in (2, 3, 5)], [49, 73, 121])
        self.assertTrue(all((graphs.wan22_length(s) - 1) % 4 == 0 for s in (1, 2.5, 4, 7)))

    def test_long_shots_become_a_shot_and_a_carry_on(self):
        shots = [{"start": "new", "scene": "a made-up pier", "motion": "waves", "camera": "", "seconds": 8.0},
                 {"start": "continue", "scene": "", "motion": "gulls", "camera": "", "seconds": 4.0}]
        got = vb.fit_shots(shots, 5.0)
        self.assertEqual([(s["start"], s["seconds"]) for s in got], [("new", 5.0), ("continue", 3.0), ("continue", 4.0)])
        self.assertEqual(sum(s["seconds"] for s in got), 12.0)


@unittest.skipUnless(HAS_FFMPEG, "needs ffmpeg")
class WanInVyru(te.Base):
    ollama_responder = staticmethod(te.gemma)
    new = te.Videos.new
    clip_item = te.Videos.clip_item

    def wan_on(self):
        real = self.app.model_index.has
        return mock.patch.object(self.app.model_index, "has", side_effect=lambda f: f.lower() in WAN_FILES or real(f))

    def test_which_model_a_job_uses(self):
        self.assertEqual(mc.video_model(self.app), "h3")
        self.app.settings.set("video_model", "wan22")
        h3_only = {f.lower() for f in mc.card("h3").files}
        with mock.patch.object(self.app.model_index, "has", side_effect=lambda f: f.lower() in h3_only):
            self.assertEqual(mc.video_model(self.app), "h3", "Wan isn't on this PC yet, so H3 makes it")
        with self.wan_on():
            self.assertEqual(mc.video_model(self.app), "wan22")
            self.assertEqual(mc.video_model(self.app, "h3"), "h3", "the one asked for wins")
            self.assertEqual([m["id"] for m in mc.video_models(self.app)], ["h3", "wan22"])

    def test_a_video_keeps_its_model_and_the_chip_changes_it(self):
        with self.wan_on():
            self.app.settings.set("video_model", "wan22")
            v = self.new(add=[self.clip_item()])
            self.assertEqual(v["video_model"], "wan22")
            self.assertEqual([m["id"] for m in v["video_models"]], ["h3", "wan22"])
            self.app.settings.set("video_model", "h3")   # your usual one changes later: this video keeps Wan
            d = post(self.app, f"videos/{v['id']}/do", {"steps": [{"op": "carry_on", "scenes": [{"what": "made-up waves", "seconds": 5}]}],
                                                       "title": "carry on"})
            steps = self.app.jobs.get(d["jobs"][0])["steps"]
            self.assertEqual({s["params"]["video_model"] for s in steps if s["block"].startswith("video.")}, {"wan22"})
            v2 = post(self.app, f"videos/{v['id']}/model", {"model": "h3"})
            self.assertEqual(v2["video_model"], "h3")
        h3_only = {f.lower() for f in mc.card("h3").files}
        with mock.patch.object(self.app.model_index, "has", side_effect=lambda f: f.lower() in h3_only), \
                self.assertRaises(Exception):   # a model that isn't on this PC can't be picked
            post(self.app, f"videos/{v['id']}/model", {"model": "wan22"})

    def test_carry_on_from_the_picture_page_uses_the_chip_or_the_clips_own_model(self):
        with self.wan_on():
            f = made_up_video(self.root / "made-up-wan.mp4", 2)
            iid = self.app.library.add("result", "made-up wan clip", files={"video": [str(f)]},
                                       recipe={"workflow": "wan22_i2v", "video_model": "wan22"})
            item = get(self.app, f"library/{iid}")
            self.assertEqual(item["video_model"], "wan22")
            with mock.patch("app.video_people.read_request", return_value={"what": "made-up gulls", "at": None, "seconds": 5}):
                r = post(self.app, f"library/{iid}/carry_on", {"motion": "made-up gulls", "seconds": 5})
                self.assertEqual(self.app.jobs.get(r["job"])["steps"][0]["params"]["video_model"], "wan22")
                r = post(self.app, f"library/{iid}/carry_on", {"motion": "made-up gulls", "seconds": 5, "video_model": "h3"})
                self.assertEqual(self.app.jobs.get(r["job"])["steps"][0]["params"]["video_model"], "h3")

    def test_animate_makes_the_wan_graph_and_frees_the_card_on_a_switch(self):
        pic = self.root / "made-up-still.png"
        from PIL import Image
        Image.new("RGB", (640, 360), (40, 120, 200)).save(pic)
        clip = made_up_video(self.root / "made-up-out.mp4", 2, sound=False)
        seen = []

        def fake_run(ctx, graph, **kw):
            seen.append(graph)
            out = self.root / f"made-up-run{len(seen)}.mp4"
            shutil.copy(clip, out)
            return [str(out)], {}

        class Ctx:
            app = self.app
            job = {"id": "made-up"}
            def safe_point(self_):
                pass
        with self.wan_on(), mock.patch.object(vb, "run_comfy", side_effect=fake_run), \
                mock.patch.object(self.app.comfy, "free") as freed:
            _, recipe, _ = vb._animate(Ctx(), {"video_model": "wan22", "seconds": 8, "checks": []}, pic, "made-up waves")
            self.assertEqual(seen[-1]["1"]["inputs"]["unet_name"], graphs.WAN22_UNET)
            self.assertEqual(recipe["video_model"], "wan22")
            self.assertEqual(recipe["seconds"], 5.0, "Wan makes 5 s at a time")
            self.assertEqual((recipe["width"], recipe["height"]), (1280, 704))
            vb._animate(Ctx(), {"video_model": "h3", "seconds": 5, "checks": []}, pic, "made-up waves")
            self.assertEqual(seen[-1]["1"]["inputs"]["unet_name"], graphs.H3_UNET)
            self.assertEqual(freed.call_count, 1, "switching models frees the card once")


if __name__ == "__main__":
    unittest.main()

