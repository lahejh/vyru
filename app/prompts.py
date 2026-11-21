"""Everything Gemma is asked, in one place, plus the JSON shapes it must answer in."""
import re

S = {"type": "string"}
B = {"type": "boolean"}
I = {"type": "integer"}


def obj(props, required=None):
    return {"type": "object", "properties": props, "required": required or list(props)}


def arr(items):
    return {"type": "array", "items": items}


GUIDE_SCHEMA = obj({"world": S, "power_system": S, "tone": S, "rules": S})
CHARACTER_SCHEMA = obj({"role": S, "personality": S, "appearance": S, "face": S})
OUTLINE_SCHEMA = obj({"arc_title": S, "arc_goal": S, "chapters": arr(obj({"number": I, "beat": S}))})
SCENE_PLAN_SCHEMA = obj({"title": S, "scenes": arr(obj({"beat": S, "location": S, "characters": arr(S), "is_fight": B}))})
MEMORY_SCHEMA = obj({
    "summary": S,
    "character_updates": arr(obj({"name": S, "state": S})),
    "new_characters": arr(obj({"name": S, "role": S, "personality": S, "appearance": S})),
    "threads_opened": arr(S),
    "threads_resolved": arr(S),
})
ARC_SCHEMA = obj({"summary": S})
SHOTS = ["extreme close-up", "close-up", "medium", "full body", "wide", "over-the-shoulder",
         "low angle", "high angle", "bird's-eye"]
SCRIPT_SCHEMA = obj({"panels": arr(obj({
    "scene_change": B,
    "shape": {"type": "string", "enum": ["tall", "wide", "square"]},
    "shot": S, "setting": S, "lighting": S, "wash": S, "technique": B,
    "characters": arr(obj({"name": S,
                           "position": {"type": "string", "enum": ["left", "center", "right", "background"]},
                           "facing": {"type": "string", "enum": ["left", "right", "viewer", "away"]}})),
    "action": S, "mood": S,
    "dialogue": arr(obj({"speaker": S, "type": {"type": "string",
                                                 "enum": ["speech", "thought", "shout", "narration", "sfx"]},
                         "text": S})),
}))})
CHECK_SCHEMA = obj({"has_text": B, "matches": B, "facing_ok": B, "single_image": B, "duplicate": B, "problem": S,
                    "speaker_side": {"type": "string", "enum": ["left", "center", "right", "none"]},
                    "free_corner": {"type": "string", "enum": ["top-left", "top-right"]}})


def _clip(text, n):
    text = (text or "").strip()
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


def tail_words(text, n=300):
    words = (text or "").split()
    return " ".join(words[-n:])


# ---------------------------------------------------------------- the story memory pack
def memory_pack(project, chars, mem, upto, recent=5, max_chars=24):
    g = project.get("guide") or {}
    out = ["=== STORY GUIDE ==="]
    out.append("Premise: " + _clip(project.get("premise"), 1500))
    for label, key in (("World", "world"), ("Power system", "power_system"), ("Tone", "tone"), ("World rules", "rules")):
        if g.get(key):
            out.append(f"{label}: {_clip(g[key], 1500)}")

    out.append("\n=== CHARACTERS (current state) ===")
    ranked = sorted(chars, key=lambda c: (c.get("origin") != "user", -(c.get("last_seen") or 0)))[:max_chars]
    for c in ranked:
        line = f"- {c['name']}"
        if c.get("role"):
            line += f" ({c['role']})"
        if c.get("personality"):
            line += ": " + _clip(c["personality"], 450)
        if c.get("state"):
            line += " | NOW: " + _clip(c["state"], 450)
        out.append(line)

    covered = set()
    if mem.get("arcs"):
        out.append("\n=== EARLIER ARCS ===")
        for a in mem["arcs"]:
            out.append(f"Chapters {a['from']}-{a['to']}: {a['summary']}")
            covered.update(range(a["from"], a["to"] + 1))
    nums = sorted(int(k) for k in mem.get("summaries", {}) if int(k) < upto and int(k) not in covered)
    older, latest = nums[:-recent] if len(nums) > recent else [], nums[-recent:]
    if older:
        out.append("\n=== EARLIER CHAPTERS (short) ===")
        for n in older:
            out.append(f"Ch {n}: {_clip(mem['summaries'][str(n)], 300)}")
    if latest:
        out.append("\n=== RECENT CHAPTERS ===")
        for n in latest:
            out.append(f"Ch {n}: {mem['summaries'][str(n)]}")
    if not nums and not mem.get("arcs"):
        out.append("\n(This is the very beginning of the story.)")

    open_threads = [t for t in mem.get("threads", []) if not t.get("resolved")]
    if open_threads:
        out.append("\n=== OPEN PLOT THREADS ===")
        for t in open_threads[-25:]:
            out.append(f"{t['id']} (since ch {t.get('opened', '?')}): {t['text']}")
    return "\n".join(out)


