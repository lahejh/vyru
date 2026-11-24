"""Models and setup — approved downloads and the one-time setup on the PC."""
import hashlib
import io
import json
import shutil
import tempfile
import threading
import unittest
from unittest import mock
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app import downloads, setup_pc
from app.downloads import ChecksumMismatch, FileSpec, Item
from app.inventory import PythonInfo, Report, compare, NEEDS_AUDIO, NEEDS_MAIN
from app.paths import Paths

BLOB = bytes(range(256)) * 4096  # 1 MB of made-up data
SHA = hashlib.sha256(BLOB).hexdigest()


class RangeHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        data = BLOB
        rng = self.headers.get("Range")
        if rng:
            start = int(rng.split("=")[1].split("-")[0])
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
            data = data[start:]
        else:
            self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), RangeHandler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/model.bin"
        self.dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_download_verifies_checksum(self):
        """A download is checked against its checksum before it's put in place"""
        spec = FileSpec(self.url, self.dir / "models" / "model.bin", len(BLOB), SHA)
        self.assertEqual(downloads.download(spec, self.dir / "partial").read_bytes(), BLOB)

    def test_resume_after_interruption(self):
        """An interrupted download carries on where it stopped"""
        spec = FileSpec(self.url, self.dir / "model.bin", len(BLOB), SHA)
        part_dir = self.dir / "partial"
        part_dir.mkdir()
        part = part_dir / (hashlib.sha1(self.url.encode()).hexdigest()[:16] + ".part")
        part.write_bytes(BLOB[:300000])
        self.assertEqual(downloads.download(spec, part_dir).read_bytes(), BLOB)

    def test_bad_checksum_thrown_away(self):
        """A file that doesn't match its checksum is thrown away, never installed"""
        spec = FileSpec(self.url, self.dir / "model.bin", len(BLOB), "0" * 64)
        with self.assertRaises(ChecksumMismatch):
            downloads.download(spec, self.dir / "partial")
        self.assertFalse(spec.dest.exists())

    def test_keeps_only_named_files_from_zip(self):
        """From a zip only the needed files are kept (for example ffmpeg.exe), then the zip goes"""
        z = self.dir / "ff.zip"
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("ffmpeg-8.0/bin/ffmpeg.exe", b"x")
            zf.writestr("ffmpeg-8.0/doc/readme.txt", b"y")
        out = downloads.keep_from_zip(z, ("ffmpeg.exe",), self.dir)
        self.assertEqual([p.name for p in out], ["ffmpeg.exe"])
        self.assertFalse(z.exists())


def fake_hf(tree):
    class R(io.BytesIO):
        headers = {}
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(url, headers=None, timeout=60):
        if "/api/models/" in url:
            repo = url.split("/api/models/")[1].split("/tree")[0]
            return R(json.dumps(tree.get(repo, [])).encode())
        raise OSError("offline in tests")
    return opener


TREE = {
    "Comfy-Org/BiRefNet": [{"type": "file", "path": "background_removal/birefnet.safetensors", "size": 465000000,
                            "lfs": {"oid": "ab" * 32}}],
    "Comfy-Org/stable-audio-3": [
        {"type": "file", "path": "checkpoints/stable_audio_3_small_sfx.safetensors", "size": 900, "lfs": {"oid": "1" * 64}},
        {"type": "file", "path": "text_encoders/t5gemma_b_b_ul2.safetensors", "size": 1200, "lfs": {"oid": "2" * 64}}],
}


class ResolveTests(unittest.TestCase):
    def test_exact_sizes_and_checksums_from_hugging_face(self):
        """Sizes and checksums come from Hugging Face's own file list, so what you approve is exact"""
        item = Item(13, "Background removal", "comfy", "background_removal", "MIT", repo="Comfy-Org/BiRefNet",
                    files=("background_removal/birefnet.safetensors",))
        downloads.resolve(item, Path("/v"), Path("/comfy/models"), fake_hf(TREE))
        spec = item.specs[0]
        self.assertEqual(spec.size, 465000000)
        self.assertEqual(spec.sha256, "ab" * 32)
        self.assertEqual(spec.dest, Path("/comfy/models/background_removal/birefnet.safetensors"))

    def test_comfy_folders_kept_for_sound_effects(self):
        """Sound-effect files land in ComfyUI's own checkpoints and text_encoders folders"""
        item = next(i for i in downloads.CATALOG if i.number == 17)
        downloads.resolve(item, Path("/v"), Path("/m"), fake_hf(TREE))
        self.assertEqual({s.dest.parent for s in item.specs}, {Path("/m/checkpoints"), Path("/m/text_encoders")})

    def test_missing_file_reported(self):
        """If a file has gone from its source, Vyru says so instead of guessing another"""
        item = Item(1, "x", "vyru", "m", "MIT", repo="Comfy-Org/BiRefNet", files=("nope.safetensors",))
        with self.assertRaises(LookupError):
            downloads.resolve(item, Path("/v"), None, fake_hf(TREE))

    def test_music_is_not_in_the_list(self):
        """The music model was removed and isn't downloaded"""
        self.assertNotIn(16, [i.number for i in downloads.CATALOG])
        self.assertFalse(any("ace" in (i.repo or "").lower() for i in downloads.CATALOG))


class SetupPlanTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.paths = Paths(self.root).ensure()
        self.calls = []

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def report(self, packages):
        py = PythonInfo(r"C:\Python312\python.exe", (3, 12, 7), False, packages)
        return Report(pythons=[py], chosen=py, main=compare(packages, NEEDS_MAIN), audio=compare(packages, NEEDS_AUDIO))

    def test_only_missing_packages_are_installed(self):
        """Setup installs only the packages that are missing; the rest of your Python is reused"""
        have = {"pillow": "11.0", "numpy": "2.1", "opencv-python": "4.10", "tokenizers": "0.20", "pypdf": "5.0",
                "python-docx": "1.1.2"}
        plan = setup_pc.build_plan(self.paths, self.report(have), lambda c, **k: self.calls.append(c) or 0, None,
                                   fake_hf(TREE), python_exe="py")
        pip_step = next(s for s in plan.steps if "core packages" in s.title)
        self.assertIn("onnxruntime-directml", pip_step.title)
        self.assertIn("rapidocr", pip_step.title)
        self.assertNotIn("pillow", pip_step.title)
        venv = plan.steps[0]
        venv.action()
        self.assertIn("--system-site-packages", self.calls[0])

    def test_torch_with_cuda_already_there_is_reused(self):
        """If PyTorch with CUDA is already installed, the audio setup reuses it"""
        have = {"torch": "2.6.0+cu124", "torchaudio": "2.6.0+cu124"}
        plan = setup_pc.build_plan(self.paths, self.report(have), lambda c, **k: 0, None, fake_hf(TREE))
        audio = next(s for s in plan.steps if s.title.startswith("Audio"))
        self.assertIn("0.3 GB", audio.size)

    def test_comfy_models_skipped_without_folder(self):
        """Without ComfyUI's models folder, ComfyUI downloads are skipped with a note"""
        plan = setup_pc.build_plan(self.paths, self.report({}), lambda c, **k: 0, None, fake_hf(TREE))
        self.assertTrue(any("models folder wasn't found" in n for n in plan.notes))

    def test_nothing_installed_without_yes(self):
        """Nothing is installed unless you type Y"""
        ran = []
        plan = setup_pc.Plan(steps=[setup_pc.Step("made-up step", "1 MB", lambda: ran.append(1) or 0)])
        log = []
        self.assertTrue(setup_pc.run_plan(plan, log, say=lambda *_: None))
        self.assertEqual(ran, [1])
        out = setup_pc.show(plan)
        self.assertIn("made-up step", out)

    def test_failed_step_doesnt_stop_the_rest(self):
        """A step that fails is logged and the other steps carry on"""
        ran = []

        def boom():
            raise OSError("made-up network error")
        plan = setup_pc.Plan(steps=[setup_pc.Step("a", "", boom), setup_pc.Step("b", "", lambda: ran.append(1) or 0)])
        log = []
        self.assertFalse(setup_pc.run_plan(plan, log, say=lambda *_: None))
        self.assertEqual(ran, [1])
        self.assertTrue(any("made-up network error" in line for line in log))


class AlreadyHereTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="vyru-here-"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_a_file_already_in_another_models_folder_is_found(self):
        """Before a download: the same file (name and size) anywhere in ComfyUI's models folder is reused"""
        (self.dir / "clip").mkdir()
        (self.dir / "clip" / "made_up_reader.safetensors").write_bytes(b"x" * 10)
        spec = FileSpec("https://example.invalid/made_up_reader.safetensors",
                        self.dir / "text_encoders" / "made_up_reader.safetensors", 10)
        self.assertEqual(downloads.found_elsewhere(spec, self.dir), self.dir / "clip" / "made_up_reader.safetensors")
        spec.size = 11   # a different size is a different file
        self.assertIsNone(downloads.found_elsewhere(spec, self.dir))

    def test_a_zip_kept_whole_goes_into_its_own_folder_and_counts_as_installed(self):
        """Materials: everything in the zip lands in a folder named after it; then it counts as installed"""
        z = self.dir / "MadeUp001_2K-JPG.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("MadeUp001_2K-JPG_Color.jpg", b"c")
            f.writestr("MadeUp001_2K-JPG_NormalGL.jpg", b"n")
        spec = FileSpec("https://example.invalid/get?file=MadeUp001_2K-JPG.zip", z)
        self.assertFalse(downloads.unzipped(spec))
        got = downloads.keep_from_zip(z, ("*",), self.dir)
        self.assertEqual(len(got), 2)
        self.assertTrue((self.dir / "MadeUp001_2K-JPG" / "MadeUp001_2K-JPG_Color.jpg").is_file())
        self.assertTrue(downloads.unzipped(spec))
        self.assertFalse(z.exists())

    def test_the_approved_list_of_22_nov_is_in_the_catalogue(self):
        """Items 19-27 (materials, fonts, two realistic models, lip sync, counting) are listed with licences"""
        got = {i.number: i for i in downloads.CATALOG}
        for n in range(19, 28):
            self.assertIn(n, got)
            self.assertTrue(got[n].licence)
        self.assertEqual(len(got[19].files), 14)


if __name__ == "__main__":
    unittest.main()


class StarterMaterialTests(unittest.TestCase):
    def test_downloaded_starter_materials_join_the_library_once(self):
        """The starter set's folders become library materials with their maps, finish and a size you can change"""
        from tests.helpers import AppTestCase  # noqa: F401
        from app.core import VyruApp
        from app.materials import import_starter
        from tests.helpers import temp_root, FakeSmi
        root = temp_root()
        try:
            folder = Path(root) / "materials" / "starter" / "Wood097_2K-JPG"
            folder.mkdir(parents=True)
            from PIL import Image
            for role in ("Color", "NormalGL", "Roughness"):
                Image.new("RGB", (8, 8), (150, 110, 70)).save(folder / f"Wood097_2K-JPG_{role}.jpg")
            app = VyruApp(root, smi_runner=FakeSmi(), ollama_url="http://127.0.0.1:9", comfy_url="http://127.0.0.1:9")
            try:
                mats = app.library.search(kind="material", tag="starter")
                self.assertEqual(len(mats), 1)
                m = mats[0]
                self.assertEqual((m["name"], m["data"]["finish"], m["data"]["size_guess"]), ("Wood, smooth", "satin", True))
                self.assertTrue(m["files"]["normal"] and m["files"]["roughness"])
                self.assertEqual(import_starter(app), [])   # once
            finally:
                app.close()
        finally:
            shutil.rmtree(root, ignore_errors=True)


class NodeInstallTests(unittest.TestCase):
    """Only an approved custom node is installed, through ComfyUI Manager's queue, then ComfyUI restarts"""

    class Comfy:
        def __init__(self):
            self.calls, self.nodes = [], {"KSampler"}

        def node_types(self):
            return set(self.nodes)

        def get(self, path, timeout=None, raw=False):
            self.calls.append(("GET", path))
            if path == "/queue":
                return {"queue_running": [], "queue_pending": []}
            if path == "/v2/manager/version":
                return b"V4.2.2"
            if path.startswith("/v2/manager/queue/status"):
                return b'{"is_processing": false, "done_count": 1, "total_count": 0, "pending_count": 0}'
            if path.startswith("/v2/manager/queue/history"):
                last = [c for c in self.calls if c[0] == "POST" and c[1].endswith("queue/task")][-1]
                if last[3] == "latest":   # the registry can't give the release: the maker's latest code instead
                    return json.dumps({"history": {last[4]: {"status": {"status_str": "error"}}}}).encode()
                self.nodes |= {"UnetLoaderGGUF", "DualCLIPLoaderGGUF"}
                return json.dumps({"history": {last[4]: {"status": {"status_str": "success"}}}}).encode()
            return b"{}"

        def post(self, path, body=None, timeout=None, raw=False):
            p = (body or {}).get("params", {})
            self.calls.append(("POST", path, p.get("id") or (body or {}).get("kind"), p.get("version"), (body or {}).get("ui_id")))
            return b"{}"

    def test_installs_the_approved_node_and_restarts(self):
        from app import nodeinstall
        c = self.Comfy()
        with mock.patch.object(nodeinstall.time, "sleep"):
            code = nodeinstall.install(c, "comfyui-gguf", say=lambda *_: None)
        self.assertEqual(code, 0)
        self.assertTrue([x for x in c.calls if x[1] == "/v2/manager/queue/task" and x[3] == "nightly"])
        self.assertTrue([x for x in c.calls if x[1] == "/v2/manager/reboot"])

    def test_no_restart_when_nothing_was_installed(self):
        from app import nodeinstall
        c = self.Comfy()
        c.get = lambda path, timeout=None, raw=False: (b"V4.2.2" if path.endswith("version") else
                                                       b'{"history": {}}' if "history" in path else b"{}")
        with mock.patch.object(nodeinstall.time, "sleep"):
            self.assertEqual(nodeinstall.install(c, "comfyui-gguf", say=lambda *_: None), 1)
        self.assertFalse([x for x in c.calls if x[1].endswith("reboot")])

    def test_nothing_else_is_installed(self):
        from app import nodeinstall
        c = self.Comfy()
        self.assertEqual(nodeinstall.install(c, "some-other-node", say=lambda *_: None), 2)
        self.assertEqual(c.calls, [])


