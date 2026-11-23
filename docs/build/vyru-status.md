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
- AI Toolkit on PC one too (found 23 Nov): `C:\Users\USER\AI-Toolkit-Easy-Install\AI-Toolkit` (Easy Install, embedded Python; torch 2.13 cu130), web page on port 8675. Vyru isn't connected to it yet (part of the next build); training on 12 GB is untested.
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

## Next build (decided 23 Nov 2026) — start here in a new chat
One build, everything below in one go. Testing is light: automatic tests after changes, a quick real check on the card only where something changed, then the user tries it. Nothing is downloaded before the user sees file names, sizes and source. Work in long stretches with few check-ins (keeps the user's usage low); short reports.

The reviews (decisions at the top of each; later sessions override earlier ones): [3D](https://claude.ai/artifact/JchQbJWScpYgao2hCGJEsP) · [Projects and Library](https://claude.ai/artifact/KKJiSy4YDvR1YHrfKWUSeH) · [Home](https://claude.ai/artifact/BtiLsTdB8YMugzfzfL3R1q) · [Videos (video editor)](https://claude.ai/artifact/2esD3fgKXuYvtGoqQKe5dS) · [Books](https://claude.ai/artifact/2ptPwWy4oWiJn3j4V1whfd) · [More screens](https://claude.ai/artifact/CuASAA33J6F33FYGnQKDVe). Where a log and this list differ, this list wins.

**First**
1. Get the code: on the PC `git bundle create backups/out.bundle --all` (repo ~9 MB), stage it, clone it; sync back with bundles as below.
2. Remove all test material through Vyru's own delete (Recently deleted): realcheck-tagged items, test projects and timelines, made-up test characters (Rhea Voss, Tomas Reed, Odile Marchand …). Show the user the count first. Keep the 46 template example pictures (`web\examples`).
3. Remove the 4 made-up Vyru parts left in the user's SketchUp model (agreed by voice; sketchup mode `clear_vyru_parts`), touching nothing else.
4. Bring back the starter materials (oak etc.) the user deleted with Select all, and mark built-ins so Select all skips them and deleting one asks.
5. From now on real checks run in a separate test copy of Vyru that is wiped afterwards, so nothing lands in the user's lists.

**Whole app**
- Projects are folders: cards five across (cover, name, item count, size). Everything made or uploaded lands in the open project, else in "My stuff" (a normal folder). Move to another project; "Use from another project" without moving; no item links/copies across projects. Private switch per project (out of Home, search, covers, prompt history). Delete a whole project by typing its name; "Pack away" (archive).
- Shared area: Materials, Characters, Styles, Voices, Places, Sounds; built-ins protected.
- Recently deleted: 3 days (was 7), Empty, Delete for good, Shift+Delete skips it.
- Versions stacked with a chosen one; bulk select, move, tag; offline search by words, who's in it, date, project (private excluded).
- Drop Simple/Advanced; technical details in a folded "Details". Plain words everywhere (see the logs' word lists).
- Uploads up to 500 MB (sent in pieces, with progress); uploaded pictures and videos go into the project and the Library so Fix, Extend, Animate and Carry on work on them. Light preview copies only for big uploads, cleared only by Cleanup's "Free up".
- Rail: Home, Projects, Books, Videos, 3D, Library (the Shared area); Settings and Help at the bottom; no More menu; the jobs pill always shows ("Nothing running · 3 finished today").

**Home** (was Make): one quiet bar with a type tag; choices change with the type, each with "Other…"; the user's words win; Gemma asks only when a mistake is costly; one version per picture; "Pick up where you left off"; one row of results; "N to look at" count opening a one-at-a-time review inside the project; three example prompts on first run, no tour; time shown before Start, "Start now / Run overnight" above ~5 min; big jobs open their own page; questions answered in the same bar; "Nothing leaves your PC" footer. Microphone: local speech-to-text (Whisper-class, runs on the processor); show the model file and size before downloading. Dropped: "Don't ask me" mode, learned "notes Vyru follows", two versions by default.

**Videos** (was Timeline; make it read differently from a project's videos folder): the video editor log including session 8 (videos in progress, scenes, Save video for TV/Phone/Square, shorter versions as their own videos, + Voice/Music/Sound/Text, settings strip under the player, Recently deleted under the clips). Prompt bar that joins, trims, extends (Carry on) and builds from words; each request one undo step. Cut on the beat: later. Fly-throughs are made by the 3D page, not here.

**Books** (writing moves out of Projects): the Books log (Story notes with "The plan" and "So far", states that carry into panels and end with "End this now", Suggest buttons for characters, Always the same / Changes with the scene, import in chunks, look picked once, review one panel at a time, Writing rules page with every built-in rule switchable). "Teach Vyru her face" (LoRA) trains on whichever PC the user works on: connect Vyru to AI Toolkit (PC one: `C:\Users\USER\AI-Toolkit-Easy-Install\AI-Toolkit`, port 8675) and do a quick 12 GB test first. Export a novel's text as Word and PDF (this build). A made-up 2,000-chapter book test. "Make a video" stays a placeholder.

**Content rules (user's decision)**: remove the built-in content blocks — Anima/Nova "safe/general" rating and the nsfw/explicit/suggestive/nude/bodily fluids/cum/saliva/liquid-on-face negatives, "child, petite" for adult women, "young" for 40+. The only rule kept: nothing sexual with characters who are children (by the age on their card); petite or youthful-looking adults are fine. Keep "cream" said as beige and no extra clothing weight in close-ups. Each panel's content comes from its scene's words; the panel check flags anything the scene didn't ask for. Then list every fixed word list or blanket rule in the code (colour/garment lists, avoided words, 3D outline words, front/back part names, "no faces on objects" …), show the list to the user, and replace each with reading the actual words or checking the actual result.

**3D**: fix the current issues (vase, towel ring); Gemma names parts and relations, Vyru does the numbers, Gemma checks the render with plain yes/no questions; SketchUp for buildings, rooms and furniture as named components; Blender for rendering; exports as pictures, video, and files for SketchUp, Blender and STL (parts merged into one solid); sizes on hover with an overall size line; "Get changes from SketchUp" as an option. Characters as MPFB bodies (pose by words, toon rendering) need a Blender add-on download: show it first. Dropped: game export, picture-to-mesh.

**More screens**: the More screens log; names accepted: Jobs, Settings, Starting points, and the picture page's plain names (Sharper and bigger, Cut out the subject, Draw more in this style, Protect from deleting, Pack for another Vyru computer, Save a copy). SketchUp "Try it" builds in a new empty file only. Restore from backup makes a copy by default. "Save a problem report" as a local file without story text.


## Waiting for the user
- A real game during a job; SketchUp: press Update the add-on (1.2) and try a curved design.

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
- Windows work goes through the build helper (`BuildHelper.bat`, user starts it): `inbox\NN-name.request` with `{"run": "selfcheck"|"realcheck"|"check-installed"|"setup"}`; output `logs\helper-NN-name.txt`, exit code in `inbox\NN-name.done`. A real check that finds Vyru open waits and retries every minute. Modes via `inbox\realcheck-mode.json` (consumed per run): parts (`{"mode": "parts", "parts": [...]}`), writing, guides, serve, heat, quality, node-info, node-details (`names`), node-install / node-install-direct (approved nodes only), games, comfy-templates (`want`), sketchup, marks (calibration set `C:\Vyru\calibration`), aitoolkit (read-only: where AI Toolkit is). Last request number: 113. PC head: see `git log -1` on the PC.
- Moving code: workspace clone; `git bundle create <base>..main`; device_commit_files to `backups\sync-in.bundle`; compare sha256; `git checkout -- docs/generated`; fetch `+main:refs/remotes/sync/main`; fast-forward; delete the bundle. Don't sync while a helper run is going.
- The PC's database is in WAL mode: copy `vyru.db` and `vyru.db-wal` to /tmp before reading.
