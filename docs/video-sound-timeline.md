# Video, sound and the timeline

## Making a video (clips)
Animate turns a still into a clip of a few seconds with sound (MiniMax H3). Vyru looks at frames across the clip: if a face drifts, or someone appears who isn't in the picture, the clip is made again (once by default, setting Automatic video redraws). A clip that still fails is kept with a Review tag.
Carry on starts a new clip from the end of a video and joins the two. With people in the picture, the last frame is first brought back to the original look so faces stay the same over many clips; a scene with nobody in it is carried on as it is.
Long videos: describe the whole video and Gemma plans the shots; new shots are drawn, the rest carry on, and everything lands on a timeline.
Smoothing adds in-between frames. It needs the frame-interpolation model (65.7 MB), which Models and updates fetches only after you approve it.

## Talking clips (lip sync)
Give a picture and a voice line: the character speaks it with the mouth in time. With LTX-2.3 the whole character moves and talks (heavy on 12 GB). The other way, best for cartoon shots, hears which of the nine classic mouth shapes each moment needs (Rhubarb Lip Sync), draws the character's mouth once in each shape (only the mouth may change) and puts the right mouth in every frame. Vyru then checks that the mouth really moves (against the face above it, so a swaying head doesn't count): if an LTX-2.3 clip keeps the mouth shut, it is kept with a Review tag and the clip is made again with mouth shapes.
On the timeline, select a picture or clip on the video track and press Make the mouth follow the voice: the voice playing under it is used, and the talking clip takes the place of that part of the picture (one Undo puts it back).

## Voices and sound
Voice lines are spoken by Chatterbox, in the default voice or a voice saved from a sample. Sound effects come from Stable Audio 3 small. Subtitles from speech are written with faster-whisper. Everything runs on this PC.

## The timeline
Tracks for video and pictures, voices, music, sound effects, subtitles and titles. Add things from the Library or your own files, drag clips to move them and their edges to trim, split, undo. Preview makes a quick low-size version; Render makes the final file in landscape 1920×1080, vertical 1080×1920 or square. Music is lowered automatically under voices.
