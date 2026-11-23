"""The Writing rules page (Books review, 23 Nov 2026): every built-in rule is listed with a one-line example and a
switch; your own lines are added freely. Nothing here is hidden: what's switched off isn't sent to Gemma."""
from __future__ import annotations

RULES = [
    {"id": "continuity", "label": "Keep to what has happened",
     "example": "A sword lost in chapter 3 doesn't turn up in a hand in chapter 9.",
     "text": "Keep strict continuity with the story memory you are given: names, power levels, injuries, items, "
             "relationships, locations and open plot threads. Never contradict it."},
    {"id": "knows", "label": "Characters only know what they've learned",
     "example": "Nobody mentions the secret before the chapter where they find it out.",
     "text": "A character only knows what the story notes say they have learned (WHO KNOWS WHAT); they never act on "
             "anything else."},
    {"id": "variety", "label": "No favourite sentences",
     "example": "Stops lines like \"Her heart pounded\" turning up in every chapter.",
     "text": "Write clean, varied prose: never reuse a sentence pattern or a striking word within a chapter."},
    {"id": "concrete", "label": "Show it, don't pile up adjectives",
     "example": "\"She slammed the door\" rather than \"the angry, furious, upset woman\".",
     "text": "Prefer concrete action and dialogue to stacked adjectives."},
    {"id": "repeats", "label": "Rewrite repeated sentence patterns",
     "example": "A second \"it didn't just X; it Y\" in a chapter is rewritten; the first stays.",
     "text": ""},   # a pass after writing (Writer.polish), not an instruction
    {"id": "pov", "label": "Keep the point of view and tense from The plan",
     "example": "A story told by Mira in the past tense stays that way.",
     "text": "Keep the point of view and tense given in THE PLAN for the whole chapter."},
    {"id": "hooks", "label": "End chapters on a hook (when The plan says so)",
     "example": "The chapter stops as the door creaks open, not after everyone goes to bed.",
     "text": "End the chapter on a hook that makes the reader want the next one."},
]
BY_ID = {r["id"]: r for r in RULES}


def enabled(story: dict) -> list[dict]:
    off = set(story.get("rules_off") or [])
    return [r for r in RULES if r["id"] not in off]


def is_on(story: dict, rid: str) -> bool:
    return rid not in set(story.get("rules_off") or [])


def instructions(story: dict) -> str:
    """The rules Gemma gets: the built-in ones you left on, then your own lines."""
    lines = [r["text"] for r in enabled(story) if r["text"]]
    plan = story.get("plan") or {}
    if not plan.get("hooks", True):
        lines = [x for x in lines if not x.startswith("End the chapter on a hook")]
    own = (story.get("writing_rules") or "").strip()
    return "\n".join(lines) + ("\nThe author's own writing rules (follow them exactly, including tone and humour):\n" + own if own else "")