def writer_system(project):
    return (f"You are the author of a long-running serialized web novel that will be adapted into a Korean-style "
            f"webtoon. Write in {project.get('language') or 'English'}.\n"
            "Keep strict continuity with the story memory you are given: names, power levels, injuries, items, "
            "relationships, locations and open plot threads. Never contradict it.\n"
            "Follow the author's writing rules exactly:\n" + (project.get("writing_rules") or "").strip())


# ---------------------------------------------------------------- setup
def guide_messages(project, chars):
    names = "\n".join(f"- {c['name']}: {c.get('description') or c.get('role') or ''}" for c in chars) or "(none yet)"
    user = f"""PREMISE:
{project.get('premise', '')}

WRITING RULES:
{project.get('writing_rules', '')}

CHARACTERS SO FAR:
{names}

TASK: Write the story guide the writer will follow for hundreds of chapters.
- world: setting, important places, factions and how society works. 120-200 words.
- power_system: how power, levels, skills or magic work, with clear limits and costs. 100-180 words. If the premise has no power system, describe how conflict and growth work instead.
- tone: genre, mood, humour level, violence level, themes. 40-80 words.
- rules: hard rules of this world that must never be broken, as 3-8 short lines starting with "- ".
Stay true to the premise. Do not plan the plot."""
    return [{"role": "system", "content": "You are a story editor setting up a new serialized web novel."},
            {"role": "user", "content": user}]


def character_messages(project, c):
    g = project.get("guide") or {}
    current = ""
    if (c.get("appearance") or "").strip() or (c.get("face") or "").strip():
        current = f"""
CURRENT CARDS - keep this exact design (same kind of being, age, body, hair, colours, outfit and marks); only rewrite it in the format below:
Appearance: {c.get('appearance') or '(none)'}
Face: {c.get('face') or '(none)'}
"""
    user = f"""STORY PREMISE:
{project.get('premise', '')}

WORLD: {_clip(g.get('world'), 1200)}
POWER SYSTEM: {_clip(g.get('power_system'), 800)}
ART STYLE: {project.get('art_style', '')}

CHARACTER: {c['name']}
ROLE: {c.get('role') or '(unknown)'}
AUTHOR'S NOTES: {c.get('description') or '(none)'}
CURRENT STATE IN THE STORY: {_clip(c.get('state'), 400) or '(none)'}
{current}
TASK: Write the character's cards.
- role: one short phrase, like "main character", "rival", "mentor", "monster".
- personality: for the writer. Motivation, goal, fear, flaw, one contradiction that makes them interesting, how they speak (voice and typical phrasing), and how they could change over the story. 80-150 words. (For a mindless monster: how it behaves.)
- appearance: for the artist. Visual only, 50-90 words.
  A person: start with the exact age and who they are, e.g. "a 24-year-old Korean man" (use the nationality the story implies). Then height and build, face, hair colour and shape, eye colour, and 2-3 distinctive visual hooks (a scar, a pendant). Describe the default outfit garment by garment as plain flat shapes with colours, e.g. "wearing plain dark-grey armour drawn as a few simple flat shapes, over a navy tunic".
  Not a person (a monster, golem, beast, spirit or object): describe its body, size, material and colours as simple flat shapes. Never give it a human age, nationality or clothes.
  No personality words.
- face: for close-ups. One sentence. A person: the same age phrase, then face, hair, eyes and marks, and the collar or neckline of their usual outfit, e.g. "a 24-year-old Korean man with messy jet-black hair, dark almond-shaped eyes and a thin scar on his left cheek, the plain navy collar of his robe". Not a person: its head or face only.
Keep everything the author's notes and the current cards say."""
    return [{"role": "system", "content": "You are a character designer for a Korean-style webtoon."},
            {"role": "user", "content": user}]


