"""Helpers for building sets, plus the checks that use them. Pure Python (no bpy).

A set is a module in blender/sets/ with `build(w)`: it fills a world.World with blocks and returns a dict of named
places. `load(name)` runs it. build_set.py meshes the result into cache/<name>.blend + cache/<name>.json.

MC coordinates: x east, y up, z south. On flat ground the surface block is y=0, so feet stand at y=1.
A block cell (x, y, z) is its min corner; its top-face centre is (x+.5, y+1, z+.5).
"""
import importlib
import math
import random

from . import world

SOLID_SKIP = ('short_grass', 'tall_grass', 'poppy', 'dandelion', 'oxeye_daisy', 'cornflower', 'azure_bluet',
              'wheat', 'carrots', 'torch', 'wall_torch', 'lantern', 'water', 'rail', 'ladder', 'fern', 'dead_bush')
PLANTS = ('short_grass', 'tall_grass', 'poppy', 'dandelion', 'cornflower', 'oxeye_daisy', 'azure_bluet')


def load(name):
    """Build set `name` (blender/sets/<name>.py). Returns (World, places)."""
    w = world.World()
    return w, importlib.import_module('sets.' + name).build(w) or {}


def solid(w, x, y, z):
    b = w.get(x, y, z)
    if not b:
        return False
    n = b[0]
    return not (n in SOLID_SKIP or n.endswith('_carpet') or 'pane' in n or n.endswith('_door') or n.endswith('fence')
                or n.endswith('_slab') or 'flower' in n or n.startswith('potted') or n.endswith('_bed'))


def lantern_post(w, x, z, h=3, top='lantern'):
    """Oak-fence lamp post with a standing lantern on top (feet-level ground at y=0). Skips occupied cells."""
    if any(w.get(x, y, z) and w.get(x, y, z)[0] not in PLANTS for y in range(1, h + 2)):
        return False
    g = w.get(x, 0, z)
    if not g or g[0] not in ('grass_block', 'dirt_path', 'dirt', 'cobblestone', 'gravel'):
        return False
    for y in range(1, h + 3):
        w.set(x, y, z, 'air')
    for y in range(1, h + 1):
        w.set(x, y, z, 'oak_fence', north='false', south='false', east='false', west='false', waterlogged='false')
    w.set(x, h + 1, z, top, hanging='false', waterlogged='false')
    return True


def hay(w, x, z, n=3, h=2):
    for i in range(n):
        for y in range(1, 1 + (h if i < n - 1 else 1)):
            w.set(x + i, y, z, 'hay_block', axis='x')


def farm_rows(w, x0, z0, wdt=9, dep=7, crop='wheat', rng=random):
    for x in range(x0, x0 + wdt):
        for z in range(z0, z0 + dep):
            w.set(x, 1, z, 'air')
            if x == x0 + wdt // 2:
                w.set(x, 0, z, 'water', level='0')
                continue
            w.set(x, 0, z, 'farmland', moisture='7')
            w.set(x, 1, z, crop, age=str(rng.choice([5, 6, 7, 7])))
    for x in range(x0 - 1, x0 + wdt + 1):
        for z in (z0 - 1, z0 + dep):
            w.set(x, 0, z, 'oak_log', axis='x')
            w.set(x, 1, z, 'air')
    for z in range(z0, z0 + dep):
        for x in (x0 - 1, x0 + wdt):
            w.set(x, 0, z, 'oak_log', axis='z')
            w.set(x, 1, z, 'air')


def dark_oak(w, x, y, z, rng):
    """Vanilla-ish dark oak: 2x2 trunk, wide flat canopy (dark_oak_leaves), a few hanging leaf clumps."""
    h = rng.choice([6, 7, 7, 8])
    for i in range(h):
        for dx in (0, 1):
            for dz in (0, 1):
                w.set(x + dx, y + i, z + dz, 'dark_oak_log', axis='y')
    top = y + h - 1
    for dy, r in ((-1, 3), (0, 4), (1, 3), (2, 2)):
        for dx in range(-r, r + 2):
            for dz in range(-r, r + 2):
                cx, cz = dx - 0.5, dz - 0.5
                if cx * cx + cz * cz > (r + 0.3) ** 2 + rng.random() * 1.5:
                    continue
                c = (x + dx, top + dy, z + dz)
                if not w.get(*c):
                    w.set(*c, 'dark_oak_leaves', distance='1', persistent='true', waterlogged='false')
    for _ in range(rng.randint(1, 3)):
        dx, dz = rng.randint(-3, 4), rng.randint(-3, 4)
        for k in range(rng.randint(1, 2)):
            c = (x + dx, top - 2 - k, z + dz)
            if not w.get(*c):
                w.set(*c, 'dark_oak_leaves', distance='1', persistent='true', waterlogged='false')


def birch(w, x, y, z, rng):
    h = rng.choice([5, 6, 7])
    for i in range(h):
        w.set(x, y + i, z, 'birch_log', axis='y')
    top = y + h - 1
    for dy, r in ((-2, 2), (-1, 2), (0, 1), (1, 1)):
        for dx in range(-r, r + 1):
            for dz in range(-r, r + 1):
                if dx == 0 and dz == 0 and dy < 1:
                    continue
                if abs(dx) == r and abs(dz) == r and (dy >= 0 or rng.random() < 0.5):
                    continue
                if not w.get(x + dx, top + dy, z + dz):
                    w.set(x + dx, top + dy, z + dz, 'birch_leaves', distance='1', persistent='true', waterlogged='false')


