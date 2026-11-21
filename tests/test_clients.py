"""Connections — Ollama, ComfyUI and workflow reading."""
import json
import unittest

from app.clients.comfy import ComfyClient, fill_workflow, read_workflow
from app.clients.http import ServiceDown, check_local
from app.clients.ollama import OllamaClient
from app.standins import FakeComfy, FakeOllama
from tests.helpers import REPO, AppTestCase

WORKFLOW = json.loads((REPO / "workflows" / "test_txt2img.json").read_text())


class LocalOnlyTests(unittest.TestCase):
    def test_refuses_anything_off_this_pc(self):
        """Connections refuse any address that isn't on this PC"""
        for url in ("https://example.com", "http://192.168.1.5:11434", "http://10.0.0.2:8188"):
            with self.assertRaises(ValueError):
                check_local(url)
        check_local("http://127.0.0.1:11434")
        check_local("http://host.docker.internal:8188")

    def test_program_down_is_reported(self):
        """A closed program is reported as not answering, not as a crash"""
        c = ComfyClient("http://127.0.0.1:9", timeout=1)
        with self.assertRaises(ServiceDown):
            c.ping()
        self.assertFalse(c.alive())


class OllamaTests(unittest.TestCase):
    def setUp(self):
        self.o = FakeOllama(models=("hf.co/made-up/gemma-12b:latest", "other:latest"),
                            responder=lambda b: "made-up reply")
        self.c = OllamaClient(self.o.url)

    def tearDown(self):
        self.o.close()

    def test_generate_frees_gpu_after_reply(self):
        """Gemma replies with Keep Alive 0, so it frees the card after each reply"""
        self.assertEqual(self.c.generate("other:latest", "hello"), "made-up reply")
        self.assertEqual(self.o.requests[-1]["keep_alive"], 0)
        self.assertEqual(self.c.loaded(), [])

    def test_picks_gemma_by_default(self):
        """The guide model defaults to the Gemma model Ollama has"""
        self.assertEqual(self.c.pick_guide_model(), "hf.co/made-up/gemma-12b:latest")
        self.assertEqual(self.c.pick_guide_model("other:latest"), "other:latest")

    def test_unload_all_confirms(self):
        """Unloading every model is confirmed by asking Ollama again"""
        self.o.load("other:latest")
        self.assertTrue(self.c.unload_all(confirm_timeout=2))


class ComfyTests(unittest.TestCase):
    def setUp(self):
        self.f = FakeComfy()
        self.c = ComfyClient(self.f.url)

    def tearDown(self):
        self.f.close()

    def test_queue_wait_and_fetch(self):
        """A workflow is queued, followed to the end, and its pictures fetched"""
        pid = self.c.queue(WORKFLOW)
        h = self.c.wait(pid, timeout=5, poll=0.02)
        files = self.c.outputs(h)
        self.assertEqual(len(files), 1)
        self.assertTrue(self.c.view(files[0]["filename"]).startswith(b"\x89PNG"))

    def test_errors_surface(self):
        """An error inside ComfyUI comes back as an error, with its message"""
        self.f.fail_next.append("CUDA error: out of memory")
        pid = self.c.queue(WORKFLOW)
        with self.assertRaises(Exception) as cm:
            self.c.wait(pid, timeout=5, poll=0.02)
        self.assertIn("out of memory", cm.exception.body)

    def test_free_unloads_models(self):
        """ComfyUI frees its models when asked"""
        self.f.models_loaded = True
        self.c.free()
        self.assertFalse(self.f.models_loaded)

    def test_upload(self):
        """Pictures can be sent to ComfyUI as inputs"""
        self.assertEqual(self.c.upload_image(b"x", "ref.png"), "ref.png")


