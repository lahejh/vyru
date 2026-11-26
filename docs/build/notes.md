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

- Characters (22 Nov 2026): pictures of a library character are drawn with MOSS edit from its reference sheets ("moss_reference"), and the character check compares results with the sheets. Masked MOSS edits (fix a spot, extend) change only the masked area; extend fills the new edge first so no grey border is left.
- Video: MiniMax H3 image-to-video with sound, 6 turbo steps by default. A clip is checked on 5 frames (faces against the reference, nobody new compared with the starting picture) and made again once by default.
- Carrying on a video re-anchors the last frame with MOSS edit only when the reference has people in it: asking the editor for "the person" in a scene with nobody in it invented a woman in the first real checks. A re-anchor that adds a person is thrown away and the plain last frame is used.
- Chatterbox's newer (V3) files load with Vyru's own loader; two S3Gen buffers the model computes itself (mel filters, window) are the only keys allowed to be missing.
- faster-whisper gets the audio as an array that Vyru reads itself (its own PyAV decoding breaks with newer PyAV) and finds CUDA 12's cuBLAS and cuDNN 9 in the audio environment's torch; without them it runs on the processor.
- Blender 5: the compositor's node tree is gone, so the depth guide is drawn with a material override (white near, black far) instead of compositor nodes. Colours are converted from sRGB, metals are recognised by name (brass, steel …), the camera distance fits the whole design, and the AgX Punchy look keeps wood looking like wood.
- 3D parts are checked before building by their shapes alone: parts floating in the air, small parts hidden inside others, two parts in one place, a round part squeezed oval. Whether the design matches the words is Gemma's look at the render (23 Nov 2026).
- Simple size edits ("10 mm wider", "2 cm thicker") are worked out by Vyru, not Gemma: Gemma once answered with a size that couldn't be used. Round parts grow evenly.
- Material seams are measured against the differences inside the texture (1.0 = the seam is as invisible as any other line).
- Platform videos and timelines keep black bars by default; Fill the frame crops evenly instead.
- Interface review (22 Nov 2026): an outside reviewer went through every screen twice; all its findings were worked through. Main decisions: the work is shown big and uncropped on item pages; screens link to each other (made from / made from this, open the result, see the webtoon, open in 3D design); every long job offers Start now and Tonight as one pair; Simple hides technical things (recipes with seeds, LoRA, model file names, temperatures, folders, the self-check), Advanced shows them; the project picker is in the top bar; Help answers come only from the user pages.
- Games: Pause for games can be switched off (on by default) and System → Games lists the programs on the graphics card with why each counts or not; your own marks ("a game" / "not a game") always win over Vyru's rules. Resume only shows when it can lift the pause: a game pause ends when the game closes.
- Wider real test (22 Nov 2026, docs/build/test-reports.md): faces are measured in the style the picture was made in (the face model for photo-like pictures). Clips and edits are also compared with the picture they started from, not only the sheet. Carrying on throws away a re-anchored frame that looks less like the original.
- Edits: restyle and extend get the picture's own words and know when nobody is in it (no people added). New checks: layout kept (restyle, outfit swap; good edits 0.57–0.95, a new place 0.40, mark 0.48) and join (extend: a new place and a visible line together). Extensions are evened out in brightness and colour at the join; the original's pixels stay exact.
- Long videos: Gemma names the main subjects in full in every new shot and starts a new shot when the place changes.
- 3D: quarter turns on boxes are straightened; parts are checked by their real shapes (round, cones narrowing to a top); round parts stay round unless they set your overall size.
- Weak spots (22 Nov 2026, runs 75–83): busy places (words like busy, crowded, market, passengers) count the main people only. Restyle: the layout check also measures the place around the people (SigLIP 2 of both pictures with the middle greyed, mark 0.82); a failed restyle is drawn again from Gemma's description guided by a region map (the colour/depth control LoRA's colour input), and the number of people is checked. Extend: new wording, a repeat check for furniture the original has once (COCO kinds + SigLIP 2 likeness ≥ 0.8). Designs drawn in a style: "Cartoon style" becomes "Flat illustration" for objects, and a face check (SigLIP 2, faces lean above −0.02) redraws. Gemma as a repeat judge was tried and dropped (too many false alarms).
- 30-item build (23 Nov 2026): real checks count only what was looked at, not only that a file was made — the lip-sync check now measures the mouth, the curved-design check found problems only by eye. Danbooru-trained models (Anima, Nova) always get the safe rating and unsafe negatives. The self-check never opens windows on the desktop. Simpler screens built from the approved sketches; nothing was removed, the detailed tools moved under More.

