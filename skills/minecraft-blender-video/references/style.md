# Cinematography guide

Defaults that make blocky scenes look like film. Break them when the video calls for it.

## Camera
- **Eye height, level horizon.** `K.cam` reframes with lens shift, so vertical edges stay vertical. Blocky worlds are all
  straight lines, so tilt and wide-angle distortion show at once.
- **Lenses:** 35–50 mm for people, 18–28 mm for landscapes and builds. Never put a wide lens close to a face.
- **Subject size:** 30–50% of frame height for mediums. In vertical video go closer than feels natural.
- **Movement:** locked-off or a slow track. Save push-ins for key moments, and shake, tilt and whips (`mc/camfx.py`) for
  impacts and fights.
- **Depth of field:** f/2–2.8 on characters, f/5.6–8 when the build or landscape is the subject.

## Depth
Give each exterior three layers: something near the lens, the action, then houses, trees or hills receding into haze.
Add background life (`K.walker`, `K.chickens`). No single flat wall should fill more than a third of the frame.

## Light
- Low sun (`sunrise`, `sunset`), `dusk` and `night` look cinematic with little work. `day` suits comedy, tutorials and
  build showcases; keep the sun to one side so blocks get a lit face and a shaded face.
- Practical lights sell the scene: lanterns, torches, lit windows.
- Light the subject with `K.hero_light` (cool rim, warm fill). Under warm skies Steve's skin goes maroon without it.

## Editing
- Open on something already happening.
- Land the key action about 60% into the shot, then hold. An action right before the cut is invisible.
- Pick the pace for the format: 1–2 s per shot for shorts, 3–6 s for trailers and music videos, longer for showcases.
- Change shot size or angle clearly between consecutive shots of the same subject.

## On-screen text
Keep captions and UI off faces and inside the platform's safe area. Add them in your editor, not in Blender.
