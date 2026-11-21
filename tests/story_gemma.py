"""A stand-in Gemma for the writing tests: answers each writing task in the shape asked, with made-up
content only. It reads which task it got from the JSON shape requested (or plain prose when none)."""
from __future__ import annotations

import json
import re

CALLS: list[str] = []
NEXT_PANEL_PROBLEM: list[dict] = []


def _user(body) -> str:
    msgs = body.get("messages") or []
    return msgs[-1]["content"] if msgs else body.get("prompt", "")


def scripted_writer(body) -> str:
    fmt = body.get("format")
    user = _user(body)
    props = set((fmt or {}).get("properties", {})) if isinstance(fmt, dict) else set()
    if not props:
        CALLS.append("prose")
        n = int((re.search(r"about (\d+) (?:more )?words", user) or [0, 120])[1])
        sentence = "Made-up Mira walked along the made-up harbour, thinking about the made-up lantern. "
        return (sentence * max(1, n // 13)).strip()
    if props == {"world", "power_system", "tone", "rules"}:
        CALLS.append("guide")
        return json.dumps({"world": "A made-up harbour town.", "power_system": "Lantern light grants small wishes.",
                           "tone": "Gentle adventure.", "rules": "- Lanterns never lie."})
    if props == {"role", "personality", "appearance", "face"}:
        CALLS.append("character")
        return json.dumps({"role": "main character", "personality": "Curious and stubborn.",
                           "appearance": "a 24-year-old woman with short red hair, wearing a plain blue coat",
                           "face": "a 24-year-old woman with short red hair and green eyes"})
    if "chapters" in props:
        CALLS.append("outline")
        m = re.search(r"Plan chapters (\d+) to (\d+)", user)
        a, b = int(m.group(1)), int(m.group(2))
        return json.dumps({"arc_title": "The made-up lantern", "arc_goal": "Find the lantern",
                           "chapters": [{"number": k, "beat": f"Made-up beat {k}."} for k in range(a, b + 1)]})
    if "scenes" in props:
        CALLS.append("scene_plan")
        k = int(re.search(r"exactly (\d+) scenes", user).group(1))
        return json.dumps({"title": "The Made-up Harbour", "scenes": [
            {"beat": f"Made-up scene {i + 1}.", "location": "harbour", "characters": ["Mira"], "is_fight": False}
            for i in range(k)]})
    if "character_updates" in props:
        checking = "PROPOSED MEMORY UPDATE" in user
        CALLS.append("memory_check" if checking else "memory")
        oro = [{"name": "Captain Oro", "role": "harbour master", "personality": "Gruff.",
                "appearance": "a 50-year-old man with a grey beard, wearing a navy coat"}]
        if checking:
            new = oro if "Captain Oro" in user.split("PROPOSED MEMORY UPDATE")[-1] else []
        else:
            new = [] if "Captain Oro" in _known(user) else oro
        return json.dumps({"summary": "Made-up summary of the chapter.", "character_updates": [
            {"name": "Mira", "state": "At the harbour with the lantern."}], "new_characters": new,
            "threads_opened": ["Who lit the made-up lantern?"], "threads_resolved": []})
    if props == {"rewrites"}:
        CALLS.append("polish")
        n = len(re.findall(r"^\d+\. ", user, re.M))
        return json.dumps({"rewrites": [f"The made-up light cut through the fog, plain sentence {k}." for k in range(n)]})
    if props == {"summary"}:
        CALLS.append("arc")
        return json.dumps({"summary": "Made-up arc summary."})
    if "panels" in props:
        CALLS.append("script")
        m = re.search(r"about (\d+) panels", user)
        p = int(m.group(1)) if m else 4
        panels = []
        for i in range(p):
            panels.append({"scene_change": i == 0, "shape": ["wide", "tall", "square"][i % 3],
                           "shot": ["wide", "medium", "close-up"][i % 3], "setting": "made-up harbour at dusk",
                           "lighting": "warm lantern light", "wash": "orange to violet", "technique": False,
                           "characters": [{"name": "Mira", "position": "left", "facing": "right"}] +
                           ([{"name": "Captain Oro", "position": "right", "facing": "left"}] if i % 2 else []),
                           "action": "Mira holds up the made-up lantern.", "mood": "hopeful",
                           "dialogue": [{"speaker": "Mira", "type": "speech", "text": "Look, it's glowing!"}]})
        return json.dumps({"panels": panels})
    if "has_text" in props:
        CALLS.append("story_check")
        if NEXT_PANEL_PROBLEM:
            return json.dumps(NEXT_PANEL_PROBLEM.pop(0))
        return json.dumps({"has_text": False, "matches": True, "facing_ok": True, "single_image": True,
                           "duplicate": False, "problem": "", "speaker_side": "left", "free_corner": "top-right"})
    if "templates" in user or "needs" in user:
        return json.dumps({})
    return "{}"


def _known(user: str) -> str:
    part = user.split("=== CHARACTERS (current state) ===")[-1].split("===")[0] if "=== CHARACTERS" in user else ""
    return part
