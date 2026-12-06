# Cast: characters, props, FX

Modules: `mc/cast.py` (characters + acting), `mc/props.py` (items/props), `mc/fx.py` (FX additions), `mc/rigs.py`
(low-level rigs). Test that rigs load with the `lineup` example shot.

## Conventions
- Blender coords (`shot.mc()` converts MC). Every character faces **-y at yaw 0**; `pos` = feet; yaw in degrees.
- Frames are plate frames at 30 fps. Helpers key and return the rig; "arriving at f" = the pose lands on f.
- Bone offsets are in the rig's **armature space** (front -y, up +z, native units) via `rigs.key_loc/key_rot`:
  +x rotation tips a bone forward (look down / bend over), +z rotation = yaw toward +x.
- Leg/arm bone rotation does nothing on villager/illager/golem/ravager (IK): move the IK targets
  (`LeftArm.IK`, `RightLeg.IK`, `Arm-R:IK`, `Leg-L:IK`, `IK l front`, ...).
- Skins: `cache/skins` (tools/make_skins.py). SUBSURF capped at 1.

## Shared (cast)
`hurt(rig, f, frames=8, amount=None)` red damage flash (0.6; golem 0.3) (per object, works on clones) ·
`get_hit(rig, f, back=0.12, frames=8)` flash + recoil · `hold_item(rig, name, bone, offset, rot, size)` ·
`bone_world(rig, bone, f=None, tail=True)` · `look_at(rig, target, f, frames=None, amount=1, limit=1.2)` ·
`launch(target, f, height=7, frames=None, drift=(0,0,0), spin=0)` ballistic toss of a rig/object.

## Iron golem (~2.75 m)
- `iron_golem(pos=None, yaw=0, f=0, scale=0.95, rest=True)`: rest=False skips the frame-f placement/arm keys; a
  `golem_fall` ending before f removes them anyway (pre-roll falls hold).
- `crack(g, stage, f, glow=6.0)`: 'base'|'low'|'medium'|'high' (or 0..3), constant keys, both directions;
  'high' adds a faint warm emission through the cracks. Key `crack(g,'base',0)` first.
- `golem_hand(g, name='poppy', f_on, f_off, side='R')` · `golem_walk(g, pts, f0, f1, period=40, stride=0.55)` (clank)
  · `golem_idle(g, f0, f1)`
- `golem_offer(g, f, frames=14, side='R', low=False, bend=0.22, hold=None, item='poppy')` / `golem_lower(g, f, frames=12)`
- `golem_fling(g, f, target=None, height=7, both=True)` arms whip up, target launched at f
- `golem_punch(g, f, side='R', recoil=10)`
- `golem_fall(g, f0, f1, over=None, yaw=None, lift=0, body_lift=0.33, side=0.8)`: ends fully prone (90 deg, resting
  on his front). With `over` (e.g. `comp.rim()`) he lies beside it, the point under his right arm, arm draped on top. `golem_get_up(g, f0, f1, stand=None)` · `hand_twitch(g, f, side='R')`
- `nametag_anchor(g)` -> `(g, 'Head', (0,0,0.5))`

## Villagers
- `villager(kind, pos=None, yaw=0, f=0)`: plains | farmer | fletcher | priest (cleric) | librarian |
  kid (baby) | toddler (smaller, bigger head) | any skin in cache/skins. `.items`, `.head_scale`.
- `eye_height(v)` · `villager_hand(v, name, f_on, f_off, side='Right')` · `vwalk(v, pts, f0, f1, run=False)`
- `scatter(vs, center, f0, f1, dist=9, seed=3, delay=(0,10))` · `throw(v, name, f, target, flight=16, height=1.4)`
  -> item entity · `take(v, f, ob, name='poppy', reach=(0,-0.8,0.6))` · `cheer(v, f0, f1, height=0.45, period=14)`
  · `nod(v, f)` · `blink(v, f)` · `eyes_wide(v, f)`
- A baby villager hiding in a composter: `composter_hop_in(m, comp, f, frames=12, peek=0.07, cam=None)`,
  `composter_sink(m, comp, f0, f1)`, `composter_peek(m, comp, f, up=0.18, frames=14, hold=None)`,
  `composter_climb_out(m, comp, f0, f1, out, yaw=None)`, `composter_take(m, f, ob)`. `peek` = eyes above the rim (m).

## Players
- `steve(pos=None, yaw=0, f=0, item=None, fill=True, fill_energy=22, skin='steve')`: `skin` is a vanilla name (`alex`,
  `ari`, `kai`…) or the path of any 64×64 classic (wide-arm) skin PNG. Call it once per player (face fill light rides with him)
- `give(st, name, f)` held item switch (sword, bread, torch, name_tag, iron_ingot, ominous_bottle, poppy, dirt,
  water_bottle; None = empty)
- `walk(st, pts, f0, f1, period=18, arms=True)` · `sprint_jump(st, pts, f0, f1, every=16, height=1.15, air=12)` ·
  `strafe(st, a, b, f0, f1, face_yaw, hop_every=None, back_and_forth=1)` · `idle(st, f0, f1)`
- `punch(st, f, hand='R')` · `swing(st, f0, f1, period=8)` · `place(st, f, up=0.6)` · `use` (= place) ·
  `raise_item(st, f, frames=6, up=(0,1,2))` · `eat(st, f0, f1, cam=None, item='bread', every=10)` (crumbs) ·
  `drink(st, f0, f1, cam=None, item='ominous_bottle', swirl=(0.1,0.35,0.4))`

