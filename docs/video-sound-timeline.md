# Videos, sound and voices

## Making a video (clips)
Animate turns a still into a clip of a few seconds with sound (MiniMax H3). Vyru looks at frames across the clip: if a face drifts, or someone appears who isn't in the picture, the clip is made again (once by default, setting Automatic video redraws). A clip that still fails is kept with a Review tag.
Carry on starts a new clip from the end of a video and joins the two. With people in the picture, the last frame is first brought back to the original look so faces stay the same over many clips; a scene with nobody in it is carried on as it is.
Long videos: describe the whole video and Gemma plans the shots; new shots are drawn, the rest carry on, and everything lands in a video in progress.
Smoothing adds in-between frames. It needs the frame-interpolation model (65.7 MB), which Models and updates fetches only after you approve it.

## Talking clips (lip sync)
Give a picture and a voice line: the character speaks it with the mouth in time. With LTX-2.3 the whole character moves and talks (heavy on 12 GB). The other way, best for cartoon shots, hears which of the nine classic mouth shapes each moment needs (Rhubarb Lip Sync), draws the character's mouth once in each shape (only the mouth may change) and puts the right mouth in every frame. Vyru then checks that the mouth really moves (against the face above it, so a swaying head doesn't count): if an LTX-2.3 clip keeps the mouth shut, it is kept with a Review tag and the clip is made again with mouth shapes.
In a video in progress, click a picture or clip in the video row and press Make the mouth follow the voice: the voice playing under it is used, and the talking clip takes the place of that part of the picture (one Undo puts it back).

## Voices and sound
Voice lines are spoken by Chatterbox, in the default voice or a voice saved from a sample. Sound effects come from Stable Audio 3 small. Subtitles from speech are written with faster-whisper. Everything runs on this PC.

## Videos
Videos opens on your videos in progress in the open project, with a New video card: describe it, use your clips (joined with short fades), or upload. Above the player: All my videos and New video. Say what to do in the bar — "join them", "15 seconds shorter", "carry on with the boat leaving", "add a title", "fade everything slowly": Gemma says what, Vyru does exactly where, and each request is one Undo (Redo brings it back). A vague request gets one question with choices; long jobs show a plan of the scenes and the time first. Clips are on the left (with Recently deleted at the bottom); the video row is under the player with + Voice, + Music, + Sound and + Text; other rows show only when used. Click a clip for its settings under the player: fades (none, short, long), moving the camera over a still, Bring it to life, Carry on, volume, Split, Remove. Clips linked together move together (Unlink to move one). A deleted clip leaves a named gap. + Voice: pick a voice you can listen to, type a line or paste a whole script — it's shown back as names and lines to check, then spoken, with subtitles from the same script. Vyru doesn't make music: + Music adds your own file, made quieter when someone speaks.

## Saving a video
Save video, with the shape as a picture: TV / computer, Phone or Square post. Subtitles on the video, or as a separate file that can be switched off. Saved videos land in the project, named after the video and its shape, and are never deleted by Vyru; saving the same shape again asks whether to replace it or keep both. More options: Make a shorter version (its own video in progress, linked to this one) and where the crop sits for other shapes.