class DirectNodeInstallTests(unittest.TestCase):
    def test_puts_the_node_in_custom_nodes_adds_its_packages_and_restarts(self):
        import io
        import tempfile
        import zipfile
        from pathlib import Path
        from app import nodeinstall
        base = Path(tempfile.mkdtemp())
        (base / "custom_nodes").mkdir()
        (base / ".venv" / "Scripts").mkdir(parents=True)
        (base / ".venv" / "Scripts" / "python.exe").write_text("")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("ComfyUI-GGUF-main/__init__.py", "# made-up")
            z.writestr("ComfyUI-GGUF-main/requirements.txt", "gguf>=0.13.0\n")

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        ran = []

        class Comfy(NodeInstallTests.Comfy):
            def get(self, path, timeout=None, raw=False):
                if path == "/system_stats":
                    return {"system": {"argv": ["C:/ComfyUI/main.py", "--base-directory", str(base)]}}
                if path == "/queue":
                    return {"queue_running": [], "queue_pending": []}
                return b"{}"

            def post(self, path, body=None, timeout=None, raw=False):
                self.calls.append(("POST", path))
                self.nodes |= {"UnetLoaderGGUF", "DualCLIPLoaderGGUF"}
                return b"{}"
        # the approved version is checked file by file (code review, 24 Nov 2026): a download that isn't it stays out
        same = Path(tempfile.mkdtemp())
        with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as z:
            z.extractall(same)
        made_up = nodeinstall.files_checksum(same / "ComfyUI-GGUF-main")
        url = nodeinstall.ZIPS["comfyui-gguf"][0]
        c = Comfy()
        install = lambda: nodeinstall.install_direct(c, "comfyui-gguf", say=lambda *_: None,  # noqa: E731
                                                     opener=lambda url, timeout=None: Resp(buf.getvalue()),
                                                     run=lambda cmd: ran.append(cmd) or mock.Mock(returncode=0, stdout="", stderr=""))
        with mock.patch.object(nodeinstall.time, "sleep"), \
                mock.patch.dict(nodeinstall.ZIPS, {"comfyui-gguf": (url, "ComfyUI-GGUF", "0" * 64)}):
            self.assertEqual(install(), 1)
        self.assertFalse((base / "custom_nodes" / "ComfyUI-GGUF").exists())
        self.assertEqual(ran, [])
        self.assertIn("6ea2651e7df66d7585f6ffee804b20e92fb38b8a", url)   # one exact version, not "main"
        with mock.patch.object(nodeinstall.time, "sleep"), \
                mock.patch.dict(nodeinstall.ZIPS, {"comfyui-gguf": (url, "ComfyUI-GGUF", made_up)}):
            code = install()
        self.assertEqual(code, 0)
        self.assertTrue((base / "custom_nodes" / "ComfyUI-GGUF" / "__init__.py").is_file())
        self.assertEqual(ran[0][-1], "gguf>=0.13.0")
        self.assertIn(("POST", "/v2/manager/reboot"), c.calls)
        self.assertEqual(nodeinstall.install_direct(c, "not-approved", say=lambda *_: None), 2)
