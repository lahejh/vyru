"""Everything Gemma is asked, in one place, plus the JSON shapes it must answer in."""

S = {"type": "string"}
B = {"type": "boolean"}
I = {"type": "integer"}


def obj(props, required=None):
    return {"type": "object", "properties": props, "required": required or list(props)}


def arr(items):
    return {"type": "array", "items": items}


GUIDE_SCHEMA = obj({"world": S, "power_system": S, "tone": S, "rules": S})
CHARACTER_SCHEMA = obj({"role": S, "personality": S, "appearance": S})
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
    "shot": S, "setting": S, "characters": arr(S), "action": S, "mood": S,
    "dialogue": arr(obj({"speaker": S, "type": {"type": "string",
                                                 "enum": ["speech", "thought", "shout", "narration", "sfx"]},
                         "text": S})),
}))})
CHECK_SCHEMA = obj({"has_text": B, "matches": B, "problem": S})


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
    user = f"""STORY PREMISE:
{project.get('premise', '')}

WORLD: {_clip(g.get('world'), 1200)}
POWER SYSTEM: {_clip(g.get('power_system'), 800)}
ART STYLE: {project.get('art_style', '')}

CHARACTER: {c['name']}
AUTHOR'S NOTES: {c.get('description') or '(none)'}

TASK: Write two cards for this character.
- role: one short phrase, like "main character", "rival", "mentor".
- personality: for the writer. Motivation, goal, fear, flaw, one contradiction that makes them interesting, how they speak (voice and typical phrasing), and how they could change over the story. 80-150 words.
- appearance: for the artist. Visual only, one paragraph of 50-90 words: apparent age, height and build, face, hair colour and style, eye colour, skin, default outfit with exact colours, accessories or weapon, and 2-3 distinctive visual hooks that make them recognisable. No personality words.
Keep everything the author's notes say."""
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
- new_characters: only characters who appear for the first time in this chapter and will matter again. role; personality (motivation, flaw, how they speak); appearance (visual only: apparent age, build, hair, eyes, outfit with colours, distinctive marks).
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

TASK: Adapt this chapter into about {p} panels (between {lo} and {hi}) for a vertical-scroll webtoon episode.
Rules:
- Pick the moments that carry the story and skip filler. Fights get several panels: wind-up, impact, reaction.
- Each panel is ONE moment that a single image can show. "action" says what we see: poses, expressions, who is left or right, what is in whose hands, important objects, lighting. 1-3 sentences.
- Refer to characters only by name. Never describe their looks; the artist has their model sheets.
- "setting" names the place and time of day, and stays identical for every panel of the same scene.
- "scene_change" is true on the first panel of a new place or time.
- "shape": tall for full-body action and reveals, wide for establishing shots and groups, square for faces and conversation.
- "shot": one of {', '.join(SHOTS)}. Vary them.
- "dialogue": at most 3 entries per panel, one or two short sentences each. Types: speech, thought, shout, narration (caption box), sfx (sound effect). Keep the important lines, cut exposition, keep each character's voice.
- Keep continuity from panel to panel: hands, weapons, injuries, clothes, positions, light direction.
- "characters" can be empty for scenery or object close-ups. Use "Unnamed" for extras."""
    return [{"role": "system", "content": "You are a webtoon storyboard writer adapting a novel chapter into a Korean webtoon episode."},
            {"role": "user", "content": user}]


NO_TEXT = "Single illustrated panel, no text, no letters, no speech bubbles, no captions, no panel borders."


def panel_prompt(style, panel, cast, change=""):
    parts = [style.strip().rstrip(".") + "."]
    if panel.get("shot"):
        parts.append(f"{panel['shot'].capitalize()} shot.")
    if panel.get("setting"):
        parts.append(f"Setting: {panel['setting']}.")
    if cast:
        parts.append("Characters: " + " | ".join(f"{name}: {look}" for name, look in cast) + ".")
    if panel.get("action"):
        parts.append("Action: " + panel["action"].strip())
    if panel.get("mood"):
        parts.append(f"Mood: {panel['mood']}.")
    if change:
        parts.append("Important: " + change.strip())
    parts.append(NO_TEXT)
    return " ".join(parts)


def sheet_prompt(style, appearance):
    return (f"{style.strip().rstrip('.')}. Character model sheet of one person: {appearance.strip()} "
            "Full body front view, side view and three-quarter view in a row, neutral standing pose, plus one face "
            "close-up, identical design in every view, plain white background, no text, no labels.")


def style_test_prompt(style):
    return (f"{style.strip().rstrip('.')}. A young traveller in a long coat standing on a cliff above a walled city "
            f"at sunset, wind in their hair, full body, detailed background. {NO_TEXT}")


def check_messages(panel, cast):
    people = ", ".join(f"{n} ({look[:120]})" for n, look in cast) or "no specific people"
    user = f"""This webtoon panel should show:
Setting: {panel.get('setting', '')}
Shot: {panel.get('shot', '')}
Action: {panel.get('action', '')}
People: {len(cast)} - {people}

Look at the image and answer:
- has_text: is there ANY writing in the image: letters, words, captions, speech bubbles, signs or watermarks?
- matches: does the image roughly show this moment (about the right number of people, the right action, the right place)? Small differences are fine.
- problem: if something is wrong, one short sentence saying what to fix. Otherwise an empty string."""
    return [{"role": "system", "content": "You check webtoon panels for an artist. Answer honestly and briefly."},
            {"role": "user", "content": user}]
