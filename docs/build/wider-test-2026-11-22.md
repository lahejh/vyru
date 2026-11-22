# Wider real test — 22 Nov 2026

Several examples of each part instead of one, on PC one's graphics card, with made-up characters, places,
objects and voices only. Runs 60–66 (`logs\partscheck-20261122-1043`, `-1140`, `-1207`, `-1317`, `-1402`,
`-1420`, `writingcheck-20261122-1432` and `-1453`). Every picture and video was looked at, not only the numbers.

## Results (last run of each)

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

## Fixed from looking at the results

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

## Weak spots fixed afterwards (runs 75–83)

| Weak spot | Fix | Checked on the card (run 83, `logs\partscheck-20261122-1943`) |
|---|---|---|
| Anime → realistic moved the scene | the restyle check now also measures the place around the people (SigLIP 2; 15 real restyles: kept 0.83–0.97, moved 0.72–0.81); when it moves, the picture is drawn again from Gemma's description guided by a map of its regions; the number of people is kept | the train-platform picture came out realistic on the same platform (the rainy-sky one too, in run 78) |
| Busy room extended repeated things | new extension wording (things cut by the edge are completed, nothing appears twice) and a repeat check for furniture the original has once (real extensions: a second armchair or table 0.82–0.87, fine ones none) | left and right extensions without a second armchair |
| Cartoon mug got a face | objects are drawn as a flat illustration (the word "cartoon" brought faces) and a face check redraws (real drawings: faces +0.009..+0.028, plain −0.078..−0.045) | three mug drawings without a face, first try |
| One person in a busy place | busy places count the main people; background people are wanted | passes first try with passengers behind |

Tried and dropped: Gemma looking for repeated things (6 right, 5 wrong on extensions Claude had looked at); extending from the blurred canvas (the band came back blank).

## Known limits

- No lip-sync: a character's mouth moves while talking, but not in time with a chosen voice line. The voice and
  subtitles are laid over the clip on the timeline.
- The repeat check knows furniture, not lamps: an extended room can still show a second lamp (usually a different
  one).
- A mug's handle is a simple post (Vyru builds from boxes, cylinders, spheres and cones).
- Realistic likeness for an older face with glasses is close to the mark (0.37–0.40 against 0.35); the scenes
  looked like the same person.