## Next build (23 Nov 2026)
- Projects are folders (My stuff for everything else); characters, styles, voices, materials, places and poses are shared and listed where they were made or used. Recently deleted keeps things 3 days. Versions are stacked with a chosen one. Built-in starters are protected: Select all skips them and deleting one asks.
- Real checks run in a test copy of Vyru (logs\<check>-<time>, marked .vyru-sandbox) that is wiped when the check ends; VYRU_KEEP_SANDBOX=1 keeps it until the next check starts.
- Videos: Gemma says what to do (join, shorter, carry on, build, voice, sound, title, fade, camera, bring to life, remove, move), Vyru does exactly where; one undo step per request; long jobs show a scene plan first; a vague request gets one question with choices. A shorter version is its own video in progress. Saving the same shape again asks: replace, or keep both. Vyru doesn't make music; you add your own.
- 3D: Gemma names the parts and how they sit (on top of, under, beside, in front of, inside, hanging from …, with a side, corner and height); Vyru works out every position, scales to the confirmed size and lays out again. Round parts can lie down. Gemma then writes yes/no questions from the words and answers them looking at the render; a "no" is fixed once and kept only if more answers are yes. "Make the legs taller" changes every leg and lifts what sits on them. Exports: pictures, a turntable video, a SketchUp file (add-on 1.3: each part a named component on a tag named after the design, saved without touching the open model), a Blender file, and an STL with every part joined into one solid in millimetres. "Get changes from SketchUp" reads moved, resized and recoloured parts back as one undo step. The 3D view is drawn by Vyru's own small WebGL viewer (no download).
- People in 3D use MPFB (mpfb-2.0.16.zip, 42.9 MB, extensions.blender.org, GPL-3.0); Blender downloads it only when you press Download MPFB. Not yet tried on the PC.
- Content (the user's decision): no built-in rating or content negatives; the one rule kept is nothing sexual with characters under 18 by the age on their card (the safe rating and sexual-content negatives when one is in the picture, and Gemma reads the panel's words and refuses a sexual scene with them). "Cream" is said as beige and clothes lose extra weight in close-ups.
- No fixed word lists for reading words: Gemma reads each character card once (saved on the card as 'read') and each panel once; drift colours come only from what a check measured. Kept on purpose: exact sizes read as numbers, face words left out of training captions, the writing-tics rule (switchable), detector class names.

## Carry on fix (23 Nov 2026)
- Gemma reads the Carry on box first: start time, length, what happens; a time alone gets a question with the start frame and Gemma's ideas. Starts from the last clear frame (black, faded, blurred skipped); the joined video is the video up to the start plus the new part; the original is never changed.
- The people come from the video itself (cache\video_people): pictures every ~1.5 s over the kept part and every 0.5 s over its last 12 s; faces grouped (likeness 0.40, small faces 0.30, merge 0.45) and followed between pictures (overlap and likeness 0.18); each person's front, side, another front and body nearest the start. Drawn videos use the drawn-character model. Gemma's look (place, people, light, framing, look) goes into every piece.
- Lengths 5 s to 2 min, in ~5 s pieces that follow each other (each cut at its last clear frame); a frame is brought back with MOSS only when a face there isn't one of the people, with ComfyUI freed before and after.
- The people check: 12 frames per piece; a face (80 px or more) under 0.35 against everyone, or more main people (a fifth of the frame tall) than at the start, is a bad frame; more than one bad frame, or one in the last two, makes it again (at least 2 remakes); faces hard to see twice: kept with Review.
- Videos prompt bar: carry-on scenes chain; a scene with a new place starts from a new picture of the same people (MOSS with their sheets, checked) before it's brought to life.


