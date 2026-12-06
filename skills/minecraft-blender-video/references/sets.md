# Building sets

A set is a file `blender/sets/<name>.py` with `build(w)`. It fills the world with blocks and returns a dict of named
places, which shots read as `K.P['name']`. Lights, glowing windows, water, bells and chests are added automatically.

```python
from mc import sets, world

def build(w):
    world.terrain(w, -60, 60, -60, 60, flat_r=26)              # flat in the middle, hills beyond
    w.place('/path/to/my_castle.nbt', (-8, 0, -12), rot=90)    # your own build
    w.place_entrance('village/plains/houses/plains_small_house_3', (6, 0, 2), 'west')   # vanilla, by its doorstep
    w.set(3, 1, 4, 'lantern', hanging='false')                 # any block + its block-state properties
    return dict(castle_gate=[0.5, 1, 6.5])
```

```bash
blender -b --factory-startup --python blender/build_set.py -- <name>      # a few seconds; rerun after every change
python3 blender/tools/blockmap.py <name> x0 x1 z0 z1 y                    # top-down text map, no Blender
```

**Coordinates:** Minecraft `(x, y, z)`: x east, y up, z south. On flat ground the surface block is y=0, so feet stand at
y=1 and adult eyes are near y=2.6. Block centres are at .5.

**Where blocks come from**
- **Your own builds:** save one in-game with a Structure Block and pass the `.nbt` path (it is under
  `saves/<world>/generated/minecraft/` in your Minecraft folder). Structure Blocks save up to 48×48×48; place several for more.
- **Vanilla structures:** anything in `$MC_ASSETS/jar/data/minecraft/structure/` (villages in five biomes, outposts, igloos,
  shipwrecks, mansions, ancient cities…), as a path without `.nbt`.
- **Code:** `w.set`, `w.fill(x0, x1, y0, y1, z0, z1, block)`, `world.oak`, `world.scatter_plants`, and
  `sets.birch / dark_oak / lantern_post / farm_rows / hay`.

**Other biomes:** `world.terrain(..., top='sand', under='sandstone')`, or `snow_block`, `netherrack`, `end_stone`. For
interiors and caves, `w.fill` a solid volume and carve it with `'air'`.

**Limits:** grass and leaves use the plains tint. Mob heads, signs, item frames and other block entities don't render,
apart from bells and chests; add them as props (`mc/props.py`). Whole world saves (`.mca`) aren't read directly.

## Looks

`K.open(ctx, look=..., set=...)`: `day`, `sunrise`, `sunset`, `dusk`, `night`, `night_fire` (darker, for scenes full of fire),
`dawn_blue`, `interior_morning`, `interior_night`. Override any key for one shot, e.g. `exposure=0.4`, `sun_az=90`, `haze=0.01`.
All keys are in `LOOKS` in `mc/env.py`; add your own there. `sun_az` is where the light comes from: 0 east, 90 north,
180 west, 270 south.

## Changing blocks during a shot

`K.place_block(cell, block, frame)` and `K.place_torch(cell, facing, frame)` pop blocks in. `fx.block_break`, `fx.explosion`
and `fx.debris` cover destruction visuals; they don't remove blocks from the set.
