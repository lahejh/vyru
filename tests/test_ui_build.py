"""The UI build of 26 Nov 2026: the card line, realistic times, plain job failures, Who's in this video fixes,
Home with something attached, books that start their plan, counts the way you see them. Made-up data only."""
from __future__ import annotations

import json
import time

import numpy as np
from PIL import Image

from app.server import route
from tests.helpers import AppTestCase


def intent_gemma(body):
    prompt = body.get("prompt") or ""
    system = str(body.get("system") or "")
    try:
        ask = json.loads(prompt)
    except ValueError:
        ask = {}
    if "Someone attached a still picture" in system:
        return json.dumps({"kind": "animate" if "life" in ask.get("words", "") else "change" if "orange" in ask.get("words", "") else "unsure"})
    if "You plan a story" in system:
        return json.dumps({"world": "A made-up harbour town.", "tone": "warm", "rules": "No magic.", "pov": "Mona, first person",
                           "tense": "past", "chapters": ["Mona finds the letters", "The pier at night"],
                           "characters": [{"name": "Mona", "role": "keeper's daughter", "look": "red hair"},
                                          {"name": "Rafi", "role": "old sailor", "look": "grey beard"}]})
    return "{}"


class CardLineTests(AppTestCase):
    def test_the_card_line_names_what_holds_the_card(self):
        """Graphics card x / 12 GB · ComfyUI 8.0 GB, Steam · the desktop itself is never named"""
        from app import cardinfo
        self.smi.used = 11900
        self.smi.processes = [(4100, "C", r"C:\Users\made-up\Comfy Desktop\python.exe", 8192),
                              (5200, "C+G", r"C:\Program Files (x86)\Steam\steamwebhelper.exe", 1100),
                              (300, "C+G", r"C:\Windows\explorer.exe", 50)]
        c = cardinfo.card(self.app, fresh=True)
        self.assertEqual(c["total_gb"], 12)
        self.assertEqual([h["name"] for h in c["holders"]], ["ComfyUI", "Steam"])
        self.assertIn("ComfyUI 8.0 GB", c["line"])
        note = cardinfo.full_note(self.app)
        self.assertIn("11.6 of 12 GB", note)
        self.assertIn("Close Steam", note)
        self.assertIn("card", route(self.app, "GET", "/api/status", {}, {}))

    def test_a_failed_gemma_job_says_what_held_the_card(self):
        """"Ollama reported an error" became: Gemma couldn't answer, the card was full, what held it, what to do"""
        from app.clients.http import ServiceError
        from app.blocks import register
        self.smi.used = 11900
        self.smi.processes = [(5200, "C", r"C:\Program Files\Docker\Docker Desktop.exe", 3000)]

        @register("test.gemma_fails", "made-up", "Test", "light", None, "made-up", accepts=(), produces=())
        def _fails(ctx, params):
            raise ServiceError("Ollama", 500, "made-up")
        jid = self.app.jobs.create("Made-up plan", [{"name": "x", "block": "test.gemma_fails", "params": {}}], "light", start_now=True)
        self.app.runner.run_next()
        job = self.app.jobs.get(jid)
        self.assertEqual(job["state"], "failed")
        self.assertEqual(job["error_code"], "gemma_error")
        self.assertIn("Gemma couldn't answer", job["error_plain"])
        self.assertIn("Docker Desktop", job["error_plain"])
        self.assertIn("press Retry", job["error_plain"])


class TimesTests(AppTestCase):
    def test_times_come_from_this_pcs_own_jobs(self):
        """Three finished keep-faces carry-ons of 10 s that took 8 min each: 4 min per 5 s, not the first value"""
        from app import estimates
        estimates._cache["value"] = None
        for k in range(3):
            jid = self.app.jobs.create("Made-up carry on", [{"name": "Carry on", "block": "video.extend",
                                       "params": {"seconds": 10, "keep_faces": True}}], "heavy")
            self.app.db.execute("UPDATE steps SET started=?, finished=? WHERE job_id=?", (1000.0, 1480.0, jid))
            self.app.db.execute("UPDATE jobs SET state='done', updated=? WHERE id=?", (time.time(), jid))
        t = estimates.all_times(self.app)
        self.assertEqual(t["keep"], 240)
        self.assertEqual(t["fast"], estimates.DEFAULTS["fast"])
        self.assertEqual(estimates.carry_on(self.app, 20, True), 960)


