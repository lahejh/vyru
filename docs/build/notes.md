# Build notes

Decisions made while building, each small and reversible. The spec stays the rulebook.

- Web server: Python's built-in server with server-sent events for live updates, so no web-server package is downloaded.
- Fonts: the PC's own (Segoe UI). The mockup's web fonts would load from the internet, which Vyru never does for the page.
- Screens follow the approved mockup's rail: Home, Project, Library, Templates, Timeline, 3D design, Queue, System, Help. Models, cleanup and settings live under System.
- Gemma may never pick the unit of a real size: "You choose" on a size needs Gemma to give the unit, otherwise you pick it.
- Free-text answers use your own words exactly as written, never Gemma's rewording.
- Old code: proven parts of Manhwa Studio 1.0 (GPU handover, Ollama and ComfyUI clients, workflow reading, writing with memory) are compared against the new code once C:\Vyru is connected, and the better of each is kept.
