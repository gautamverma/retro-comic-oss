# Approaches tried

What was tried for turning a retro Hindi comic into a video, what worked, what failed
and why. Read it before you change the approach.

Test material: one 4-page, 23-panel children's comic from the 1990s, with flat colors,
thick black panel borders and ink outlines, and Devanagari text in speech bubbles.

Goal: about 1-2 hours of human work per comic; recurring characters across many issues.

## Summary

| # | Approach | Result | Decision |
|---|---|---|---|
| 1 | GrabCut 2.5D parallax | Broken cutouts, color bleed, layers slipped | Failed |
| 2 | Page pan with one narrator | Worked; nothing moved; one voice | Superseded by A |
| 3 | AI image-to-video (two hosted models) | Art redrawn, poor quality | Failed |
| 4 | Puppet pipeline (scaffold) | Depended on character separation | Abandoned |
| A | Motion comic | Clean, faithful to the art, multi-voice | **Built (`retro_comic/`)** |
| B | AI layer separation (SAM2, LaMa) | Crops and cutouts good; backgrounds muddy; text erase failed | Partly kept |
| C | Cutout puppet | Cutting out and moving characters looked broken | Failed |
| D-J | Rig, lip sync, interpolation, vectorize, redraw, full generative video | Not built | Ruled out or deferred |

## Failed and superseded

**1. GrabCut 2.5D parallax.** OpenCV contour panel detection with a grid fallback, GrabCut
foreground, Telea inpainting, Ken Burns zoom with parallax.
- GrabCut uses color statistics; flat colors with black outlines give it too little to separate.
- Telea copies nearby pixels, so it pulled borders and the next panel's art into the background.
- Foreground and background got different transforms on zoom (a code defect).
- The grid fallback cut panels across borders on pages that are not a regular grid.

**2. Page pan with one narrator.** The camera pans across the page and stops on each panel
while one TTS voice reads. Worked, but nothing moved and one voice read every part.

**3. AI image-to-video.** One generated clip per panel with two hosted image-to-video models.
Both redrew the flat-color art and lost the style.

**4. Puppet pipeline.** Planned SAM2 separation, multi-voice TTS with lip-sync timing, head
bob and mouth shapes. It stalled on character separation.

## Comparison round (3 panels as the test set)

**A. Motion comic (built).** The original panel art; the camera eases toward each speaker's
head; action panels shake; panels crossfade; one voice per character.

**B. AI layer separation (partly kept).**
- Panel crops with OpenCV contours alone merged and split panels. **Working method (kept):**
  a vision model returns panel boxes and reading order; OpenCV snaps each edge to the strongest
  dark line nearby and steps inside the border. Clean on all 23 panels; repeat runs match at
  IoU 0.98-1.00.
- SAM2 cutouts prompted with the model's boxes and points were clean. The model named characters
  wrongly until the descriptions were made precise.
- LaMa background plates were muddy.
- Erasing bubble text, to show lines one at a time, failed with three methods: Otsu threshold
  (ghost text, missed colored bubbles), color distance from the bubble interior (erased
  background ink) and text-row detection with a black-hat filter (matched bushes). Bubbles stay
  as printed, and the camera keeps them in frame.
- The model gave 2 of 5 test bubbles the wrong speaker, so the human review stays.

**C. Cutout puppet (failed).** SAM2 cutouts over the LaMa plate; characters breathe and sway;
the speaker bobs with the voice level. A drawn mouth looked pasted on; stretching the printed
mouth was too small to see. Cutting characters out and moving them looked broken.

## Not built

| # | Approach | Why not |
|---|---|---|
| D | Part-rigged puppet (Live2D, Spine, Inochi2D) | Same cut-out look that C failed on; needs a GPU |
| E | AI talking-head lip sync | Faces only; simple comic faces may not track; GPU or hosted service |
| F | Image-to-video for action panels only | Not tested with current models |
| G | Image edit + interpolation | GPU or hosted service; possible later for action panels |
| H | Vectorize, then animate | Too much manual grouping per comic |
| I | Redraw in a 2D animation tool | Manual animation, not a pipeline |
| J | Comic as storyboard for full generative video | Loses the art and character consistency; highest cost |

## Series features

**Voices.** Giving a male character a female voice, to keep voices distinct, was wrong.
Every character now needs `gender` and `age`, and the voice comes from those. A series voice
is locked once and never changes. Polly has one male Hindi voice, so male characters differ
only by pitch steps.

**Identification** (39 head crops, labels checked by eye):
- The vision model with registry descriptions named 39 of 39 correctly.
- Titan image embeddings matched 36 of 39 against reference crops.
- Grouping unknown characters with embeddings failed at every threshold from 0.75 to 0.85: a
  disguised character and a minor character merged, or the disguises split. One vision-model
  call with a sheet of the crops grouped all 9 correctly.
- Design: the model's name decides; embeddings only raise review flags; the model groups
  unknown characters across issues, and a group seen in 2 or more issues is offered for promotion.
- Unknown faces scored 0.82-0.87 against a known character of the same type, so an unknown is
  suggested as a known character only at 0.90 or more.
- The reference crops came from the same comic, so accuracy on other issues is not measured.

**Pronunciation.** Polly's `<phoneme>` tag is not documented for Hindi, so the pipeline uses
respelling rules. The danda (।) must count as a word break, or rules before it do not match.

## Lessons

- Use a vision model to understand the page (panels, speakers, groups) and a deterministic
  method for exact pixels (border snap).
- For flat-color art, methods that redraw the art or cut it apart lowered quality. Camera,
  voices and sound gave the most value for the least risk.
- Keep the human review of speakers and text; it is the main human-time cost (20-40 minutes
  for 4-5 pages).
- Ask for each character's gender and age before picking a voice.
- Measure before you choose a method.
- Cache every paid call by its input, so a re-run costs only what changed.