class HomeAttachedTests(AppTestCase):
    ollama_responder = staticmethod(intent_gemma)

    def setUp(self):
        super().setUp()
        f = self.root / "made" / "pier.png"
        f.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (64, 64), (90, 120, 160)).save(f)
        self.pic = self.app.library.add("result", "Made-up pier", files={"image": [str(f)]})

    def make(self, text, how=None):
        return route(self.app, "POST", f"/api/library/{self.pic}/make", {}, {"text": text, "how": how})

    def test_bring_it_to_life_makes_a_clip_not_a_still_edit(self):
        r = self.make("bring it to life, the water ripples")
        self.assertEqual(r["did"], "animate")
        self.assertEqual(self.app.jobs.get(r["job"])["steps"][0]["block"], "video.animate")

    def test_a_change_is_a_change_and_unsure_asks(self):
        r = self.make("make the sky orange")
        self.assertEqual(r["did"], "change")
        self.assertEqual(self.app.jobs.get(r["job"])["steps"][0]["block"], "edit.change")
        q = self.make("something")
        self.assertIn("question", q)
        self.assertEqual(self.make("something", how="animate")["did"], "animate")

    def test_a_sound_asks_for_a_video(self):
        f = self.root / "made" / "hum.wav"
        f.write_bytes(b"RIFF0000WAVE")
        snd = self.app.library.add("result", "Made-up hum", files={"audio": [str(f)]})
        r = route(self.app, "POST", f"/api/library/{snd}/make", {}, {"text": "put it under the beach video"})
        self.assertTrue(r["needs_video"])


class BookStartTests(AppTestCase):
    ollama_responder = staticmethod(intent_gemma)

    def test_start_the_book_starts_gemmas_plan_and_fills_the_notes_and_characters(self):
        r = route(self.app, "POST", "/api/books", {}, {"title": "Made-up Harbour Lights", "how": "gemma",
                                                       "about": "Mona finds letters from a sailor who vanished."})
        self.assertIn("job", r)
        self.app.runner.run_next()
        b = route(self.app, "GET", f"/api/books/{r['id']}", {}, {})
        self.assertTrue(b["plan"]["made"])
        notes = route(self.app, "GET", f"/api/books/{r['id']}/notes", {}, {})
        self.assertEqual(notes["plan"]["world"], "A made-up harbour town.")
        self.assertEqual(notes["plan"]["rules"], "No magic.")
        self.assertEqual(sorted(c["name"] for c in b["cast"]), ["Mona", "Rafi"])
        self.assertTrue(all(c["confirmed"] is False for c in b["cast"]))   # "Found": you keep or remove them

    def test_webtoon_only_writes_a_script(self):
        from app.story.prompts import scene_messages
        r = route(self.app, "POST", "/api/books", {}, {"title": "Made-up strip", "how": "webtoon", "about": "A made-up cat."})
        s = self.app.story(r["id"]).story()
        self.assertEqual(s["mode"], "script")
        msgs = scene_messages(s, "", 1, "One", [{"beat": "the cat waits"}], 0, "", 300)
        self.assertIn("webtoon script", msgs[1]["content"])
        self.assertIn("NAME: words", msgs[1]["content"])

    def test_book_cards_count_chapters_and_words(self):
        r = route(self.app, "POST", "/api/books", {}, {"title": "Made-up count", "how": "mine"})
        store = self.app.story(r["id"])
        store.save_chapter(1, {"number": 1, "title": "One", "written": True, "words": 1200, "source": "imported"})
        card = [c for c in route(self.app, "GET", "/api/books", {}, {}) if c["id"] == r["id"]][0]
        self.assertEqual((card["chapters"], card["words"], card["imported"]), (1, 1200, True))


class WhoIsInTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.folder = self.root / "made"
        self.folder.mkdir(parents=True, exist_ok=True)
        f = self.folder / "v.mp4"
        f.write_bytes(b"made-up")
        self.vid = self.app.library.add("result", "Made-up walk", files={"video": [str(f)]})
        pics = []
        for k in range(3):
            p = self.folder / f"face{k}.png"
            Image.new("RGB", (32, 32), (40 * k, 90, 120)).save(p)
            pics.append(str(p))
        vec = self.folder / "v.npy"
        np.save(vec, np.ones((2, 512), np.float32))
        from app import video_cast
        cast = {"version": video_cast.CAST_VERSION, "video": str(f), "cards": [
            {"id": "c1", "name": "Person 1", "auto_name": "Person 1", "kind": "person", "pictures": pics[:2], "vectors": str(vec), "seen": 5},
            {"id": "a1", "name": "Human 3", "auto_name": "Human 3", "kind": "animal", "pictures": pics[2:], "vectors": str(vec), "seen": 2}],
            "renamed": {}, "not_these": [], "same": [], "answered": {}, "looks": {}, "wearing": {}, "saved": {}, "named": []}
        self.app.library.update(self.vid, data={"cast": cast})

    def change(self, body):
        return route(self.app, "POST", f"/api/library/{self.vid}/cast", {}, body)

    def test_this_is_keeps_the_name_you_pick_and_says_so(self):
        """His report: "These two are the same" kept the card he was on and removed Person 1"""
        r = self.change({"op": "this_is", "id": "a1", "to": "c1"})
        self.assertEqual([c["name"] for c in r["cards"]], ["Person 1"])
        self.assertEqual(len(r["cards"][0]["pictures"]), 3)
        self.assertIn("Human 3's pictures are on Person 1 now", r["said"])
        again = route(self.app, "POST", f"/api/library/{self.vid}/cast", {}, {"peek": True})
        self.assertNotIn("said", again)

    def test_a_moved_picture_says_where_it_went(self):
        pic = self.app.library.get(self.vid)["data"]["cast"]["cards"][0]["pictures"][0]
        r = self.change({"op": "move", "id": "c1", "picture": pic, "to": "a1"})
        self.assertEqual(r["said"], "Moved to Human 3.")

    def test_a_picture_of_your_own_goes_on_the_card(self):
        p = self.folder / "mine.png"
        Image.new("RGB", (200, 200), (10, 200, 10)).save(p)
        up = self.app.library.add("result", "Made-up snip", files={"image": [str(p)]})
        r = self.change({"op": "add_picture", "id": "a1", "item": up})   # an animal: the whole picture, no face needed
        card = [c for c in r["cards"] if c["id"] == "a1"][0]
        self.assertEqual(len(card["pictures"]), 2)
        self.assertEqual(r["said"], "Added to Human 3.")

    def test_a_saved_animal_card_never_breaks_looks_like(self):
        """Two saved animal cards held 768-wide vectors; faces are 512-wide: every Who's in this video? crashed"""
        from app import video_cast
        av = self.folder / "animal.npy"
        np.save(av, np.ones((3, 768), np.float32))
        self.app.library.add("character", "Made-up Human 4", data={"vectors": str(av)})
        fv = self.folder / "friend.npy"
        np.save(fv, np.ones((2, 512), np.float32) / np.sqrt(512))
        self.app.library.add("character", "Made-up Mona", data={"vectors": str(fv)})
        mine = self.folder / "mine.npy"
        np.save(mine, np.ones((2, 512), np.float32) / np.sqrt(512))
        cast = {"cards": [{"id": "c1", "kind": "person", "auto_name": "Person 1", "vectors": str(mine)}], "answered": {}}
        video_cast._looks_like(self.app, cast)
        self.assertEqual(cast["cards"][0]["looks_like"]["name"], "Made-up Mona")


class SpeechTests(AppTestCase):
    def test_the_microphone_says_why_in_plain_words(self):
        from unittest import mock
        from app import speech
        (speech.model_dir(self.app)).mkdir(parents=True, exist_ok=True)
        (speech.model_dir(self.app) / "model.bin").write_bytes(b"x")
        (speech.model_dir(self.app) / "config.json").write_text("{}")

        class Broken:
            def text(self, wav):
                raise RuntimeError("the speech model didn't load")

            def stop(self):
                pass
        self.app.listener = Broken()
        with mock.patch("app.media.run_ffmpeg"), mock.patch.object(speech, "free_ram_gb", return_value=1.2):
            with self.assertRaises(ValueError) as e:
                speech.hear(self.app, b"made-up audio")
        self.assertIn("only 1.2 GB of the computer's memory is free", str(e.exception))