# ---------------------------------------------------------------- writing
def pacing_note(project, start, end):
    t = project.get("target_chapters")
    if t:
        pct = round(100 * start / max(int(t), 1))
        return (f"The full story is planned for about {t} chapters. These are chapters {start}-{end} (about {pct}% in). "
                "Pace the big arcs for that length: the opening builds the main character and the world through events, "
                "the middle escalates, and the final stretch resolves the main threads.")
    return "The story is open-ended. Keep it going arc after arc with rising stakes; never wrap the whole story up."


def outline_messages(project, pack, start, count, note=""):
    end = start + count - 1
    first = "\nChapter 1 must hook the reader and introduce the main character and the world through events, not explanation." if start == 1 else ""
    user = f"""{pack}

PACING: {pacing_note(project, start, end)}{first}
{('AUTHOR NOTE FOR THIS BATCH: ' + note) if note else ''}

TASK: Plan chapters {start} to {end} ({count} chapters). Continue directly from where the story stands.
For each chapter write a beat of 2-4 sentences: what happens, who is involved, what changes, and how the chapter ends.
Vary the chapters: fights, character moments, mystery, consequences and rest. Move open plot threads forward and pay some off.
Name the current arc and its goal."""
    return [{"role": "system", "content": writer_system(project)}, {"role": "user", "content": user}]


def scene_plan_messages(project, pack, n, beat, next_beat, prev_tail, k):
    user = f"""{pack}

CHAPTER {n} BEAT: {beat}
NEXT CHAPTER'S BEAT (set it up, do not reach it): {next_beat or '(not planned yet)'}
END OF THE PREVIOUS CHAPTER:
{prev_tail or '(this is the first chapter)'}

TASK: Split chapter {n} into exactly {k} scenes that together cover the beat.
For each scene: the beat (2-3 sentences: what happens and what changes), the location, the characters present (exact names), and whether it is a fight.
Give the chapter a short title."""
    return [{"role": "system", "content": writer_system(project)}, {"role": "user", "content": user}]


def scene_messages(project, pack, n, title, scenes, i, prev_text, words):
    lines = []
    for j, s in enumerate(scenes):
        mark = "  <- WRITE THIS ONE" if j == i else ("  (written)" if j < i else "")
        lines.append(f"{j + 1}. [{s.get('location', '')}] {s.get('beat', '')}{mark}")
    fight = (f" This is a fight scene: write it blow by blow, at least {words} words, with clear positions, "
             "techniques and consequences.") if scenes[i].get("is_fight") else ""
    user = f"""{pack}

CHAPTER {n}: "{title}"
SCENES IN THIS CHAPTER:
{chr(10).join(lines)}

STORY TEXT JUST BEFORE THIS SCENE:
{prev_text or '(the chapter starts here)'}

TASK: Write scene {i + 1} of {len(scenes)} in full, about {words} words.{fight}
Start exactly where the text above stops. Stay inside this scene's beat: don't jump ahead to later scenes and don't end the chapter early.
Prose only: no title, no scene number, no notes, no summary at the end."""
    return [{"role": "system", "content": writer_system(project)}, {"role": "user", "content": user}]


def continue_message(more):
    return {"role": "user", "content": f"Continue this scene from exactly where it stops. Write about {more} more words, "
                                       "then stop at the natural end of the scene. Prose only, don't repeat anything."}


# ---------------------------------------------------------------- memory
MEMORY_SYSTEM = ("You keep the continuity notes for a serialized novel. You are precise and only record what the "
                 "chapter text actually says.")


def memory_messages(pack, n, text, open_threads):
    ids = ", ".join(t["id"] for t in open_threads) or "none"
    user = f"""CURRENT STORY MEMORY:
{pack}

CHAPTER {n} TEXT:
{text}

TASK: Update the story memory after chapter {n}.
- summary: 120-200 words covering every important event, reveal and change in this chapter, in order.
- character_updates: for every known character whose situation changed, their FULL current state in 1-3 sentences: power level or rank, skills, injuries, items, location, relationships, current goal. Exact names.
- new_characters: only characters who appear for the first time in this chapter and will matter again. role; personality (motivation, flaw, how they speak); appearance (visual only: start with the exact age, e.g. "a 30-year-old Korean man", then build, hair, eyes, distinctive marks, and the outfit garment by garment as plain flat shapes with colours).
- threads_opened: new mysteries, promises, enemies or setups that need a payoff later. One sentence each.
- threads_resolved: ids of open threads this chapter paid off. Open thread ids: {ids}."""
    return [{"role": "system", "content": MEMORY_SYSTEM}, {"role": "user", "content": user}]


