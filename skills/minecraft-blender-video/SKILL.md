---
name: minecraft-blender-video
description: Make Minecraft videos and renders in Blender from code, with real game blocks, structures, player skins and mobs. Works for any kind of video (story shorts, skits, fights, trailers, music videos, build showcases, time-lapses, explainers, thumbnails) in any aspect ratio. Use for any request to animate, film or render something Minecraft in Blender.
---

# Minecraft videos in Blender

Every set and every shot is a small Python file. Blender runs headless: you write code, render small draft stills, look
at them, fix, then render the final frames.

## 1. Agree on the video

Find out what isn't clear from the request, and pick sensible defaults for the rest:
- **Kind and length.** Story, skit, fight, trailer, showcase, time-lapse, single image…
- **Format.** Vertical 1080×1920 for Shorts/Reels/TikTok, 1920×1080 for YouTube. Renders are 30 fps.
- **Place.** A vanilla village, the user's own build (an `.nbt` from a Structure Block), or something you build in code.
- **Cast.** Steve, Alex or the user's own skin PNG; villagers, golems, illagers, creepers…
- **Mood.** Pick a look: `day`, `sunset`, `night`…

Then write a shot list: one line per shot with what happens, the shot size, the look and the length. Show it to the
user before building if the video is more than a few shots. Don't apply the story style of the reference frames unless
the user wants it.

## 2. Setup (once per machine)

Needs Blender 4.2 LTS, Python 3 with Pillow, and ffmpeg. The game files are Mojang's and the rigs are MCprep's: each user
extracts their own copy, and they must never be committed or shared.

```bash
export MC_ASSETS=~/minecraft-assets BLENDER=blender        # BLENDER: path to the binary if it isn't on PATH
mkdir -p $MC_ASSETS/jar $MC_ASSETS/mcprep
unzip -q ~/.minecraft/versions/<version>/<version>.jar -d $MC_ASSETS/jar     # Java Edition client jar
unzip -q MCprep_addon_<version>.zip -d $MC_ASSETS/mcprep    # github.com/Moo-Ack-Productions/MCprep/releases
```

## 3. Start a project

```bash
cp -r <this skill's folder>/template my-video && cd my-video
python3 blender/tools/make_skins.py                                              # villager skins
$BLENDER -b --factory-startup --python blender/build_set.py -- village           # and again with: meadow
$BLENDER -b --factory-startup --python blender/run.py -- s01 --pct 30 --samples 8 --out drafts/s01
```

The last command writes three stills of Steve walking up a village street. Set the size and default set in
`project.json`. The example shots in `blender/shots/example.py` are a walk, a creeper explosion and a build time-lapse:
copy from them, then delete them.

## 4. Make the video

1. **Set:** write `blender/sets/<name>.py` or use `village` / `meadow`. See `references/sets.md`.
2. **Shots:** one function per shot in any file in `blender/shots/`:
   ```python
   from mc import cast as C, fx, rigs, shot as S
   from shots import kit as K
   from shots.kit import M, at, off

   def s01(ctx):
       N = ctx['N']                                             # length in frames
       K.open(ctx, look='sunset', set='village')                # always first
       a, b = (0.5, 1, 4), (0.5, 1, 9)                          # Minecraft x, y, z; feet stand at y=1
       cam = K.cam([(0, (1.4, 2.4, 7.4), (0.5, 2, 4)),          # (frame, camera position, aim point)
                    (N - 1, (1.4, 2.4, 12.4), (0.5, 2, 9))], lens=35)
       hero = C.steve(M(a), K.yaw_to(a, b), item='sword', skin='alex')
       C.walk(hero, [M(a), M(b)], 0, N)
       K.hero_light(hero, cam, height=1.8)
       K.check_cam(cam, [0, N // 2, N - 1])                     # prints what blocks the lens, if anything
   ```
   `M()` converts Minecraft coordinates to Blender's; cast and FX functions take Blender coordinates. Characters,
   actions, items and effects are listed in `references/cast.md`.
3. **Edit list:** put each shot's start time in `blender/edl.py`, then run `python3 blender/edl.py`. If there's narration
   or music, record it first and cut to its timing.
4. **Drafts:** render 3 stills per shot at `--pct 30 --samples 8`, then
   `python3 blender/tools/contact_sheet.py drafts sheet.jpg`. **Look at the sheet** and compare it with
   `references/examples/` for light, depth and subject size. Fix before going on; drafts take seconds and finals take hours.
5. **Final frames:** `tools/render_all.sh 100 24` renders every shot and skips finished ones. To redo a shot or a
   bad frame, delete `blender/frames/<shot>` or that one image and run it again.
6. **Join:** `python3 tools/find_glitch_frames.py`, then `python3 tools/stitch_plate.py` writes a silent `video.mp4`. Add
   voice, music, sound effects and text in any editor, or with ffmpeg or Remotion.

For a single image or thumbnail, write one shot and render one frame: `run.py -- thumb --frames 0 --pct 100 --samples 64`.

## 5. Read when needed

- `references/style.md`: camera, light, depth and editing defaults. Read it before designing shots.
- `references/sets.md`: building places, importing your own builds, looks.
- `references/cast.md`: characters, acting, items, fights, effects.
- `references/examples/`: finished frames as the quality bar.
- `references/styles/village-lore.md`: an optional ready-made style for "In this village…" story shorts.

## 6. Common problems

- **Subject hidden or cut off:** run `K.check_cam`, and plan with `blender/tools/blockmap.py`. Tall grass at the lens isn't caught by
  the check, so look at the draft.
- **Villager face missing:** their faces are flat. Turn them toward the camera with `K.cheat`.
- **Arms don't move:** villagers, illagers and golems use IK. Key the `*.IK` bones' location, not the arm rotation.
- **Dark or maroon skin at sunset:** add `K.hero_light` or `K.face_fill`.
- **Sword looks like a thin line:** turn the player about 3/4 to the camera.
- **Magenta blocks:** a texture is missing. Check `MC_ASSETS`, then rebuild the set.
- **Slow renders:** `export MC_SUBSURF=1 MC_SHADOW_DIST=6`.

Videos must follow the Minecraft Usage Guidelines (https://www.minecraft.net/usage-guidelines). Don't use the official
soundtrack without a licence.
