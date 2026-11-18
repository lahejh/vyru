MANHWA STUDIO  -  version 1.0
=============================

A private program on your own PC. You give it an idea, Gemma writes the novel
chapter by chapter, and ComfyUI turns each chapter into a vertical webtoon strip
with speech bubbles. It opens as a page in its own window at http://127.0.0.1:8790.
Only this PC can open it. Nothing goes to the internet.

It uses what is already on the PC:
  - Ollama with your Gemma model
  - Comfy Desktop (ComfyUI) with the MOSS-Image workflow
No extra programs are needed apart from a small Python (step 2).


INSTALL  (nothing here uses the graphics card)
-------
1. Unzip so the folder is C:\Manhwa
   You should see C:\Manhwa\start.bat, C:\Manhwa\app, C:\Manhwa\workflows

2. Python, kept inside the folder (nothing is installed into Windows):
   python.org > Downloads > Windows > "Windows embeddable package (64-bit)", Python 3.12 or newer.
   Unzip it into C:\Manhwa\python  so that  C:\Manhwa\python\python.exe  exists.
   (If Python is already installed with the "py" launcher, start.bat uses that instead.)

3. Workflow: export your working MOSS workflow from ComfyUI in API format into
   C:\Manhwa\workflows  (see the README.txt inside that folder).

4. Double-click C:\Manhwa\start.bat. A black window opens (keep it open) and the page opens.
   For a desktop icon: right-click start.bat > Show more options > Send to > Desktop.

5. In the page: Settings > pick your Gemma model and the workflow > Save settings.
   The check on the right should show Ollama and ComfyUI as "running",
   the workflow as "usable" and "Can delete ComfyUI's copies".
   Press "Draw a test image". This is the first time the graphics card is used.

Keep Comfy Desktop open while drawing. Ollama runs in the background anyway.


HOW YOU USE IT
--------------
1. Projects > New project.
2. Setup:
   - Story: your premise, writing rules (e.g. how long fights are), total chapters
     (or empty for open-ended), words per chapter, panels per chapter, chapters per batch.
   - Art style: pick a preset or write your own, "Test this style", then Lock style.
   - Story guide: leave empty (Gemma drafts it) or press "Draft with Gemma" and edit it.
   - Main characters: name + your notes > "Draft cards with Gemma" >
     "Draw 4 model sheet options" > click the one you like. Tick "Lock look".
3. Write & draw > "Write next chapters" (e.g. 10 or 20) and walk away.
   Gemma plans the arc, writes each chapter scene by scene, then updates and
   double-checks the story memory itself. You don't have to read anything.
4. "Make manhwa" (you can press it straight away: it waits until writing is done).
   Gemma writes the panel scripts, leaves the GPU, ComfyUI draws every panel,
   then Gemma looks at each panel and redraws ones with text in them or that don't match.
5. Read: the finished strips. Tick "Edit" to drag bubbles, double-click a bubble to change
   its words, redo a panel (or redo with a note), or flip between versions.
   "Save as images" saves 800 x 1280 slices into the chapter's export folder.
6. Next batch: "Write next chapters" again. It carries on from the story memory.
7. Story (spoilers) tab: the arc plan, summaries, characters now, plot threads and the
   full novel text, plus Rewind (delete chapters after a point and restore the memory).

Stop button: stops after the current step. Nothing is lost; press the same button again
to carry on where it stopped.


THE GRAPHICS CARD
-----------------
Only one of Gemma or ComfyUI holds the GPU at a time. Before ComfyUI draws, the program
unloads every Ollama model (also one Open WebUI loaded) and checks it is gone. Before Gemma
runs, it tells ComfyUI to free its models. When there is nothing left to do, both are
released, so the PC is free for games.
If the 12 GB card runs out of memory with Gemma, lower "Context size" in Settings to 12288.


PRIVACY
-------
- The page only answers on 127.0.0.1 and refuses requests from other sites.
- logs\technical.log holds only times, counts and error codes. Never story text.
- ComfyUI's own copy of every picture is deleted right after the program saves it.
- The browser is told not to cache anything.
- Project folders have random names (projects\p3f9a...), not story titles.
- "Delete this project" (end of Setup) removes the whole project folder: story, memory,
  pictures and exports. It is a normal Windows delete, not a secure wipe.


NOT IN THIS VERSION YET
-----------------------
- Animation (shots, voices, video): next stage, once the strips look right.
- Character LoRAs: the model sheet you pick is kept for training one later.
  For now faces are kept consistent by the fixed appearance cards.
- A rough storyboard check before drawing (left out so you're not spoiled).


SECOND PC (HBL)
---------------
Install the same way on HBL. Each PC keeps its own projects; nothing is shared.


REMOVE
------
Close the black window, then delete C:\Manhwa.