def memory_check_messages(n, text, proposed_json, char_names, open_threads):
    threads = "\n".join(f"{t['id']}: {t['text']}" for t in open_threads) or "none"
    user = f"""CHAPTER {n} TEXT:
{text}

KNOWN CHARACTERS: {', '.join(char_names) or 'none'}
OPEN THREADS:
{threads}

PROPOSED MEMORY UPDATE:
{proposed_json}

TASK: Check the proposed update against the chapter text, item by item.
- Remove anything the chapter does not actually say.
- Fix wrong names, numbers, levels and facts.
- Add any important change that is missing, especially deaths, injuries, level-ups, new skills, new items, betrayals and relationship changes.
- A known character must never appear in new_characters.
- Keep a thread id in threads_resolved only if this chapter really resolved it.
Return the corrected update in the same JSON format."""
    return [{"role": "system", "content": MEMORY_SYSTEM}, {"role": "user", "content": user}]


def arc_messages(a, b, summaries):
    body = "\n".join(f"Ch {n}: {s}" for n, s in summaries)
    user = f"""Summarise chapters {a}-{b} into one arc summary of 150-250 words.
Keep every fact later chapters may depend on: deaths, power-ups, alliances, enemies, items, secrets revealed, promises.

{body}"""
    return [{"role": "system", "content": MEMORY_SYSTEM}, {"role": "user", "content": user}]


# ---------------------------------------------------------------- manhwa
def script_messages(project, chars, n, title, text, p):
    cast = "\n".join(f"- {c['name']}" + (f" ({c['role']})" if c.get("role") else "") for c in chars) or "(none)"
    lo, hi = max(4, p - 3), p + 3
    user = f"""CHARACTERS (use these exact names):
{cast}

CHAPTER {n}: {title}
{text}

TASK: Adapt this chapter into about {p} panels (between {lo} and {hi}) for a vertical-scroll Korean webtoon episode.

STORY
- Pick the moments that carry the story and skip filler. Fights get several panels: wind-up, impact, reaction.
- Each panel is ONE moment that a single image can show.

CAMERA (vary it like a real manhwa)
- About a third of the panels are close-ups or extreme close-ups: faces, eyes, hands, a weapon, an object.
- In close-ups, say the expression and where the eyes look ("jaw set, looking past the viewer", "eyes narrowed at the golem").
- Open every new place with a "wide" establishing shot (the outside before the inside).
- After an important line or blow, add a reaction panel: a close-up of the face that reacts.
- Conversations: alternate over-the-shoulder shots and close-ups instead of two people standing side by side.
- Never use the same shot three panels in a row. Shots: {', '.join(SHOTS)}.
- "shape": tall for full-body action and reveals, wide for establishing shots and groups, square for close-ups.

ACTING
- "action" says what we see: the pose, the expression, what is in whose hands, important objects. 1-3 sentences.
- Characters act and look at each other or at what they react to. Nobody poses for the camera.
- Refer to characters only by name. Never describe their looks; the artist has their model sheets.
- "characters": everyone visible, each with "position" (left, center, right, or background) and "facing" (left, right, viewer, or away = seen from behind). People who talk or fight face each other: the one on the left faces right, the one on the right faces left.
- Keep screen direction inside a scene: whoever starts on the left stays on the left unless the text says they move.
- "characters" can be empty for scenery or object close-ups. Use "Unnamed" for extras.

PLACE, LIGHT AND COLOUR
- "setting" names the place and time of day, identical for every panel of the same scene.
- "lighting" is the scene's colour plan, identical for every panel of the scene: where the main light comes from, its colour, the shadow colour and one accent colour, matched to the mood. Warm light with cool blue-grey shadows by default; red tones for battle and danger, blue for sadness or loneliness, purple for eerie or uneasy scenes, warm golden tones for safe or happy ones. Example: "torchlight from the left, warm orange light, cool blue-grey shadows, amber accent".
- "wash" is the scene's two background colours for close-ups, identical for every panel of the scene, e.g. "dusky orange fading to violet".
- "scene_change" is true on the first panel of a new place or time.
- "technique" is true only when a martial technique, skill or power is being used in the panel.

DIALOGUE
- Mostly speech bubbles. Use narration only for a short place or time caption, or a brief inner thought, at most one in every four panels.
- At most 3 entries per panel, and each at most 15 words. Split longer lines across panels. Types: speech, thought, shout, narration, sfx.
- Keep the important lines and each character's voice; cut exposition.
- Keep continuity from panel to panel: hands, weapons, injuries, clothes, positions, light direction."""
    return [{"role": "system", "content": "You are a webtoon storyboard writer adapting a novel chapter into a Korean webtoon episode."},
            {"role": "user", "content": user}]


