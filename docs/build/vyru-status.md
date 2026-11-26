# Vyru — status (one file; replaces setup-and-status, build-handoff and the UI review; updated 25 Nov 2026, late evening)
Technical facts and decisions only. No story content. A new chat can carry on from here.

## Rules
- Fully private and local: no cloud or paid online models, nothing leaves the PC (especially family pictures). Backups stay on the PC and never go to a cloud drive (Google Drive shows up as G: on PC one).
- Nothing is built, installed, downloaded or run on the GPU without the user's explicit approval. The user games on PC one; no advice about gaming or when to run things.
- Test only with made-up characters and stories. Never open story text, story memory or panels of the user's own; never open `Documents\Manhwa Library` or ComfyUI input files of the user's (e.g. `dsr_*.png`). Never look at the user's own uploaded videos or pictures; job records (block, state, timings) are fine.
- Propose first and wait for a go-ahead. Short replies. Save only real decisions; anything removed is removed everywhere.
- Never run destructive code in the user's live Blender; tests never touch the user's open SketchUp model.
- Real checks run in a test copy of Vyru that is wiped afterwards (`realcheck.sandbox_app`), never in the user's lists. A test copy takes the card only when the user's Vyru isn't running a job; no GPU tests while he's using Vyru.

## PCs
- **PC one** (`xhbl`, `C:\Users\USER`): RTX 4070 Ti 12 GB, ~32 GB RAM, ~938 GB free on C:. Git for Windows, Tailscale.
- AI Toolkit on PC one: `C:\Users\USER\AI-Toolkit-Easy-Install\AI-Toolkit` (embedded Python `python_embeded`, torch 2.13 cu130), port 8675. Vyru is connected (runs it hidden). 12 GB test passed 23 Nov: 30 steps at 768 px, 2.86 s a step, peak 10.9 GB, LoRA made (`data\aitoolkit_test.json`).
- **HBL** (`desktop-q62rmuf`, `C:\Users\MPC`): RTX 4070 Ti Super 16 GB, AI Toolkit for LoRA training (later).
- SketchUp on PC one: settings for 2023, 2025, 2026; program 2025 (25.0.571). Vyru add-on 1.3 installed for all three on 23 Nov (named components on a tag, save a copy, read changes back); SketchUp loads it after its next restart. The user's open model has no Vyru parts left.
- Blender 5.3: `C:\Program Files\Blender Foundation\Blender 5.3\blender.exe`. MPFB 2.0.16 installed and on (23 Nov, approved; Blender's own extension download). MakeHuman's asset pack (hair, clothes, skins) not downloaded.
- Speech model (microphone): `models\speech\whisper-large-v3-turbo` was already on PC one (since 21 Nov).

## ComfyUI (Comfy Desktop, PC one)
- Code `C:\Users\USER\AppData\Local\Comfy-Desktop\ComfyUI-Installs\ComfyUI\ComfyUI` (venv `.venv`), models `...\Comfy-Desktop\ComfyUI-Shared\models`, port 8188, `--enable-manager` (Manager 4.2.2; its registry and git fetch don't work on this PC).
- Custom nodes added: ComfyUI-GGUF (23 Nov, approved; put in place by Vyru from GitHub, packages gguf and protobuf into ComfyUI's venv).
- Model sets: MOSS (+ edit LoRA, colour/depth control LoRA), Anima Turbo v1.1, NovaAnime XL v19 + IP-Adapter + OpenPose ControlNet, MiniMax H3 (video; fl2va, and ref2va for reference to video, 21 GB, approved and downloaded 25 Nov; its 8-step turbo LoRA 26 Nov), Wan 2.2 TI2V 5B (video, 24 Nov), Stable Audio 3 small (effects), Z-Image Turbo, FLUX.2 klein 4B, LTX-2.3 distilled GGUF + Gemma 3 12B GGUF (lip sync), FILM smoothing. The user's S3 character LoRAs are not part of this project.
- MiniMax H3 and MOSS don't fit together: switching between them without `/free` filled the 12 GB card and left 4 GB of memory (a MOSS edit ran 15+ min). Carry-on frees ComfyUI before and after its MOSS edit.

## Ollama
- `127.0.0.1:11434`, Gemma (huihui gemma-4 12B abliterated q4_0, can see pictures), keep-alive 0 s; Open WebUI 0.13.4 at `localhost:3000`, private.

## Vyru
- Code `C:\Vyru`, Git `main` (the PC's repo counts; head after the code review fixes on 25 Nov, see `git log -1`). Started with `C:\Vyru\Vyru.bat` (its console window: "Close this window to stop Vyru"). Backup bundle `backups\pre-vyru-build-20261121.bundle`, tag `pre-vyru-build`.
- GitHub (24 Nov 2026): private repo `lahejh/vyru` (https://github.com/lahejh/vyru), code only; `.gitignore` also blocks pictures, videos, sound, databases, models, 3D/design files, exports and archives in any folder. Remote `github` on the PC; the PC's `main` still counts.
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
- Videos page rebuilt (list with pictures/names/projects, New video with name and project, empty ones not kept, older untitled videos named after their first clip, select/Remove/Split/Group/trim, keys, undo labels, seek bar, timeline fits); Home and picture bars grow; Crop; picture edits stack under their picture as versions (not one more thumbnail each); unchanged edits noticed; no copies from drags; unused Home attachments not kept; plain look-at banner and video review; Jobs by project with pictures; clips show a frame of themselves.
- 473 automatic tests passed on Windows (run 133), 477 after the picture fix (run 139); real checks in test copies (runs 134–137): carry-on same people, own sound (made-up hum 99 % of the new part); real Gemma one job per request; clicked through the real page on port 8795.
- Cleaned in the user's Vyru through its own delete: Claude's test clip and talking-test video, the 3 "image" copies from dragging (Recently deleted, 3 days), 4 empty untitled videos (nothing in them) and 1 emptied one; 135 "Real check" jobs dismissed from Jobs. Vyru restarted by Claude on 24 Nov (last at ~12:07) with the new code. One older edit (an unblur) is still its own tile; it can be stacked under its original if the user wants.

## Wan 2.2 beside MiniMax H3 (24 Nov 2026, runs 140–143)
The user's choice: a second video model, picked by a chip in a video's bar and beside Carry on, Settings → Usual video model (H3 by default), kept per video; a clip carries on with the model that made it.
- Wan 2.2 TI2V 5B (Apache 2.0) downloaded with approval on 24 Nov: model fp16, VAE, umT5 XXL fp8 text reader, 16.9 GB. ComfyUI's example settings (20 steps, cfg 5, shift 8, uni_pc / simple, 24 fps). The card is freed when the model changes.
- Real check with a made-up cafe still (768×512): H3 5 s in 1.8 min, 768×512, with sound; Wan 5 s in 6.0 min, 1152×768, no sound. Both kept the faces first try; same sharpness at one screen size (the still was small); Wan turned tumblers into wine glasses (H3 kept them). A Wan carry-on kept the people and the tumblers.
- 483 automatic tests passed on Windows (run 142), 486 after the card fix (run 145).
- The Wan carry-on test ran at the same time as the user's own carry-on and his job failed (Gemma waited ~20 min). Fixed: a test copy and the open Vyru take turns with the card (`app\engine\cardclaim.py`); the open Vyru shows "Waiting: a Vyru check is using the graphics card".

## Carry-on fixes (agreed 24 Nov, built 25 Nov 2026; automatic tests only so far)
The user's findings: faces, skin and bodies drift after 3-4 carry-ons and every 5 s piece; hands change size and
touching people merge; "zoom out" made different people when faces weren't in the start frame; Wan 2.2 changed them
too; an animated photo of a baby blinking got a woman added and passed. Built in the agreed order (details in
`docs\build\notes.md`):
- New start picture with everyone (MOSS from their sheets, checked) when the start frame shows a body without its face
  or he asks to see everyone; the new part starts with a cut.
- Whole-person checks every piece: skin tone, upper body (build and clothes), colours, with limits from the video
  itself; all measures logged as `carry_on_check` for tuning.
- One wrong frame or a stranger fails a piece or an animated clip, unless he asked for someone new.
- Prompts: real camera moves (Gemma reads "zoom out" etc.), each person's action tied to them, no negative words.
- 24 new automatic tests; Windows self-check 146 passed apart from one Setup test (fixed). Not pushed to GitHub yet;
  the PC's `main` has it. Real checks: see "Real checks of the carry-on fixes and the characters tests" below.

## Code review fixes (agreed 24 Nov, built overnight 25 Nov 2026; automatic tests only so far)
All fixes from the 24 Nov code reviews in one go (details in `docs\build\notes.md`): timeline saves (whole-file
swap, one change at a time on the latest version, out-of-date saves refused), new things in the right project, Back
to where you came from, pack-away paths, no screen jumps when a job finishes, Home attachment kept while away, games
and heat watched during waits, SketchUp add-on 1.4, smoothing at the clip's own speed, one undo for several clips,
Open in 3D, redraw words replaced, Gemma loaded once per request, voices in one go with no 50-line cap, big files
streamed, frozen-clip check, one set of delete routes and a right count, template pickers, Setup's silence timer,
ComfyUI-GGUF pinned and checked. 538 automatic tests in the Linux shell, all passing apart from the Windows-only ones;
browser click-throughs and the Windows self-check not run yet.

## Real checks of the carry-on fixes and the characters tests (25 Nov 2026, runs 147–152)
Details in `docs\build\test-reports.md`; pictures in `logs\small-tests-20261125-0710`, `-0910`, `-1052`.
- Fixed on the way: MOSS within 3 MP on 12 GB (a two-person start picture hung for 30+ min; ccc5fc7); a ComfyUI time
  limit stops Vyru's own prompt by its id; carry-on MOSS steps time out after 10 min; a real check keeps every new start
  picture tried (`app.keep_tries`, 78526db). Self-check 148: 546 passed, 0 failed.
- Animated still: passed. Close-ups ("zoom out"): fail — MOSS draws generic people from the words, never the video's,
  so the new start picture is always rejected and the video model invents the missing person (Vyru's check catches it).
- Three carry-ons in a row: faces drift 0.89 → 0.72 → 0.63 → 0.55, colours warm up; Vyru's check passes the faces (slow
  drift stays under its limits; colours are compared with each piece's start, not the upload).
- Characters: Grounding DINO finds a dog or "the green dragon" by name in every frame; Vyru itself finds nobody to check
  in them. CCIP tells a cartoon character from a lookalike (0.01–0.04 vs 0.18); for the dog and dragon neither CCIP nor
  SigLIP separates a lookalike once the pose changes. Colour check false alarm on an asked-for umbrella.
- H3 end-pinning (AddGuide at the last frame, fl2va): no help (MOSS never made a better end; the clip started from the pin).
- H3 reference to video (ref2va, 20 steps, 3–4 min per 5 s): better faces than fl2va on a carry-on (0.84/0.78 vs
  0.77/0.71), colours kept, the same pair recognisable in a new place; but it pushes in or cuts to a close-up although a
  still camera was asked for.
- Run 153: three 10 s carry-ons with ref2va (references from the upload every piece + its start frame for the framing,
  last second carried in, "one continuous shot"): 0.82 → 0.75 → 0.80 and 0.83 → 0.77 → 0.75 (fl2va 0.72 → 0.63 → 0.55);
  both people in every frame, no cuts, colours steady; ~4.5 min per 5 s piece.

## Characters build — in progress (go-ahead 25 Nov 2026, evening)
Agreed by the user (by voice): two carry-on choices, keep faces (H3 ref2va from the people's own pictures, ~5 min per
5 s) or fast (fl2va, ~1.5 min), automatic with a chip; plus the smaller fixes (head pictures for animals/creatures, a
drift limit against the original video, no colour flag for asked-for things); end-pinning dropped; then the cards
and looks below.
- Stage 1 DONE (commit on the PC's main, automatic tests only): `graphs.minimax_r2v`; `video_blocks.keep_faces_choice`
  (auto: people + longer than one piece, or someone to show isn't in the frame / zoom out; off for Wan; needs the
  model), each piece gets each person's 3 clearest views + a place/framing picture (`frame_with_everyone` for wider
  shots) + the last second carried in (cut off after) + "one continuous shot"; MOSS new start picture removed;
  `video.new_place` now ref2va (needs the model); faces chip beside Carry on and on the Videos bar (`videos/<id>/faces`),
  time shown per choice. Not run on Windows or real clips yet.
  Windows self-check 154 (stage 1): 550 passed, 0 failed.
- Stage 2 partly DONE: drift limit (`video_people.drifted`, a piece fails when a face's mean likeness is 0.2 below the
  person's own in the video); colours compared part by part, middle value (`cell_casts`, `colour_shift`), so an
  asked-for thing coming in isn't a colour change. Head crops for animals/creatures go with stage 3 (Vyru doesn't
  find animals until the cards exist).
- Stage 3 DONE (automatic tests, `app\video_cast.py`, `tests\test_video_cast.py`): "Who's in this video?" button on a
  video's page; cards kept in the video item's data `cast` (people from `people_of_video`, cartoon characters on the
  drawn path, animals/creatures by kind with Grounding DINO "animal"/"creature" grouped by SigLIP 0.85, seen twice);
  Rename, These two are the same (vectors joined), Move a picture (API), Not this one, Look again; Save to Library
  (a character with pictures + `faces.npy`, real people private); "Looks like Mona?" in another video (face 0.5);
  carry-on words use the card names (`labelled_people`). Card pictures at `/api/library/<id>/cast/<card>/<n>`.
- Stage 4 DONE (automatic tests): animal/creature cards go to the reference model as subjects ("the dog comes back");
  looks on a card (drop a picture → What should Mona take? clothes / clothes and body shape / all but face / typed;
  Change body in words; "Next carry-on:" picks the look), sent as one more reference picture + words; with a look on,
  only the face is checked (no skin/clothes limits). No preview picture (MOSS doesn't keep the person).
- Windows self-check 156 (stages 1–4): 561 passed, 0 failed. Last request number: 156.
- After 156 (all in `C:\Vyru` main, 162223c): animals, creatures and named things checked in carry-on pieces (only
  those in the start frame or named; gone from most frames or turned into something else fails; head crops don't tell
  a lookalike apart, measured); Gemma names animal cards; each keep-faces try keeps its own file (run 157 lost the kept
  clip: "ffmpeg couldn't make the file"); a zoom's colours compared with the video's own pictures; a look comes on during
  a carry-on and stays on; cards follow a carried-on video; things by name, move a picture (click it), back views
  placed by clothes or asked ("Mona or Person 2?"). Windows self-check 158: 570 passed, 0 failed.
- Click-through 159 (made-up test copy): cards, move, Not this one, rename, Change body, Next carry-on all work.
  Fixed after it: things looked for only in clear pictures (a black end frame came up as "glass of water"), 6 pictures
  (Grounding DINO ~10 s a word a picture on PC one: the first look took ~4 min), busy buttons, Enter in a name box
  opened it again, Escape closed every open window. These fixes are in 162223c; a self-check after them is still due.
- Run 157 (older code): close-ups failed on the file bug, but the pictures showed ref2va's zoom out working (both
  people with their own looks, one shot). Run 160 (running, started ~18:45 PC time): carry_fixes:closeups,
  carry_fixes:chain, characters:dog, characters:look; pictures to the newest `logs\small-tests-*`. Last request: 160.
- Run 160 (details in test-reports): close-up of hands zoom out good first try; three carry-ons same people, faces
  0.81 → 0.77 → 0.76 and 0.75 → 0.68 → 0.65, 23–31 min per 10 s (remakes on colours); made-up beagle carried on well
  (fixed after: a dog's face counted as a person, Gemma named the card by its colours); one-face close-up hit a
  ComfyUI crash (rerun 162). Looks DON'T work yet: the armour never came on in a carry-on and the check passed it
  (face only). Next for looks: a check that the look shows; try it at a cut / new place and without the carried-in
  second; ask the user before more GPU time on it.
- Self-check 161 (all fixes, c57e575): 572 passed, 0 failed. Run 162 (close-ups again): both zoom outs passed Vyru's
  check first try (8.9 and 7.7 min); from her close-up the camera pulls back and the man comes in with his own look,
  faces 0.80 / 0.79; from the hands both come in. Last request number: 162. The characters build is done apart from
  looks (above) and the speed choices.
- Speed (user asked): keep faces is ~7–8 min per 5 s piece (ref2va 21 GB on 12 GB, 20 steps, 7 pictures + carried
  second, checks, remakes). Offered: look for a ref2va turbo LoRA (show file, size, source first), and a looser colour
  limit for keep faces after looking at the remade pieces.
- 26 Nov: speed-up approved and downloaded (download list item 31, request 164): LightX2V's
  `minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors`, 1.96 GB, lightx2v/Minimax-h3-Turbo, MiniMax H3
  community licence, in ComfyUI's loras folder. Keep faces now uses it (e15eda3): LoRA 1.0, MiniMaxH3SigmaShift 6/3,
  euler, simple, 8 steps (`turbo=False` keeps the 20-step example). ComfyUI has the node and sees the file (request 165).
  Request 166 (characters:ref2va, approved): 1.7 / 2.0 / 1.6 min per 5 s clip (was 3–4 min at 20 steps). Carry-ons
  from the start frame 0.82/0.77 and from the last second 0.80/0.76 (20 steps: 0.84/0.78), no strangers, same clothes;
  both still cut to a close-up of her at the end (as at 20 steps). New place in a park: a glowing green patch in the
  background in every frame and 0.66/0.52, so `video.new_place` stays on 20 steps (turbo off) until a shift 12/3 or
  4-step v0.1 (544p) test is approved. Looser colour limit not done. Last request number: 166.
- Not built: a preview of a look (MOSS doesn't keep the person) and an H3 start/end picture for a look change (no
  picture of her in it; the reference model gets the look picture and "changes during this shot").

## Next build: characters (agreed 25 Nov 2026; tests first)
Order: tests done (runs 147–152, above) → the user decides what the build takes from them → one build.
- Tests first: the carry-on checks on a made-up cartoon, a made-up dog and a made-up creature (animals and creatures
  matched by whole-body look; creatures can be found by name, e.g. "the green dragon"); H3 reference mode (ComfyUI's
  `MiniMaxH3ReferenceToVideo`, up to 9 reference pictures; it needs the `ref2va` model, not the installed `fl2va`,
  downloaded with approval 25 Nov; does it carry on smoothly or only suit new scenes?); H3 multiframe anchors (`MiniMaxH3AddGuide`,
  works with the installed model): does pinning a piece's end to a checked picture stop drift?
- "Who's in this video?" button on a video's page: cards of the people, cartoon characters, animals and creatures
  found over the whole video (objects only when named); rename ("Mona"); "These two are the same", "Move to…", "Not
  this one"; Vyru asks only about pictures it's unsure of (e.g. a back view: "Mona or Character 2?"). Kept with the
  video; Save to Library to reuse; in another video "Looks like Mona" to confirm. Real people private by default.
- Carry on uses the cards: names in requests; "the dog comes back" draws him in from his pictures; the start picture is
  shown first (Start / Try again).
- Looks on a card: drop a picture (clothes, armour) on the card → "What should Mona take?": only the clothes (her own
  body kept), clothes and body shape, everything except the face, or typed; preview beside her card, checked (face,
  skin, build), saved as "Mona – silver armour". "Change body" (thinner, muscular, typed) saved as a look. Changing
  during a clip: H3 start and end picture, the check expects that body change but still checks her face; at a cut the
  next scene starts from the new look.
- Not in it: the hand check (separate idea), anything special for fights.

## Ideas kept for later (user's choice, 24 Nov 2026)
- SeedVR2 (ByteDance, Apache-2.0, 3B/7B, GGUF for 12 GB): HD on Save video (carry-ons are ~480p), Sharper and bigger for pictures, Clean up for old or compressed clips. Not downloaded.
- Unblurring a deliberately blurred face needs a clear photo of the same person (reference-based fix: MOSS now, or PuLID-Flux / HonestFace later). Other options looked at: PhotoDeblur (camera shake only), CodeFormer, HYPIR, InstantIR, LucidFlux (FLUX.1-dev licence, heavy), SUPIR.
- Cloud (looked at 26 Nov 2026): paid closed services (Kling, Veo, Seedance, Wan 3.0) ruled out by the user. Renting a card (RunPod A100 80 GB ~$2/h, H100 ~$4.40/h, ~$14/month to keep ~200 GB of models) looked at for FLUX.2 dev, full Wan 2.2 14B, faster keep faces and a bigger guide (Qwen3.8 27B, Gemma 4 31B); judged not worth it for now (a 1-min fight ~$15–25). Stays fully local. A free look test of FLUX.2 klein 4B beside Anima/Nova (6 scenes, made-up characters) was offered, not decided.

## Waiting for the user
- UI check (25 Nov 2026, evening; nothing changed yet): the user says there are many UI issues and he can't remove a
  clip added to the timeline by mistake. Found in the code: on a video longer than about a minute a click on a clip
  counts as a drag (threshold 0.05 s, not pixels), so it shifts and isn't selected (no Remove); clicking "✓ In this
  video" in the clips panel adds another copy; carry-on's follow-up question drops Fast/Keep faces and the model; Home's
  📎 takes videos/sounds but only picture changes work; menus (New project, More ▾, ⋯, Home's type tag) never close;
  Your videos hides saved videos when none is in progress; Who's in this video? pictures overlap (window 640 px, not
  900); time estimates too short (keep faces measured 7–8 min per 5 s; Videos plan 5 min per 5 s for everything); new
  looks only by drag and drop; some errors shown twice. Next: a full click-through like a user in a test copy
  (serve-sandbox; the user starts BuildHelper.bat himself — he declined computer use for it), then fix all in one go.
- UI check, Books and Jobs (26 Nov 2026, from his screen recording and voice notes; nothing changed yet): "Start the
  book" only makes an empty book (should start Gemma's plan); the premise doesn't fill Story notes or the characters it
  names; Webtoon tab offers a 15-min look test before any chapter; premise cut off at the top and repeated in Story
  notes; "Delete the book…" only opens the folder page; book cards show "0 things · 2 KB" and a blank icon; Books in the
  rail (and a Book plan started from Home, and a failed load) go to the list of all books instead of the book he was in.
  Jobs: "Gemma's plan for the book" showed only "running" for 6 min, then failed "Ollama reported an error" (Ollama had
  nothing loaded; the card had 11.9 of 12 GB used, not by ComfyUI per its stats; Docker Desktop, Comfy Desktop, Steam,
  browsers on the card). Jobs must say what a job waits for and name what holds the card. His 25 Nov plan job sat
  queued 12 min and was dismissed.
- UI check, two more recordings (26 Nov 2026, 06:56 silent and 07:05 narrated; nothing changed yet): Home in a book
  ("What next for Baka?") sends uploads and results into the book, whose page shows no pictures/clips, and Projects →
  a book opens the book page ("that video was made in Books, not sure why"); "Saving to" changes silently as he opens
  things; "bring it to life" with an attached picture made a still edit (every attached request = change the picture);
  microphone fails "That value can't be used…" (likely no card room for the speech model during a video job); item
  page title "Library" while the rail shows Books, Back labels vary; Bring it to life: Gemma's ideas never came, empty
  words allowed; Carry on row squeezed; Videos: removing the only clip leaves the picture under "This video is empty",
  timeline below the window's bottom, no prompt examples ("is this a proper format?"), exact-version viewer small with
  Close bottom-left and looks low quality, Undo "the last change"; deleted clip but Baka "still showing"; Murim 00 (his
  imported book, 56 MB): doesn't know what it is or how to delete it; pages blank up to ~20 s while a video job runs;
  Jobs shows "Start it" for an Ollama error although Ollama runs; My stuff "0 things · 231 MB". Quality: bring-to-life
  lost two of three people, turn-around changed jersey numbers and hair through the helmet (checks flagged both).
- Who's in this video? fails on any video with people: "That value can't be used…" (dialog and toast). Cause found:
  `video_cast._looks_like` compares face vectors (n×512) with every saved Library character's vectors, and two saved
  animal cards hold SigLIP vectors (k×768) → matmul ValueError. Compare only like with like; never let it break the cards.
- His voice report on another video (two women): slow, then six cards (Person 1, Person 2, Human 1–4): the "animal /
  creature" search found the same women again and Gemma named them "human". He used "These two are the same…" to say
  "this is Person 1"; it merges the other way (keeps the card he's on, removes Person 1), with no word about it, so in
  the end only Human 3 and Human 4 were left; he saved those, which are the two 768-d "animal" characters now in the
  Library (and the cause of the crash above). Moving a picture gives no sign where it went. He wants: move wrong
  pictures to the right person easily, and add his own picture to a person's card (a snip/screenshot from outside, a
  file, or a frame from the video).
- Agreed 26 Nov 2026 (voice): ONE build — every UI fix above plus a new clean look (his references: one question and
  one main button per screen, big rounded panels with "See all", picture-first cards, almost no help text, controls in
  one bar, purple only for what matters; result big on the right with settings on the left, picture cards instead of
  dropdowns, Ideas chips, time beside the button, "where am I" line, graphics-card line at the bottom, live progress;
  Books in three columns with live writing; Webtoon as a panel editor with Scene/Fix/Expression/Pose/Things tabs; new
  book in 3 steps; a Speech bar: Speech text / Upload voice / No speech, voices with ▶, speed, subtitles, "Give Rafi a
  voice", mouths follow the words). Nothing removed. Sketches first, for his OK: Design canvas
  https://claude.ai/artifact/5sq5FjPCQBPwx1Gq7cF8e3 (Home, Videos, Book, Webtoon, New book; made-up content).
  Also agreed: a "Webtoon only" start — Gemma writes a script (scenes and lines) instead of prose, straight to panels.
- 26 Nov: the user had Gemini draw the screens from Claude's prompts (pictures in `docs\design\`, made-up content;
  Gemini's menu labels and body text are garbled, ignore them). Look chosen: 03 dark gold "cinematic", with 02's single
  Style/Cast/Shape row and round progress; menu and top bar as in 03 on every screen. Per screen, keep Gemini's layout
  except: Videos — names on voice rows, Undo, smaller Save video; Home — Style/Cast/Shape picture cards beside Make it
  (05); New book — "how you want to write" is its own step 2; Book — highlight the open chapter; Who's in this video —
  only Done in gold; Projects — Library on its own page, no repeated rows; Jobs (10, ignore its "AI Studio" page behind)
  — a failed job says why in plain words and what to do, no 100 % red bar; waiting jobs say what they wait for. No bell,
  no profile picture, realistic times, the bottom line names what holds the card. The user found Jobs (10) "too much":
  Jobs becomes a small quiet drop-down under the "making" pill (slim rows, small thumbnail, one status line, thin
  progress, small × to stop; a failure is one short red line with what to do and a small Retry; one quiet card line on
  top; no glow, no big cards). Webtoon editor (11, "AI Studio" frame again — ignore it and its glow): layout kept (pages
  left, page centre with the panel selected, Scene/Fix/Expression/Pose/Things on the right, Pose from a picture,
  Generate); add names under the expressions and the two versions of the selected panel to pick from. Overall: less
  glow and lighter frames everywhere than Gemini drew.
- UI check, Who's in this video? (26 Nov 2026, by voice; agreed by the user, not built): he didn't know how to use it
  (it made three "Person" cards; clicking shows pictures, but nothing says what to do next or what they're for), and
  nothing shows that carry-on keeps those people. Agreed fix: a strip of faces on the video page itself, filled in
  automatically after upload ("Person 1, Person 2"); tap a face to name it or say it's wrong (optional); Carry on shows
  the same strip under "Keeping these faces"; a one-line explanation; no separate window to find. Goes with the other
  UI fixes.
- Decide from the 25 Nov results (proposed by Claude, not decided): H3 reference mode instead of the MOSS new start
  picture for "zoom out"/"show everyone" and new places; ref2va for carry-ons with people (run 153 stopped the drift);
  drop end-pinning; head crops (and maybe Gemma) for animals and creatures; a drift
  limit against the upload's own likeness and colours.
- In Settings, update the SketchUp add-on to 1.4 and restart SketchUp. (BuildHelper was started and Vyru restarted
  with the new code by Claude on 25 Nov.)
- Try pictures and videos in the restarted Vyru (24 Nov): carry-on with its own sound, the new Videos page, crop, delete.
- A clean carry-on time for Wan 2.2 (the test's 27.8 min overlapped his own job) can be measured when he isn't using Vyru.
- A real game during a job.

## Known limits
- MOSS can't redraw specific people from their sheets (it draws generic people from the words); faces in its "new start
  picture" never match. H3 reference mode can.
- Carry on: faces smaller than 80 px in a new piece aren't judged (wide shots; the people count still runs). Hands and fingers aren't measured. The whole-person and colour limits are first values, not yet tried on real clips. A made-up animated clip's own faces drift (the test upload's animate check failed 4 of 5 frames), so a video Vyru made can carry slightly different faces into the people list.
- People in 3D: the pose from words is weak ("arms crossed" came out with the arms out); bodies have no hair or clothes (MakeHuman's asset pack would be another download).
- The face measure is weak when the face looks down (0.25 for a clearly matching face).
- 3D: Gemma's look at the render is lenient (it said yes to a flat disc lip once); chrome renders almost white.
- LTX-2.3 lip sync 5–7 min for a 5 s clip on 12 GB; a clip whose mouth stays shut is redone with mouth shapes.
- Repeat check: a lamp right beside its copy can still pass when its colours differ a little; a second, different window far across a room passes on purpose.
- Grounding DINO is run one phrase at a time, about 1–2 s a phrase on PC one's processor.
- Turntables ~1 min of rendering per second of video. LTX-2.3 is heavy on 12 GB (offloading).

## How to work on the PC
- The chat's device shell is a Linux VM that sees only `C:\Vyru` (after the user adds the folder). It can run the automatic tests (`python3 -m unittest tests.<module>`, ffmpeg and onnxruntime are there): one call lasts at most 3 min and background processes end with it, so long modules run class by class; it has about 4 GB of memory (the story test runs out) and no `tokenizers` or `rapidocr` (two installed-model tests error there). Ask for delete permission on `C:\Vyru` at the start of a session (Git needs it). The safety check refused access to ComfyUI's own log folder — don't ask again. ComfyUI's queue can be read in the built-in browser at `http://127.0.0.1:8188/queue`.
- Windows work goes through the build helper (`BuildHelper.bat`, user starts it): `inbox\NN-name.request` with `{"run": "selfcheck"|"realcheck"|"check-installed"|"setup"}`; output `logs\helper-NN-name.txt`, exit code in `inbox\NN-name.done`. A real check that finds Vyru open waits and retries every minute. Modes via `inbox\realcheck-mode.json` (consumed per run): parts (`{"mode": "parts", "parts": [...]}`), writing, guides, serve, heat, quality, node-info, node-details (`names`), node-install / node-install-direct (approved nodes only), games, comfy-templates (`want`), sketchup, marks (calibration set `C:\Vyru\calibration`), aitoolkit (read-only), aitoolkit-test (the 12 GB training test), design-files (3D exports, no card), design-look (3D designs, pictures to `logs\design-look-<time>`), small-tests (`parts`: home, books, videos, mic, person, carry, people, everyday, wan; runs while Vyru is open, taking turns with its jobs for the card; pictures to `logs\small-tests-<time>`), serve-sandbox (`minutes`; a seeded made-up test copy at `http://127.0.0.1:8795/` beside the open Vyru; `inbox\stop-serve` ends it), find-programs (read-only: where ComfyUI and Ollama start from), mpfb-info (read-only), tidy-tests. Last request number: 154 (154 self-check of stage 1; 153 the ref2va chain; 149 and 152 small-tests, 150 check-installed, 151 setup for the ref2va download). Small-tests parts added: `characters` (`:cartoon`, `:dog`, `:creature`, `:anchors`, `:ref2va`, `:ref2va_chain`; the ref2va ones only by name). Windows self-check 146: 534 passed, 1 failed (Setup's output lost Windows lines; fixed in 8e43b3e).
- The page script can be checked without a browser: `node tests\js\core_checks.js` (a made-up page around core.js).
- Computer use on PC one works through the desktop app (File Explorer, Command Prompt and Terminal at click level): Claude starts BuildHelper.bat / Vyru.bat by double-click; on 25 Nov the console's X closed Vyru (the taskbar's terminal icon shows both console windows). Closing Vyru may take down the ComfyUI it started.
- Editing in `C:\Vyru` while a Windows self-check runs can mix old and new code: work in a clone in the shell's home (`git clone $HOME/mnt/Vyru $HOME/vw`, faster tests too), then `git pull --ff-only $HOME/vw main` in `C:\Vyru` when the helper is between runs. Vyru's page can be driven in the built-in browser at `http://127.0.0.1:8790/`.
- Pushing to GitHub: through the GitHub plugin (add_repo `lahejh/vyru`, push), not from the PC (no sign-in there): check `git ls-files -ci --exclude-standard` is empty; `git bundle create` into `backups\`; stage it; push from the workspace clone; delete the bundle.
- Moving code: workspace clone (bundle from the PC); `git bundle create <base>..main` with a unique file name; device_commit_files to `backups\sync-in.bundle`; compare sha256; fetch `+main:refs/remotes/sync/main`; fast-forward; delete the bundle (its own command). Don't sync while a helper run is going.
- If ComfyUI exits (Comfy Desktop shows "ComfyUI exited unexpectedly"), its own Restart ComfyUI button brings it back
  (computer use, Comfy Desktop granted on 25 Nov); Vyru's own start of the .exe doesn't restart a crashed server.
- The PC's database is in WAL mode: copy `vyru.db` and `vyru.db-wal` to /tmp before reading.
