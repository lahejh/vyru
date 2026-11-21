# Build sign-off list

A part is signed off only when its automatic tests and its real check both pass. Real checks run on PC one's GPU with made-up characters only, while the card isn't needed for games. The self-check log behind each line is in `logs\`.

| Part | Automatic tests | Real check | Signed off |
| --- | --- | --- | --- |
| Skeleton: folders, settings, database, logs, live updates | pass | waiting for PC one | no |
| Engine room: queue, GPU handover, pause for games, temperature watch, watchdog, overnight window | pass | waiting for PC one (first long job sets the temperature points) | no |
| Interface shell: rail, top bar, Home, Queue, Templates, Library, System, Help | pass | waiting for PC one | no |
| Gemma guide: needs lists, ask instead of guess, Gemma's guess, You choose, fixed actions | pass | waiting for PC one (real Gemma, local models compared) | no |
| Library and characters | core passes; sheets and LoRA flow not built | — | no |
| Image, edit and templates | draw (MOSS), upscale and background removal pass; fix a spot, extend, restyle, outfit swap not built | RealCheck.bat waiting to run | no |
| Quality checks | not built | — | no |
| Writing and comics | webtoon slices (800×1280, 1.0's gaps) pass; writing with memory, novel import, storyboard not built | — | no |
| Video | not built | — | no |
| Audio and timeline | not built | — | no |
| 3D design and materials | SketchUp protocol and stand-in pass; add-on not built | — | no |
| LoRA | AI Toolkit runner and stand-in pass; packaging not built | — | no |
| Models, cleanup, help | setup, approved downloads, node and model checks, generated docs pass; cleanup not built | Setup.bat run on PC one | no |