def lights(w):
    """Practical lights for every lantern, torch, campfire and lit furnace in the world."""
    out = []
    for (x, y, z), (bn, pr) in w.b.items():
        if bn == 'lantern':
            hang = pr.get('hanging') == 'true'
            pos, kind, e = (x + 0.5, y + (0.45 if hang else 0.35), z + 0.5), 'lantern', 30.0
        elif bn == 'torch':
            pos, kind, e = (x + 0.5, y + 0.75, z + 0.5), 'torch', 14.0
        elif bn == 'wall_torch':
            d = {'east': (0.2, 0), 'west': (-0.2, 0), 'south': (0, 0.2), 'north': (0, -0.2)}[pr.get('facing', 'north')]
            pos, kind, e = (x + 0.5 + d[0], y + 0.8, z + 0.5 + d[1]), 'torch', 14.0
        elif bn == 'campfire' and pr.get('lit', 'true') == 'true':
            pos, kind, e = (x + 0.5, y + 0.5, z + 0.5), 'torch', 30.0
        elif bn == 'furnace' and pr.get('lit') == 'true':
            pos, kind, e = (x + 0.5, y + 0.5, z + 0.5), 'torch', 6.0
        else:
            continue
        out.append(dict(name=f'L_{bn}_{x}_{y}_{z}', pos=pos, kind=kind, e=e,
                           color=(1.0, 0.62, 0.3) if kind == 'lantern' else (1.0, 0.55, 0.25),
                           cutoff=14.0))
    return out


def windows(w):
    """Glass cells that get a warm glow card: [dict(cell, axis)]."""
    out = []
    for (x, y, z), (bn, pr) in w.b.items():
        if 'glass' in bn:
            if 'pane' in bn:
                axis = 'x' if (pr.get('north') == 'true' or pr.get('south') == 'true') else 'z'
            else:
                axis = 'z' if (w.get(x - 1, y, z) and w.get(x + 1, y, z)) else 'x'
            out.append(dict(cell=(x, y, z), axis=axis))
    return out


POST_CORE = {'lantern': 0.32, 'soul_lantern': 0.32, 'torch': 0.12, 'wall_torch': 0.15}


def _post_core(n):
    """Half-width of the core box of a thin blocker (fence / wall / bars / lantern post) or None."""
    if n.endswith('fence_gate'):
        return None
    if n.endswith('fence') or n.endswith('_wall') or n == 'iron_bars' or n.endswith('pane') or n.endswith('chain'):
        return 0.2 if not n.endswith('_wall') else 0.3
    return POST_CORE.get(n)


def in_post(w, p, pad=0.0):
    """The thin blocker whose core box (fence post, wall, bars, lantern, torch) contains MC point p (+pad m), or None."""
    for q in {(math.floor(p[0] + dx), math.floor(p[1] + dy), math.floor(p[2] + dz))
              for dx in (-pad, 0, pad) for dy in (-pad, 0, pad) for dz in (-pad, 0, pad)}:
        b = w.get(*q)
        hw = _post_core(b[0]) if b else None
        if hw is None:
            continue
        if abs(p[0] - (q[0] + 0.5)) <= hw + pad and abs(p[2] - (q[2] + 0.5)) <= hw + pad and q[1] - pad <= p[1] <= q[1] + 1 + pad:
            return q, b[0]
    return None


def check_cams(w, cams, posts=True):
    """{name: [problems]}: a solid block within 0.25 m of the lens, or the target occluded. posts=True also tests thin
    blockers (fence posts, walls, bars, lantern posts, lanterns, torches): lens within 0.3 m of one, or one on the
    line of sight to the target."""
    out = {}
    for name, c in cams.items():
        probs = []
        if posts:
            hit = in_post(w, c['pos'], pad=0.3)
            if hit:
                probs.append(f'lens within 0.3 of {hit[1]} at {hit[0]}')
            p, t = c['pos'], c['target']
            n = max(2, int(math.dist(p, t) / 0.05))
            for i in range(2, n - 1):
                k = i / n
                hit = in_post(w, [p[j] + (t[j] - p[j]) * k for j in range(3)])
                if hit:
                    probs.append(f'line of sight crosses {hit[1]} at {hit[0]} ({k:.2f})')
                    break
        p = c['pos']
        for dx in (-0.25, 0, 0.25):
            for dy in (-0.25, 0, 0.25):
                for dz in (-0.25, 0, 0.25):
                    q = (math.floor(p[0] + dx), math.floor(p[1] + dy), math.floor(p[2] + dz))
                    if solid(w, *q):
                        probs.append(f'solid within 0.25 at {q}')
        t = c['target']
        n = max(2, int(math.dist(p, t) / 0.2))
        for i in range(1, n):
            k = i / n
            q = tuple(math.floor(p[j] + (t[j] - p[j]) * k) for j in range(3))
            if solid(w, *q):
                probs.append(f'line of sight blocked at {q} ({k:.2f})')
                break
        out[name] = sorted(set(probs))
    return out
