"""Models and setup — checking what the PC already has before downloading."""
import json
import unittest

from app.inventory import check, compare, plain

SYS_PY = r"C:\Users\USER\AppData\Local\Programs\Python\Python312\python.exe"
OLD_PY = r"C:\Python310\python.exe"
COMFY_PY = r"C:\Users\USER\Documents\ComfyUI\.venv\Scripts\python.exe"
STORE = r"C:\Users\USER\AppData\Local\Microsoft\WindowsApps\python.exe"


def fake_pc(sys_packages, torch_cuda=True, ffmpeg=True):
    pythons = {SYS_PY: ([3, 12, 7], False, sys_packages), OLD_PY: ([3, 10, 11], False, {}),
               COMFY_PY: ([3, 12, 9], True, {"torch": "2.7.1+cu128", "numpy": "2.1.0", "pillow": "11.0"})}

    def runner(cmd):
        if cmd[:2] == ["py", "-0p"]:
            return 0, f" -V:3.12 *        {SYS_PY}\n -V:3.10          {OLD_PY}\n"
        if cmd[:2] == ["where", "python"] or cmd[:2] == ["which", "-a"]:
            return 0, f"{SYS_PY}\n{STORE}\n"
        if cmd[0] in pythons:
            v, venv, pk = pythons[cmd[0]]
            if "pip" in cmd:
                return 0, json.dumps([{"name": k, "version": val} for k, val in pk.items()])
            if "torch" in cmd[-1]:
                return 0, json.dumps({"v": pk.get("torch"), "cuda": torch_cuda, "cuda_v": "12.4"})
            return 0, json.dumps({"v": v, "venv": venv})
        if cmd[0] == "ffmpeg":
            return (0, "ffmpeg version 8.0.1-essentials_build-www.gyan.dev\n") if ffmpeg else (-1, "")
        if cmd[0] == "nvidia-smi":
            return 0, "581.57\n"
        return -1, ""
    return runner


class InventoryTests(unittest.TestCase):
    def test_uses_what_is_installed_and_lists_only_the_rest(self):
        """Installed Python and packages are reused; only missing or too-old ones are listed"""
        r = check(fake_pc({"Pillow": "11.1.0", "numpy": "2.2.0", "opencv-python": "4.10.0", "pypdf": "3.0.0"}),
                  extra_pythons=(COMFY_PY,))
        self.assertEqual(r.chosen.path, SYS_PY)
        status = {name: s for name, _, _, s in r.main}
        self.assertEqual(status["pillow"], "have")
        self.assertEqual(status["opencv-python-headless"], "have")  # opencv-python counts
        self.assertEqual(status["pypdf"], "too old")
        self.assertEqual(status["onnxruntime-directml"], "missing")
        self.assertIn("pypdf", r.missing("main"))
        self.assertNotIn("pillow", r.missing("main"))

    def test_never_picks_comfyui_python_or_old_ones(self):
        """ComfyUI's own Python is never chosen; Pythons older than 3.12 and the Store stub are skipped"""
        r = check(fake_pc({}), extra_pythons=(COMFY_PY,))
        paths = [p.path for p in r.pythons]
        self.assertNotIn(STORE, paths)
        self.assertIn(COMFY_PY, paths)
        self.assertEqual(r.chosen.path, SYS_PY)
        self.assertIn("never changed", plain(r))

    def test_torch_without_cuda_is_not_enough(self):
        """PyTorch without CUDA doesn't count for the audio models"""
        r = check(fake_pc({"torch": "2.6.0", "torchaudio": "2.6.0"}, torch_cuda=False))
        self.assertEqual(dict((n, s) for n, _, _, s in r.audio)["torch"], "no CUDA")

    def test_no_python_at_all(self):
        """With no usable Python, the private Python (item 1) is needed"""
        r = check(lambda cmd: (-1, ""))
        self.assertIsNone(r.chosen)
        self.assertIn("item 1", plain(r))

    def test_ffmpeg_and_driver_found(self):
        """ffmpeg and the NVIDIA driver version are found if present"""
        r = check(fake_pc({}))
        self.assertTrue(r.ffmpeg.startswith("8.0.1"))
        self.assertEqual(r.driver, "581.57")

    def test_version_compare(self):
        """Versions compare by number, not as text"""
        self.assertEqual(compare({"numpy": "1.26.4"}, {"numpy": "1.26"})[0][3], "have")
        self.assertEqual(compare({"numpy": "1.9.0"}, {"numpy": "1.26"})[0][3], "too old")


if __name__ == "__main__":
    unittest.main()


class VyruEnvironmentTests(unittest.TestCase):
    def test_vyru_own_environments_are_what_count_once_made(self):
        """Once Vyru's own environments exist, their packages are compared, so Setup doesn't reinstall them"""
        import tempfile
        from pathlib import Path
        root = Path(tempfile.mkdtemp())
        env, audio = root / "env.exe", root / "audio.exe"
        env.write_text("")
        audio.write_text("")
        base = fake_pc({"Pillow": "11.1.0"})
        main_pk = {"pillow": "11.3", "numpy": "2.2", "opencv-python-headless": "4.12", "onnxruntime-directml": "1.24",
                   "rapidocr": "3.10", "tokenizers": "0.23", "pypdf": "6.0", "python-docx": "1.2"}
        audio_pk = {"torch": "2.6.0+cu124", "torchaudio": "2.6.0", "chatterbox-tts": "0.1.7", "faster-whisper": "1.2.1"}

        def runner(cmd):
            if cmd[0] in (str(env), str(audio)):
                pk = main_pk if cmd[0] == str(env) else audio_pk
                if "pip" in cmd:
                    return 0, json.dumps([{"name": k, "version": v} for k, v in pk.items()])
                if "torch" in cmd[-1]:
                    return 0, json.dumps({"v": "2.6.0+cu124", "cuda": True, "cuda_v": "12.4"})
                return 0, json.dumps({"v": [3, 13, 17], "venv": True})
            return base(cmd)
        r = check(runner, env_python=str(env), audio_python=str(audio))
        self.assertEqual(r.missing("main"), [])
        self.assertEqual(r.missing("audio"), [])
        self.assertIn("Vyru's own environment", plain(r))
