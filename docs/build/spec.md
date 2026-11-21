<!-- Copy of the approved spec (Doc artifact 2iJdvT7JA4TVzctVg2R7MV), kept here so every build session can read it. The Doc is the original. -->
# Vyru — full spec
·
## Status and how to approve
This is the full Vyru spec, for your approval. Nothing beyond the backup and Git history has been built, installed or downloaded.
Step 1 is done and the old program is removed (PC one, 21 Nov 2026):
- Removed at your request: Manhwa Studio 1.0, its 18 Nov copy, the old projects, the logs and the backup zip. Vyru is built as a new program.
- Kept: the local Git history in C:\Manhwa — code only, no story. The two old versions are tagged v1.0-nov18 and v1.0-baseline, so proven parts can be reused while building Vyru.
Changed after your review (21 Nov): Gemma guides you in every section and asks instead of guessing; no cloud option at all; the 3D screen starts from what you want to design; longer videos and one-button LoRA training are planned; Vyru is built in one go, with a full self-check, logs and a sign-off for every part.
How to approve: read it through, comment on any line you want changed, and answer the questions in the last section. A go-ahead on the spec starts the build. Downloads and installs still wait for your approval, from one list.
The clickable mockup of the main screens is here: Vyru — main screens mockup. Press Play on any screen and use the left rail to move between them.
## What Vyru is and the ground rules
Vyru is a private creative workshop that runs on each PC: images, comics, video, audio, 3D designs and anything that combines them, made from shared building blocks and templates. It replaces Manhwa Studio 1.0 as a new program, and the old comic pipeline is rebuilt as its first template.
Ground rules
- A workshop, not a conveyor belt. Every step is visible, editable and can be re-run from that point. Templates are starting points, never fixed paths.
- Fully local, no cloud at all. Runs on 127.0.0.1 only. No cloud or paid models of any kind, for pictures or for text: nothing leaves the PC. Each PC runs its own copy; nothing is shared or synced between PC one and HBL.
- Gemma guides, you decide. In every section you say what you want in your own words. Gemma asks about what you didn't say, and nothing starts until you agree.
- You approve first. Nothing downloads, installs or uses the GPU without your go-ahead. Heavy jobs (renders, videos, training) start only when you press Start or at a time you set, never while you are still working.
- Games come first. Vyru gives up the GPU when you start a game and waits.
- Everything can be remade. Every result keeps its prompt, seed, models and settings.
- Undo everywhere. Deleting anything except Vyru's own drafts needs a dry run and your OK.
- Easy for anyone. Simple mode is the default; advanced mode is one click away.
Not in scope: cloud or paid online models (decided against, not even as an option), syncing between PCs, access from the internet, user accounts.
## Architecture
Vyru is one local Python program with a web interface, built in five layers that all work through a single job queue. The outside programs it drives (Ollama, ComfyUI, Blender, SketchUp) stay separate and are reached only on this PC.
Only the engine room talks to the outside programs, which is how one GPU scheduler keeps them from clashing over the card.
Technology
- Program: Python 3.12+, kept inside Vyru's own folder. Manhwa Studio 1.0 used only Python's built-in parts; Vyru adds a few packages (image handling, a web server with live updates, measuring tools). Downloading them is on the approval list.
- Interface: a local web page served by Vyru, opened in its own app window. Live progress over a direct connection to the page, so previews appear while things draw.
- Data: one small database file for the library, jobs, recipes and search; the actual images, clips, audio and 3D files stay as normal files in folders.
- Outside programs: Ollama (Gemma), Comfy Desktop (ComfyUI), Blender run in the background without its window, SketchUp through a small Vyru add-on, and ffmpeg for video and audio assembly.
Folder layout (C:\Vyru)
| Folder | Holds |
| app\, web\ | Vyru's code and interface (in Git) |
| templates\, workflows\ | Templates and ComfyUI workflows (in Git) |
| addons\sketchup\ | The SketchUp add-on (in Git) |
| docs\ | Help and documentation, partly generated (in Git) |
| python\, tools\ | Private Python, ffmpeg and other helpers |
| data\ | The database |
| library\ | Characters, style kits, materials, places, voices, results |
| projects\ | Projects, with random folder names |
| cache\ | Drafts and temporary files (auto-cleaned) |
| backups\, logs\ | Backups before changes; technical logs |
Starting fresh
- Manhwa Studio 1.0 and its projects were deleted on 21 Nov 2026. Only the old code's Git history is kept, in C:\Manhwa.
- That folder becomes C:\Vyru when the build starts, and Vyru's code continues the same Git history. The page address stays 127.0.0.1:8790.
- Proven parts of the old code (GPU handover, the Ollama and ComfyUI connections, workflow reading, Gemma writing with memory) are reused where they fit; everything else is written new.
- Each PC detects its own hardware profile (PC one 12 GB, HBL 16 GB) and sizes jobs to it. HBL gets the same install later.
## Engine room
One queue runs every job, and one GPU scheduler decides who holds the card at any moment: Gemma, ComfyUI, Blender or nobody.
Jobs
- Every action becomes a job made of steps, with live progress, an estimated time, a log, and Stop, Pause and Resume.
- Progress is saved after each step, so a job survives a restart or a crash and carries on where it stopped.
- Jobs come in three weights. Light: Gemma text, small checks. Standard: single images and edits. Heavy: video, Blender renders, batches of many images. Heavy jobs never start by themselves; they wait for Start or for a time window you set.
GPU scheduler
- Keeps 1.0's handover: before ComfyUI draws, every Ollama model is unloaded and confirmed gone; before Gemma runs, ComfyUI frees its models; before Blender renders, both are freed.
- Before a job it compares the memory the job needs with what the card has free. If it won't fit, it says so and offers a lighter setting.
- When the queue is empty, everything is released so the PC is free.
Pause for games
- Vyru watches for games and other programs using the GPU. When one starts, it stops at the next safe point, frees the card and shows "Paused for game".
- When the game closes it resumes, or asks first (your setting). A Pause everything button and a hotkey work any time.
Watchdog
- Spots a step that has stopped moving, ComfyUI or Ollama going down, and out-of-memory errors.
- Tries once more with lighter settings; if that fails, it stops cleanly and explains the problem in plain words with a fix button (for example, "Comfy Desktop is closed — open it").
Temperature watch
- Vyru reads the GPU temperature during every job. If the card stays at 85 °C or more for about a minute, Vyru pauses at the next safe point and carries on once it is back under 75 °C. Short spikes are ignored, and the gap stops it switching on and off.
- These are starting values, not NVIDIA settings. NVIDIA only publishes a maximum: 90 °C for both cards, where the driver slows the card down to protect it (NVIDIA spec). Both numbers can be changed in Settings.
- The first real test session logs how hot the card actually runs on a long job, and the numbers are set from that.
- Every pause goes into the log and the morning summary. If the card keeps reaching the limit, Vyru says so, since that usually points to dust or poor airflow.
- Your Ollama Model Manager also watches temperature. The build checks what it does, so the two don't fight.
- The same watch runs on HBL.
Overnight runs
- Queue heavy jobs for a time window (for example 01:00–07:00). Vyru stops at the end of the window and leaves a morning summary: what finished, what failed and why, what waits for your review.
## Asset library
Everything reusable lives in one library shared by all projects on that PC, with characters as the main section. Every item can be dragged into any block that accepts it.
| Kind | What it holds | Used by |
| Character | Card (look, outfits, notes), reference sheet (turnaround, expressions), reference images, LoRA per model family, voice, favourite poses | Image, edit, video, audio, writing |
| Style kit | Model family, LoRAs, prompt words, settings, palette, sample images, quality pass marks | Image, edit, video |
| Material | Texture maps, real-world size, finish (matte, satin, honed, polished), source | 3D design, renders |
| Place or prop | Reference images, 3D model, layout, notes | Image, video, 3D design |
| Voice | Local voice model, samples, language | Audio, timeline |
| Pose or camera | Pose skeleton, depth map, lens and angle preset | Image, video, director panel |
| Result | Every image, clip, sound or model made | Everything |
What every item keeps: prompt, negative prompt, seed, model and version, LoRAs, workflow, settings, source images and the item it came from. That allows "Make again" and "Make variations" on anything.
Finding things: folders, tags, favourites, text search, and "find similar" by picture. Each item shows which projects use it.
Locking: a locked character or style kit can't be changed by accident; changes make a new version.
Making a character: describe it, Gemma drafts the card, Vyru draws four sheet options, you pick one, Vyru makes the full reference sheet, then optionally a LoRA and a voice. The reference sheet is used when drawing, not just the text card — the main fix over 1.0.
### Keeping characters and styles consistent
Vyru starts with the simplest method that works and keeps LoRAs for characters you use a lot.
| Method | Training needed | Best for |
| Reference images plus prompt words (default) | None | Most characters; uses the reference sheet and fixed words like "bald" |
| Face tool | None | A quick likeness from one photo; weaker on head and hair |
| Fix a spot | None | Correcting one picture, such as hair that shouldn't be there |
| LoRA | Yes, on HBL | Characters used again and again |
Matching a style you made before: pick a handful of frames you like from your own cartoon, video or pictures, and Vyru saves them as a style kit. Every new picture or shot then uses them as a reference, with no training, which also keeps the look when you carry on an older video. Characters in those frames can be saved to the library too. A very unusual style is harder to copy, so check the preview first; if you'll use the style a lot, train a style LoRA.
Make a LoRA, for a character or a style (one button in simple mode)
- Vyru picks the training images and writes the captions. For a character, traits that must never change, such as a bald head, are left out of the captions so the LoRA learns them as fixed. For a style, it takes many frames from your pictures or video.
- It packs a training set for HBL. You carry it over, since the PCs don't share anything.
- On HBL, Vyru imports the package and, when you press Start, runs AI Toolkit for you in the background: no browser page and no black windows. You follow the progress in Vyru; when training ends, Vyru closes AI Toolkit and frees the GPU. A setting lets you run AI Toolkit yourself instead. HBL's AI Toolkit setup is checked when this part is built.
- A short test training of a few minutes runs first, so mistakes show up before the long one.
- After training, Vyru draws a test grid, so you see straight away whether the character or style looks right. You then carry the finished LoRA back to PC one.
- Try again never just repeats. Vyru works out the likely cause (captions, strength, steps, wrong base model, negative prompt), changes that one thing and tells you what it changed. After three failed tries it stops and explains, instead of looping.
Moving between PCs: nothing syncs. You can export any item or project as a package file and import it on the other PC yourself.
## Building blocks
A building block does one job; any block's result can feed any block that accepts it, so the same parts make a comic, a video, a room render or something new. Models listed as installed are on PC one today; everything else needs your approval to download.
| Block | What it does | Runs on | Models |
| Writing | Stories, scripts, storyboards, with self-checking memory (from 1.0) | Ollama | Gemma, installed |
| Image | Text to image, with character references, poses, depth, and a box per character | ComfyUI | MOSS, Anima, NovaAnime XL with IP-Adapter and pose ControlNet, installed; a realistic model to add |
| Edit | Fix a spot, extend, upscale, remove background, restyle, swap outfit | ComfyUI | MOSS edit LoRA installed; upscaler and background removal needed |
| Video | Image to video, camera moves, first and last frame, multi-shot, extend, video to video, character replace, upscale, smoothing; longer videos as many short shots | ComfyUI | MiniMax H3 installed (slow on 12 GB); second video model and smoothing model suggested |
| Audio | Character voices, narration, sound effects; music from files you add (no music model, decided 21 Nov); lip sync later | Local models | None yet: voice is a gap |
| Timeline | Built-in editor for clips, voices, music, subtitles, transitions | Vyru, ffmpeg | ffmpeg needed |
| Assembly and export | Webtoon slices (800×1280 as now), comic pages, platform video presets, image sets, print PDF | Vyru, ffmpeg | — |
| 3D design | Build and edit any design in SketchUp; realistic renders and walkthroughs in Blender | SketchUp, Blender | Installed |
| Materials | Materials from a free library, from ComfyUI, or from your photo | Vyru, ComfyUI | Seamless-texture workflow needed |
| Quality check | Can follow any visual block (see Quality checks) | Vyru | Measuring models needed |
### 3D design
The 3D module handles any kind of design: furniture, cups and tableware, products, jewellery, props, signs, wall drawings, interiors, buildings, vehicles. It never assumes a house, and it never starts from a floor plan unless you bring one.
- Say what you want: tell Gemma in your own words. It works out the kind of design itself; you never have to pick a category.
- Start from anything: a description, a sketch, a photo, your own SketchUp model or a floor plan. The plan is just one option among these.
- Questions first: Gemma asks what's unclear (real sizes, units, shape, style, materials) with picture choices and You choose. Nothing is built until the sizes are confirmed, since a wrong size is costly.
- Build in SketchUp through the Vyru add-on. Parts are grouped and named, so they can be found later.
- Edit only what you ask for: "make the handle 5 mm thicker" changes that part and nothing else, with a before and after and undo.
- Render in Blender behind the scenes: realistic stills and turnaround or walkthrough videos as heavy jobs.
- Guide ComfyUI: Blender also outputs poses, depth and outlines, so ComfyUI can draw the design in any style that matches the 3D model.
The SketchUp versions on the PCs differ and are all older than 2024. The add-on checks which version it is running in and uses only what that version supports. Installing it into each SketchUp needs your approval; the exact versions are checked under Help > About SketchUp during the build.
### Materials
- Three sources: a free library (download needs approval), generated by ComfyUI, or a photo you upload of any material.
- From a photo: Vyru straightens it, removes shadows and lighting, makes it tile seamlessly, works out the surface maps, and asks the real-world size (for example one tile = 60 × 60 cm).
- Finish: each material has a finish setting — matte, satin, honed or polished — that sets how it reflects light in renders.
- Previewed on a wall, floor and sphere, then saved to the library for reuse in SketchUp and Blender.
### Timeline editor
- Tracks for video, images, voices, music, effects and subtitles. Trim, split, move, transitions, titles.
- Music dips automatically under voices. Subtitles come from the script, or from the voice track with a local speech model.
- Quick low-resolution preview while editing; the final render is a heavy job.
- Any clip can go back to its block for a redo, then returns to its place on the timeline.
### Longer videos and steady faces
- Local video models make clips of a few seconds. A longer video is planned as a series of short shots, joined on the timeline.
- A minute or two is a realistic start on the 12 GB card. Twenty minutes means hundreds of clips and several overnight runs.
- Faces drift when each clip only starts from the last frame of the one before. So every clip goes back to the original photo or reference sheet, the face check compares each clip with it and redoes any that drift, and a LoRA keeps faces steadier still.
- Your own photos, family pictures included, are handled like everything else: made and kept on the PC only.
### Writing, and novels you already have
- Bring your own novel: drop in Word, text or PDF files. Vyru splits them into chapters or episodes, and Gemma reads them once to build the story memory: characters, places and what has happened so far. You confirm the character list, then any chapter can become a comic or a video.
- Gemma writes too: new chapters, carrying on where yours stops, or help with a single scene or a tighter chapter. Its story memory is checked after each chapter, so earlier events aren't forgotten.
- Your lengths: you set words per chapter and panels per chapter as ranges, from a preset or by telling Gemma, and they apply to every chapter until you change them. Long chapters are written scene by scene.
- A chapter with dozens of panels is usually an overnight job on the 12 GB card.
## Templates and chaining
A template is a saved chain of blocks with sensible defaults and a few questions for you. Vyru starts with about 40, and any job you run can be saved as a new one.
What a template holds: the blocks and how they connect, default settings, the questions it asks, slots for library items ("main character", "style kit"), which checks run, and which models it needs with fallbacks.
Running one:
- Answer a short form, with pictures where possible.
- See the plan, and optionally a rough storyboard preview.
- Press Start. Each step shows up as it runs; change any step and re-run from there.
New ComfyUI models plug in: drop in a workflow saved in API format. Vyru reads it (as 1.0 already does: prompt, seed, size, image inputs, outputs), asks which block it belongs to, and offers it as an option there.
Launch set (about 40):
| Group | Templates |
| Comics | Webtoon chapter (the 1.0 pipeline), comic page, four-panel strip, single illustration with dialogue, cover |
| Characters | Character sheet, expression sheet, outfit set, turnaround, LoRA training set |
| Images | Poster, portrait in a style, scene from a description, product shot, background plate, restyle a photo, variations |
| Edits | Fix a spot, extend canvas, upscale for print, remove background, outfit swap |
| Video | Animate a still, character intro, camera move over a still, short scene from a storyboard, trailer from a chapter |
| Audio | Character voice lines, narration, sound effects pass |
| Writing | Novel chapters, import your own novel, episode script, storyboard from a script |
| 3D design | Room from a floor plan, furniture piece, product model, restyle a room render, walkthrough video, material from a photo |
| Export | Webtoon slices, vertical social video, landscape video, print PDF |
## Interface and screens
One main workspace — a big centre preview, two side panels you can hide, and one command bar — with a handful of screens around it. The mockup shows each screen.
Workspace layout
- Left rail: Home, Projects, Library, Templates, Queue, Models, Cleanup, Help, Settings.
- Centre: the big preview — an image, a clip, the 3D view or the timeline.
- Left panel: the project's steps, storyboard and contents.
- Right panel: settings for whatever is selected; the director panel lives here.
- Bottom: the command bar for talking to Gemma (type, or speak once a local speech model is approved), live progress and the to-do.
- Top: project name, Simple/Advanced switch, theme, and a GPU chip that always shows who holds the card and how hot it is.
How it feels
- Thumbnail pickers: models, styles, characters and poses are chosen by picture, not by file name.
- Drag and drop: a character onto a shot, an image onto the video block, a material onto a wall.
- Live previews while things draw; undo and a history list everywhere; dark and light themes; keyboard shortcuts.
- Simple mode shows template forms and a few picture choices. Advanced mode adds every setting, seeds, workflows and the chain editor.
Director panel: shot size, lens, camera angle, light (time of day, direction, mood), pose (from the library or drawn) and composition. Vyru turns these into prompt words plus pose and depth guides.
Storyboard previews: quick rough sketches before the full render. Optional per project, so you can switch them off where you don't want spoilers.
| Screen | What it's for |
| Home | Start something: command bar, templates, recent projects, to-dos across projects, system status |
| Project workspace | Make and refine: preview, steps and storyboard, settings and director panel |
| Library | Browse and manage characters, style kits, materials, places, voices, results |
| Character page | Card, reference sheet, LoRAs, voice, where it's used |
| Templates | Gallery; in advanced mode, the chain editor |
| Timeline | Edit clips, voices, music and subtitles into a finished video |
| 3D design | Say what to design, Gemma's questions, SketchUp/Blender view, parts, materials |
| Material maker | Photo to seamless material, step by step |
| Queue | Jobs, GPU holder, overnight window, pause for games |
| Models and updates | Installed, missing and suggested models; updates waiting for approval |
| Cleanup and storage | The four cleanup levels, budgets, dry run |
| Help | Tour, Gemma help assistant, docs |
| Settings | Connections, folders, hardware profile, privacy |
Later, after the main build: a live canvas, a connection to Open WebUI, and phone access over your private network.
## Gemma, your guide in every section
Gemma is your guide everywhere: images, video, audio, the timeline, 3D and writing. You say what you want in your own words; Gemma picks the right template, fills in only what you said, asks about the rest and shows the plan. Nothing starts until you say yes.
How Vyru stops Gemma guessing
- Every template lists what it needs, such as size, style or length. Gemma may fill in only what you actually said.
- Anything missing becomes a short question with picture choices to tap. Vyru checks that every gap was asked, so Gemma can't skip one.
- A You choose button on any question lets Gemma decide that part.
- A value Gemma suggests shows as Gemma's guess until you confirm it.
- Clear, small instructions just happen, with undo: "lower the music" lowers the music. Gemma asks only if it's unclear, such as the whole video or just the selected clip.
- More questions where a wrong guess is costly (real sizes in 3D, long renders); one or two quick ones for a quick picture. A setting chooses fewer or more questions.
Which model guides
- A dropdown picks the local guide model: Gemma by default, or another local model from your Ollama Model Manager.
- The build tests a few local models side by side on the same made-up tasks, so the choice rests on results.
- No cloud models, by decision: nothing you type or make leaves the PC.
| Role | What Gemma does |
| Guide | Turns your words into a plan in any section, asks about the gaps, waits for your yes |
| Prompt helper | Turns plain words into prompts tuned for each model family, and shows you the result |
| Storyboard planner | Breaks a script or idea into shots with size, angle and characters |
| Writer | Stories and scripts with self-checking memory |
| Story-side checker | Checks a picture fits the moment: right characters, mood, continuity |
| Help assistant | Answers questions from the docs, or does the task for you after a confirm |
| Error explainer | Rewrites technical failures in plain words with the fix |
Limits and safeguards
- Gemma's job is kept small: understand you, fill in the form, ask. The templates, questions and checks do the heavy lifting, so a 12B model is enough.
- It is never the only checker; measuring tools come first.
- Every action Gemma proposes goes through the same fixed list of actions as the buttons. An invented tool name (the known quirk) is caught and retried, never run.
- Everything Gemma does shows in the history and can be undone.
- Gemma gets only the doc sections relevant to each question, and Keep Alive stays at 0 so it frees the GPU after each reply.
## Help, guidance and documentation
Help is built into every screen and comes from one set of plain files in C:\Vyru\docs, which stay current because parts of them are generated from Vyru's own code and settings.
In the interface
- A first-run guided tour, and a "Show me around" button on each section.
- The Gemma help assistant: ask anything; it answers, or offers to do it.
- Next-step hints, for example "This character has no reference sheet yet — make one?"
- A tooltip on every control, and sample projects built with made-up characters.
- A to-do panel per project in three groups: done, still needed, waiting for your approval.
- Plain-language error messages, each with a fix button where a fix exists.
The documentation
- Plain text files: getting started, each screen, each block, each template, models, troubleshooting, privacy.
- Generated parts — the lists of blocks, templates, settings, models and actions — are rebuilt from the code on every start and update, so they can't go stale.
- The same files feed the help screens and Gemma. Gemma is given only the few sections that match each question.
- Docs are written alongside each part; every sign-off includes its help pages.
## Quality checks
Every image and video passes automatic checks in a fixed order — measuring tools, then Gemma, then you — and a failure is redrawn automatically up to a limit (default 3 tries) before it waits for you.
Gemma only sees pictures the measuring tools passed, and only pictures that still fail after three tries land in the review tray. You can still reject any accepted picture.
Prevention comes first: reference sheets and LoRAs when drawing, poses, one box per character, and locked style kits stop most failures before any check runs.
| Check | What it measures | Tool (download needs approval) |
| Character match | Face and look against the character's reference sheet | Face-matching model, with an anime-friendly option |
| Prompt match | How well the picture fits what was asked | Image–text matching model |
| Stray text | Letters where none should be (outside bubbles) | Text-reading (OCR) model |
| People and object count | Right number of people and key objects in the shot | Object detector |
| Blur | Sharpness | Simple measure, no model |
Added later: hands and anatomy, near-duplicates, match to the style kit, and for video: flicker, face drift across frames, motion smoothness, audio sync.
How it runs
- Cheap measures run first. Gemma only sees pictures that passed them, and checks the story side.
- Pass marks are tuned per style, since realistic and anime faces measure differently. They are set from test sessions with made-up characters.
- Each redraw changes the seed and strengthens the references; the reason is logged.
- Anything still failing goes to a review tray with the reason, for you to accept, redo or fix by hand.
- Video: a short low-resolution preview is checked before the full render starts, then frames are sampled from the full clip.
- Model licences are checked when choosing each tool; some face models allow private use only, which fits Vyru.
## Cleanup and storage
Cleanup runs at four levels. Only Vyru's own drafts and temporary files are removed automatically; anything else needs a dry run and your OK.
| Level | What it covers | Who acts |
| 1. GPU and memory | Models unloaded between jobs, ComfyUI freed, stuck jobs caught by the watchdog | Automatic |
| 2. Working files | Drafts deleted once a result is accepted; ComfyUI's own copies deleted after saving (as now); old versions kept as a recipe (prompt, seed, settings) so they can be remade; preview cache trimmed | Automatic, with settings |
| 3. System advisor | Finds big unused or duplicate models, old ComfyUI outputs, leftover caches and Docker images; shows the space each would free | Suggests only — never deletes models or programs |
| 4. Projects | Archive a project (finished files and recipes in one zip), or delete it fully: story, pictures, videos, drafts and exports. Shared library items stay; for items used only in that project, Vyru asks whether to delete them too | You, after a dry run |
Storage limits
- A storage budget per project and in total, with the current use shown in Settings and the status bar.
- A warning when free space on the drive runs low (default: under 50 GB).
- Every cleanup that removes more than drafts starts as a dry run listing what would go and the space it frees.
- A delete is a normal Windows delete, not a secure wipe.
## Models and updates
Vyru manages ComfyUI's models: before every job it checks that the models and nodes it needs are there, and it never downloads, installs or updates without your approval. Ollama models stay with your own Ollama Model Manager; Vyru only reads which ones exist.
Before each job
- Check the needed models and custom nodes are installed, and that the job fits this PC's card.
- If something is missing, say so plainly and offer an installed alternative, or a download showing the file, size and source.
- After approval: download into the right ComfyUI folder, verify the file, test-load it, then continue the job.
Model list: every model has its purpose (what it's good for), size, card memory needed, files and folders, source, licence, and which blocks and templates use it. Fit is shown per PC: 12 GB on PC one, 16 GB on HBL.
Scheduled checks (default weekly)
- Looks for updates to ComfyUI, its nodes and models, and for useful new models: what each is good for, its size and whether it fits 12 GB.
- Results wait in Models and updates for your approval. This check and approved downloads are Vyru's only internet use, and both can be switched off.
Updating safely
- Never during a job.
- Back up first (a Git commit plus copies of changed workflows and settings).
- Test with a quick made-up-character job, and roll back automatically if it breaks.
Already suggested, not approved: ComfyUI 0.46.2, Anima Aesthetic v1.1, a second video model, one realistic model, an upscaler and a local voice model. Each gets its size and 12 GB fit checked before it is offered.
## Privacy and safety
Vyru keeps every privacy rule of Manhwa Studio 1.0 and adds a few.
- Only this PC can open it: the page answers on 127.0.0.1 and refuses requests coming from other sites. Phone access, if you want it later, goes over your private network only, switched on by you, with a PIN.
- No telemetry and no cloud models, by decision. Nothing you type or make leaves the PC, family photos included. The internet is used only for approved downloads and the update check, both of which can be turned off.
- Logs hold no story: technical logs keep times, counts and error codes, never story text or prompts. Recipes live with each item in the library, not in logs.
- No traces left elsewhere: project folders have random names; ComfyUI's own copies are deleted after saving; the browser is told not to cache.
- Each PC is separate. Packages move between PCs only when you export and import them.
- Git holds code only. Projects, the library and outputs never go into Git.
- Backups before every change: before each update and before the build starts, with Git tags to roll back to.
- During the build: tests use made-up characters and stories only. Your story text, story memory and panels are never opened by me; you test real projects yourself.
## How it's built and checked
Vyru is built in one go from one design, not in phases. Every part gets automatic tests written alongside it, one self-check runs them all and writes a plain log, and each part is signed off only once it is tested and checked.
Against drift
- One design: this spec is the rulebook. The build is checked against it, and it changes only with your OK.
- The whole skeleton first: the shared parts for every section are laid down before any feature is filled in, so nothing gets rebuilt later.
- Tests that stay: every test reruns after every change, so a break shows up at once.
What gets checked, part by part
| Part | Checked without the GPU | Real check (made-up characters) | Needs your OK for |
| Engine room and interface | Queue, GPU handover, pause for games, temperature watch, undo, themes | A test image draws; Pause, Stop and game pause work; card temperature logged on a long job to set the pause points | Python packages; renaming the folder |
| Gemma guide | Every template's needs list, ask instead of guess, Gemma's guess marks | Real Gemma on made-up requests; a few local models compared | — |
| Library and characters | Recipes, search, locking, packages, style kits from frames | A made-up character sheet reused in different pictures | — |
| Image, edit and templates | Every template runs end to end | Spot fix, upscale, background removal, director panel | Upscaler and background-removal models |
| Quality checks | Each check on prepared good and bad pictures | Bad pictures caught and redrawn | Measuring models |
| Writing and comics | Novel import, chapter lengths, story memory | A made-up short chapter to webtoon slices | — |
| Video | Shot planning, long-video splitting, carrying on a video | A still animated, a clip carried on, faces checked across clips | Optional second video model |
| Audio and timeline | Edits, music under voices, subtitles, export presets | A short clip with voices, music and subtitles | Voice and speech models; ffmpeg |
| 3D design and materials | Add-on commands against a stand-in SketchUp | A made-up design built, one part edited, rendered; a material from a photo | Add-on in each SketchUp; free material library |
| LoRA | Image picking, captions, package, retry logic | Test training and test grid, on HBL once Vyru is there | — |
| Models, cleanup, help | Model checks, dry runs, generated docs | A missing model handled end to end; a dry-run cleanup; the tour | Update check switched on |
Once PC one is signed off, the same install goes onto HBL, including running AI Toolkit automatically. Until then, LoRA packages are trained in AI Toolkit by hand. Docs and help are written alongside each part.
Self-check, logs and sign-off
- One self-check runs every test and writes a plain log: what passed, what failed and why. It runs after every change, and later from the System screen too.
- No GPU for most tests: stand-in versions of Ollama, ComfyUI, Blender, SketchUp and AI Toolkit replace the real ones.
- Real test sessions on the GPU use made-up characters only, in realistic, manhwa, anime, cartoon and painted styles. They run while you're not gaming; the pause for games stays on.
- I check every result: I look at every test picture, video and log. For each one I note what Vyru and Gemma chose, what I would have chosen and where they differ, then fix the gaps and run it again.
- Sign-off: a part is signed off only when its automatic tests and its real check both pass. The sign-off list, with the logs behind it, is kept in Vyru's docs.
- Limits: tests catch broken code, not ugly results. Looks are judged in the real sessions, and by you on your own projects.
- Privacy during the build: this comparing happens only while building, only with made-up material. Your photos, stories and family pictures are never used, and the finished Vyru sends nothing anywhere.
- Approvals: before the build starts you get one list of every download and install, with file, size and source. Nothing on it is fetched until you approve it.
- Safety net: a backup and a Git tag before the build starts, and a Git commit for every working step, so anything can be rolled back.
## Risks
The biggest risks are slow video on a 12 GB card and a screen that gets cluttered as features arrive; both have a plan.
| Risk | What it would cause | What Vyru does about it |
| Video is slow on 12 GB | Long renders that clash with gaming | Preview before full render, overnight window, lighter draft settings, pause for games |
| Long videos drift | Faces change over many clips | Every clip anchored to the original reference, face check redoes drifting clips, start with a minute or two |
| Gemma is a small model | Wrong plans or guesses | Small job only (understand, fill, ask); templates and checks do the rest; local models compared during the build |
| Gemma can't be the only checker | Mistakes slip through | Measuring tools first, Gemma second, you decide last |
| LoRA retries waste evenings | Hours lost | Short test training first, each retry changes one diagnosed thing, stops after three tries and explains |
| Screens get cluttered | Hard to use | Simple mode by default, hideable panels, mockup approved before building, every part checked before sign-off |
| Disk fills up | Slow PC, failed jobs | Budgets, automatic draft cleanup, recipes instead of old versions, low-space warning |
| SketchUp versions differ and are old | Add-on fails in one version | Version check, only shared features used, tested in each installed version |
| An update breaks a model or node | Jobs fail | Backup, test job, automatic rollback, never mid-job |
| The project is large | Slow progress | One design built in one go, skeleton first; every test reruns after each change; each part signed off |
| Measuring-model licences | Some are private-use only | Fine for private use; licence checked when choosing |
| The two PCs drift apart | Different versions behave differently | Version shown in Settings, same installer, packages for moving items |
## Decisions needed from you
These are the open choices; each has my suggested default, which I'll use unless you say otherwise.
| # | Question | Suggested default |
| 1 | Is the spec approved, or what should change? | — |
| 2 | Is the mockup's layout the right direction? | — |
| 3 | When should C:\Manhwa (now only the Git history) become C:\Vyru? | When the build starts |
| 4 | Where should character LoRAs be trained, given the PCs don't sync? | Export a training package to HBL by hand, import the LoRA back |
| 5 | Speaking to the command bar needs a local speech model. When? | With the other audio models, on the approval list |
| 6 | Phone access later, over your private network? | Plan for it, build after sign-off |
| 7 | Update check frequency and overnight window | Weekly; 01:00–07:00 |
| 8 | Approve the downloads from one list, or one at a time? | One list, shown before the build starts |
