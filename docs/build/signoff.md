# Build sign-off list

A part is signed off only when its automatic tests and its real check both pass. Real checks run on PC one's GPU with made-up characters only, while the card isn't needed for games. The self-check log behind each line is in `logs\`.

| Part | Automatic tests | Real check | Signed off |
| --- | --- | --- | --- |
| Skeleton: folders, settings, database, logs, live updates | pass | waiting for PC one | no |
| Engine room: queue, GPU handover, pause for games, temperature watch, watchdog, overnight window | pass (133 on Windows) | 21 Nov: pictures draw, handover, Pause everything mid-picture all pass; heat check 20 pictures/331 s peaked 74 °C → pause 80 °C / resume 70 °C. Still to do: a real game started during a job, Stop | no |
| Interface shell: rail, top bar, Home, Queue, Templates, Library, System, Help | pass | waiting for PC one | no |
| Gemma guide: needs lists, ask instead of guess, Gemma's guess, You choose, fixed actions | pass | 21 Nov: real Gemma made a correct plan from made-up words in 15 s and freed the card. Still to do: compare a few local models | no |
| Library and characters | core passes; sheets and LoRA flow not built | — | no |
| Image, edit and templates | draw (MOSS), upscale and background removal pass; fix a spot, extend, restyle, outfit swap not built | 21 Nov: 7 made-up pictures in 5 styles all match their requests; upscale and cut-out pass. MOSS letters neon signs (lanterns fixed by the negative prompt) — the stray-text check will redraw these | draw, upscale, cut-out: yes |
| Quality checks | not built | — | no |
| Writing and comics | webtoon slices (800×1280, 1.0's gaps) pass; writing with memory, novel import, storyboard not built | — | no |
| Video | not built | — | no |
| Audio and timeline | not built | — | no |
| 3D design and materials | SketchUp protocol and stand-in pass; add-on not built | — | no |
| LoRA | AI Toolkit runner and stand-in pass; packaging not built | — | no |
| Models, cleanup, help | setup, approved downloads, node and model checks, generated docs pass; cleanup not built | Setup.bat run on PC one | no |
