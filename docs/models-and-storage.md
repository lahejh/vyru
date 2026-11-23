# Models, updates and storage

## Models and updates (System)
Shows each set of models Vyru uses and whether every file is in ComfyUI's model folder. Suggested models are listed with their size, licence and what they add; nothing is downloaded until you press Approve and download, and only while Internet use is on. A download is checked against its published checksum before it is used.
If a job needs a model that isn't there, it stops with a plain message pointing here.

## Cleanup and storage (System)
Shows free space and Vyru's own files. Working files older than a week (frames, previews, temporary renders) can be removed: Dry run first lists what would go, Clean up then removes it. Vyru warns when free space drops under the warning level in Settings. It suggests, and never deletes anything by itself.

## Backups (System → Storage)
Once a day, when nothing else runs, Vyru backs up what can't be made again: your projects, your library and its settings. Models, the cache, logs, check runs and exports are left out (they can be made or fetched again). Every file is stored once by its content, so a backup only costs the files that changed; old backups are thinned to 7 daily, 4 weekly and 6 monthly, under the size limit in Settings (20 GB by default; the oldest go first, the newest always stays). They stay on this PC: on a second disk inside the PC when there is one, never on a USB stick, network or cloud drive. Restore brings a backup back into a new folder, restored\<date>; nothing is overwritten.

## After ComfyUI updates itself
Vyru notices the new version, looks for every node it uses and draws one small made-up picture. A short report goes into logs\comfy-update-<date>.md and shows on System for a week; nothing is sent anywhere.

## Archiving or deleting a project
On the Project screen: Archive packs the project into one zip and hides it. Delete first shows exactly what would go (story, pictures, videos, drafts, exports). Library items other projects also use always stay; items only this project used are listed, and go only if you tick them.

## The tour
Help → Show me around walks through the screens. It also runs once the first time Vyru opens.