NO_TEXT = ("No text, no letters, no speech bubbles, no captions, no sound effects, no lettering strokes, "
           "no signature, no watermark.")
FRAME = "Full-bleed illustration filling the whole frame, no blank areas, no borders, no panels, no split screen."
EXTRA_NEGATIVE = "comic page layout, multiple panels, panel grid, split screen, collage, inset panels, duplicated person, clone"
YOUNG_NEGATIVE = "teenager, child, baby face"
PEOPLE_NEGATIVE = "people, person, man, woman, human figure, character, crowd"
GENERIC = ("unnamed", "unknown", "extra", "crowd", "people", "soldiers", "guards", "students", "villagers", "team", "group")
_PEOPLE_WORDS = re.compile(r"\b(face|faces|hair|expressions?|adults?|armou?r|metal|costumes?|clothing|skin|eyes)\b", re.I)


def place_words(position, facing):
    pos = {"left": "on the left", "center": "in the centre", "right": "on the right",
           "background": "in the background"}.get(position or "", "")
    face = {"left": "facing left", "right": "facing right", "viewer": "facing the viewer",
            "away": "seen from behind"}.get(facing or "", "")
    return ", ".join(x for x in (pos, face) if x)


def age_of(text):
    """Age from a character card ("24-year-old", "about 19", "in his 30s", "aged 40"), or None."""
    t = (text or "").lower()
    for pat in (r"(\d{1,2})[\s-]*(?:year|yr)s?[\s-]*old", r"\baged?\s+(\d{1,2})\b", r"\babout\s+(\d{1,2})\b",
                r"\bin (?:his|her|their) (\d)0s\b", r"\bearly (\d)0s\b", r"\bmid[\s-]?(\d)0s\b", r"\blate (\d)0s\b"):
        m = re.search(pat, t)
        if m:
            v = int(m.group(1))
            return v * 10 if v < 10 else v
    return None


def style_without_people(style):
    """For empty establishing shots: drop face, hair and costume words from the style block."""
    style = re.sub(r"\s+on the characters\b", "", style.strip().rstrip("."))
    parts = [x.strip() for x in re.split(r",\s*", style)]
    return ", ".join(x for x in parts if not _PEOPLE_WORDS.search(x))


def technique_line(style):
    if re.search(r"ink[- ]wash|murim|martial", style or "", re.I):
        return "Brush-stroke energy trails for the martial technique."
    return "The power is drawn as a few simple flat-colour effect shapes."


