# Quality checks

## What gets checked
Every picture Vyru draws is checked before you see it, cheapest check first: blur, stray text, people and object count, prompt match and character match. Gemma's story-side check comes after these once Writing is built, and you have the last word. A template lists which checks its pictures get; a step with no checks (a quick sketch, an export) is drawn once and not checked.

## Blur
Measures how much fine detail the picture has, the same way for every style. A picture that is soft all over fails; a sharp subject on a soft background passes.

## Stray text
Reads the picture for letters where none should be, such as lettering on neon signs or scribbles on walls. A line of letters or a clear word counts; one shape that happens to look like a letter (an emblem on a shield, a robot's screen) doesn't. Words you put in quotes in your request, such as a sign that says "Open", are allowed, and so are letters on a thing your words asked for (a shop sign, a book, a poster): that thing is found by its words, with no list of things that carry letters. Speech bubbles are added after drawing, so a drawn picture should have no letters at all.

## People and object count
Runs when you said how many people (or things such as cats, lanterns or dragons) should be in the picture. Any kind of thing can be counted: everyday ones by the object detector, anything else found by its words. Extra people fail, including a duplicate of your character in the background, except in a busy place (a market, a platform at rush hour, a cafeteria): there people in the background are wanted and the number counts the main people. Whether a place is busy comes from what your words mean, not from a list of words. Too few fails too, except in the cartoon style, where simplified figures are often missed by the detectors. Tiny specks in the far background don't count.

## Repeats in extended pictures
When a picture is made wider or taller, the new part must not copy something from the original (a second armchair beside the first, the same lamp twice). The things your words name are found in the original and in the new part; a thing in the new part that looks like the one such thing in the original, in shape and colour and close beside it, fails. A thing cut by the edge and completed is fine, and so are kinds the original already has several of.

## Prompt match
Compares the picture with your own words (not the style words Vyru adds) and fails pictures that don't look like what you asked for.

## Character match
Compares each character with their reference sheet: faces for realistic pictures, the whole character (hair, clothes, colours) for drawn styles. It runs once a character has a reference sheet in the library.

## When a picture fails
Vyru draws it again with a new seed and words aimed at what failed (for stray text: every sign blank; for blur: sharp focus; for extra people: no bystanders). It tries up to the number set in System → Settings → Automatic redraws (3 by default). The reason for every redraw is written to the technical log as check names only, never your words. Failed tries are drafts and are deleted.

## The review tray
If every try fails, the best one is kept and waits with the reasons in plain words: Home says how many pictures and how many videos are waiting ("1 video to look at"). Open them: videos play right there. Keep it keeps it as it is; Draw it again (Make it again for a video) makes it again from the same request, with your words on what's not right. You can still reject any picture you accepted earlier: Reject in the Library sends it back to the review tray.

## Pass marks
Realistic and drawn pictures measure differently, so each check has its own pass mark per style family. Vyru's own styles are known by name; a style of your own ("cinematic film still", "gouache") is placed by what its words mean. The marks were set from made-up test pictures during the build and are rechecked on a labelled set of made-up pictures after a model update. Tuned marks live in data\check_marks.json and replace the built-in ones without a code change.

## Where the checks run
The measuring models are small and run on the processor by default, so the card stays with ComfyUI between a drawing and its redraw. System → Settings → Checks run on can move them to the card; that is faster but shares the card's memory with ComfyUI. A check whose model isn't installed yet is skipped with a note, never failed. Nothing about the checks goes online.
