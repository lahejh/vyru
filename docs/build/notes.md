# Build notes

Decisions made while building, each small and reversible. The spec stays the rulebook.

- Web server: Python's built-in server with server-sent events for live updates, so no web-server package is downloaded.
- Fonts: the PC's own (Segoe UI). The mockup's web fonts would load from the internet, which Vyru never does for the page.
- Screens follow the approved mockup's rail: Home, Project, Library, Templates, Timeline, 3D design, Queue, System, Help. Models, cleanup and settings live under System.
- Gemma may never pick the unit of a real size: "You choose" on a size needs Gemma to give the unit, otherwise you pick it.
- Free-text answers use your own words exactly as written, never Gemma's rewording.
- Kept from Manhwa Studio 1.0 (compared on 21 Nov 2026): the MOSS workflow; %%PROMPT%%/%%NEGATIVE%% placeholders; Save turned into Preview so ComfyUI keeps only a temp copy; finding ComfyUI's output and temp folders from how Comfy Desktop starts it; Gemma's thinking switched off with a fallback; a 16k context; 1.0's picture sizes (832×1216, 1216×832, 1024×1024) and its proven prompt lines (no stray text, one full-bleed picture, no duplicated people). Writing with memory is compared when the Writing part is built.
- Windows steps run from .bat files (Setup, Vyru, SelfCheck, RealCheck): Claude's shell on the PC is a Linux VM that sees only C:\Vyru.
- Quality checks run on the processor by default (setting "Checks run on"): about 2–3 s a picture, and the card stays with ComfyUI between a drawing and its redraw, so MOSS isn't unloaded and reloaded for every check. DirectML on the card stays available as the other choice.
- A picture is drawn once plus up to "Automatic redraws" more times (3 by default). Each redraw gets a new seed and words aimed at what failed; failed tries are deleted as drafts; if every try fails, the best one goes to the review tray.
- Check models (21 Nov 2026): face match buffalo_l (det_10g + w600k_r50); CCIP ccip-caformer-24-randaug-pruned (imgutils' default); anime person detector v1.1_n (12 MB, as approved); prompt match SigLIP 2 base fp16 — 0.75 GB, not the estimated 0.4 GB, confirmed by you; D-FINE medium. Text reading (item 10) needs no download: PP-OCRv6 small comes inside the RapidOCR package already installed.
- Blur uses the "blur effect" measure (how much detail survives a deliberate re-blur), which hardly depends on style; a plain sharpness number swung tenfold between flat cartoon and painted pictures.
- Stray text counts lines of letters and clear words only; single letter-like shapes are ignored (the first test pictures showed a shield emblem and a robot's screen read as single Chinese characters).
- People count uses both detectors for drawn styles (the higher count wins, so a background duplicate is caught) and D-FINE alone for realistic. Too few people doesn't fail the cartoon style, where simplified figures are often missed.
- "Scene from a description" now draws with the Draw block, so its style words and the no-text lines are used (it ran the bare workflow before, which ignored the style).
- Setup compares Vyru's own environments (python\env, python\audio) once they exist, instead of the Python they were made from.
- Writing and comics (21 Nov 2026): 1.0's writing, memory, memory check, arcs, storyboard and panel prompts were ported almost word for word (they were proven); the changes are word and panel ranges instead of single numbers, storyboarding a long chapter in parts (~1,800 words each, sharing the panel range), and a new "help with a scene" draft.
- A story lives in its project's folder as plain JSON and Markdown files (story, cast, memory, chapters, storyboards, snapshots), as in 1.0, not in the database; the database only knows the project. Panels are also library results (tag "panel"), so the review tray works for them.
- Gemma's story check runs as its own step after all panels are drawn (one handover to Gemma for the whole chapter, then one back to ComfyUI for the redraws), as 1.0 did, instead of after every picture, which would reload MOSS each time. It is skipped with a note when the guide model can't see pictures.
- Lettering is done by Vyru (Pillow) into the white space above each panel, so bubbles never cover the art; 1.0 lettered in the browser.
- Characters found while writing are kept at once; characters found in an imported novel wait for you to confirm (keep, remove, same person as).
- Blocks now raise a "plain error" for things you can fix yourself (no project open, no premise, a scanned PDF), shown as written instead of "something unexpected".
- After the writing real checks (21 Nov 2026): ComfyUI may stop answering for a while when Windows is short of memory; a job now waits up to 2½ minutes for it, and Gemma is never loaded while a silent ComfyUI still fills the card (the first real check lost the import step that way: Gemma loaded on top and Ollama gave up after 5 minutes).
- Gemma kept writing "it didn't just X; it Y" even when told not to, so the chapter keeps the first and Gemma rewrites only the repeats (one small extra call when needed).
- Prompt match is skipped for close-up panels (scores there say little); Gemma's story check judges them. Panels use their own, lower prompt-match mark (0.05), set from the real check (panel scores 0.07–0.20).