## Everyday pictures and videos (24 Nov 2026, from the screen report)
- Vyru starts ComfyUI itself when a job needs it (Comfy Desktop found in the usual folders, Start-menu shortcuts or the setting ComfyUI program), at most once a minute, and the job waits; the message names ComfyUI and what it is.
- One request in the Videos bar is one job: every "from words" part becomes one video.long with one shot plan; carry-on, voices, sounds and bring-to-life are parts of the same job, each placed when its part is made. Starting a job is not an undo step.
- A carry-on is one card ("Beach walk + 30 s", files video and new_part) and is never listed twice. It continues the clip you named, or the last moving clip (a video ending on a picture still carries on from its clip); after a middle clip it goes right after it and the rest moves along. More scenes after a clip, when Gemma would make a new video, asks: carry on (same people) or a separate new video.
- Carried-on sound: the original's speech-free stretches (faster-whisper's voice finder in the audio environment) from the 90 s before the start, looped with fades (setting Sound of carried-on parts: original by default, the model's, or none). The model's own made-up sounds and music are no longer used by default.
- Deleting is everywhere: a project takes its videos to Recently deleted (they come back with it) and stops its unfinished jobs; a deleted video stops what was being made for it; a deleted clip is a gap at once, left out of saving and refused by the player.
- The Videos page was rebuilt like common editors (CapCut, iMovie): a list with covers, names and projects; New video asks name and project; empty new videos aren't kept; select, Remove / Split / Group right above the timeline; Delete, Space, Ctrl+Z / Ctrl+Y; undo labels; a seek bar; pending parts shown on the video; the timeline fits the width.
- Drags that start inside the page never upload (Chrome on Windows puts the dragged thumbnail in the drop as a file). A picture attached on Home and not used goes to Recently deleted.
- A change that comes back almost the same (under 0.3 % of pixels changed after a slight blur, measured on real unchanged and changed edits) is tried once more, then kept for a look with a plain reason instead of being reported done.
- Page tests in a real browser (tests/test_ui_everyday.py, headless Chrome on the build machine) click through pictures and videos as a person would; they're skipped on the PC, which has no browser driver.
- Picture edits (change, fix a spot, extend, restyle, outfit, sharper, cut out, crop) stack under the picture they came from as versions, like a phone's photo app; they were one more thumbnail each ("it keeps creating more and more").

## Code review fixes (agreed 24 Nov 2026, built 25 Nov)
- Timeline saves: written to a new file and swapped in (retried while Windows holds the file a moment); one lock and a
  revision number per timeline. Changes go through `Timeline.change(app, tid)` (load the latest, change, save, nobody
  in between): the Videos page, `timeline.place`, subtitles, render exports, lip sync. A save from an out-of-date copy
  is refused with a plain message instead of wiping out the other save. The prompt bar asks Gemma without holding the
  video and applies the steps to the latest version.
- Wrong project: a thing's own page makes Draw more in this style, Use in a video and Open in 3D in that thing's
  project (shared things keep the open project). Back goes to where you came from (`state.cameFrom`).
- Pack away: paths compared in one spelling (resolved, case-folded on Windows); files in other projects' videos (and
  videos in Recently deleted) count as used elsewhere.
- A finished job's callback that moves you (`watchJob(..., {here: true})`: Books, 3D) runs only if you're still on
  that page; otherwise a note with Open.
- Home attachment: kept while you look elsewhere; dropped on ✕, Escape, or when the page closes (`pagehide`, a
  keepalive request).
- Jobs: waits (up to 30 min) keep looking at games and heat. SketchUp add-on 1.4 waits at most 2 s for a line
  (Vyru offers the update in Settings). Smoothing keeps the clip's own frame rate.