class WorkflowReaderTests(unittest.TestCase):
    def test_reads_prompt_seed_size_inputs_outputs(self):
        """Any API-format workflow is read: prompt, negative, seed, size, outputs, models"""
        info = read_workflow(WORKFLOW)
        self.assertEqual(info.positive, ["6"])
        self.assertEqual(info.negative, ["7"])
        self.assertEqual(info.seeds, [("3", "seed")])
        self.assertEqual(info.size, ["5"])
        self.assertEqual(info.outputs, ["9"])
        self.assertIn("standin.safetensors", info.models)

    def test_fills_values_without_touching_the_original(self):
        """Values are filled into a copy; the saved workflow stays as it was"""
        g = fill_workflow(WORKFLOW, prompt="a made-up fox", negative="blurry", seed=42, width=800, height=1280)
        self.assertEqual(g["6"]["inputs"]["text"], "a made-up fox")
        self.assertEqual(g["7"]["inputs"]["text"], "blurry")
        self.assertEqual(g["3"]["inputs"]["seed"], 42)
        self.assertEqual((g["5"]["inputs"]["width"], g["5"]["inputs"]["height"]), (800, 1280))
        self.assertEqual(WORKFLOW["6"]["inputs"]["text"], "PROMPT")

    def test_rejects_non_api_files(self):
        """A workflow not saved in API format is refused with a hint"""
        with self.assertRaises(ValueError):
            read_workflow({"nodes": [], "links": []})


class WorkflowBlockTests(AppTestCase):
    def test_workflow_block_saves_results_and_recipe(self):
        """The ComfyUI block saves each result with its recipe (seed, size, models)"""
        jid = self.app.jobs.create("made-up picture", [{"name": "draw", "block": "comfy.workflow", "params": {
            "workflow": "test_txt2img", "prompt": "a made-up fox", "seed": 7, "width": 1024, "height": 1024}}],
            "standard")
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done", job["error_plain"])
        result = job["steps"][0]["result"]
        self.assertEqual(result["recipe"]["seed"], 7)
        self.assertTrue(all(p.endswith(".png") for p in result["files"]))

    def test_comfy_out_of_memory_retries_smaller(self):
        """When ComfyUI runs out of memory, Vyru retries once at a smaller size"""
        self.comfy.fail_next.append("CUDA error: out of memory")
        jid = self.app.jobs.create("made-up picture", [{"name": "draw", "block": "comfy.workflow", "params": {
            "workflow": "test_txt2img", "prompt": "fox", "width": 1024, "height": 1024}}], "standard")
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "done")
        self.assertEqual(job["steps"][0]["result"]["recipe"]["width"], 768)

    def test_comfy_closed_is_explained(self):
        """If Comfy Desktop is closed, the job explains it and offers the fix"""
        self.comfy.close()
        jid = self.app.jobs.create("made-up picture", [{"name": "draw", "block": "comfy.workflow", "params": {
            "workflow": "test_txt2img", "prompt": "fox"}}], "standard")
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["error_code"], "comfy_down")
        self.comfy = FakeComfy()  # so tearDown can close something


if __name__ == "__main__":
    unittest.main()


class OldCodeLessonsTests(unittest.TestCase):
    """Lessons carried over from Manhwa Studio 1.0's proven code."""

    def test_moss_workflow_is_read(self):
        """The real MOSS workflow from 1.0 is read: prompt, negative, seed, size and output found"""
        graph = json.loads((REPO / "workflows" / "moss_txt2img.json").read_text())
        info = read_workflow(graph)
        self.assertEqual((info.positive, info.negative), (["18:4"], ["18:5"]))
        self.assertTrue(info.placeholders)
        self.assertEqual(info.size, ["18:6"])
        self.assertEqual(info.problems, [])
        self.assertIn("moss_image_sft_int8_convrot.safetensors", info.models)
        g = fill_workflow(graph, info, prompt="a made-up lighthouse", negative="blurry", seed=5, width=832, height=1216)
        self.assertEqual(g["18:4"]["inputs"]["text"], "a made-up lighthouse")
        self.assertEqual(g["18:5"]["inputs"]["text"], "blurry")
        self.assertEqual(g["9"]["class_type"], "PreviewImage")  # only a temp copy is left in ComfyUI

    def test_plain_help_for_the_wrong_format(self):
        """A workflow saved in the normal format gets plain help to export it in API format"""
        with self.assertRaises(ValueError) as cm:
            read_workflow({"nodes": [], "links": []})
        self.assertIn("Export (API)", str(cm.exception))

    def test_thinking_switched_off_with_fallback(self):
        """Gemma's thinking is switched off; if Ollama doesn't know that switch, it's dropped"""
        seen = []

        def responder(body):
            seen.append(body.get("think"))
            return "ok"
        o = FakeOllama(responder=responder)
        try:
            c = OllamaClient(o.url)
            c.generate("gemma-test:latest", "hi")
            self.assertEqual(seen, [False])
            self.assertEqual(o.requests[-1]["options"]["num_ctx"], 16384)
        finally:
            o.close()
