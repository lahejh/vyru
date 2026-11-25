# Test reports

Every full and wider test of Vyru, newest first, in one file (folded together on 23 Nov 2026). Made-up material only.

## Characters build — real checks, 25 Nov 2026 (run 157 onwards)

- Head crops for animals and creatures, measured without the graphics card on run 152's made-up beagle and green
  dragon (SigLIP 2, best likeness to the upload's own crops, least / middle / most): beagle heads — upload 0.967 /
  0.989 / 0.991, carried on 0.87 / 0.968 / 0.981, lookalike 0.968; whole body — carried on 0.88 / 0.978 / 0.995,
  lookalike 0.976. CCIP on heads put the lookalike closer than the real carry-on (0.027 vs 0.055). "green dragon head"
  found the whole dragon every time. So head crops don't tell a lookalike of the same kind apart; the carry-on check
  for animals and creatures only catches one that's gone or turned into something else.
- Run 157 (small-tests `carry_fixes:closeups`, `carry_fixes:chain`; code of self-check 156): both close-ups ("zoom out,
  show the two of them" from a close-up of one face, and from a close-up of hands) failed with "ffmpeg couldn't make
  the file": every keep-faces try came back from ComfyUI with the same name, so the cut tries overwrote each other and
  the kept one was deleted with the others (fixed: each try keeps its own file). Looking at the last try's frames:
  the zoom out worked both times — the camera pulls back, the man who wasn't in the frame comes in with his own grey
  beard, glasses and navy sweater, one continuous shot. Vyru's check failed them on colours (7–10 of 12 frames: what
  came into view filled parts of the picture the start frame showed as the window). With the fix (compared with the
  video's own pictures too, 1.5 times the limit while the framing changes) the measured shifts are at most 8.1 and
  6.6, under the limits.
- Run 157, three 10 s carry-ons in a row with keep faces: each 2 pieces, passed first time, 14.8–15.9 min each
  (about 7.5 min a piece with the checks). Faces 0.898 → 0.785 → 0.714 → 0.775 and 0.889 → 0.732 → 0.691 → 0.682,
  both people in every frame, no strangers, same clothes and colours. The same file bug made each carry-on's second
  piece overwrite its first (the frames repeat), so these are rerun after the fix.

- Run 160 (small-tests carry_fixes:closeups, carry_fixes:chain, characters:dog, characters:look; code 162223c;
  pictures `logs\small-tests-20261125-1719`):
  - Close-up from one face: ComfyUI failed mid-piece (500; it restarted on its own); rerun queued.
  - Close-up of hands, "zoom out, show the two of them": passed Vyru's check first try in 8.1 min; the camera pulls
    back from the hands and both people come in with their own faces and clothes, one shot (the test's own label
    says FAIL only because both faces show in 4 of 8 frames, from halfway through, as asked).
  - Three 10 s carry-ons with keep faces: 30.7, 22.8 and 22.9 min (4 of 6 pieces remade, on colours); same people,
    clothes and colours, no cuts; faces 0.808 → 0.774 → 0.759 and 0.754 → 0.683 → 0.651 (fl2va reached 0.55).
  - Made-up beagle: "Who's in this video?" (188 s) gave the dog a good card but also a "Person 1" (the face model read
    the dog's face) and Gemma named it "Brown and white" (fixed: c5f0568, a1d81bb). Its 10 s carry-on (35 min): the same
    beagle, blaze and markings, stands up and trots to the camera, one shot; found in 12 of 12 frames (0.95); sent to
    Review as "faces hard to see" because of that dog-face person (fixed in a1d81bb).
  - A look on a made-up person (silver armour picture, only the clothes, 10 s keep faces): 22 min, passed Vyru's check,
    faces 0.85 / 0.83 — but the armour never came on: both people keep their own clothes in all 12 frames. The
    reference model ignores the look picture in a carry-on, and the check (face only with a look on) can't see that.

- Self-check 161: 572 passed, 0 failed. Run 162 (close-ups again, `logs\small-tests-20261125-2034`): from one face,
  passed first try in 8.9 min, the man comes in with his grey beard, glasses and navy sweater, faces 0.80 / 0.79; from
  the hands, passed first try in 7.7 min. (The test's FAIL label is its old rule wanting both faces in most frames.)

## Carry-on fixes and the characters tests — real checks, 25 Nov 2026 (runs 147–152)

Made-up material only, in test copies wiped afterwards; Claude looked at every picture (`logs\small-tests-20261125-0710`,
`-0910`, `-1052`). Windows self-check 148: 546 passed, 0 failed (5 browser tests skipped).

- Animated still ("the baby blinking"): passed — same baby, one blink, same colours, nobody added.
- MOSS start picture for two people hung (step 2 of 30 for over half an hour, twice): three 1 MP pictures and a 1 MP
  result don't fit on 12 GB. Fixed (ccc5fc7): MOSS stays within 3 MP in all; a time limit stops Vyru's own ComfyUI
  prompt by its id; a lighter retry makes MOSS's pictures smaller. It now takes about 55 s.
- Close-ups ("zoom out" from one face, and from hands only): fail. All six MOSS start pictures (kept since 78526db)
  draw new, generic people from the words (often in a park or an office), never the video's people, so each is
  rejected; the video model then invents the missing person. Vyru's check caught it every time (kept for review).
- Three 10 s carry-ons in a row: the drift reproduced — likeness 0.89 → 0.72 → 0.63 → 0.55 (woman), 0.89 → 0.64 →
  0.56 → 0.50 (man); faces older and sharper, a striped top, colours warmer each time, water turned amber. Vyru's
  check passed the faces and flagged body/clothes in 1 of 12 frames only: slow drift goes under its limits.
- Characters (Vyru finds no people in a dog or a dragon, so its check passes them unchecked): Grounding DINO found
  each by name in every frame (0.93–0.95). Cartoon: CCIP tells her from a lookalike clearly (0.01–0.04 against 0.18);
  her eyes went from black to teal; the colour check flagged the asked-for red umbrella (a false alarm). Dog and
  dragon: the whole-body measures do not tell the same one from a lookalike once the pose changes (dog CCIP 0.02–0.06,
  lookalike 0.02; dragon SigLIP 0.94–0.98, lookalike 0.95). Both stayed themselves by eye; the dog's face markings
  shifted a little, the dragon's wings glitched once when spreading.
- H3 end-pinning (MiniMaxH3AddGuide at the last frame, installed fl2va model): no help. MOSS never brought a piece's
  end back closer to the people (each try had strangers), and the anchored clip started from the pin, not its first
  frame (joins 26–29 against 3.5 plain). Plain 0.77 → 0.62 → 0.59; pinned 0.72 → 0.55 → 0.57.
- H3 reference to video (ref2va, approved download, ComfyUI's R2V example, 20 steps, 3–4 min for 5 s), with each
  person's three clearest views from the video: from the start frame 0.85 / 0.75 (fl2va 0.77 / 0.71), from the last
  second as a clip 0.84 / 0.78; the same pair in a new place (a park) is clearly them by eye (0.61 / 0.54 in the new
  light). Colours stayed. But it pushes in to a close-up, or cuts to one, although the words asked for a still camera.
- ComfyUI exited once (exit code 3) during the dog test; Claude restarted it from Comfy Desktop's own button.
- Run 153 (the user's go-ahead): the three 10 s carry-ons again with H3 reference to video — every piece gets each
  person's three clearest views from the upload plus its start frame (place and framing), the last second carried in
  at frame 0, and "one continuous shot, both always in view". Likeness 0.94 → 0.82 → 0.75 → 0.80 (man), 0.93 → 0.83 →
  0.77 → 0.75 (woman); fl2va was 0.89 → 0.72 → 0.63 → 0.55. Both people in every frame looked at, no cuts or push-ins,
  no strangers, joins 3–10 (0-255), colours steady (a drink turned amber once). By eye the same two people at the end.
  4.3–5.0 min per 5 s piece (20 steps), without Vyru's own checks.

## Code review fixes — 25 Nov 2026 (automatic tests; Windows self-check waiting)

The fixes from the code reviews of 24 Nov, built in one go overnight with the user's go-ahead. Each comes with a test
that fails on the code before it (`tests\test_review_fixes.py`, 26 tests; `tests\js\core_checks.js` runs the page
script in Node with a made-up page around it).

- Run in Claude's Linux shell on PC one, module by module: 538 tests, all pass apart from what only Windows has
  (two installed-model tests need `tokenizers` and RapidOCR; one export test runs out of the shell's 4 GB). The wider
  real-check rehearsals (characters, edits, videos, timeline, voices, 3D, cleanup, new models, webtoon) all pass on
  the stand-ins.
- Found by the rehearsal: the full-timeline real check kept an old copy of its timeline across a render that saved
  into it. The new save check refused it, as it should; the real check now reloads.
- Not run here: the browser click-throughs (no Chrome in the shell; the step for the Home attachment was updated)
  and the Windows self-check (BuildHelper wasn't running; request 146 is waiting in `inbox`).
- Measured, no change needed: `guide_bad_json` never fired in any log (21–25 Nov); a project page with 400 items
  answers in 7 ms, the item list in 4 ms. The two carry-on "stalled" Gemma calls in the 24 Nov log were the wait
  fixed by the card turns that day.

## Carry-on fixes — 25 Nov 2026 (automatic tests; real check waiting for the user's yes)

The four carry-on fixes the user agreed on 24 Nov (new start picture, whole-person checks, one wrong frame fails,
positive prompts with real camera moves), built in one go.

- 24 new automatic tests (510 in all). Each fails on the code before the fix: the start picture with both people,
  skin tone and colours that changed, one odd frame in the middle, a stranger in one frame of an animated still, "zoom
  out" read as a camera move, no negative words reaching the video model, each person's action tied to them.
- Run in Claude's Linux shell on PC one (BuildHelper wasn't running): every module passes, apart from three that
  need what only Windows has (the text tokenizer and RapidOCR for the installed-model tests; the story test ran out
  of the shell's 4 GB). The video, timeline and long-video rehearsals of the wider real check pass on the stand-ins.
- The stand-in ComfyUI now makes a clip from the still it was given (its colours carry through), like a video
  model; the test pattern it used before failed the new colour check, as it should.
- Not yet: the Windows self-check (BuildHelper) and a real check on made-up clips (the graphics card, about 30 min).

## Wan 2.2 beside MiniMax H3 — 24 Nov 2026 (runs 140–143)

The user chose Wan 2.2 TI2V 5B as a second video model (chip, setting, kept per video) and approved the download.

- Download (run 141): Wan 2.2 TI2V 5B fp16, its VAE and the umT5 XXL text reader (fp8), 16.9 GB, ~11 MB/s.
- Automatic tests: 483 passed, 0 failed, 3 skipped on PC one (run 142; the browser click-throughs ran on the build
  machine, including the model chip).
- Real check in a test copy, made-up people only (run 143), the same made-up cafe still (768×512, two people at a
  table) made into 5 s by each model:
  - MiniMax H3: 1.8 min, 768×512, with sound, faces kept (first try).
  - Wan 2.2: 6.0 min, 1152×768, no sound, faces kept (first try). The same two people throughout (looked at). It
    turned their tumblers into wine glasses within half a second (H3 kept them); "raise their glasses" was all it was
    told.
  - Sharpness at one screen size (1280 wide): the same (blur effect 0.461 vs 0.463). The still was only 768×512, so
    Wan's bigger frames had no more detail to keep; it should only look sharper from a bigger picture.
  - A Wan carry-on of the made-up clip from 0:04 for 5 s: the same two people, the tumblers kept (the carry-on tells
    it the scene), passed first try, own sound. It took 27.8 min because it ran at the same time as the user's own
    carry-on in his open Vyru: both jobs used the card, and **his job waited about 20 min for Gemma and failed**. Fixed: a
    test copy and the open Vyru now take turns with the card (see notes). His later carry-ons ran normally.
- After the fix: 486 passed, 0 failed on PC one (run 145). Run 144 had one failure, the game-interrupt timing test
  (a picture drawn 3 times instead of 2, on a busy PC); it passed in run 145 and six times in a row on the build machine.

## Everyday pictures and videos — 24 Nov 2026 (runs 133–137)

From the user's screen report (35 screenshots and notes): pictures and videos made easy for a normal person, one go.
Built: ComfyUI started by Vyru; one job per request; one card per carry-on; carried-on parts with the video's own
background sound; asking instead of making new people; deleting everywhere (projects take their videos, unfinished
jobs stop); the Videos page rebuilt (list with pictures, names and projects; New video with name and project; select,
Remove, Split, Group, trim, undo labels, keys; seek bar; what's being made shown on the video); crop; a change that
came back unchanged is noticed; no copies from dragging; unused Home attachments not kept; plain words; Jobs by
project; a picture's page shows what's being made from it.

- Automatic tests: 473 passed on PC one (run 133; the two browser click-throughs need Chrome and Playwright and ran
  on the build machine: pictures and videos, 18 steps each).
- Real check in a test copy, made-up people only (run 134): a made-up cafe clip of two people with a made-up
  background hum (523 Hz) and a black last second; carried on from 0:04 for 10 s in 2 pieces, 7 min; the same two
  people throughout (looked at), glasses clinked and laughing; **the new part's sound is the video's own: the hum is
  99 % of it (99 % in the upload)**. A background guest was found as a third person (not in the scene, so not used);
  the check now counts the people in the scene.
- Run 134 also found: right after the carry-on, the Videos bar's call to Gemma failed ("Ollama returned 500";
  ComfyUI's models still filled the card). Fixed: when Gemma can't load and no job is running, ComfyUI's models
  are freed and Gemma is asked again.
- Real Gemma in the Videos bar (run 135): "add more scenes where they finish their drinks and leave" after the clip
  became a carry-on (same people), never new people; "carry on … for 30 seconds" is one job (a new place, then put in
  the video), shown on the video; deleting the project took its video and stopped the job.
- Clicked through the real page in the built-in browser on PC one (runs 136–137, a made-up test copy beside the
  open Vyru on port 8795): Videos → Use my clips → name and project → the clip → "carry on with them clinking their
  glasses and laughing, for 10 seconds" → the plan (from which clip, same people, its own sound, where it goes) →
  Start now → "Being made for this video" → the new part landed after the clip. Found and fixed on the way: the name
  box in dialogs was 320 px tall; the bar's hint spilled onto a second line; clips showed a grey play sign instead
  of a frame; the timeline needed a scrollbar; **the clip carried on from kept its black last second before the new
  part** (it's now cut where the new part starts); the carry-on box kept its text after starting.

## Carry on fix — 23 Nov 2026 (runs 129–132)

The user's carry-on of an uploaded film made a scene with none of its people. His box text ("cut the video at 3
minutes 15 seconds") went straight to the video model, it started from the film's last frame (completely black),
"no people appear" was added, and the check passed it (1 bad frame of 5, compared with the drawn-character model).

Built: Gemma reads the box (start, length, what happens; a time alone asks, with the start frame and four ideas);
the start is the last clear frame there; the joined video is the video up to the start plus the new part; the
people come from the video (pictures over the whole kept part, faces grouped and followed between pictures, each
person's clearest views); Gemma's look at the video goes into every piece; lengths 5 s–2 min in ~5 s pieces that
follow each other; 12 frames of each piece checked (a face that isn't one of them, or someone new: made again, up
to 3 tries; faces hard to see twice: kept for a look). Videos prompt bar: scenes chain; a new place starts from a
new picture of the same people.

- Automatic tests: 451 passed on PC one (run 129), 22 for carry-on.
- Real check, made-up people only (two made-up people at a cafe table, 5 s clip plus a black second):
  - Run 130: Gemma read "from 0:04 they clink their glasses and laugh, for 10 seconds" as start 4, 10 s; "cut
    the video at 0:03" asked with four fitting ideas. Stopped by hand: the face fix between pieces ran 15+ min
    with the card full and 4 GB of memory left. Fixed: ComfyUI frees the card before and after that edit, the edit
    works at 0.6 MP, and it only runs when a face at a piece's end isn't one of the people.
  - Run 131: started at 3.96 s, 10.4 s new part in 2 pieces, both passed first time, no face fix needed, 5 min.
    Looked at: the same two people all the way, glasses clinked, laughing. Gemma's details right (place, both
    people's looks, light, look). The woman was grouped as two people (side views and front views).
  - Run 132: faces are now followed from one picture to the next: 2 people, her views together (34 s).

## Next build — 23 Nov 2026

The whole "Next build" list in one build (projects as folders, Home, Library, Books, Videos, 3D, content rules,
words read by Gemma instead of word lists, real checks in a test copy). Automatic tests after every change: 435 on
Windows, all passing (run 116). Real checks on PC one, made-up material only, each in a test copy of Vyru wiped
afterwards (runs 117–122).

### Results
- 3D exports (run 117, no graphics card): Blender file 114 KB in 2 s; STL with every part joined into one solid
  (boolean union in Blender 5.3) 105 KB, 2,150 triangles, in 2 s.
- 3D built the new way (runs 119, 120, 122): vase, towel ring, mug, nightstand. First run: the vase's lip was a wide
  flat disc, the nightstand's legs stood in a row, its knob was hidden in the top, the towel ring's round wall plate
  stood up like a cup. Fixed by measuring the parts (a thin round part on a turned part joins its outline; parts
  alike standing on the floor go under what sits on one of them, spread to its corners; a hidden part goes onto the
  front of what it's fixed to; a round part's axis comes from its two equal sides). Second run: all four right by
  eye, nothing left over, Gemma's look all yes except "fixed to the wall?" (no wall is drawn) and "is the handle
  small?". Builds 40–85 s each.
- AI Toolkit on 12 GB (run 121): 30 training steps on made-up faces at 768 px in 143 s with loading, 2.86 s a step,
  card memory peak 10.9 GB of 12; a LoRA file was made. Training on PC one works.
- Small real test of what only ran with stand-ins (runs 123–128, test copies, `logs\small-tests-*`): Home — a typed
  request planned in 13 s, picture in 34 s (it first asked for the style; now the usual style is used and shown as a
  chip). Books — Gemma's plan 11 s, chapter 1 in 145 s (2,780 words), Word 42 KB and PDF 148 KB. Videos — Gemma's
  edit from words (slow fades and a title) in 6 s, one Undo takes it back, saved for phone in 3 s (it first came out
  as a strip between black bars; now another shape fills the frame, cropped where you set it). Microphone — a made-up
  line spoken by Vyru's voice was heard back word for word in 22 s. People in 3D — MPFB 2.0.16 downloaded and turned
  on by Blender; a body in 18 s with flat colour and outlines (first runs: no outlines, body settings and pose not
  applied — fixed through MPFB's own macro dictionary, its rig's bone names and an outline line set). The pose from
  words is still weak ("arms crossed" came out with the arms out), and bodies have no hair or clothes (that needs
  MakeHuman's asset pack, another download).
- Earlier the same day (run 118, before the 3D fixes): one part changed, drawn in a style, turntable (217 s for 3 s).

## 30-item build — 22–23 Nov 2026

All 30 items in one build, plus delete/edit for results and the simpler screens. Automatic tests after every
change (388 on Windows, all passing, run 109). Real checks on PC one's card, made-up material only, runs 104–112
(`logs\partscheck-20261123-0653`, `-0831`, `-0922`). Every picture, clip and design was looked at.

### Results

- Repeat check calibration (run 104): 12 of 12 agree with the eye; repeats measured 0.82–0.89, mark 0.86.
- Lip sync: the first LTX-2.3 clip (764 s for 4.7 s) moved the head but kept the mouth shut. Rebuilt as ComfyUI's
  own image + audio template (ancestral sampler, picture strength 0.7, a prompt about the speaking mouth with the
  line): 278–421 s for 4.7 s and the mouth opens and closes with the words (run 112: mouth 22.5 vs head 2.9). Mouth shapes (Rhubarb + MOSS): 215–228 s,
  eight shapes. A new mouth check measures it (talking LTX 26.8 vs head 6.2; frozen 0.5 vs 2.6; mouth shapes 28–31
  vs 0); in Auto a clip whose mouth stays shut is made again with mouth shapes.
- Z-Image Turbo and FLUX.2 klein 4B quick tests pass (21 s, 18 s); the realistic look test drew six scenes twice
  with MOSS, Z-Image and klein (351 s).
- Older face (Odile, seventies, glasses): likeness up from 0.37–0.40 to 0.41–0.46 in close and medium shots; a wide
  cliff-path shot has a face too small to measure. One scene of her looking down at a letter measured 0.25 though
  it is clearly her: the face measure is weak for faces turned down.
- Curved 3D parts: a mug with a C handle, a vase with a belly and neck, a towel ring. Found by looking: a mug handle
  set into the cup was called "the same space" (now judged by the real shapes), Gemma's vase came out straight
  (now sent back when the words ask for a belly, neck, flare or taper), a 65 mm bar on an 18 cm towel ring (bars
  are kept thin), a handle stuck on the front of the cup (now centred on its side).
- Webtoon chain (Anima layout → Nova repaint): seven panels, two versions each, special panels (fight, monster),
  lettering, reader page, series look test. Found by looking: in a plain close-up Nova put white drops on the
  woman's face. The layout was clean; it came from "(cream shirt:1.3)". Fixed with Danbooru's safe rating and
  unsafe negatives in every Anima and Nova prompt, cream said as beige, and clothes without extra weight in
  close-ups. Run 112: both versions of that close-up clean, the rest of the chapter unchanged.
- Template example pictures: 46 of 46 drawn (627 s); one (a teal-haired girl) looked like a known character and was
  redrawn with a different made-up woman.
- Self-check on Windows found what the cloud tests couldn't: the Rhubarb stand-in, a test that opened a made-up page
  on the desktop (opening files is now replaced in tests), a drive path with backslashes, and test copies picking up
  this PC's example pictures.

### Known limits

- The face measure is weak when the face looks down (0.25 for a clearly matching face).
- 3D: Gemma's designs vary from run to run. Last run (112): the mug is right (rounded cup, handle on its side); the
  vase has its neck and a lip, but the lip is a wide flat disc and the belly is straight; the towel ring's wall plate
  sat at the bottom inside the ring. Round parts always stand upright, so a round plate on a wall can't face forward.
- LTX-2.3 lip sync is heavy on 12 GB (about 7 minutes for a 5-second clip).
- Still to be tried by you: a real game during a job, SketchUp add-on 1.2 (press Update in System), training in HBL.

## Wider real test — 22 Nov 2026

Several examples of each part instead of one, on PC one's graphics card, with made-up characters, places,
objects and voices only. Runs 60–66 (`logs\partscheck-20261122-1043`, `-1140`, `-1207`, `-1317`, `-1402`,
`-1420`, `writingcheck-20261122-1432` and `-1453`). Every picture and video was looked at, not only the numbers.

### Results (last run of each)

| Part | What was tried | Result |
|---|---|---|
| Characters | Three new made-up characters — realistic (an older woman), anime (a young musician), cartoon (a blacksmith) — with three scenes each | 9 of 9 scenes kept the character; card and sheet in about 2 minutes each |
| Edits | Fix a spot, extend, restyle, outfit swap on a realistic portrait, an anime scene, a cartoon landscape and a painted room | 14 of 16; see limits |
| Videos | A person brought to life, nature with nobody, a camera move over a still, carrying on, a 12-second video from words (Gemma's shots), a library character, a character talking, smoothing | 8 of 8 kinds work |
| Timeline | Clips, narration, rain, music under the voice, a title and subtitles from the narration; landscape with bars and vertical filled | both final videos right (18 s, sound, 1920×1080 and 1080×1920) |
| Voices | A five-sentence narration, a voice saved from a sample with three lines, a lively line, a German line | all listened to and matched (babble cut) |
| 3D design | A desk lamp, an open bookshelf, a coffee mug: built from sizes, one change each, drawn in a style with the depth control, turntable | all built and changed; see limits |
| Webtoon | A made-up chapter from story to lettered strips | 765 words in 2 scenes in about 2 minutes; 9 panels (8–10 asked), Gemma's story check redrew 1; 8 lettered 800×1280 strips in about 8 minutes |
| Cleanup | Graphics card handed back, old working files (dry run, then removed), archive a project, delete a project with a shared item | all right; the shared item stayed |

### Fixed from looking at the results

1. Carrying on turned an old fisherman into a young woman — the re-anchored frame is now compared with the
   original and thrown away when it looks less like it.
2. Faces in photo-like pictures and clips were measured with the drawn-character model when no style was given —
   now the style the picture was made in decides.
3. A smoothed video came back as the clip that was put in (ComfyUI also lists its input) — fixed, and a "smoothed"
   clip without new frames is now an error.
4. The long video drew a different boat (a motorboat with a face) for a new shot — Gemma now describes the main
   subjects in full every time and starts a new shot when the place changes; the paper boat now sails from a rainy
   street into a sunny canal.
5. Restyling an empty landscape or room added people — the restyle knows when nobody is in the picture.
6. A restyle replaced a train carriage with a street — a new layout check redraws it.
7. Extensions drew a new place beside the original (a café beside a train, a street beside a reading room) and left
   hard lines at the join — the extension now gets the picture's own words, a join check, and the brightness and
   colour are evened out at the join (the original's pixels stay exact).
8. A kept extension disappeared when ComfyUI reused a preview name — every try has its own file now.
9. An outfit swap with a raised hood failed the likeness check — edits and clips are also compared with the picture
   they started from.
10. 3D: a bookshelf's back panel was turned sideways and later put at the front; a mug's handle hung beside the cup;
    a round body was squeezed oval; "the top 1 cm thicker" failed — quarter turns on boxes are straightened, backs go
    to the back, parts are checked by their real shapes, round parts stay round, part names are found by one word,
    and size changes are worked out exactly.
11. Drawn as anime or cartoon, a lamp got eyes — objects are drawn without the style's words about eyes and skin.
12. Webtoon close-ups made a tan-skinned heroine pale with red hair — close-ups keep the skin tone from her full
    look; in the next chapter she looked the same in every panel.

### Weak spots fixed afterwards (runs 75–83)

| Weak spot | Fix | Checked on the card (run 83, `logs\partscheck-20261122-1943`) |
|---|---|---|
| Anime → realistic moved the scene | the restyle check now also measures the place around the people (SigLIP 2; 15 real restyles: kept 0.83–0.97, moved 0.72–0.81); when it moves, the picture is drawn again from Gemma's description guided by a map of its regions; the number of people is kept | the train-platform picture came out realistic on the same platform (the rainy-sky one too, in run 78) |
| Busy room extended repeated things | new extension wording (things cut by the edge are completed, nothing appears twice) and a repeat check for furniture the original has once (real extensions: a second armchair or table 0.82–0.87, fine ones none) | left and right extensions without a second armchair |
| Cartoon mug got a face | objects are drawn as a flat illustration (the word "cartoon" brought faces) and a face check redraws (real drawings: faces +0.009..+0.028, plain −0.078..−0.045) | three mug drawings without a face, first try |
| One person in a busy place | busy places count the main people; background people are wanted | passes first try with passengers behind |

Tried and dropped: Gemma looking for repeated things (6 right, 5 wrong on extensions Claude had looked at); extending from the blurred canvas (the band came back blank).

### Known limits

- No lip-sync: a character's mouth moves while talking, but not in time with a chosen voice line. The voice and
  subtitles are laid over the clip on the timeline.
- The repeat check knows furniture, not lamps: an extended room can still show a second lamp (usually a different
  one).
- A mug's handle is a simple post (Vyru builds from boxes, cylinders, spheres and cones).
- Realistic likeness for an older face with glasses is close to the mark (0.37–0.40 against 0.35); the scenes
  looked like the same person.

## Full build and test — 22 Nov 2026

Everything in the spec is now built. Made-up characters, stories, designs and sounds only; the live-page test ran
on a made-up sandbox (`logs\servecheck-*`), so your own projects and library were never shown or opened.

### Results

| What | Result |
|---|---|
| Automatic tests, cloud copy | 259 / 259 |
| Automatic tests on PC one (Windows) | 259 / 259 (final run, check 57) |
| Characters (GPU) | card + 4 sheet options 96–99 s; picked sheet + expression sheet 35 s; scene from the sheet 81–145 s (same face, skin, hair, scar, coat); LoRA package; style kit |
| Edits (GPU) | fix a spot 25 s, extend 36 s, restyle 36 s, outfit swap 34 s — all keep the character (check 53) |
| Video (GPU) | 4 s clip with sound in ~90 s; carried on and joined (8.9 s), nobody new appears |
| Audio (GPU) | Chatterbox voice listened to and trimmed (every sentence matched); saved voice; sound effect 3–5 s; subtitles by faster-whisper on the card in 4–5 s |
| Timeline | preview 1 s; vertical final render with sound, titles, subtitles and music under the voice in 3–5 s |
| 3D and materials | seamless material from a photo in 1 s; bedside table built in Blender in 39–89 s with no part problems; one part edited; painted picture of it; 3 s turntable in ~3.5 min |
| Models and cleanup | 7 model sets complete; missing model stops with a plain pointer to Models and updates; cleanup dry run |
| Guide (Gemma) | 6 / 6 requests got a fitting template (the side table went to Furniture piece, which fits better than the expected Product model), 11 / 11 values, no needless questions, ~13 s a plan |
| Real page on PC one | every screen, plan from words (picture and 3D), timeline, project + delete dry run, cleanup dry run, models card, tour — no page errors |
| Card temperature | peak 76 °C, average ~54–56 °C |

### Fixed during the test (found by looking at the results)

1. Chatterbox V3 wouldn't load (new file names, two computed buffers) — own loader.
2. Chatterbox babbled after sentences (17.6 s for 7 s of text) — every sentence is now listened to with
   faster-whisper; babble is cut and a wrong take is spoken again.
3. faster-whisper failed on PC one (PyAV change, missing cuBLAS) — reads the audio itself and uses torch's CUDA files.
4. Carrying on a scene with nobody in it invented a woman — re-anchoring only when there are people, and thrown
   away if it adds someone. The real check now fails a clip whose checks fail.
5. Blender 5 has no compositor node tree — the depth guide is drawn another way.
6. Gemma's first table floated its top 150 mm in the air and hid the knob — parts are checked before building,
   Gemma fixes what is found, Vyru settles anything left; thin panels and knobs on the front are asked for.
7. "Make the knob 10 mm wider" failed once — simple size changes are worked out exactly by Vyru.
8. Renders were washed out and cut off — true colours, metals by name, camera fits the whole design.
9. Extended sides were blurred — the edit now sees the original picture.
10. Restyle lightened a dark-skinned character; showing the sheet made outfit swap paste a second figure in —
    the character's own words, a skin-tone guard and a likeness check instead.
11. Page: a slow screen could add its cards to the next screen; SketchUp card showed "null"; video items had no
    player or video actions; delete plans stacked; file pickers unstyled.
12. Gemma "guessed" a picture from words, and there was no template for a video from words — pictures and
    library items are only ever picked; new template Video from a description.

### Waiting for you

- Approve in System → Models and updates if you want them: frame smoothing (FILM, 65.7 MB) and the MOSS colour and
  depth control LoRA (313 MB).
- Material starter set (item 18): not fetched yet.
- SketchUp add-on: System → SketchUp add-on → Install, if you use SketchUp.
- HBL and AI Toolkit for LoRA training: later.
- Restart Vyru once (the two old copies) and try game pause with a game.

### Known limits

- When you give a number of people, busy places (a market) often show background figures; those pictures are
  redrawn and may end in the review tray.
- The likeness check for edits doesn't measure skin tone itself; the words and the guard do.
- A voice copied from a short sample (under 10 s) sounds less like it; 10–30 s is best.
- A turntable takes about a minute of rendering per second of video.

## Full test — 21 Nov 2026

Code at the end of the test: `30e05a5` on PC one. Made-up material only. The live-page test ran on a made-up
sandbox (`logs\servecheck-*`), so your own projects and library were never shown or opened.

### Results

| Part | Result |
|---|---|
| Automatic tests, cloud copy | 189 / 189 |
| Automatic tests on PC one (Windows) | 189 / 189 (195 s) |
| What's installed | everything present; nothing left to download |
| Base real check (GPU) | 12 / 12: Gemma plan 13 s, one picture 61 s, six pictures in five styles 156 s, Pause frees the card and the job finishes after Resume, **Stop cancels the picture in ComfyUI and keeps nothing** (new), upscale, cut-out |
| Quality checks real check | 19 / 19 in 8.7 min: good pictures pass in three styles; blur, wrong words, wrong people count, pasted letters and someone else's face are caught; redraw loop and review tray work |
| Writing and comics real check | 11 / 11 in 10.6 min: chapter of 729 words (range 700–900) in 128 s with checked memory; 9-panel webtoon end to end in 434 s; Gemma's story check flagged 3 panels, redrew them, 2 left for review; 8 lettered 800×1280 slices; made-up novel imported in 76 s, 4 characters found to confirm |
| Guide-model comparison (new) | Gemma (huihui gemma-4 12B): 4 / 4 templates, 6 / 6 values, no needless questions, ~12 s a plan. qwen2.5-coder 3B: 3 / 4, misses the style. qwen3-coder 30B is too big for the card and was skipped |
| Real page on PC one (new) | Every screen; words → plan → question → answer → Start → Queue → picture in Library; full-size viewer; new project; settings; phone width. No page errors |
| Card temperature | peak 73 °C, average 57–59 °C across the three GPU runs |

### Fixed during the test

1. Project screen: labels and number boxes lost their sizes because the page's own safety rules block inline
   styles. Now classes; a test guards it.
2. Gemma quoting just "3" made Vyru ask "how many chapters?" needlessly. A bare number now counts when it appears
   exactly once in your words. Ranges like "2,000 to 2,500 words", "between 2000 and 2500" and numbers written as
   words ("three") are read too, in Gemma's answers and in yours.
3. Library and review-tray pictures could not be opened full size. A click opens them; Esc or a click closes.
4. Library results were named after ComfyUI's temp files. They are now named from the first words you used, so
   they can be searched.
5. The Queue bar sat empty while a picture was drawing. It now moves ("working"); with Windows animations turned
   off (as on PC one) it shows a striped bar instead.
6. When Vyru was closed the page went silent. It now says Vyru isn't answering and catches up when it's back.
7. The cut-out check used a Pillow call that disappears in Pillow 14; replaced.

New test tools: the real Stop check, the guide-model comparison (`{"mode": "guides"}`) and the live-page mode on a
sandbox (`{"mode": "serve", "minutes": 20}`, stopped early by `inbox\stop-serve`).

### Still open (known, none failing)

- Asked-for signs: letters MOSS draws on a sign you asked for are flagged; after 3 redraws the picture waits in the
  review tray. Fix with the Edits part (fix a spot) and Gemma asking what a sign should say.
- A character's look drifts between panels without reference sheets (glasses dropped in a close-up). The character
  part uses the sheets when drawing.
- Gemma's story check leaves some panels for you (2 of 9 this run).
- Realistic faces from words only vary (likeness 0.16; with a sheet 0.63).
- Check models reload each job step (~8 s).
- A set people count also counts background crowds (busy square: 11 for 1). Plain pictures set no count, so this
  only matters when a number is given.
- Starting with Vyru.bat and pausing for a real game can't be tested from here; worth one look by you.