def panel_prompt(style, panel, cast, change=""):
    """Order: scene and shot, characters, style, the scene's light, ending.
    cast: list of (name, look, place, age, face)."""
    shot = (panel.get("shot") or "medium").lower()
    close = "close" in shot
    wide = "wide" in shot or "bird" in shot
    action = (panel.get("action") or "").strip()
    setting = (panel.get("setting") or "").strip().rstrip(".")
    wash = (panel.get("wash") or "").strip().rstrip(".") or "soft muted colours taken from the scene's light"
    parts = []
    if not cast:  # nobody in the picture
        if close:
            parts += [f"{shot.capitalize()} shot, no people.", action,
                      f"Background: a plain flat wash of {wash}, with no objects."]
        else:
            parts += ["Empty scene with no people.", f"{shot.capitalize()} shot of {setting}." if setting else
                      f"{shot.capitalize()} shot.", action, "Drawn with simple flat shapes and very little texture."]
        style_text = style_without_people(style)
    else:
        parts += [f"{shot.capitalize()} shot.", action]
        if close:
            parts.append(f"Background: a plain flat wash of {wash}, with no objects.")
        elif wide:
            parts.append(f"Background: {setting or 'the place'}, drawn with simple flat shapes and very little texture.")
        else:
            parts.append(f"Against a plain flat background of {wash}, with only a faint flat silhouette of "
                         f"{setting or 'the place'}.")
        parts.append(" ".join(f"{name}" + (f" ({place})" if place else "") + ": "
                              + ((face if (close and face) else look).strip().rstrip(".")) + "."
                              for name, look, place, age, face in cast))
        generic = any(any(g in name.lower() for g in GENERIC) for name, *_ in cast)
        if not generic:
            n = len(cast)
            humans = all(age is not None for _, _, _, age, _ in cast)
            adults = humans and all(age >= 18 for _, _, _, age, _ in cast)
            if n == 1:
                line = "Only one person in the picture, no duplicates" + (", clearly a grown adult" if adults else "")
            else:
                word = "people" if humans else "figures"
                line = (f"Exactly {'two' if n == 2 else n} {word} in the picture, each appearing only once"
                        + (", clearly grown adults, not teenagers" if adults else ""))
            parts.append(line + ".")
        parts.append("Characters look at each other or at what they react to, not at the camera"
                     + (" unless they face the viewer." if any("viewer" in pl for _, _, pl, _, _ in cast) else "."))
        style_text = style.strip().rstrip(".")
    if panel.get("technique"):
        parts.append(technique_line(style))
    parts.append(style_text + ".")
    if panel.get("lighting"):
        parts.append(f"Lighting: {panel['lighting'].strip().rstrip('.')}"
                     + ("; the same light tints skin and hair." if cast else "."))
    if panel.get("mood"):
        parts.append(f"Mood: {panel['mood'].strip().rstrip('.')}.")
    if change:
        parts.append("Important: " + change.strip())
    parts += [FRAME, NO_TEXT]
    return " ".join(x for x in parts if x)


def panel_negative(base, cast):
    neg = [base.strip().rstrip(",")] if base.strip() else []
    if not cast:
        neg.append(PEOPLE_NEGATIVE)
    elif all(age is not None and age >= 18 for _, _, _, age, _ in cast) and "teenager" not in base:
        neg.append(YOUNG_NEGATIVE)
    return ", ".join(neg)


def sheet_prompt(style, appearance):
    return (f"Character model sheet of one person: {appearance.strip().rstrip('.')}. Full body front view, side view and "
            "three-quarter view in a row, neutral standing pose, plus one face close-up, identical design in every view, "
            f"plain white background. {style.strip().rstrip('.')}. Even flat light. No labels. {NO_TEXT}")


def style_test_prompt(style):
    return ("Full body shot. A young adult traveller in a long coat standing on a cliff above a walled city at sunset, "
            "wind in their hair, looking at the city. Background: the walled city and hills below. "
            f"{style.strip().rstrip('.')}. Lighting: low orange sunset light from the right, long purple shadows; the "
            f"same light tints skin and hair. {FRAME} {NO_TEXT}")


def check_messages(panel, cast):
    people = ", ".join(f"{n} ({place + ', ' if place else ''}{look[:120]})" for n, look, place, *_ in cast) or "no specific people"
    first = next((d.get("speaker") for d in panel.get("dialogue", []) if d.get("type") in ("speech", "shout", "thought")
                  and d.get("speaker")), "")
    user = f"""This webtoon panel should show:
Setting: {panel.get('setting', '')}
Shot: {panel.get('shot', '')}
Action: {panel.get('action', '')}
People: {len(cast)} - {people}

Look at the image and answer:
- has_text: is there ANY writing in the image: letters, words, captions, speech bubbles, signs or watermarks?
- matches: does the image roughly show this moment (about the right number of people, the right action, the right place)? Small differences are fine.
- facing_ok: does every character face the way the description says (left/right, toward the person they talk to or the thing they attack)? False if someone faces the wrong way.
- single_image: is this ONE single picture? False if it looks like a comic page with several panels, a grid, a split screen or inset frames.
- duplicate: is the same character drawn twice in the picture?
- problem: if something is wrong, one short sentence saying what to fix. Otherwise an empty string.
- speaker_side: where is {first or "the person who speaks"}'s face in the image: left, center or right? "none" if nobody speaks or you can't tell.
- free_corner: which top corner has no face or important detail, so a speech bubble can go there: top-left or top-right?"""
    return [{"role": "system", "content": "You check webtoon panels for an artist. Answer honestly and briefly."},
            {"role": "user", "content": user}]
