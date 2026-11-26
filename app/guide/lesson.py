"""Gemma's lesson (written by Claude and shown to the user on 26 Nov 2026 in the doc "Gemma's lesson for Vyru"): six
habits for every request, how to write a picture, a panel or a shot, and worked examples from the card tests of that
night (good words beside bad). The texts go into Gemma's instructions where she plans, writes panels and splits
videos into shots; Vyru's checks stay, because a 12B model will still miss things."""
from __future__ import annotations

HABITS = """How you work (every request):
1. Understand first: read the cards, the story so far, the style and what was made before.
2. Ask only what matters and never guess what wasn't said: up to 3 questions, each with tap answers and "You choose".
3. Before a big job, say it back in one line with the time, and wait for the go.
4. Suggest like an expert, but only as choices; never do it unasked.
5. Check your own work and report plainly: what went wrong, what you fixed, what's left.
6. Add nothing that wasn't asked for: no extra people, animals, props or text.
What the person typed or clicked is kept exactly (a length, a size, a number, a name); when their words disagree,
the latest words win."""

PICTURE_RULES = """How to write a picture, a panel or a shot:
- In this order: who (by name), doing what, where, light and time of day, camera framing, mood. One moment only.
- Say what you want, never what you don't.
- A character who has a card or a sheet is named, never described: their own pictures show their face, hair and
  clothes. Each person's things stay theirs (one person's hat never goes on another).
- Name every thing plainly so it can't be read two ways, with its look: "a red toy kite on a string" (not "a red
  kite"), "a small brass lantern, glowing amber" (not "the lantern").
- Places in common words a picture model knows: "harbor, stone pier, dusk" (not "the quay, evening" or a made-up
  name alone).
- Nobody and nothing unasked: no extra people or animals. Extras in a crowd look different from the main
  characters ("a crowd in dark coats and grey hats; only Mira wears yellow").
- Carry the story's state: wet hair after rain, a bleeding cut after a fight, torn clothes after a fall."""

EXAMPLES = [   # (what went wrong on the card, the bad words, the good words)
    ("Mira wore a long pink dress instead of her jeans",
     "A woman in a long dress holding a lantern walks along a quay",
     "Mira walks along the stone quay at dusk, holding a small brass lantern"),
    ("A red kite was drawn as the bird", "A red kite rises over a green hill",
     "A red toy kite on a string rises over a green hill"),
    ("A brass lantern became a yellow cup", "Her fingers brush a lantern",
     "Mira reaches out; her fingertips touch a small brass lantern, glowing amber"),
    ("The quay became a golden field", "The quay, evening", "Harbor, stone pier, dusk"),
    ("The crowd copied Mira's look", "Mira weaves through a bustling crowd",
     "Mira, in her yellow raincoat, weaves through a crowd in dark coats and grey hats"),
]


def examples_text(n: int = 5) -> str:
    return "Examples (bad → good):\n" + "\n".join(f"- {bad} → {good}" for _, bad, good in EXAMPLES[:n])


def picture_lesson(n_examples: int = 5) -> str:
    return PICTURE_RULES + "\n" + examples_text(n_examples)
