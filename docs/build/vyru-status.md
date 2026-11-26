# Vyru — status (one file; replaces setup-and-status, build-handoff and the UI review; updated 26 Nov 2026, night)
Technical facts and decisions only. No story content. A new chat can carry on from here: start with "Now" and "First in the new chat".

## Rules
- Fully private and local: no cloud or paid online models, nothing leaves the PC (especially family pictures). Backups stay on the PC and never go to a cloud drive (Google Drive shows up as G: on PC one).
- Nothing is built, installed, downloaded or run on the GPU without the user's explicit approval. The user games on PC one; no advice about gaming or when to run things.
- Test only with made-up characters and stories. Never open story text, story memory or panels of the user's own; never open `Documents\Manhwa Library` or ComfyUI input files of the user's (e.g. `dsr_*.png`). Never look at the user's own uploaded videos or pictures; job records (block, state, timings) are fine.
- Propose first and wait for a go-ahead. Short replies. Save only real decisions; anything removed is removed everywhere.
- Think wide, not tunnel view: Vyru covers everything (pictures, videos, books, webtoons, 3D such as house layouts, furniture and products, sound and voices), so plans, tests and Gemma's lessons cover all of it, not only what the conversation is about.
- Never run destructive code in the user's live Blender; tests never touch the user's open SketchUp model.
- Real checks run in a test copy of Vyru that is wiped afterwards (`realcheck.sandbox_app`), never in the user's lists. A test copy takes the card only when the user's Vyru isn't running a job; no GPU tests while he's using Vyru.

