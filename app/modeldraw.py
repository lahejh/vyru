"""Drawing one picture with the model (or chain) a card names. Each model gets the prompt it reads best: plain
sentences for MOSS, Anima, Z-Image and FLUX.2 klein; Danbooru tags for Nova Anime XL. A chain runs its steps in
order (Anima's layout, then Nova's repaint over it)."""
from __future__ import annotations

from .graphs import (ANIMA_NEGATIVE, NOVA_NEGATIVE, NOVA_QUALITY, anima_layout, klein_txt2img, nova_repaint,
                     zimage_txt2img)

DRAWABLE = ("moss", "nova", "anima_nova", "zimage", "klein4b")


def tags_from_words(words: str, style_tags: str = "") -> str:
    """Nova's prompt for a picture without character cards: the quality tags, then the words as they are."""
    return ", ".join(x for x in (NOVA_QUALITY, words.strip().rstrip("."), style_tags) if x)


def draw(ctx, model_id: str, *, sentences: str, tags: str | None = None, negative: str = "", size=(1024, 1024),
         seed=None, refs=(), style: float = 1.0, hires: float | None = None) -> tuple[list[str], dict]:
    from .blocks import load_workflow, run_comfy
    w, h = size
    tags = tags or tags_from_words(sentences)
    refs = [str(r) for r in refs][:4]
    if model_id == "moss":
        got, recipe = run_comfy(ctx, load_workflow(ctx, "moss_txt2img"), prompt=sentences, negative=negative, seed=seed,
                                width=w, height=h)
    elif model_id == "zimage":
        got, recipe = run_comfy(ctx, zimage_txt2img(), prompt=sentences, negative="", seed=seed, width=w, height=h)
    elif model_id == "klein4b":
        got, recipe = run_comfy(ctx, klein_txt2img(w, h), prompt=sentences, negative="", seed=seed, width=w, height=h)
    elif model_id == "nova":
        g = nova_repaint(style_refs=len(refs), from_image=False, width=w, height=h, style=style, hires=hires)
        got, recipe = run_comfy(ctx, g, prompt=tags, negative=negative or NOVA_NEGATIVE, seed=seed, width=w, height=h,
                                images=refs or None)
    elif model_id == "anima_nova":
        layout, lrec = run_comfy(ctx, anima_layout(), prompt=sentences, negative=ANIMA_NEGATIVE, seed=seed, width=w,
                                 height=h)
        g = nova_repaint(style_refs=len(refs), style=style, hires=hires)
        got, recipe = run_comfy(ctx, g, prompt=tags, negative=negative or NOVA_NEGATIVE, seed=lrec.get("seed"),
                                images=[layout[0]] + refs)
        recipe["layout_prompt"] = sentences
        from pathlib import Path
        for f in layout:   # the layout was only a step
            Path(f).unlink(missing_ok=True)
    else:
        raise ValueError(f"Vyru can't draw with {model_id} yet")
    recipe.update({"model": model_id, "prompt": tags if model_id in ("nova", "anima_nova") else sentences})
    return got, recipe