- Several clips removed = one undo (`remove-many`). "Open in 3D" passes the design's id.
- Picture redraws: the fix words of the try before are replaced, not piled up (`reasons` keeps all). Positive words
  for one person ("shown once"). Gemma's panel check gets each look whole; carry-on words up to 1,500 characters.
- Gemma: `OllamaClient.held()` keeps one load across the questions of one request (Home's plan, Books' Suggest,
  edits; per thread), let go at the end; handing the card to ComfyUI lets it go anyway. A restyle's description is
  asked before MOSS loads.
- Voices: all lines of a request in one helper run (`voice_lines`), no 50-line cap.
- Big files: sent to the page, backed up, restored and uploaded to ComfyUI a megabyte at a time.
- A clip that doesn't move at all fails its check (no model: 99.9th percentile of frame differences under 4).
- One set of delete/restore routes (api2); Recently deleted counts rows really deleted. Template pickers: the LoRA set
  takes characters and style kits (`item_kind` "a|b"), video templates only videos (`item_type`). 3D listing looks
  each design up once. Nested transactions become savepoints.
- Setup: a command is stopped only after 15 min with no output at all (any output counts, also a progress bar), or
  after its overall limit. ComfyUI-GGUF pinned to commit 6ea2651e (12 Jan 2026) and checked file by file (paths and
  contents, so GitHub's zip packing doesn't matter); its packages (gguf, sentencepiece, protobuf) stay unpinned.
  Setup's wording: ComfyUI's Python only gets an approved node's packages; no "tell Claude".

## Carry-on fixes (agreed 24 Nov 2026, built 25 Nov)
The user found faces, skin, wrinkles and bodies drifting after 3-4 carry-ons and every 5 s piece; "zoom out" giving
different people when faces weren't in the start frame; a photo of a baby blinking getting a woman added and passing.
- New start picture: when the frame where the new part starts shows more people than faces (a head cut off, someone
  from behind, a close-up of hands), or you ask to see everyone ("zoom out", "show both"), MOSS first draws the same
  moment with everyone fully in view from their sheets (Picture 1 = the frame, then the sheets), checked against them
  (3 tries). It's used only when it shows more of them than the frame; one that still misses someone is used and the
  clip waits for a look. The new part then starts with a cut. A face that's there but drifted is brought back in the
  same framing instead; people who stepped out of the frame stay out.
- Whole-person check (realistic videos): skin colour of the cheek nearer the camera (Lab, light counted half) and the
  upper body under the face (measured in face sizes, SigLIP 2), against the video itself; each limit comes from how
  much that person moved in their own video (skin: 2× its 90th percentile, at least 10; body: the least two of their
  own pictures agree, minus 0.05, between 0.5 and 0.85). Colours of the whole picture against the piece's start (2×
  the video's own spread over its last stretch, at least 8). Every measure goes into the job log
  (`carry_on_check`) so the limits can be tuned on real clips. Drawn videos keep the drawn-character check, which
  already looks at the whole character.
- One wrong frame fails a piece or an animated clip (it used to pass one in the middle, and an animated still passed
  with most frames fine). Exceptions: a face turned away measures low and isn't taken for someone else; asking for
  someone new (Gemma reads it: "a waiter comes over") lets new faces and people through; an animated clip fails on
  blur only when most frames are blurred.
- Prompts: the camera move is its own field (Gemma reads "zoom out" from the Carry on box and the Videos bar) and its
  own sentence; a zoom is made once at the start, a pan or orbit goes on. Gemma's beats name each person by where they
  are and how they look and say what each one does, even for one piece. Only positive words go to the video model
  (CFG 1, no negative side): "no one new appears" and "No people appear" are gone.
- Known limit: hands and fingers aren't measured (no hand model); the limits above are first values to check on real
  clips.