## Raiders
- `pillager(pos, yaw, f, crossbow=True)` · `vindicator(pos, yaw, f, axe=True)` · `evoker(pos, yaw, f)` ·
  `captain(pos, yaw, f, kind='pillager')` (ominous banner in the head slot)
- `aim(p, f, target=None, frames=6)` · `fire(p, f, target, cam, stick_to=None, frames=4)` -> arrow
- `axe_run(v, pts, f0, f1)` · `axe_chop(v, f0, f1, period=10)` (pair with `Door.chop`) ·
  `cast_spell(e, f0, f1, cam=None)` + `fx.evoker_fangs`
- `crowd(src, spots, yaws=None, f=0)` linked clones · `raider_crowd(spots, kinds=None, f=0, yaws=None)`; <= 16 per shot.
- Ravager: `ravager(pos, yaw, f, scale=0.8)`, `rv_walk(r, pts, f0, f1)`, `rv_charge(r, pts, f0, f1)`,
  `rv_roar(r, f, frames=24)`, `rv_stun(r, f0, f1)`, `rv_stagger(r, f, back=1.2)`
- Vex: `vex(pos=None, f=0, scale=1.25, glow=0.8, sword=True)` -> `Vex(.root, .parts, .wings)`,
  `vex_fly(vx, pts, f0, f1, cam=None, trail=True, charging=False)`, `vex_charge(vx, f_on, f_off=None)`

## Props (mc/props.py)
`item(name, size=None, emit=None)`: poppy, iron_ingot, bread, name_tag, ominous_bottle, steak, arrow, carrot,
crossbow, crossbow_loaded, iron_axe, hoe, book, experience_bottle, sword, torch, dead_bush, water_bottle,
glass_bottle, wheat, emerald, dirt. Props return a `Prop` (`.root`, `at(pos, yaw_deg, frame)`, `show(f_on, f_off)`):
`block(bn, props, name, cells)`, `hay_bale(axis)`, `flower_pot(plant='dead_bush'|'poppy'|None)`, `pot_swap(a, b, f)`,
`composter(level)` (+ `set_level(level, f)`, `rim()`, `inside(depth)`), `bell(stand, facing)` (+ `ring(f, swings=4)`),
`banner(standing)`, `banner_cloth(scale, wave, name)`, `door(wood, hinge)` (+ `open`, `close`, `chop(f0, f1, cam)`,
`break_(f, cam)`), `item_pop(name, start, f0, land=None, flight=14, height=1.2, frames=90, ...)`,
`mc_box(name, size_px, tex_rel, uv, tex_wh, ...)`,
`free_door(cell, hinge='left', name='set_door', mesh_filter='door')`: cuts the set door whose lower block is MC `cell`
out of the merged door meshes (keeps uv/tint/materials) into a swingable `Door` (None if nothing found).
`Composter.rim()/inside()` are valid right after `at()` (no scene update).

## FX (mc/fx.py additions)
`evoker_fangs(cam, start, target, f0, n=8, spacing=0.9, every=2, emit=1.0, light=False, light_energy=25)` · `arrow_streak(cam, start, end, f0, frames=4,
stick_to=None)` · `sparks(cam, pos, f0)` · `iron_chips(cam, pos, f0)` · `compost_particles(cam, pos, f0)` ·
`potion_swirl(cam, center, f0, f1, color)` · `heal_sparkle(cam, center, f0)` · `mob_poof(cam, pos, f0)` ·
`item_crumbs(cam, pos, f0, tex)` · `light_trail(cam, ob, f0, f1)` · `vex_trail(cam, vex_root, f0, f1, charging)`.
Every fx function accepts a `shot.Cam` or the camera object. `glint(..., max_frac=0.07)` clamps the star to 7 % of
the frame height at the camera distance.

## Screen tracks (pin a name tag or label in your editor)
`export_track(target, key='track', path=None, N=None, offset=(0,0,0), occlusion=True, sid=None)`; call after the
shot is built, before rendering (no render needed).
- Path `blender/cache/track/<sid>.json` (sid = first argv after `--`); other keys -> `<sid>.<key>.json`.
- `{"fps": 30, "frames": [{"x", "y", "visible", "pxPerBlock"}]}`, one entry per plate frame i = 0..N-1; N defaults to `edl.plates()[sid]`.
- x, y normalised 0..1, **top-left origin, y down**, of the target point.
- `visible` false when behind the camera, outside the frame or hidden by other geometry (ray cast).
- `pxPerBlock` = on-screen pixels of 1 m (one block) at that depth.

## Other mobs (mc/rigs.py)
`creeper()`, `chicken()`, `sheep(sheared=False)` return rigs: place with `.at(pos, yaw)`, move with
`path_walk(rig, pts, f0, f1)`. MCprep ships many more rigs (see `MCprep_resources/rigs/`); add a loader next to `creeper()`.

## Fights and camera hits
`mc/fight.py` (swings, crits, knockback, dodges, deaths, charges), `mc/fightfx.py` (crit stars, sweeps, outlines, totem) and
`mc/camfx.py` (shake, jolt, whip, follow, POV). Each function's docstring gives its arguments.

## Example
```python
g = C.iron_golem(M((0.5, 1, 0.5)), yaw=0)
kid = C.villager('kid', M((0.5, 1, 3.0)), yaw=180)
C.golem_offer(g, 30, low=True)                # holds out a poppy
C.take(kid, 50, g.items['poppy'])
```
