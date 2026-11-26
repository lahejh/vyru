"""Everything Gemma is asked while writing and storyboarding, plus the JSON shapes it must answer in.

Ported from Manhwa Studio 1.0, where these prompts were proven over many chapters. Changes for Vyru:
chapter and panel lengths are ranges you set, a long chapter is storyboarded part by part, and there are
two new tasks — helping with one scene, and Gemma's story check of a drawn panel.
"""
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
    "character_updates": arr(obj({"name": S, "state": S, "look_now": S, "look_ends": B, "lasting": S})),
    "time": S, "weather": S,
    "knows": arr(obj({"who": S, "what": S})),
    "new_characters": arr(obj({"name": S, "role": S, "personality": S, "appearance": S})),
    "threads_opened": arr(S),
    "threads_resolved": arr(S),
})
ARC_SCHEMA = obj({"summary": S})
SHOTS = ["extreme close-up", "close-up", "medium", "full body", "wide", "over-the-shoulder",
         "low angle", "high angle", "bird's-eye"]
SCRIPT_SCHEMA = obj({"panels": arr(obj({
    "scene_change": B, "flashback": B,
    "shape": {"type": "string", "enum": ["tall", "wide", "square"]},
    "shot": S, "setting": S, "lighting": S, "wash": S, "technique": B,
    "characters": arr(obj({"name": S,
                           "position": {"type": "string", "enum": ["left", "center", "right", "background"]},
                           "facing": {"type": "string", "enum": ["left", "right", "viewer", "away"]}})),
    "action": S, "mood": S,
    "looks": arr(obj({"name": S, "now": S})),
    "hook": B, "cliffhanger": B, "space_after": {"type": "string", "enum": ["none", "short", "long"]},
    "dialogue": arr(obj({"speaker": S, "type": {"type": "string",
                                                 "enum": ["speech", "thought", "shout", "monologue", "threat",
                                                          "narration", "caption", "system", "sfx"]},
                         "text": S})),
}))})
CHECK_SCHEMA = obj({"has_text": B, "matches": B, "facing_ok": B, "single_image": B, "duplicate": B, "problem": S,
                    "looks_ok": B, "extra": S,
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
    out.append("Premise: " + (_clip(project.get("premise"), 1500) or "(none given: follow the chapters so far)"))
    for label, key in (("World", "world"), ("Power system", "power_system"), ("Tone", "tone"), ("World rules", "rules")):
        if g.get(key):
            out.append(f"{label}: {_clip(g[key], 1500)}")
    plan = project.get("plan") or {}
    bits = [f"Point of view: {plan['pov']}" if plan.get("pov") else "", f"Tense: {plan['tense']}" if plan.get("tense") else ""]
    for label, key in (("The ending", "ending"), ("How the main character changes", "change"), ("The first big turn", "turn")):
        v = (plan.get("answers") or {}).get(key)
        if v and v != "not sure yet":
            bits.append(f"{label}: {_clip(v, 400)}")
    if any(bits):
        out.append("\n=== THE PLAN ===")
        out += [b for b in bits if b]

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
        if c.get("look_now"):
            line += " | LOOKS NOW: " + _clip(c["look_now"], 200)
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

    knows = [k for k in mem.get("knows", []) if int(k.get("since") or 0) < upto][-40:]
    if knows:
        out.append("\n=== WHO KNOWS WHAT ===")
        for k in knows:
            out.append(f"- {k['who']} knows (since ch {k.get('since', '?')}): {_clip(k['what'], 200)}")
    t = mem.get("timeline", {}).get(str(upto - 1)) if mem.get("timeline") else None
    if t:
        out.append(f"\nAT THE END OF THE LAST CHAPTER: {t.get('time') or ''} {('· ' + t['weather']) if t.get('weather') else ''}".rstrip())
    open_threads = [t for t in mem.get("threads", []) if not t.get("resolved")]
    if open_threads:
        out.append("\n=== OPEN PLOT THREADS ===")
        for t in open_threads[-25:]:
            out.append(f"{t['id']} (since ch {t.get('opened', '?')}): {t['text']}")
    return "\n".join(out)


def writer_system(project):
    from .rules import instructions
    return (f"You are the author of a long-running serialized web novel that may be adapted into a webtoon. "
            f"Write in {project.get('language') or 'English'}.\n" + instructions(project))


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
ART STYLE: {project.get('art_style', '') or '(any)'}

CHARACTER: {c['name']}
ROLE: {c.get('role') or '(unknown)'}
AUTHOR'S NOTES: {c.get('description') or '(none)'}
CURRENT STATE IN THE STORY: {_clip(c.get('state'), 400) or '(none)'}
{current}
TASK: Write the character's cards.
- role: one short phrase, like "main character", "rival", "mentor", "monster".
- personality: for the writer. Motivation, goal, fear, flaw, one contradiction that makes them interesting, how they speak (voice and typical phrasing), and how they could change over the story. 80-150 words. (For a mindless monster: how it behaves.)
- appearance: for the artist. Visual only, 50-90 words.
  A person: start with the exact age and who they are, e.g. "a 24-year-old Korean man" (use the nationality the story implies). Then height and build, skin tone, face, hair colour and shape, eye colour, and 2-3 distinctive visual hooks (a scar, a pendant). Describe the default outfit garment by garment as plain flat shapes with colours, e.g. "wearing plain dark-grey armour drawn as a few simple flat shapes, over a navy tunic".
  Not a person (a monster, golem, beast, spirit or object): describe its body, size, material and colours as simple flat shapes. Never give it a human age, nationality or clothes.
  No personality words.
- face: for close-ups. One sentence, with the same words as the appearance for who they are (the same nationality, or none if the appearance gives none), skin tone and hair colour. A person: the same age phrase, then skin tone, face, hair, eyes and marks, and the collar or neckline of their usual outfit, e.g. "a 24-year-old Korean man with messy jet-black hair, dark almond-shaped eyes and a thin scar on his left cheek, the plain navy collar of his robe". Not a person: its head or face only.
Keep everything the author's notes and the current cards say."""
    return [{"role": "system", "content": "You are a character designer for a webtoon."},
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
    if (project or {}).get("mode") == "script":   # a "Webtoon only" book: a script that goes straight to panels
        user = user.replace(f"Write scene {i + 1} of {len(scenes)} in full, about {words} words.",
                            f"Write scene {i + 1} of {len(scenes)} as a webtoon script, about {words} words.")
        user = user.replace("Prose only: no title, no scene number, no notes, no summary at the end.",
                            "Script only, ready to draw as panels: each line is either what we see, in square brackets "
                            "([Mona runs up the pier, rain in her face]), or a line of speech as NAME: words. A few words "
                            "of thought or narration as NARRATION: words. No prose paragraphs, no title, no notes.")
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
  look_now: what you would SEE now that differs from their usual look, in plain words (wet hair, a bandaged arm, a torn sleeve, blood on the cheek), or "" when nothing differs. look_ends: true when the chapter says it's over (washed, healed, changed clothes). lasting: a mark that stays for good from now on (a scar), else "".
- time: when the chapter ends (time of day, and the day or date if the story says). weather: the weather then, if the story says.
- knows: each new thing a character learned in this chapter that they didn't know before, as {{"who", "what"}}.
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
def script_messages(project, chars, n, title, text, lo, hi, part=None, parts=1):
    cast = "\n".join(f"- {c['name']}" + (f" ({c['role']})" if c.get("role") else "") for c in chars) or "(none)"
    p = round((lo + hi) / 2)
    where = (f"PART {part} OF {parts} OF " if parts > 1 else "")
    scope = (f"this part of the chapter (part {part} of {parts}; the other parts get their own panels)"
             if parts > 1 else "this chapter")
    user = f"""CHARACTERS (use these exact names):
{cast}

{where}CHAPTER {n}: {title}
{text}

TASK: Adapt {scope} into about {p} panels (between {lo} and {hi}) for a vertical-scroll webtoon episode.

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
- Refer to characters only by name. Never describe their usual looks; the artist has their model sheets.
- "looks": for each person whose look in THIS panel differs from usual because of what the text says (hair wet in the shower, a fresh cut that bleeds, a bandage, sleepwear, a rain-soaked coat, a towel), say in plain words what we see. Take it from the chapter's words only; leave it empty when nothing differs.
- "characters": everyone visible, each with "position" (left, center, right, or background) and "facing" (left, right, viewer, or away = seen from behind). People who talk or fight face each other: the one on the left faces right, the one on the right faces left.
- Keep screen direction inside a scene: whoever starts on the left stays on the left unless the text says they move.
- "characters" can be empty for scenery or object close-ups. Use "Unnamed" for extras.

PICTURE WORDS (Gemma's lesson)
- In "action", give each important thing its look and a plain name ("a small brass lantern, glowing amber", "a red toy kite on a string"), never just "the lantern".
- Each person's things stay theirs: say whose hat, whose sword.
- Extras and crowds look different from the main characters ("a crowd in dark coats and grey hats").
- No people, animals or objects the chapter doesn't have.

PLACE, LIGHT AND COLOUR
- "setting" names the place and time of day in common words a picture model knows ("harbor, stone pier, dusk"; a made-up name only beside them), identical for every panel of the same scene.
- "lighting" is the scene's colour plan, identical for every panel of the scene: where the main light comes from, its colour, the shadow colour and one accent colour, matched to the mood. Warm light with cool blue-grey shadows by default; red tones for battle and danger, blue for sadness or loneliness, purple for eerie or uneasy scenes, warm golden tones for safe or happy ones. Example: "torchlight from the left, warm orange light, cool blue-grey shadows, amber accent".
- "wash" is the scene's two background colours for close-ups, identical for every panel of the scene, e.g. "dusky orange fading to violet".
- "scene_change" is true on the first panel of a new place or time.
- "technique" is true only when a martial technique, skill or power is being used in the panel.

DIALOGUE
- Mostly speech bubbles. Use narration only for a short place or time caption, or a brief inner thought, at most one in every four panels.
- At most 3 entries per panel, and each at most 15 words. Split longer lines across panels. Types: speech, thought, shout, monologue (a character's inner voice), threat (a menacing line), narration, caption (a place or time label), system (a game-style system message, only in stories that have them), sfx.
- "flashback" is true on panels set in the past.
- Keep the important lines and each character's voice; cut exposition.
- Keep continuity from panel to panel: hands, weapons, injuries, clothes, positions, light direction.

PACING
- "hook": true on the opening panel when it is built to grab the reader. "cliffhanger": true on the last panel when the chapter ends on suspense.
- "space_after": "long" after a reveal or before a big moment (the scroll pauses), "short" between quick beats, "none" inside a fast run."""
    from ..guide.lesson import examples_text
    return [{"role": "system", "content": "You are a webtoon storyboard writer adapting a novel chapter into a Korean "
                                          "webtoon episode.\n" + examples_text()},
            {"role": "user", "content": user}]


def check_messages(panel, cast):
    people = ", ".join(f"{n} ({place + ', ' if place else ''}{look})" for n, look, place, *_ in cast) or "no specific people"
    first = next((d.get("speaker") for d in panel.get("dialogue", []) if d.get("type") in ("speech", "shout", "thought")
                  and d.get("speaker")), "")
    user = f"""This webtoon panel should show:
Setting: {panel.get('setting', '')}
Shot: {panel.get('shot', '')}
Action: {panel.get('action', '')}
People: {len(cast)} - {people}

Look at the image and answer:
- has_text: is there ANY writing in the image: letters, words, captions, speech bubbles, signs or watermarks?
- matches: does the image roughly show this moment (about the right number of people, the right action, the right place)? Small differences are fine, but the wrong kind of place is not (outdoors instead of a room, a boat instead of a building).
- facing_ok: does every character face the way the description says (left/right, toward the person they talk to or the thing they attack)? False if someone faces the wrong way.
- single_image: is this ONE single picture? False if it looks like a comic page with several panels, a grid, a split screen or inset frames.
- duplicate: is the same character drawn twice in the picture?
- looks_ok: does each person look the way "right now" says for them (for example wet hair, a bleeding cut)? True if nothing is said about it.
- extra: something that changes the moment, in a few words: someone who shouldn't be there, a weapon, blood or bare skin the moment didn't ask for, a person wearing or holding what belongs to someone else (one person's hat on another), or an object that contradicts the moment. Ordinary background that fits the place and time (a pier on a quay, boats in a harbour, trees in a park, clouds) is not extra. Empty if nothing.
- problem: if something is wrong, one short sentence saying what to fix. Otherwise an empty string.
- speaker_side: where is {first or "the person who speaks"}'s face in the image: left, center or right? "none" if nobody speaks or you can't tell.
- free_corner: which top corner has no face or important detail, so a speech bubble can go there: top-left or top-right?"""
    return [{"role": "system", "content": "You check webtoon panels for an artist. Answer honestly and briefly."},
            {"role": "user", "content": user}]


# ---------------------------------------------------------------- new in Vyru
def help_scene_messages(project, pack, instruction, words):
    user = f"""{pack}

TASK: The author asks for help with a scene: {instruction}
Write it in full, about {words} words, true to the story memory above (names, powers, injuries, places,
relationships). Prose only: no title, no notes, no summary at the end."""
    return [{"role": "system", "content": writer_system(project)}, {"role": "user", "content": user}]


def words_for(lengths):
    """The target words for a chapter from your range, and how many scenes that makes (one per ~800 words)."""
    lo, hi = lengths
    target = round((lo + hi) / 2)
    return target, max(2, min(8, round(target / 800)))


STORY_CHECK_SCHEMA = CHECK_SCHEMA


TICS = re.compile(r"\b(?:didn't|did not|wasn't|was not|isn't|is not|doesn't|does not|weren't|were not)\s+(?:just|merely|simply)\b"
                  r"|\bnot (?:just|merely) an? \w+[;,] (?:it|but)\b", re.I)
POLISH_SCHEMA = obj({"rewrites": arr(S)})


def polish_messages(project, sentences):
    listing = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(sentences))
    user = f"""These sentences from one chapter all lean on the same pattern ("it didn't just X; it Y", "not just a X; it was..."). Rewrite each one so it says the same thing directly, in a different shape, keeping every name and fact, the tense and the voice. Keep each about as long. Return them in the same order.

{listing}"""
    return [{"role": "system", "content": writer_system(project)}, {"role": "user", "content": user}]
