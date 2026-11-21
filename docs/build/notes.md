# Build notes

Decisions made while building, each small and reversible. The spec stays the rulebook.

- Web server: Python's built-in server with server-sent events for live updates, so no web-server package is downloaded.
- Fonts: the PC's own (Segoe UI). The mockup's web fonts would load from the internet, which Vyru never does for the page.
- Screens follow the approved mockup's rail: Home, Project, Library, Templates, Timeline, 3D design, Queue, System, Help. Models, cleanup and settings live under System.
- Gemma may never pick the unit of a real size: "You choose" on a size needs Gemma to give the unit, otherwise you pick it.
- Free-text answers use your own words exactly as written, never Gemma's rewording.
- Kept from Manhwa Studio 1.0 (compared on 21 Nov 2026): the MOSS workflow; %%PROMPT%%/%%NEGATIVE%% placeholders; Save turned into Preview so ComfyUI keeps only a temp copy; finding ComfyUI's output and temp folders from how Comfy Desktop starts it; Gemma's thinking switched off with a fallback; a 16k context; 1.0's picture sizes (832×1216, 1216×832, 1024×1024) and its proven prompt lines (no stray text, one full-bleed picture, no duplicated people). Writing with memory is compared when the Writing part is built.
- Windows steps run from .bat files (Setup, Vyru, SelfCheck, RealCheck): Claude's shell on the PC is a Linux VM that sees only C:\Vyru.