## Wan 2.2 beside MiniMax H3 (24 Nov 2026, the user's choice)
- Wan 2.2 TI2V 5B (Apache 2.0, 16.9 GB with its VAE and the umT5 text reader in fp8) is a second video model beside
  MiniMax H3, with ComfyUI's own example settings (20 steps, cfg 5, shift 8, uni_pc / simple, 24 fps, 121 frames for
  5 s). Chosen by a chip in a video's bar and beside Carry on, Settings → Usual video model (H3 by default), and kept
  per video; a clip carries on with the model that made it. The card is freed when the model changes (they don't fit
  together). Wan has no sound of its own: carry-ons use the video's own sound anyway.
- Wan clips over 5 s are a 5 s shot and carry-ons (its pieces stay at 5 s).
- A test copy and your open Vyru share the card in turns (`app\engine\cardclaim.py`): a real check beside your open
  Vyru ran at the same time as the user's carry-on, which waited about 20 min for Gemma and failed (run 143). A test copy now
  starts a job only when your Vyru isn't running one and holds a claim on the card (a locked file in `data\`, let go
  when its queue is empty or it ends, even after a crash); your Vyru starts nothing new meanwhile and says "Waiting: a
  Vyru check is using the graphics card". A running job of yours that hits the claim waits at its next safe point and
  ComfyUI's models are left alone.
