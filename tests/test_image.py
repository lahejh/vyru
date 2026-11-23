"""Image, edit and templates — drawing, upscaling, cut-outs, model checks."""
import json

from app import prompts
from app.modelcheck import MissingModels, MissingNodes, ModelIndex, check_graph
from tests.helpers import REPO, AppTestCase


def steps(*pairs):
    return [{"name": n, "block": b, "params": p} for n, b, p in pairs]


class DrawTests(AppTestCase):
    def test_draw_keeps_recipe_in_library(self):
        """A made-up picture is drawn with MOSS and saved to the library with its full recipe"""
        jid = self.app.jobs.create("made-up picture", steps(("draw", "image.draw", {
            "prompt": "a made-up fox detective in a rainy alley", "style": "manhwa", "shape": "portrait",
            "seed": 11, "poll": 0.02})), "standard")
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done", job["error_plain"])
        [iid] = job["steps"][0]["result"]["items"]
        recipe = self.app.library.get(iid)["recipe"]
        self.assertEqual((recipe["seed"], recipe["width"], recipe["height"]), (11, 832, 1216))
        self.assertIn("No text", recipe["prompt"])
        self.assertIn("manhwa", recipe["prompt"].lower())
        graph = list(self.comfy.prompts.values())[0]
        self.assertEqual(graph["18:4"]["inputs"]["text"], recipe["prompt"])
        self.assertEqual(graph["9"]["class_type"], "PreviewImage")
        self.assertEqual(self.app.library.get(iid)["name"], "A made-up fox detective in a rainy alley")

    def test_result_names(self):
        """Library names come from your words, shortened; ComfyUI's file name only when there were none"""
        from app.blocks import result_name
        long = {"asked": {"prompt": "a made-up lighthouse keeper cat reading a map by lantern light, painted"}}
        self.assertEqual(result_name(long, "x/ComfyUI_temp_1.png"), "A made-up lighthouse keeper cat reading a map…")
        self.assertEqual(result_name({}, "x/ComfyUI_temp_1.png"), "ComfyUI_temp_1")

    def test_draw_then_upscale_then_cut_out(self):
        """Blocks chain: draw → upscale → background removal, each working on the step before"""
        jid = self.app.jobs.create("made-up chain", steps(
            ("draw", "image.draw", {"prompt": "a made-up lantern", "style": "anime", "poll": 0.02}),
            ("upscale", "edit.upscale", {"style": "anime", "poll": 0.02}),
            ("cut out", "edit.remove_background", {"poll": 0.02})), "standard")
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done", job["error_plain"])
        up_graph = list(self.comfy.prompts.values())[1]
        self.assertEqual(up_graph["2"]["inputs"]["model_name"], "RealESRGAN_x4plus_anime_6B.pth")
        self.assertEqual(len(self.comfy.uploads), 2)

    def test_missing_node_explained(self):
        """If ComfyUI lacks a node, the job says which one and points to Models"""
        self.comfy.node_types.remove("RemoveBackground")
        self.app._comfy_nodes = None
        jid = self.app.jobs.create("made-up cut-out", steps(("cut out", "edit.remove_background", {
            "images": [str(REPO / "web" / "app.css")], "poll": 0.02})), "standard")
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["error_code"], "missing_nodes")
        self.assertIn("RemoveBackground", job["error_plain"])


class ModelCheckTests(AppTestCase):
    def test_missing_model_file_found_before_drawing(self):
        """A missing model file is found before anything is queued"""
        models = self.root / "comfy-models"
        (models / "diffusion_models").mkdir(parents=True)
        (models / "diffusion_models" / "moss_image_sft_int8_convrot.safetensors").write_bytes(b"x")
        graph = json.loads((REPO / "workflows" / "moss_txt2img.json").read_text())
        with self.assertRaises(MissingModels) as cm:
            check_graph(graph, None, ModelIndex(models))
        self.assertIn("flux2-vae_small.safetensors", cm.exception.files)
        with self.assertRaises(MissingNodes):
            check_graph(graph, {"KSampler"}, None)


class PromptTests(AppTestCase):
    def test_proven_prompt_lines(self):
        """1.0's proven lines are kept: no stray text, one full-bleed picture, no duplicated people"""
        p = prompts.scene_prompt("a made-up knight", "painted", people=1, adults=True)
        self.assertIn("Only one person", p)
        self.assertIn(prompts.NO_TEXT, p)
        self.assertIn("duplicated person", prompts.negative("", people=1, adults=True))
        self.assertNotIn("teenager", prompts.negative("", people=1, adults=True))   # the user's decision, 23 Nov 2026
        self.assertIn("people", prompts.negative("", people=0))