## Now (26 Nov 2026, night)
### What the user found trying the UI build
1. Home: he deleted a character from its page (opened from Home's Characters row); its pictures went, but back on Home the name stayed until a browser refresh.
2. Videos: a 10 s video from a description (he picked a picture and 10 s) failed after 5–10 min with "Gemma's answers couldn't be read twice in a row. Press Retry"; Retry kept failing; it suggested another guide in Setup.
3. Books: the plan (10 chapters, 4 characters, world, tone, rules, point of view) and chapters 1 and 2 worked; the "Chapters to write" box on the right goes past the plan's 10 (11, 12, 13…) with no limit.
4. Webtoon: Start after two chapters ran; ComfyUI made pictures, but they didn't follow the chapters (the story in them was different).
5. Webtoon: after waiting, nothing showed in Vyru (no panels at all).
He asked why these weren't checked before: the webtoon start and a full 10 s video were never run end to end on the card; only short card tests were allowed and the automatic tests didn't catch them.

### Causes found (plan step 1, done 26 Nov 2026; code and job records only, no card)
1. Home's Characters row reads a 20-second copy of the shared list (`shared()` in `web\js\home.js`) that a delete never clears; the deleted card's picture is gone, so its letter and name stay. Other pages may keep stale lists the same way.
2. The 10 s video (job `2cfe2230`, block `video.long`): both of Gemma's shot-list answers took 85 s, the time a full 4096-token answer takes (other answers take 10–20 s), so both were cut off at the cap and couldn't be read. The second try sends the same request. The failure toast says "Press Retry" but has no button (Retry is only in the Jobs drop-down); the job records show it never ran a second time. The job got the description, 10 s and the style only: the video template (`templates\video_from_description.json`) has no characters or picture, so whoever is picked under Who on Home's Video tab never reaches `video.long`, although the block can take both.
3. "Chapters to write" is a plain 1–100 box, not tied to the plan; past the planned chapters Gemma plans the next ones herself without showing them (`Writer.ensure_outline`).
4. "Start now" on the webtoon page ran the look test (job `fc5c1a63`): six fixed sample moments with the book's first two characters, drawn with Anima + Nova, Nova Anime XL and MOSS, never the chapters. Its place is the first 120 characters of the premise when no panels are planned (`looktest.series_scenes`), which put story events into the test pictures.
5. Nothing on the page shows the look test's sheets or locks a look: `projects/<id>/look` exists but no button calls it, so the page stays on "First, pick the look" and the chapter's panels can never start. True since the Books build; the tests locked the look through the API.
- Why the tests missed them: the stand-in Gemma always answers short, well-formed JSON; the tests call the API, not the page; no test clicks from the look test to the panels, or deletes and goes back to Home.
- Found on the way: a background "Who's in this video?" search failed once with a KeyError (`cast_background_failed`); a carry-on failed its colour check three times and went to look at (as built).

### Fix build (agreed and built 26 Nov 2026, night; commit 933a58c on the PC's `main`)
His choices: the webtoon starts with the usual look (look test optional); a sheet for each main character before the first panels, and taught faces used in panels. Details in `docs\build\notes.md` ("Fixes from trying the UI build").
1. Lists: the library tells open pages about every change (one "library" event per burst); Home's Characters row redraws, list screens redraw unless he's typing, selecting or in a dialog.
2. Videos: up to 8 s is one shot of his words (no Gemma); longer: a bounded shot list, a cut-off answer keeps its finished shots, the second try is asked shorter, two bad answers make one continuous shot (said in the result); `gemma_call` logs `stop` and `tokens`; characters picked under Who reach `image.draw` and `video.long`; Retry on the failure message and a failed tile with Retry on Home.
3. Books: writing stops at the plan's end ("of N planned"); "Plan the next 10 chapters" shows Gemma's lines to change, keep or plan again before any is written.
4. Webtoon: a look line on top (usual look, or the one picked); "Try other looks" draws the look test, its sheets shown with "Use this look" and "Back to the usual look"; the test's place from the chapters, never the premise; "First, a sheet for each main character" (Make the sheet / Use one from the Library / Go on with words only); panels with sheet-linked characters are checked against the sheets (`character_match`); a panel with one person who has a taught face is drawn with it (trigger, denoise 0.8).
5. The background face search logs where it broke; the 26 Nov KeyError wasn't found from the records.
- Correction told to him: before this build, panels were never compared with the sheets (faces from words only).
- Tests: `tests\test_fixes_26nov.py` (18, all fail on the code before) and `tests\test_ui_fixes_26nov.py` (4 browser click-throughs, workspace); full Linux run 591 passed apart from the known rapidocr one; Windows self-check 170: 604 passed, 0 failed, 9 skipped (the browser click-throughs run in the workspace).
- Not run on the card yet (needs his go): a full 10 s video from Home, Plan the next 10, a sheet for a book character, a webtoon chapter with sheets and a taught face.
Then plan steps 3 to 6 as agreed.

### Agreed plan (26 Nov 2026)
1. Find the causes of the five problems from the code and job records only (not his story or panels), no GPU. Then a short fix plan for his OK.
2. Fix them all in one build.
3. Prompt check: every job keeps its full chain (what was asked or what the chapter says → Gemma's answer → the exact prompt sent to ComfyUI or the video model → the result). Claude reads each chain and checks nothing is lost, changed or made up (who, where, what happens, clothes, how many people); Gemma checks each picture against its text.
4. Teach Gemma to work like Claude. Lesson and examples written by Claude and shown to him before they're built in:
   - Six habits: understand first (cards, story, style, what's already made); ask only what matters (up to 3 questions a round with tap answers + "You choose", a few rounds at most, "just make it" any time), never guess what he didn't say; say it back in one line with the time before a big job and wait for his go; suggest like an expert, as choices only; check its own work and report plainly (what went wrong, what it fixed, what's left); add nothing he didn't ask for.
   - Picture lesson: who (the card's own words, unchanged), doing what, where, light and time, camera framing, mood; carry the story's state (wet hair, a bleeding cut, torn clothes); nobody unasked; one moment per picture; say what you want, not what you don't. His words always win over the default rules: people he asks for are expected by the check, get their own card (Person 3, renamable) and are kept in later carry-ons when in frame or named.
   - How: the lesson in Gemma's instructions; worked examples and example conversations (good beside bad) for pictures, webtoon panels, videos, carry-ons; only the needed passage and cards, not the whole book; small steps run by Vyru (understand/ask → fill in → Vyru's code writes each model's own wording → check); a fixed answer form (Ollama structured output), which may end the "couldn't be read" error; Gemma compares the result with its filled-in text.
   - Claude grades Gemma on a wide set of made-up requests (short, vague, conflicting, long, every part of Vyru) and fixes the lesson where it misses. Honest limit: a 12B model will still miss things, so Vyru's checks stay.
5. One big wandering test, in a test copy, made-up content only, after his go (probably most of a day of card time). It acts like a restless user (clicks during jobs, deletes and undoes, odd values, going past limits) on the same projects it makes (nothing made twice), and covers every main feature at least once and wide: a 20-chapter book (all chapters written); short webtoons in 3–4 genres, 2 chapters each, one from the book; cartoon, TV-style and web-series videos; carry-on, keep faces, Who's in this video, speech and music, Save video; 3D (house layouts, furniture, a product); everyday photo edits; family-style videos with sound; ads and social clips; music videos; old photos brought to life; voices; vague, mixed and odd requests. Claude looks at every picture, clip, log and prompt, fixes what breaks, and only then calls it ready.
6. Folded into the plan (open items): looks on a card don't work yet (must work for any outfit or item; a check that the look shows); never tried for real: a game during a job, the mic during a video job, face training ("Teach Vyru her face") inside Vyru, backups and restore; not yet checked: ComfyUI update handling, finding new models, cleanup freeing space; GitHub push (nothing pushed since 24 Nov); no one has used Vyru end to end like a normal person yet. Not built yet (later): copying a voice from a recording, SeedVR2, hands and fights, chapter to video, hair/clothes/poses for 3D people, look previews, new places on the speed-up (shift 12/3 or 4-step test), a looser colour limit for keep faces, bring to life losing people and turn-arounds changing details.
7. Tidy this status note (done 26 Nov evening).

### First in the new chat
1. The PC link (desktop app on PC one, + → Add folder → `C:\Vyru`) is per chat: add it again if the device tools are missing. Ask for delete permission on `C:\Vyru` (Git needs it).
2. Copy this note over `docs\build\vyru-status.md` on the PC if the PC copy is older.
3. The fix build passed its self-check (170). His Vyru runs the new code only after it's closed and opened again.
4. With his go: the real checks on the card listed under "Fix build"; then plan step 3 (prompt check).

## PCs
- **PC one** (`xhbl`, `C:\Users\USER`): RTX 4070 Ti 12 GB, ~32 GB RAM, ~938 GB free on C:. Git for Windows, Tailscale.
- AI Toolkit on PC one: `C:\Users\USER\AI-Toolkit-Easy-Install\AI-Toolkit` (embedded Python `python_embeded`, torch 2.13 cu130), port 8675. Vyru is connected (runs it hidden). 12 GB test passed 23 Nov: 30 steps at 768 px, 2.86 s a step, peak 10.9 GB, LoRA made (`data\aitoolkit_test.json`).
- **HBL** (`desktop-q62rmuf`, `C:\Users\MPC`): RTX 4070 Ti Super 16 GB, AI Toolkit for LoRA training (later).
- SketchUp on PC one: settings for 2023, 2025, 2026; program 2025 (25.0.571). Vyru add-on 1.3 installed for all three on 23 Nov (1.4 is in Vyru: the user updates it in Settings and restarts SketchUp). The user's open model has no Vyru parts left.
- Blender 5.3: `C:\Program Files\Blender Foundation\Blender 5.3\blender.exe`. MPFB 2.0.16 installed and on (23 Nov, approved; Blender's own extension download). MakeHuman's asset pack (hair, clothes, skins) not downloaded.
- Speech model (microphone): `models\speech\whisper-large-v3-turbo` was already on PC one (since 21 Nov).

## ComfyUI (Comfy Desktop, PC one)
- Code `C:\Users\USER\AppData\Local\Comfy-Desktop\ComfyUI-Installs\ComfyUI\ComfyUI` (venv `.venv`), models `...\Comfy-Desktop\ComfyUI-Shared\models`, port 8188, `--enable-manager` (Manager 4.2.2; its registry and git fetch don't work on this PC).
- Custom nodes added: ComfyUI-GGUF (23 Nov, approved; put in place by Vyru from GitHub, packages gguf and protobuf into ComfyUI's venv; pinned and checked).
- Model sets: MOSS (+ edit LoRA, colour/depth control LoRA), Anima Turbo v1.1, NovaAnime XL v19 + IP-Adapter + OpenPose ControlNet, MiniMax H3 (video; fl2va, and ref2va for reference to video, 21 GB, approved and downloaded 25 Nov; its 8-step turbo LoRA 26 Nov), Wan 2.2 TI2V 5B (video, 24 Nov), Stable Audio 3 small (effects), Z-Image Turbo, FLUX.2 klein 4B, LTX-2.3 distilled GGUF + Gemma 3 12B GGUF (lip sync), FILM smoothing. The user's S3 character LoRAs are not part of this project.
- MiniMax H3 and MOSS don't fit together: switching between them without `/free` filled the 12 GB card and left 4 GB of memory (a MOSS edit ran 15+ min). Carry-on frees ComfyUI before and after its MOSS edit.

## Ollama
- `127.0.0.1:11434`, Gemma (huihui gemma-4 12B abliterated q4_0, can see pictures), keep-alive 0 s; Open WebUI 0.13.4 at `localhost:3000`, private.

## Vyru
- Code `C:\Vyru`, Git `main` (the PC's repo counts; see `git log -1`). Started with `C:\Vyru\Vyru.bat` (its console window: "Close this window to stop Vyru"). Backup bundle `backups\pre-vyru-build-20261121.bundle`, tag `pre-vyru-build`.
- GitHub (24 Nov 2026): private repo `lahejh/vyru` (https://github.com/lahejh/vyru), code only; `.gitignore` also blocks pictures, videos, sound, databases, models, 3D/design files, exports and archives in any folder. Remote `github` on the PC; the PC's `main` counts. No push recorded since 24 Nov: the carry-on fixes, code review fixes, characters build and UI build are only on the PC's `main`.
- Spec: https://claude.ai/artifact/2iJdvT7JA4TVzctVg2R7MV · Reviews (decisions at the top of each): [3D](https://claude.ai/artifact/JchQbJWScpYgao2hCGJEsP) · [Projects and Library](https://claude.ai/artifact/KKJiSy4YDvR1YHrfKWUSeH) · [Home](https://claude.ai/artifact/BtiLsTdB8YMugzfzfL3R1q) · [Videos](https://claude.ai/artifact/2esD3fgKXuYvtGoqQKe5dS) · [Books](https://claude.ai/artifact/2ptPwWy4oWiJn3j4V1whfd) · [More screens](https://claude.ai/artifact/CuASAA33J6F33FYGnQKDVe).
- Reports: `docs\build\test-reports.md` (all test runs in one file), decisions `docs\build\notes.md`, user docs `docs\*.md`, this note also at `docs\build\vyru-status.md`.
- Manhwa pipeline reference (exact settings from the user's earlier pipeline): project doc `claude/manhwa-pipeline-reference.md`.

## Built in the next build (23 Nov 2026)
All of the "Next build" list in one build; 435 automatic tests passing on Windows; real checks only where things changed (runs 116–128, see test-reports).
- First steps: test material removed through Vyru's own delete (145 items, 13 projects, 9 timelines), starter materials back and protected (Select all skips built-ins, deleting one asks), SketchUp test parts gone.
- Whole app: projects as folders (My stuff for the rest), Shared area, Recently deleted 3 days, versions stacked, bulk select/move/tag, offline search, uploads up to 500 MB in pieces, new rail and jobs pill, plain words, technical details folded.
- Home, Library, picture page, Jobs, Starting points, Settings, Help; microphone (local speech model). A cheap choice like the style is the usual one, shown as a chip, not asked.
- Books: plan, write, Story notes, characters with Suggest, import in chunks, Writing rules, Word/PDF export, 2,000-chapter test, "Teach Vyru her face" via AI Toolkit.
- Videos: prompt bar (Gemma says what, Vyru does where; one undo per request; scene plan for long jobs), Save video (TV/Phone/Square; another shape fills the frame, cropped where set), shorter versions, + Voice/Music/Sound/Text, script → names and lines.
- 3D: Gemma names parts and relations, Vyru does the numbers (plus measured fixes: rims join a turned outline, flat round parts face the wall, alike legs go to the corners, hidden parts go to the front, a round part's axis from its equal sides); Gemma's yes/no look at the render; own WebGL view with sizes on hover; exports (pictures, video, SketchUp, Blender, STL one solid); Get changes from SketchUp; people via MPFB (body settings, flat colour with outlines).
- Content: built-in blocks removed; only rule kept: nothing sexual with characters under 18 by their card's age. Word lists replaced by Gemma reading cards and panels (kept on purpose: exact sizes as numbers, face words out of training captions, writing-tics rule, detector class names, cream → beige, no clothing weight in close-ups).
- Small real test on PC one (runs 123–128): Home, Books, Videos, microphone and people in 3D all worked with real Gemma, ComfyUI and Blender.

## Carry on fix (23 Nov 2026, runs 129–132)
The user's carry-on of an uploaded film made a scene with none of its people (his "cut at 3:15" went to the video model as the motion; it started from the film's black last frame). Fixed, approved by him:
- Gemma reads the Carry on box (start, length, what happens); a time alone asks, showing the start frame and Gemma's ideas. Length picker 5 s–2 min (or typed), about 5 min per 5 s on 12 GB.
- Starts from the last clear frame (black, faded, blurred skipped). Joined = video up to the start + new part.
- People from the video itself (`app\video_people.py`, cache `cache\video_people`): pictures over the whole kept part, faces grouped and followed between pictures, each person's clearest views; Gemma's look (place, each person, light, framing, look) in every piece's prompt.
- ~5 s pieces that follow each other; MOSS brings a piece's end back only when a face there isn't one of the people. 12 frames per piece checked; made again up to 3 tries; faces hard to see twice → Review.
- Videos prompt bar: scenes chain; a new place starts from a new picture of the same people (`video.new_place`).
- 451 automatic tests passed on Windows; real check with two made-up people: 10 s in 2 pieces, both passed first time, same people throughout, 5 min.

## Everyday pictures and videos (24 Nov 2026, runs 133–139)
From the user's screen report (35 screenshots + notes). Scope: pictures and videos only (Books and 3D left out). All in one go, tested by clicking through as a normal user:
- ComfyUI started by Vyru when a job needs it (found: `C:\Users\USER\AppData\Local\Programs\Comfy Desktop\Comfy Desktop.exe`; setting ComfyUI program overrides). When Gemma can't load (Ollama 500) and no job runs, ComfyUI's models are freed and Gemma is asked again.
- One request = one job; one card per carry-on ("Name + 30 s", with Watch only the new part); carried-on parts use the original video's background sound (speech-free stretches, setting Sound of carried-on parts: original / model / none); more scenes after a clip asks or carries on, never new people unasked; a carry-on in a video cuts the source clip where the new part starts; "making part 2 of 6" shown on the video, the picture's page and Jobs.
- Delete everywhere: projects take their videos (back with them) and stop their unfinished jobs; a deleted video stops its jobs; deleted clips are gaps at once.
- Videos page rebuilt (list with pictures/names/projects, New video with name and project, empty ones not kept, older untitled videos named after their first clip, select/Remove/Split/Group/trim, keys, undo labels, seek bar, timeline fits); Home and picture bars grow; Crop; picture edits stack under their picture as versions; unchanged edits noticed; no copies from drags; unused Home attachments not kept; plain look-at banner and video review; Jobs by project with pictures; clips show a frame of themselves.
- 477 automatic tests passed on Windows (run 139); real checks in test copies (runs 134–137): carry-on same people, own sound; real Gemma one job per request; clicked through the real page on port 8795.
- Cleaned in the user's Vyru through its own delete (24 Nov): Claude's test clips and videos, 3 drag copies, empty untitled videos; 135 "Real check" jobs dismissed. One older edit (an unblur) is still its own tile; it can be stacked under its original if the user wants.

## Wan 2.2 beside MiniMax H3 (24 Nov 2026, runs 140–145)
The user's choice: a second video model, picked by a chip in a video's bar and beside Carry on, Settings → Usual video model (H3 by default), kept per video; a clip carries on with the model that made it.
- Wan 2.2 TI2V 5B (Apache 2.0) downloaded with approval on 24 Nov: model fp16, VAE, umT5 XXL fp8 text reader, 16.9 GB. ComfyUI's example settings (20 steps, cfg 5, shift 8, uni_pc / simple, 24 fps). The card is freed when the model changes.
- Real check with a made-up cafe still (768×512): H3 5 s in 1.8 min, 768×512, with sound; Wan 5 s in 6.0 min, 1152×768, no sound. Both kept the faces first try; Wan turned tumblers into wine glasses (H3 kept them). A Wan carry-on kept the people and the tumblers.
- A test copy and the open Vyru take turns with the card (`app\engine\cardclaim.py`); the open Vyru shows "Waiting: a Vyru check is using the graphics card" (after a test once made his own job fail).

## Carry-on fixes (agreed 24 Nov, built 25 Nov 2026; real checks in runs 147–166)
The user's findings: faces, skin and bodies drift after 3-4 carry-ons and every 5 s piece; hands change size and touching people merge; "zoom out" made different people when faces weren't in the start frame; Wan 2.2 changed them too; an animated photo of a baby blinking got a woman added and passed. Built (details in `docs\build\notes.md`):
- Whole-person checks every piece: skin tone, upper body (build and clothes), colours, with limits from the video itself; all measures logged as `carry_on_check` for tuning.
- One wrong frame or a stranger fails a piece or an animated clip, unless he asked for someone new.
- Prompts: real camera moves (Gemma reads "zoom out" etc.), each person's action tied to them, no negative words.
- The MOSS new start picture was later replaced by H3 reference mode (characters build).

## Code review fixes (agreed 24 Nov, built overnight 25 Nov 2026; in the Windows self-checks from 148 on)
Timeline saves (whole-file swap, one change at a time on the latest version, out-of-date saves refused), new things in the right project, Back to where you came from, pack-away paths, no screen jumps when a job finishes, Home attachment kept while away, games and heat watched during waits, SketchUp add-on 1.4, smoothing at the clip's own speed, one undo for several clips, Open in 3D, redraw words replaced, Gemma loaded once per request, voices in one go with no 50-line cap, big files streamed, frozen-clip check, one set of delete routes and a right count, template pickers, Setup's silence timer, ComfyUI-GGUF pinned and checked.

## Real checks of the carry-on fixes and the characters tests (25 Nov 2026, runs 147–153)
Details in `docs\build\test-reports.md`; pictures in `logs\small-tests-20261125-0710`, `-0910`, `-1052`.
- Fixed on the way: MOSS within 3 MP on 12 GB (ccc5fc7); a ComfyUI time limit stops Vyru's own prompt by its id; carry-on MOSS steps time out after 10 min; a real check keeps every new start picture tried (`app.keep_tries`, 78526db).
- Animated still: passed. Close-ups ("zoom out") with MOSS: fail — MOSS draws generic people from the words, never the video's.
- Three carry-ons in a row with fl2va: faces drift 0.89 → 0.72 → 0.63 → 0.55, colours warm up; the check passed them (slow drift stays under its limits).
- Characters: Grounding DINO finds a dog or "the green dragon" by name in every frame. CCIP tells a cartoon character from a lookalike (0.01–0.04 vs 0.18); for the dog and dragon neither CCIP nor SigLIP separates a lookalike once the pose changes.
- H3 end-pinning (AddGuide at the last frame, fl2va): no help; dropped.
- H3 reference to video (ref2va): better faces than fl2va on a carry-on (0.84/0.78 vs 0.77/0.71), colours kept, the same pair recognisable in a new place; but it pushes in or cuts to a close-up although a still camera was asked for.
- Run 153: three 10 s carry-ons with ref2va: 0.82 → 0.75 → 0.80 and 0.83 → 0.77 → 0.75 (fl2va 0.72 → 0.63 → 0.55); both people in every frame, no cuts, colours steady.

## Characters build — done apart from looks and the speed choices (go-ahead 25 Nov 2026, evening)
Agreed by the user: two carry-on choices, keep faces (H3 ref2va from the people's own pictures) or fast (fl2va), automatic with a chip; head pictures for animals/creatures, a drift limit against the original video, no colour flag for asked-for things; end-pinning dropped; cards and looks.
- Stage 1: `graphs.minimax_r2v`; `video_blocks.keep_faces_choice` (auto: people + longer than one piece, or someone to show isn't in the frame / zoom out; off for Wan; needs the model); each piece gets each person's 3 clearest views + a place/framing picture (`frame_with_everyone` for wider shots) + the last second carried in (cut off after) + "one continuous shot"; MOSS new start picture removed; `video.new_place` now ref2va; faces chip beside Carry on and on the Videos bar (`videos/<id>/faces`).
- Stage 2: drift limit (`video_people.drifted`, a piece fails when a face's mean likeness is 0.2 below the person's own in the video); colours compared part by part, middle value (`cell_casts`, `colour_shift`).
- Stage 3 (`app\video_cast.py`): "Who's in this video?" cards kept in the video item's data `cast` (people, cartoon characters on the drawn path, animals/creatures by kind via Grounding DINO grouped by SigLIP 0.85, seen twice); Rename, These two are the same, Move a picture, Not this one, Look again; Save to Library (real people private); "Looks like Mona?" in another video; carry-on words use the card names. Card pictures at `/api/library/<id>/cast/<card>/<n>`.
- Stage 4: animal/creature cards go to the reference model as subjects; looks on a card (drop a picture → what to take; Change body in words; "Next carry-on:" picks the look), sent as one more reference picture + words; with a look on, only the face is checked. No preview picture (MOSS doesn't keep the person).
- After that (162223c, c57e575): animals, creatures and named things checked in carry-on pieces; Gemma names animal cards; each keep-faces try keeps its own file; things looked for only in clear pictures; 6 pictures for the first look (~4 min); busy buttons; Enter/Escape fixes. Self-check 161: 572 passed, 0 failed.
- Run 160: hands close-up zoom out good first try; three carry-ons 0.81 → 0.77 → 0.76 and 0.75 → 0.68 → 0.65, 23–31 min per 10 s (remakes on colours); made-up beagle carried on well. Looks DON'T work yet: the armour never came on in a carry-on and the check passed it (face only). Run 162: both zoom outs passed first try (8.9 and 7.7 min), faces 0.80 / 0.79.
- Speed (26 Nov, approved download, request 164): LightX2V's `minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors`, 1.96 GB, lightx2v/Minimax-h3-Turbo, MiniMax H3 community licence, in ComfyUI's loras folder. Keep faces uses it (e15eda3): LoRA 1.0, MiniMaxH3SigmaShift 6/3, euler, simple, 8 steps (`turbo=False` keeps the 20-step example). Request 166: 1.7 / 2.0 / 1.6 min per 5 s clip (was 3–4 min). Carry-ons 0.82/0.77 and 0.80/0.76 (20 steps: 0.84/0.78), no strangers, same clothes; both still cut to a close-up of her at the end. New place in a park: a glowing green patch in every frame and 0.66/0.52, so `video.new_place` stays on 20 steps until a shift 12/3 or 4-step v0.1 (544p) test is approved.

## UI build — new look and every UI fix (agreed and built 26 Nov 2026; Windows self-check 167: 586 passed, 0 failed; final self-check 169: 586 passed, 0 failed, 5 skipped)
The one-page checklist was agreed by the user; built in one go (e97a1a5, 82ab063, 754a089). He allowed short graphics-card tests only. He has since tried it: findings under "Now".
- Look: dark gold (`web\v3.css`, colours in `app.css`); menu Home/Projects/Books/Videos/3D/Library, Settings/Help at the bottom; top bar: crumbs (`setCrumbs`), Saving to (drop-down), making pill with a small Jobs drop-down, Gemma guide (help answers from any page). Theme in Settings. Bottom line: card use and what holds it (`app\cardinfo.py`, cached 8 s).
- Times from this PC's own finished jobs (`app\estimates.py`, `GET estimates`; first values keep 300 s, fast 120 s, Wan 360 s per 5 s).
- Plain failures: Ollama errors are "Gemma couldn't answer…" plus how full the card was, what held it and what to do (`CARD_CODES` in the runner); queued jobs say what they wait for; book writing shows "scene 2 of 4" live (`ctx.say`).
- Home: kind tabs, bar with 📎 and mic, ideas, Style/Cast/Shape as picture cards beside Make it with the time; Just made big with round progress; Characters and Projects rows. With something attached, `library/<id>/make`: Gemma says change or animate (asks when unsure); a video is carried on; a sound asks which video.
- Videos: clips left, prompt bar with example chips, player, Keep faces / Fast chips with times, model chip; Speech/Music/Text panel (voice per name, speed via ffmpeg atempo, subtitles, mouths-follow, upload voice, no speech); timeline Video/Speech/Music; Undo/Redo; Save video with 16:9/9:16/1:1.
- Who's in this video: faces strip on a video's page, found in the background after upload (`video_cast.find_soon`, `peek`); This is…, moves, + Add a picture from a file, a pasted snip or a moment of the video, New look from a picture, Change body.
- Books: new book in 3 steps; Start the book starts Gemma's plan (also world rules and Found characters). "Webtoon only" = story mode `script` (scenes as [what we see] / NAME: words). Book page: Contents / chapter with live writing line / chapter plan with Write it with Gemma; Pictures and clips tab; Delete the book; webtoon editor (chapters, panel strip, Scene/Fix/Expression/Pose/Things, versions, Generate).
- Projects: picture-first cards with counts; Library in rows with See all. Item pages: crumbs, "← Back to …", Carry on card, Bring it to life. Mic: one retry, then a plain reason. Toasts once. Menus close on outside click / Escape.
- Help pages rewritten for the new screens. New tests: `tests\test_ui_build.py`.
- Linux: 591 tests, only the known rapidocr one errors; click-through in a test copy on port 8795 with real Gemma (request 168): Who's in this video, This is…, move, rename, add a moment, Bring it to life ideas, Videos, new book plan. Not run end to end on the card: a full 10 s video from Home and a webtoon chapter (both failed for the user).

## Ideas kept for later (user's choice)
- Internet for Gemma (being discussed 26 Nov, not decided): facts and reference pictures for stories and pictures, ideas from the net (genre trends, tropes, pacing, what readers like), "something like this" from a webtoon or website → a plan in that spirit with his own characters and world. Discussed way: a local search tool such as SearXNG that sends only the search words out, more sources beside it, each with its own switch in Settings, off by default; an offline Wikipedia copy as the no-internet option. His call: no extra guard against copying. It would change the fully-local rule for search words, so it's his decision.
- Possibly Claude as a guide later (his remark, not decided); build so a smarter guide could slot in.
- SeedVR2 (ByteDance, Apache-2.0, 3B/7B, GGUF for 12 GB): HD on Save video (carry-ons are ~480p), Sharper and bigger for pictures, Clean up for old or compressed clips. Not downloaded.
- Unblurring a deliberately blurred face needs a clear photo of the same person (reference-based fix: MOSS now, or PuLID-Flux / HonestFace later).
- Cloud (looked at 26 Nov 2026): paid closed services ruled out by the user. Renting a card judged not worth it for now. A free look test of FLUX.2 klein 4B beside Anima/Nova (6 scenes, made-up characters) was offered, not decided.

## Waiting for the user
- His go for the fix build's real checks on the card; his OK on Gemma's lesson; his go before any card time for the big test.
- In Settings, update the SketchUp add-on to 1.4 and restart SketchUp.
- A clean carry-on time for Wan 2.2 (the test's 27.8 min overlapped his own job).

## Known limits
- MOSS can't redraw specific people from their sheets (it draws generic people from the words); that's why keep faces and new places use H3 reference mode.
- Carry on: faces smaller than 80 px in a new piece aren't judged (wide shots; the people count still runs). Hands and fingers aren't measured. Whole-person and colour limits set from runs 147–166; a looser colour limit for keep faces is still open. A made-up animated clip's own faces drift, so a video Vyru made can carry slightly different faces into the people list.
- H3 reference mode tends to end on a close-up even when a still camera is asked for.
- People in 3D: the pose from words is weak; bodies have no hair or clothes (MakeHuman's asset pack would be another download).
- The face measure is weak when the face looks down (0.25 for a clearly matching face).
- 3D: Gemma's look at the render is lenient; chrome renders almost white.
- LTX-2.3 lip sync 5–7 min for a 5 s clip on 12 GB; a clip whose mouth stays shut is redone with mouth shapes.
- Repeat check: a lamp right beside its copy can still pass when its colours differ a little; a second, different window far across a room passes on purpose.
- Grounding DINO is run one phrase at a time, about 1–2 s a phrase on PC one's processor (~10 s a word a picture in the cast search).
- Turntables ~1 min of rendering per second of video. LTX-2.3 is heavy on 12 GB (offloading).

## How to work on the PC
- The chat's device shell is a Linux VM that sees only `C:\Vyru` (after the user adds the folder). It can run the automatic tests (`python3 -m unittest tests.<module>`, ffmpeg and onnxruntime are there): one call lasts at most 3 min and background processes end with it, so long modules run class by class; it has about 4 GB of memory (the story test runs out) and no `tokenizers` or `rapidocr` (two installed-model tests error there). Ask for delete permission on `C:\Vyru` at the start of a session (Git needs it). The safety check refused access to ComfyUI's own log folder — don't ask again. ComfyUI's queue can be read in the built-in browser at `http://127.0.0.1:8188/queue`. Copying the database to the shell's /tmp fails; copy `vyru.db` and `vyru.db-wal` to `$HOME/db` instead.
- Windows work goes through the build helper (`BuildHelper.bat`, user starts it or Claude by double-click): `inbox\NN-name.request` with `{"run": "selfcheck"|"realcheck"|"check-installed"|"setup"}`; output `logs\helper-NN-name.txt`, exit code in `inbox\NN-name.done`. A real check that finds Vyru open waits and retries every minute. Modes via `inbox\realcheck-mode.json` (consumed per run): parts, writing, guides, serve, heat, quality, node-info, node-details (`names`), node-install / node-install-direct (approved nodes only), games, comfy-templates (`want`), sketchup, marks (calibration set `C:\Vyru\calibration`), aitoolkit (read-only), aitoolkit-test, design-files, design-look, small-tests (`parts`: home, books, videos, mic, person, carry, people, everyday, wan, characters with `:cartoon`, `:dog`, `:creature`, `:anchors`, `:ref2va`, `:ref2va_chain`, carry_fixes with `:closeups`, `:chain`; runs while Vyru is open, taking turns with its jobs for the card; pictures to `logs\small-tests-<time>`), serve-sandbox (`minutes`; a seeded made-up test copy at `http://127.0.0.1:8795/`; `inbox\stop-serve` ends it), find-programs, mpfb-info, tidy-tests. Last request number: 170 (167 self-check of the UI build, 168 the click-through test copy, 169 the final self-check, 170 the fix build's self-check).
- The page script can be checked without a browser: `node tests\js\core_checks.js`.
- The chat's cloud workspace (not the PC) has Chrome and Playwright: the browser click-throughs (`tests.test_ui_smoke`, `tests.test_ui_everyday`) and screenshots with made-up data run there, on a clone from a bundle of the PC's `main` (staged from `backups\`). Windows-only fonts and sizes are checked in the test copy on port 8795.
- Computer use on PC one works through the desktop app (File Explorer, Command Prompt and Terminal at click level): Claude starts BuildHelper.bat / Vyru.bat by double-click; the console's X closes Vyru (the taskbar's terminal icon shows both console windows). Closing Vyru may take down the ComfyUI it started.
- Editing in `C:\Vyru` while a Windows self-check runs can mix old and new code: work in a clone in the shell's home (`git clone $HOME/mnt/Vyru $HOME/vw`), then `git pull --ff-only $HOME/vw main` in `C:\Vyru` when the helper is between runs. Vyru's page can be driven in the built-in browser at `http://127.0.0.1:8790/`.
- Pushing to GitHub: through the GitHub plugin (add_repo `lahejh/vyru`, push), not from the PC (no sign-in there): check `git ls-files -ci --exclude-standard` is empty; `git bundle create` into `backups\`; stage it; push from the workspace clone; delete the bundle.
- Moving code: workspace clone (bundle from the PC); `git bundle create <base>..main` with a unique file name; device_commit_files to `backups\sync-in.bundle`; compare sha256; fetch `+main:refs/remotes/sync/main`; fast-forward; delete the bundle (its own command). Don't sync while a helper run is going.
- If ComfyUI exits (Comfy Desktop shows "ComfyUI exited unexpectedly"), its own Restart ComfyUI button brings it back (computer use, Comfy Desktop granted on 25 Nov); Vyru's own start of the .exe doesn't restart a crashed server.
- The PC's database is in WAL mode: copy `vyru.db` and `vyru.db-wal` before reading.
