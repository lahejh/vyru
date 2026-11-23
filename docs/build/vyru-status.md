# Vyru — status (one file; replaces setup-and-status, build-handoff and the UI review, 23 Nov 2026)
Technical facts and decisions only. No story content. A new chat can carry on from here.

## Rules
- Fully private and local: no cloud or paid online models, nothing leaves the PC (especially family pictures). Backups stay on the PC and never go to a cloud drive (Google Drive shows up as G: on PC one).
- Nothing is built, installed, downloaded or run on the GPU without the user's explicit approval. The user games on PC one; no advice about gaming or when to run things.
- Test only with made-up characters and stories. Never open story text, story memory or panels of the user's own; never open `Documents\Manhwa Library` or ComfyUI input files of the user's (e.g. `dsr_*.png`).
- Propose first and wait for a go-ahead. Short replies. Save only real decisions; anything removed is removed everywhere.
- Never run destructive code in the user's live Blender; tests never touch the user's open SketchUp model.

## PCs
- **PC one** (`xhbl`, `C:\Users\USER`): RTX 4070 Ti 12 GB, ~32 GB RAM, ~938 GB free on C:. Git for Windows, Tailscale.
- AI Toolkit on PC one too (found 23 Nov): `C:\Users\USER\AI-Toolkit-Easy-Install\AI-Toolkit` (Easy Install, embedded Python; torch 2.13 cu130), web page on port 8675. Vyru isn't connected to it yet; training on 12 GB is untested.
- **HBL** (`desktop-q62rmuf`, `C:\Users\MPC`): RTX 4070 Ti Super 16 GB, AI Toolkit for LoRA training (later).
- SketchUp on PC one: settings for 2023, 2025, 2026; program 2025 (25.0.571). Vyru add-on 1.2 (curved parts); 1.1 is installed until the user presses Update in System (1.2 not yet tried live).
- Blender 5.3: `C:\Program Files\Blender Foundation\Blender 5.3\blender.exe`.

## ComfyUI (Comfy Desktop, PC one)
- Code `C:\Users\USER\AppData\Local\Comfy-Desktop\ComfyUI-Installs\ComfyUI\ComfyUI` (venv `.venv`), models `...\Comfy-Desktop\ComfyUI-Shared\models`, port 8188, `--enable-manager` (Manager 4.2.2; its registry and git fetch don't work on this PC).
- Custom nodes added: ComfyUI-GGUF (23 Nov, approved; put in place by Vyru from GitHub, packages gguf and protobuf into ComfyUI's venv).
- Model sets: MOSS (+ edit LoRA, colour/depth control LoRA), Anima Turbo v1.1, NovaAnime XL v19 + IP-Adapter + OpenPose ControlNet, MiniMax H3 (video), Stable Audio 3 small (effects), Z-Image Turbo, FLUX.2 klein 4B, LTX-2.3 distilled GGUF + Gemma 3 12B GGUF (lip sync), FILM smoothing. The user's S3 character LoRAs are not part of this project.

## Ollama
- `127.0.0.1:11434`, Gemma (huihui gemma-4 12B abliterated q4_0), keep-alive 0 s; Open WebUI 0.13.4 at `localhost:3000`, private.

## Vyru
- Code `C:\Vyru`, Git `main` (the PC's repo counts). Backup bundle `backups\pre-vyru-build-20261121.bundle`, tag `pre-vyru-build`.
- Spec: https://claude.ai/artifact/2iJdvT7JA4TVzctVg2R7MV · Mockup: https://claude.ai/artifact/5Dp4r5YpNf7th32MGbNif5 · Interface sketches (simpler screens, approved and built 23 Nov): https://claude.ai/artifact/KgGZEp1ByWJuCFiL8Ywdnd
- Reports: `docs\build\test-reports.md` (all test runs in one file), sign-off `docs\build\signoff.md`, decisions `docs\build\notes.md`, user docs `docs\*.md`.
- Manhwa pipeline reference (exact settings from the user's earlier pipeline): project doc `claude/manhwa-pipeline-reference.md`.

## Built in the 30-item build (22–23 Nov 2026)
Checks without fixed lists (repeats, busy places, counting any kind of thing, style kinds, letters on asked things), game spotting by behaviour, steadier older-face likeness, curved 3D parts, materials starter set, space-saving backups, ComfyUI update report, pass-mark recheck after model updates, long-novel search, months-of-use cleanup test, doc cleanup, lip sync (LTX-2.3 + mouth shapes), manhwa panel engine (Anima → Nova, look test, two versions per panel, contact sheets, picks, reader page, lettering, special panels, true-scale layouts, character prompt rules, LoRA recipe, model cards), template example pictures, live Queue timer; delete/edit/select all for results; jobs wait (and say why) instead of failing when ComfyUI or Ollama restarts or the card is full; the simpler screens (Make with one prompt bar and a Just made feed, picture page with main actions first, More menu in the rail, Queue pill, chapter review, timeline lip sync).

## Waiting for the user
- Restart Vyru for the new screens. A real game during a job; SketchUp: press Update the add-on in System (1.2) and try a curved design; LoRA training (AI Toolkit is on PC one and HBL; not connected yet).
- Test panels from real-check runs 107 and 110 (real-check project, "Chapter 1 panel 2", seeds 41/42) had white drops on the face; can be deleted.

## Known limits
- The face measure is weak when the face looks down (0.25 for a clearly matching face).
- 3D: Gemma's designs vary run to run (last run: mug right; vase lip a wide flat disc; towel ring's plate at the bottom). Round parts always stand upright.
- LTX-2.3 lip sync 5–7 min for a 5 s clip on 12 GB; a clip whose mouth stays shut is redone with mouth shapes.
- Nova (Danbooru-trained) needs the safe rating and unsafe negatives in every prompt; food/fluid colour words (cream) are said another way.
- Repeat check: a lamp right beside its copy can still pass when its colours differ a little; a second, different window far across a room passes on purpose.
- Grounding DINO is run one phrase at a time (the saved model scores later phrases too low), about 1–2 s a phrase on PC one's processor.
- Turntables ~1 min of rendering per second of video. LTX-2.3 is heavy on 12 GB (offloading).

## How to work on the PC
- The chat's device shell is a Linux VM that sees only `C:\Vyru`. Ask for delete permission on `C:\Vyru` at the start of a session (Git needs it). The safety check refused access to ComfyUI's own log folder — don't ask again.
- Windows work goes through the build helper (`BuildHelper.bat`, user starts it): `inbox\NN-name.request` with `{"run": "selfcheck"|"realcheck"|"check-installed"|"setup"}`; output `logs\helper-NN-name.txt`, exit code in `inbox\NN-name.done`. A real check that finds Vyru open waits and retries every minute. Modes via `inbox\realcheck-mode.json` (consumed per run): parts (`{"mode": "parts", "parts": [...]}`), writing, guides, serve, heat, quality, node-info, node-details (`names`), node-install / node-install-direct (approved nodes only), games, comfy-templates (`want`), sketchup, marks (calibration set `C:\Vyru\calibration`), aitoolkit (read-only: where AI Toolkit is). Last request number: 113. PC head `74078a6` (23 Nov).
- Moving code: workspace clone; `git bundle create <base>..main`; device_commit_files to `backups\sync-in.bundle`; compare sha256; `git checkout -- docs/generated`; fetch `+main:refs/remotes/sync/main`; fast-forward; delete the bundle. Don't sync while a helper run is going.
- The PC's database is in WAL mode: copy `vyru.db` and `vyru.db-wal` to /tmp before reading.