- A carry-on logs how long it took to get ready (`carry_ready`: people, Gemma's look, the plan); the Wan real check
  saves the test copy's timings (`wan_events.json`) before the copy is wiped.

## Characters build (agreed 25 Nov 2026 by voice, built 25 Nov)
- Carry on has two ways, picked automatically with a chip to choose: keep faces (MiniMax H3 reference to video,
  `ref2va`, from each person's own pictures in the video: up to 3 each, a picture of the place and framing, the last
  second before the new part carried in and cut off after, "one continuous shot"; about 4.5 min per 5 s piece) or
  fast (H3 first/last frame from the frame before, about 1.5 min). Automatic keeps faces when there are people (or
  animals on the cards) and the carry-on is longer than one piece, or someone to show isn't in the frame (zoom out,
  "show everyone", a body without a face). Wan 2.2 carries on with itself. MOSS's new start picture and H3's
  end-pinning are gone (MOSS draws generic people; pinning didn't help). A new place is H3 reference too.
- Drift limit: a piece fails when a face's mean likeness is 0.2 under that person's own likeness in the video.
  Colours are compared part by part (a 4×4 grid, the middle value), so something asked for coming in isn't a colour
  change; when the framing changes (a zoom, a wider start) the colours may match any of the video's own pictures, and
  frames in the first two thirds of the piece get 1.5 times the limit (they're half one framing, half the other).
- Each keep-faces try keeps its own file (ComfyUI names every try the same once its copy is deleted; run 157 lost
  the kept clip that way).
- Who's in this video?: cards kept with the video (people, cartoon characters, animals and creatures by kind, and
  things you name, e.g. "the red umbrella"); Rename, These two are the same, Move a picture (click it), Not this one,
  Look again (what you said is kept), Save to Library (real people private), Looks like Mona? in another video.
  Gemma names an animal or creature card with its everyday word ("dog", "green dragon") until you rename it. A
  carried-on video uses the cards of the video it carries on from.
- Animals, creatures and named things in a carry-on: only those in the start frame or named in the request ("Rex
  comes back", "the dog", "the dragon") go to the reference model. A piece fails when one is missing from more than
  half its frames or looks like something else (SigLIP 2 middle value 0.1 under the card's own). Measured on the
  made-up beagle and dragon: whole-body or head crops can't tell a lookalike of the same kind (head crops: 0.968
  for both; "dragon head" finds the whole dragon), so the check doesn't claim to; identity comes from his pictures.
- Looks on a card: drop a picture (only the clothes / clothes and body shape / all but the face / typed) or Change
  body in words; "Next carry-on:" picks one. It goes to the reference model as one more picture and words; with a
  look on, only the face is checked. In a carry-on (no cut) the look comes on during the first piece and stays on
  (kept with the clip as `looks`, so the next carry-on doesn't change it again); in a new place it's on from the start.
- Not built: Vyru asking about pictures it's unsure of (a back view: "Mona or Character 2?"), a preview of a look
  (MOSS doesn't keep the person), and an H3 start/end picture for a look change (there's no picture of her in it).

## UI build (26 Nov 2026)
- One build from the agreed checklist: the dark gold look (`web\v3.css`), the frame (crumbs, Saving to drop-down,
  Jobs drop-down, Gemma guide, card line), every screen from the Gemini pictures with its fixes, and the UI problems
  from his recordings. Status note section "UI build" lists what changed and how it was checked.
- Decisions kept from the checklist: Saving to changes only when picked; Keep faces / Fast as two chips (neither lit:
  automatic); times from this PC's own jobs; Webtoon only = a script mode of the same writer; Upload voice uses a
  recording as it is (copying a voice needs a new model, later); the exact version is 720p.

## Fixes from trying the UI build (26 Nov 2026, night)
His five findings, causes found from the code and job records (status note, "Causes found"); all fixed in one build:
- Lists: the library tells open pages about every change (`Library.on_change` → one "library" event per burst); Home
  redraws its Characters row, list screens redraw unless you're typing, selecting or in a dialog.
- Videos: up to 8 s is one shot of your words (no Gemma); longer ones get a bounded shot list (`shots_schema`:
  3 s a shot at least, short fields, a word cap from the length); a cut-off answer keeps its finished shots
  (`salvage_shots`); a second try is asked shorter and steadier; two bad answers make one continuous shot (said in
  the result), never a failed job. `gemma_call` logs why Gemma stopped (`stop`, `tokens`). Characters picked under
  Who go to `image.draw` and `video.long` as `characters`. Retry on the failure message and a failed tile on Home.
- Books: writing stops at the plan's end (`planned_left`); "Plan the next 10" (`writing.outline`) keeps Gemma's
  lines in `outline.to_check` until he keeps them (lines editable) or plans again. The old `projects/<id>/write`
  route still plans by itself (tests and real checks only).
- Webtoon (his choices): the usual look straight away (Anima + Nova for manhwa/anime); the look test is optional,
  its sheets on the page with Use this look (that model, its own pictures as style references) and Back to the usual
  look; its place comes from the chapters, never the premise. Each main character (in 2+ of the chapter's scenes,
  or a main role) gets a sheet first (`books/<id>/cast/sheet` → `character.create` linked to the book), with "Go on
  with words only". Panels with sheet-linked characters get the `character_match` check; a panel with one person
  who has a taught face for Nova is drawn with it (trigger word, denoise 0.8, as in his earlier pipeline).
- The background face search logs where it broke (`cast_background_failed` with `where`); the KeyError of
  26 Nov wasn't found from the records.

## Prompt check, first build (26 Nov 2026, night; his go)
From the two card runs (171, 173) and Claude looking at every panel and clip:
- Chains: `app\chain.py` reads a job end to end (asked or the panel plan → Gemma's reading / shot list → each exact
  prompt per model → result and checks). Panels now keep their `source` (the panel plan) and Gemma's `read`;
  long videos keep Gemma's shot list (`gemma_shots`) and their stills and clips (`parts`). Real checks write
  `chain_*.txt` beside the pictures.
- Two people in a panel: after the Nova repaint, each person found (the drawn-person finder) is repainted on their
  own (mask, denoise 0.55, style ≤ 0.6) with only their own words and the other person's clothes in the negative;
  skipped unless exactly two are found (`sides_skipped`). The sailor's navy cap kept landing on Mira.
- A panel's things and actions: Gemma's panel reading also gives `things` (plain tags with their look) and
  `doing`; they go into Nova's tags at 1.2 (only the layout's sentences named the lantern, so Nova made a cup).
  Readings are versioned (`PANEL_READ_VERSION`).
- Plain words: the shot list names things so they can't be read two ways (a red toy kite on a string) and adds no
  animals. Pictures from Home still take the words as said; that belongs to Gemma's lesson (plan step 4).
- Story check: background that fits the place and time isn't "extra"; one person's things on another is.
- Length: a long video's clips are cut to their shots and the whole to the length asked.
