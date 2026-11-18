Put your ComfyUI workflow here, saved in API format.

How to get it:
1. Open Comfy Desktop and load the workflow that already makes good pictures (your MOSS-Image one).
2. Workflow menu > Export (API). Save it in this folder, e.g. moss.json
3. In Manhwa Studio > Settings, pick it under Workflow and press Save.

Shortcut: the workflow Open WebUI uses is already in API format.
Open WebUI > Admin Panel > Settings > Images > ComfyUI Workflow: copy the text into a new file here.

The program finds the prompt box, seed and picture size by itself.
If Settings says it cannot find the prompt box, type %%PROMPT%% into the prompt box in ComfyUI and export again
(and %%NEGATIVE%% into the negative box, if the workflow has one).

Later you can add a second file for the Anima models and pick it per project.
