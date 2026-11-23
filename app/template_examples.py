"""Example pictures on the template cards.

A card shows the newest picture you made with that template; until you have one, a made-up example drawn once
on this PC (web\\examples\\<template>.jpg, never sent anywhere). Writing and sound templates show a small drawing
of what they make (a page, a sound wave) instead of a picture, also made up.
"""
from __future__ import annotations

from pathlib import Path

# what a typical result of each template looks like, in words (made-up subjects only), and the style to draw in
EXAMPLES = {
    "animate_a_still": ("a made-up girl with a red scarf on a windy hilltop, hair and scarf blowing, film still", "anime"),
    "background_plate": ("an empty made-up harbour street at dusk with lanterns, no people", "painted"),
    "camera_move_over_still": ("a wide made-up mountain valley with a winding river at sunrise", "painted"),
    "character_intro": ("portrait of a made-up young knight with silver hair and a blue cloak, confident smile", "anime"),
    "character_sheet": ("character model sheet of a made-up courier girl with a yellow raincoat, front, side and "
                        "three-quarter views, plain white background", "manhwa"),
    "character_voice_lines": ("a made-up cartoon fox speaking into an old radio microphone", "cartoon"),
    "comic_page": ("a comic page with six panels of a made-up harbour chase, white gutters", "manhwa"),
    "cover": ("a tall dramatic book cover of a made-up lighthouse in a storm, lightning", "painted"),
    "episode_script": ("an open screenplay on a wooden desk with a pencil and a cup of tea, warm light", "painted"),
    "expressions_sheet": ("expression sheet of a made-up boy with messy black hair: happy, angry, sad, surprised, "
                          "four head portraits in a row, white background", "manhwa"),
    "extend_canvas": ("a very wide made-up seaside village panorama with boats", "painted"),
    "fix_a_spot": ("a made-up woman in a sunhat in a flower field, close-up", "realistic"),
    "four_panel_strip": ("a four-panel comic strip of a made-up cat stealing a fish, white gutters", "cartoon"),
    "furniture_piece": ("a clean 3D render of a made-up oak bedside table with one drawer, studio light", "realistic"),
    "help_with_scene": ("a notebook with handwritten notes and a fountain pen beside a window, morning light", "painted"),
    "illustration_with_dialogue": ("two made-up friends laughing on a park bench in autumn", "manhwa"),
    "import_novel": ("a stack of old books with a reading lamp on a desk", "painted"),
    "landscape_video": ("a wide made-up beach at sunset with gentle waves, film still", "realistic"),
    "lora_training_set": ("a grid of nine portraits of the same made-up anime woman with short copper-red hair and freckles, different angles",
                          "anime"),
    "material_from_photo": ("a seamless close-up of weathered oak wood planks, even light", "realistic"),
    "narration": ("an old radio and a cup of cocoa on a table by a rainy window", "painted"),
    "outfit_swap": ("a made-up young man in a smart navy suit, full body, studio background", "realistic"),
    "outfits_sheet": ("the same made-up girl in three outfits side by side: school uniform, raincoat, party dress, "
                      "white background", "manhwa"),
    "portrait_in_a_style": ("head and shoulders portrait of a made-up old fisherman with a grey beard", "painted"),
    "poster": ("a tall movie-style poster of a made-up space station above a blue planet", "painted"),
    "print_pdf": ("printed comic pages fanned out on a table", "realistic"),
    "product_model": ("a clean 3D render of a made-up ceramic coffee mug with a curved handle, studio light",
                      "realistic"),
    "product_shot": ("a clean studio photo of a made-up glass perfume bottle on a white background", "realistic"),
    "remove_background": ("a made-up red sneaker cut out on a plain light grey background", "realistic"),
    "restyle_a_photo": ("a made-up city street at night redrawn as a painting, neon reflections", "painted"),
    "restyle_a_room_render": ("a cosy made-up living room with a green sofa, watercolour style", "painted"),
    "room_from_floor_plan": ("a 3D cutaway of a made-up small flat with a kitchen and a bedroom, top view",
                             "realistic"),
    "scene_from_description": ("a made-up dragon sleeping on a pile of books in a library", "anime"),
    "short_scene_from_storyboard": ("a made-up detective walking through a rainy alley, film still", "manhwa"),
    "sound_effects_pass": ("a made-up cartoon thunderstorm over a small house", "cartoon"),
    "storyboard_from_script": ("rough storyboard sketches pinned on a cork board", "painted"),
    "trailer_from_chapter": ("a made-up hero standing on a cliff facing a huge storm, cinematic", "manhwa"),
    "turnaround": ("turnaround of a made-up armoured girl: front, three-quarter, side and back views, white "
                   "background", "manhwa"),
    "upscale_for_print": ("a very detailed made-up fantasy castle on a hill", "painted"),
    "variations": ("a made-up cute robot watering a plant", "cartoon"),
    "vertical_social_video": ("a made-up dancer in a sunny street, tall frame, film still", "realistic"),
    "video_from_description": ("a made-up paper boat sailing down a rainy street gutter, film still", "realistic"),
    "walkthrough_video": ("a 3D render of a made-up modern kitchen seen from the doorway", "realistic"),
    "webtoon_chapter": ("a tall webtoon panel of a made-up girl looking up at falling cherry blossoms", "manhwa"),
    "webtoon_slices": ("a tall webtoon strip with speech bubbles, a made-up rooftop conversation", "manhwa"),
    "write_chapters": ("an open book with glowing pages on a desk at night", "painted"),
}


def folder(paths) -> Path:
    return Path(paths.web) / "examples"


def example_file(app, template_id: str) -> Path | None:
    """Your newest picture made with this template, else its made-up example."""
    try:
        for row in app.db.query("SELECT id FROM jobs WHERE template_id=? AND state='done' ORDER BY updated DESC LIMIT 5",
                                (template_id,)):
            for step in app.db.query("SELECT result FROM steps WHERE job_id=? ORDER BY idx DESC", (row["id"],)):
                import json
                res = json.loads(step["result"] or "{}")
                for iid in reversed(res.get("items") or []):
                    item = app.library.get(iid)
                    for role in ("image", "sheet", "view", "option"):
                        for f in (item or {}).get("files", {}).get(role, []):
                            if Path(f).is_file():
                                return Path(f)
    except Exception:  # noqa: BLE001 - no history: the example
        pass
    f = folder(app.paths) / f"{template_id}.jpg"
    return f if f.is_file() else None


def missing(app) -> list[str]:
    return [t for t in EXAMPLES if not (folder(app.paths) / f"{t}.jpg").is_file()]
