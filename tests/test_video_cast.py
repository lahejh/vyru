"""Who's in this video? The cards of a video's people (made-up only)."""
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from app import video_cast
from tests.test_carry_on import pattern_video, post, two_people
from tests.test_video_audio import Base


class Cards(Base):
    def setUp(self):
        super().setUp()
        video = pattern_video(self.root / "made_up.mp4", 2)
        self.iid = self.app.library.add("result", "made-up upload", files={"video": [str(video)]}, recipe={"uploaded": "x"})
        self.people = two_people(self.root / "people")

    def cast(self, body=None):
        with mock.patch("app.video_people.people_of_video", return_value=self.people):
            return post(self.app, f"library/{self.iid}/cast", body or {})

    def test_the_people_of_a_video_get_cards_kept_with_it(self):
        cast = self.cast()
        self.assertEqual([(c["name"], c["kind"], c["private"]) for c in cast["cards"]],
                         [("Person 1", "person", True), ("Person 2", "person", True)])
        self.assertEqual(self.app.library.get(self.iid)["data"]["cast"]["cards"][0]["id"], "c1")

    def test_rename_same_and_not_this_one_are_kept_when_the_list_is_made_again(self):
        self.cast()
        self.cast({"op": "rename", "id": "c1", "name": "Mona"})
        with self.assertRaises(Exception):
            self.cast({"op": "rename", "id": "c2", "name": "mona"})      # one name, one card
        cast = self.cast({"op": "same", "id": "c1", "other": "c2"})
        self.assertEqual([c["name"] for c in cast["cards"]], ["Mona"])
        self.assertEqual(len(cast["cards"][0]["pictures"]), 2)
        self.assertEqual(len(np.load(cast["cards"][0]["vectors"])), 4)  # both looks known to the check
        again = self.cast({"again": True})
        self.assertEqual([c["name"] for c in again["cards"]], ["Mona"])
        self.people["people"].append({**self.people["people"][0], "name": "Person 3"})
        self.cast({"again": True})
        gone = self.cast({"op": "remove", "id": "c3"})
        self.assertNotIn("Person 3", [c["auto_name"] for c in gone["cards"]])
        self.assertNotIn("Person 3", [c["auto_name"] for c in self.cast({"again": True})["cards"]])

    def test_a_cards_pictures_are_shown_by_number(self):
        from app.server import route, ApiError
        self.cast()
        got = route(self.app, "GET", f"/api/library/{self.iid}/cast/c1/0", {}, {})
        self.assertTrue(Path(got.path).is_file())
        with self.assertRaises(ApiError):
            route(self.app, "GET", f"/api/library/{self.iid}/cast/c1/9", {}, {})

    def test_a_saved_card_is_asked_about_in_another_video(self):
        self.cast()
        self.cast({"op": "rename", "id": "c1", "name": "Mona"})
        cast = self.cast({"op": "save", "id": "c1"})
        saved = self.app.library.get(cast["saved"]["Person 1"])
        self.assertEqual((saved["kind"], saved["name"]), ("character", "Mona"))
        self.assertTrue(Path(saved["data"]["vectors"]).is_file())
        self.assertTrue(all(Path(p).is_file() for p in saved["files"]["reference"]))
        video = pattern_video(self.root / "another.mp4", 2)
        other = self.app.library.add("result", "another made-up video", files={"video": [str(video)]})
        with mock.patch("app.video_people.people_of_video", return_value=self.people):
            again = post(self.app, f"library/{other}/cast", {})
            self.assertEqual(again["cards"][0]["looks_like"]["name"], "Mona")
            yes = post(self.app, f"library/{other}/cast", {"op": "looks_like", "id": "c1", "yes": True})
            self.assertEqual(yes["cards"][0]["name"], "Mona")
            self.assertNotIn("looks_like", post(self.app, f"library/{other}/cast", {"again": True})["cards"][0])

    def test_animals_and_creatures_get_cards_too(self):
        from PIL import Image
        frames = []
        for k in range(4):
            f = self.root / f"f{k}.png"
            Image.fromarray(np.random.default_rng(k).integers(30, 220, (120, 200, 3), dtype=np.uint8)).save(f)   # a clear picture
            frames.append([k * 0.5, str(f)])
        self.people["frames"] = frames
        dog = [{"label": "animal", "score": 0.9, "box": [10, 10, 90, 100]}]
        bird = [{"label": "animal", "score": 0.6, "box": [120, 5, 130, 12]}]      # far behind: background
        rng = np.random.default_rng(2)
        base = rng.normal(size=8)
        vec = lambda crops, store: np.stack([(base + rng.normal(scale=0.02, size=8)) / np.linalg.norm(base) for _ in crops])  # noqa: E731
        with mock.patch("app.checks.measures.find_things", side_effect=lambda img, words, store, **k: dog + bird), \
                mock.patch("app.checks.measures.image_vectors", side_effect=vec):
            cast = self.cast({"again": True})
        animals = [c for c in cast["cards"] if c["kind"] == "animal"]
        self.assertEqual([(c["name"], c["seen"], c["private"]) for c in animals], [("Animal 1", 4, False)])
        with mock.patch("app.checks.measures.find_things", side_effect=lambda img, words, store, **k: dog + bird), \
                mock.patch("app.checks.measures.image_vectors", side_effect=vec), \
                mock.patch.object(self.app.ollama, "can_see", return_value=True), \
                mock.patch.object(self.app.ollama, "generate", return_value='{"kind": "Brown dog!", "colours": "brown and white"}') as asked:
            cast = self.cast({"again": True})
        animals = [c for c in cast["cards"] if c["kind"] == "animal"]
        self.assertEqual([(c["name"], c["what"]) for c in animals], [("Brown dog", "brown dog")])   # Gemma's word
        self.assertEqual(len(asked.call_args.kwargs["images"]), 2)
        self.assertEqual(video_cast.things_named(animals, "the dog runs back in"), ["Brown dog"])
        self.assertTrue(all(Path(p).is_file() for p in animals[0]["pictures"]))
        renamed = self.cast({"op": "rename", "id": animals[0]["id"], "name": "Biscuit"})
        self.assertIn("Biscuit", [c["name"] for c in renamed["cards"]])
        two = video_cast._apply({"cards": [{"auto_name": "Animal 1", "what": "dog"}, {"auto_name": "Animal 2", "what": "dog"},
                                           {"auto_name": "Creature 1"}], "renamed": {}, "not_these": [], "same": []})
        self.assertEqual([c["name"] for c in two["cards"]], ["Dog 1", "Dog 2", "Creature 1"])

    def test_a_dogs_face_read_as_a_person_gets_no_person_card(self):
        from PIL import Image
        body = Path(self.people["folder"]) / "person_1_body.png"
        Image.new("RGB", (64, 64), (150, 100, 60)).save(body)
        self.people["people"][0]["references"].append(str(body))
        found = lambda img, store, conf, size=640: [{"label": "dog", "score": 0.9, "box": [0, 0, 60, 60]}]   # noqa: E731
        with mock.patch.object(self.app.check_models, "has", side_effect=lambda *n: n == ("objects",)), \
                mock.patch("app.checks.measures.objects", side_effect=found):
            cast = self.cast({"again": True})
            self.assertEqual([c["auto_name"] for c in cast["cards"] if c["kind"] == "person"], ["Person 2"])
            self.assertEqual([p["name"] for p in video_cast.without_animal_faces(self.app, self.people)["people"]], ["Person 2"])

    def test_a_thing_gets_a_card_when_you_name_it(self):
        from PIL import Image
        from app.video_blocks import reference_pictures
        frames = []
        for k in range(3):
            f = self.root / f"u{k}.png"
            Image.fromarray(np.random.default_rng(k).integers(30, 220, (120, 200, 3), dtype=np.uint8)).save(f)   # a clear picture
            frames.append([k * 0.5, str(f)])
        black = self.root / "black.png"
        Image.new("RGB", (200, 120), (0, 0, 0)).save(black)
        self.people["frames"] = frames + [[2.0, str(black)]]   # a black end: nothing is found in it
        umbrella = [{"label": "red umbrella", "score": 0.8, "box": [20, 10, 120, 110]}]
        vec = lambda crops, store: np.stack([np.eye(8)[0] for _ in crops])   # noqa: E731
        self.cast()
        with mock.patch("app.checks.measures.find_things", side_effect=lambda img, words, store, **k: umbrella if words == ["red umbrella"] else []), \
                mock.patch("app.checks.measures.image_vectors", side_effect=vec):
            cast = self.cast({"op": "find", "words": "the red umbrella"})
            things = [c for c in cast["cards"] if c["kind"] == "thing"]
            self.assertEqual([(c["name"], c["find"], c["seen"]) for c in things], [("Red umbrella", "red umbrella", 3)])
            self.assertEqual(self.cast({"again": True})["named"], ["red umbrella"])   # found again when looked again
            self.assertIn("Red umbrella", [c["name"] for c in self.cast()["cards"]])
            self.assertEqual(video_cast.things_named(things, "she opens the red umbrella"), ["Red umbrella"])
        _, words = reference_pictures({"people": []}, None, things=things)
        self.assertIn("(Red umbrella) is the red umbrella in <Picture 1>", words)
        with mock.patch("app.checks.measures.find_things", return_value=[]):
            r = self.app_post_error({"op": "find", "words": "a green bicycle"})
        self.assertIn("didn't find a green bicycle", r)

    def app_post_error(self, body):
        from app.engine.watchdog import PlainError
        item = self.app.library.get(self.iid)
        try:
            with mock.patch("app.video_people.people_of_video", return_value=self.people):
                video_cast.change(self.app, item, body)
        except PlainError as e:
            return str(e)
        return ""

    def test_a_back_view_goes_on_a_card_by_the_clothes_or_is_asked_about(self):
        from PIL import Image
        from app.video_blocks import reference_pictures
        root = Path(self.people["folder"])
        a = np.eye(8)[0]
        b = 0.9 * a + 0.436 * np.eye(8)[1]   # two people in alike clothes
        for k, v in ((0, a), (1, b)):
            np.save(root / f"t{k}.npy", np.stack([v, v]))
            self.people["people"][k]["look"] = {"torso": str(root / f"t{k}.npy"), "torso_floor": 0.85}
        frames = []
        for k in range(3):
            f = self.root / f"b{k}.png"
            Image.new("RGB", (200, 200), (90, 90, 90)).save(f)
            frames.append([k * 0.5, str(f)])
        self.people["frames"] = frames
        seen = iter([a, (a + b) / np.linalg.norm(a + b), np.eye(8)[3]])   # Person 1 clearly, can't tell, nobody known
        body = [{"label": "person", "box": [40, 10, 160, 190], "score": 0.9}]
        with mock.patch.object(self.app.check_models, "has", return_value=True), \
                mock.patch("app.checks.measures.objects", return_value=body), \
                mock.patch("app.checks.measures.faces", return_value=[]), \
                mock.patch("app.checks.measures.image_vectors", side_effect=lambda crops, store: np.stack([next(seen)])):
            cast = self.cast({"again": True})
        one = next(c for c in cast["cards"] if c["auto_name"] == "Person 1")
        self.assertEqual([Path(x).name for x in one["backs"]], ["back_0.00_0.png"])
        self.assertEqual(len(cast["questions"]), 1)
        q = cast["questions"][0]
        self.assertEqual(q["id"], "back_0.50_0.png")
        self.assertEqual(sorted(q["choices"]), ["c1", "c2"])
        from app.server import route
        self.assertEqual(Path(route(self.app, "GET", f"/api/library/{self.iid}/cast/q/{q['id']}", {}, {}).path), Path(q["picture"]))
        self.cast({"op": "rename", "id": "c2", "name": "Omar"})
        cast = self.cast({"op": "answer", "q": q["id"], "id": "c2"})
        self.assertEqual(cast["questions"], [])
        omar = next(c for c in cast["cards"] if c["name"] == "Omar")
        self.assertEqual([Path(x).name for x in omar["backs"]], ["back_0.50_0.png"])
        self.assertEqual(cast["placed"], {"back_0.50_0.png": "Person 2"})
        people = video_cast.labelled_people(self.people, cast)
        pics, words = reference_pictures(people, None)
        self.assertIn(one["backs"][0], pics)   # a view from behind goes to the reference model

    def test_an_animal_on_the_cards_comes_back_from_its_own_pictures(self):
        from app.video_blocks import reference_pictures
        from PIL import Image
        pic = self.root / "dog.png"
        Image.new("RGB", (64, 64), (150, 100, 60)).save(pic)
        dog = {"id": "a1", "name": "Biscuit", "kind": "animal", "pictures": [str(pic), str(pic), str(pic)]}
        pics, words = reference_pictures({"people": []}, None, things=[dog])
        self.assertEqual(len(pics), 2)
        self.assertIn("<Subject 1> (Biscuit) is the animal in <Picture 1> and <Picture 2>", words)
        with mock.patch("app.video_people.people_of_video", return_value={**self.people, "people": []}), \
                mock.patch("app.video_people.check_frames", return_value={"ok": True, "rows": [], "why": []}):
            self.app.library.update(self.iid, data={"cast": {"version": 1, "cards": [dog]}})
            res = self.run_job("video.extend", {"video": self.iid, "motion": "Biscuit comes back", "seconds": 10}, "heavy")
        kinds = [next((n["class_type"] for n in g.values() if n["class_type"].startswith("MiniMaxH3")
                       and n["class_type"].endswith("ToVideo")), None) for g in self.comfy.prompts.values()]
        self.assertGreaterEqual(len(kinds), 2)
        self.assertEqual(set(kinds), {"MiniMaxH3ReferenceToVideo"})
        self.assertTrue(self.app.library.get(res["items"][0])["recipe"]["faces"]["kept"])

    def dog_card(self, name="Biscuit", seed=3):
        rng = np.random.default_rng(seed)
        base = rng.normal(size=8)
        base /= np.linalg.norm(base)
        own = np.stack([base + rng.normal(scale=0.01, size=8) for _ in range(3)])
        own /= np.linalg.norm(own, axis=1, keepdims=True)
        np.save(self.root / f"{name}.npy", own)
        return {"id": "a1", "name": name, "kind": "animal", "pictures": [], "vectors": str(self.root / f"{name}.npy")}, base

    def frames(self, n=8):
        from PIL import Image
        out = []
        for k in range(n):
            f = self.root / f"t{k}.png"
            Image.new("RGB", (200, 120), (90, 140, 60)).save(f)
            out.append(f)
        return out

    def test_an_animal_gone_from_most_frames_or_turned_into_something_else_fails_a_piece(self):
        dog, base = self.dog_card()
        frames = self.frames()
        other = np.roll(base, 3)
        box = [{"label": "animal", "score": 0.9, "box": [10, 10, 90, 100]}]

        def check(found, vec):
            seen = iter(found)
            with mock.patch("app.checks.measures.find_things", side_effect=lambda img, words, store, **k: box if next(seen) else []), \
                    mock.patch("app.checks.measures.image_vectors", side_effect=lambda crops, store: np.stack([vec for _ in crops])):
                return video_cast.check_things(self.app, frames, [dog])
        ok = check([True] * 8, base)
        self.assertTrue(ok["ok"], ok)
        self.assertGreater(ok["measures"]["Biscuit"]["own"], 0.95)
        gone = check([True, True, True] + [False] * 5, base)
        self.assertEqual((gone["ok"], gone["gone"]), (False, ["Biscuit"]))
        self.assertIn("Biscuit is missing in 5 of 8 frames.", gone["why"])
        turned = check([True] * 8, other)
        self.assertEqual((turned["ok"], turned["changed"]), (False, ["Biscuit"]))
        one_frame = check([False] + [True] * 7, base)   # a close-up of a wing, or a frame where it turns away
        self.assertTrue(one_frame["ok"])

    def test_only_the_animals_in_the_frame_or_named_come_into_a_carry_on(self):
        dog, base = self.dog_card("Biscuit", 3)
        cat, cbase = self.dog_card("Rex", 4)
        cat["what"] = "cat"
        box = [{"label": "animal", "score": 0.9, "box": [10, 10, 90, 100]}]
        start = self.frames(1)[0]
        with mock.patch("app.checks.measures.find_things", side_effect=lambda img, words, store, **k: box), \
                mock.patch("app.checks.measures.image_vectors", side_effect=lambda crops, store: np.stack([base for _ in crops])):
            self.assertEqual(video_cast.things_in(self.app, start, [dog, cat]), ["Biscuit"])
        self.assertEqual(video_cast.things_named([dog, cat], "Rex jumps on the sofa"), ["Rex"])
        self.assertEqual(video_cast.things_named([dog, cat], "the cat comes back"), ["Rex"])
        self.assertEqual(video_cast.things_named([dog, cat], "Rexford waves"), [])

    def test_a_piece_with_the_animal_missing_is_made_again(self):
        from PIL import Image
        pic = self.root / "dog.png"
        Image.new("RGB", (64, 64), (150, 100, 60)).save(pic)
        dog, _ = self.dog_card()
        dog["pictures"] = [str(pic)]
        bad = {"ok": False, "why": ["Biscuit is missing in 6 of 8 frames."], "gone": ["Biscuit"], "changed": [],
               "measures": {}}
        good = {"ok": True, "why": [], "gone": [], "changed": [], "measures": {"Biscuit": {"seen": 8}}}
        with mock.patch("app.video_people.people_of_video", return_value={**self.people, "people": []}), \
                mock.patch("app.video_cast.things_in", return_value=["Biscuit"]), \
                mock.patch("app.video_blocks.check_clip", return_value={"ok": True, "why": [], "scores": []}), \
                mock.patch("app.video_cast.check_things", side_effect=[bad, good]) as checked:
            self.app.library.update(self.iid, data={"cast": {"version": 1, "cards": [dog]}})
            res = self.run_job("video.extend", {"video": self.iid, "motion": "the dog wags its tail", "seconds": 5,
                                                "keep_faces": "on"}, "heavy")
        self.assertEqual(checked.call_count, 2)
        self.assertEqual(len(self.comfy.prompts), 2)
        item = self.app.library.get(res["items"][0])
        self.assertEqual(item["recipe"]["tries"], 2)
        self.assertTrue(item["data"]["checks"]["ok"])

    def test_a_look_from_a_dropped_picture_and_a_change_of_body(self):
        from PIL import Image
        from app.video_blocks import reference_pictures
        armour = self.root / "armour.png"
        Image.new("RGB", (64, 64), (190, 190, 200)).save(armour)
        aid = self.app.library.add("result", "made-up silver armour", files={"image": [str(armour)]})
        self.cast()
        self.cast({"op": "rename", "id": "c1", "name": "Mona"})
        cast = self.cast({"op": "look", "id": "c1", "picture": aid, "take": "clothes"})
        card = cast["cards"][0]
        self.assertEqual(card["looks"][0]["name"], "Mona – made-up silver armour")
        _, words = reference_pictures(video_cast.labelled_people(self.people, cast), None)
        self.assertIn("(Mona) wears the clothes from <Picture 2>, keeping their own face, hair and body", words)
        cast = self.cast({"op": "body", "id": "c1", "words": "more muscular"})
        _, words = reference_pictures(video_cast.labelled_people(self.people, cast), None)
        self.assertIn("(Mona) is now more muscular, keeping their own face and hair", words)
        cast = self.cast({"op": "wear", "id": "c1", "look": None})
        _, words = reference_pictures(video_cast.labelled_people(self.people, cast), None)
        self.assertNotIn("Mona) is now", words)
        self.assertEqual(len(self.cast({"again": True})["cards"][0]["looks"]), 2)   # kept when looked at again

    def test_a_look_comes_on_during_a_carry_on_and_stays_on_in_the_next(self):
        import json
        from PIL import Image
        armour = self.root / "armour.png"
        Image.new("RGB", (64, 64), (190, 190, 200)).save(armour)
        aid = self.app.library.add("result", "made-up silver armour", files={"image": [str(armour)]})
        self.cast()
        self.cast({"op": "rename", "id": "c1", "name": "Mona"})
        self.cast({"op": "look", "id": "c1", "picture": aid, "take": "clothes"})

        def carry(video):
            before = set(self.comfy.prompts)
            with mock.patch("app.video_people.people_of_video", return_value=self.people), \
                    mock.patch("app.video_people.check_frames", return_value={"ok": True, "rows": [], "why": [],
                                                                              "extra_people_frames": 0, "scores": []}):
                res = self.run_job("video.extend", {"video": video, "motion": "they walk on", "seconds": 10,
                                                    "keep_faces": "on"}, "heavy")
            texts = [json.dumps(g) for k, g in self.comfy.prompts.items() if k not in before]
            return res, texts
        res, texts = carry(self.iid)
        self.assertEqual(len(texts), 2)
        self.assertIn("(Mona) changes during this shot into the clothes from <Picture", texts[0])
        self.assertIn("(Mona) wears the clothes from <Picture", texts[1])
        item = self.app.library.get(res["items"][0])
        self.assertEqual(item["recipe"]["looks"], {"Mona": "Mona – made-up silver armour"})
        _, again = carry(res["items"][0])   # the joined video: same cards, the look already on
        self.assertIn("(Mona) wears the clothes from <Picture", again[0])
        self.assertNotIn("changes during this shot", again[0])

    def test_with_a_new_look_only_the_face_is_checked(self):
        from app import video_people as vp
        p = {**self.people["people"][0], "new_look": {"take": "clothes", "picture": None, "words": ""}}
        captured = {}
        real = vp._look_of
        with mock.patch("app.video_people._look_of", side_effect=lambda x: captured.setdefault(x["name"], real(x))):
            vp.check_frames(self.app, [], {**self.people, "people": [p, self.people["people"][1]]}, None)
        self.assertEqual(list(captured), ["Person 2"])   # Person 1's clothes and build aren't held to the video

    def test_carrying_on_uses_the_names(self):
        self.cast()
        cast = self.cast({"op": "rename", "id": "c2", "name": "Omar"})
        people = video_cast.labelled_people(self.people, cast)
        from app.video_blocks import reference_pictures
        _, words = reference_pictures(people, None)
        self.assertIn("(Omar) is the person in", words)


if __name__ == "__main__":
    unittest.main()
