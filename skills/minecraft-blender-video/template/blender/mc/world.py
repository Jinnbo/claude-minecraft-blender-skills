"""Voxel world: place real village structure NBTs and vanilla blocks, mesh them in Blender.

World coords are Minecraft (x east, y up, z south). Blender = (x, -z, y).
"""
import math
import os
import random

import bmesh
import bpy
from mathutils import Vector

from . import blocks, nbt

_MC_ROOT = __import__('os').environ.get('MC_ASSETS', __import__('os').path.expanduser('~/minecraft-assets'))
DATA = _MC_ROOT + '/jar/data/minecraft/structure'
TEXROOT = blocks.ASSETS + '/textures/'

GRASS = (0.569, 0.741, 0.349)      # plains grass #91BD59
FOLIAGE = (0.467, 0.671, 0.184)    # plains foliage #77AB2F
WATER = (0.247, 0.463, 0.894)      # #3F76E4
TINTS = {
    'grass_block': GRASS, 'short_grass': GRASS, 'tall_grass': GRASS, 'fern': GRASS, 'large_fern': GRASS,
    'sugar_cane': GRASS, 'oak_leaves': FOLIAGE, 'jungle_leaves': FOLIAGE, 'acacia_leaves': FOLIAGE,
    'dark_oak_leaves': FOLIAGE, 'mangrove_leaves': FOLIAGE, 'vine': FOLIAGE,
    'birch_leaves': (0.502, 0.655, 0.333), 'spruce_leaves': (0.380, 0.600, 0.380),
    'lily_pad': (0.125, 0.502, 0.188), 'water': WATER,
}
EMIT = {'lantern': 4.0, 'soul_lantern': 3.0, 'torch': 5.0, 'wall_torch': 5.0, 'glowstone': 3.0,
        'sea_lantern': 3.0, 'campfire': 4.0, 'lava': 6.0, 'fire': 6.0, 'jack_o_lantern': 3.0,
        'shroomlight': 3.0, 'redstone_lamp': 0.0, 'candle': 3.0, 'end_rod': 3.0}
EMIT_TEX = ('lantern', 'torch', 'glowstone', 'sea_lantern', 'campfire_fire', 'lava', 'fire_0', 'fire_1',
            'jack_o_lantern', 'shroomlight')
NO_CULL_SELF = ('leaves',)

MODELS = blocks.Models()


def parse_state(s):
    """'minecraft:oak_stairs[facing=east,half=bottom]' -> ('oak_stairs', {...})"""
    s = blocks.strip_ns(s)
    if '[' in s:
        n, rest = s.split('[', 1)
        props = dict(kv.split('=') for kv in rest.rstrip(']').split(',') if kv)
        return n, props
    return s, {}


_FACINGS = ['north', 'east', 'south', 'west']


def rotate_props(props, rot):
    k = (rot // 90) % 4
    if not k:
        return dict(props)
    p = dict(props)
    if p.get('facing') in _FACINGS:
        p['facing'] = _FACINGS[(_FACINGS.index(p['facing']) + k) % 4]
    if 'axis' in p and k % 2 == 1 and p['axis'] in ('x', 'z'):
        p['axis'] = 'z' if p['axis'] == 'x' else 'x'
    if 'rotation' in p:
        p['rotation'] = str((int(p['rotation']) + 4 * k) % 16)
    sides = {d: p[d] for d in _FACINGS if d in p}
    for d, v in sides.items():
        p[_FACINGS[(_FACINGS.index(d) + k) % 4]] = v
    if p.get('shape') in ('north_south', 'east_west') and k % 2 == 1:
        p['shape'] = 'east_west' if p['shape'] == 'north_south' else 'north_south'
    return p


class World:
    def __init__(self):
        self.b = {}

    # ------------------------------------------------------------ editing
    def set(self, x, y, z, name, **props):
        if name in ('air', 'cave_air', 'void_air'):
            self.b.pop((x, y, z), None)
        else:
            self.b[(x, y, z)] = (name, props)

    def get(self, x, y, z):
        return self.b.get((x, y, z))

    def fill(self, x0, x1, y0, y1, z0, z1, name, **props):
        for x in range(min(x0, x1), max(x0, x1) + 1):
            for y in range(min(y0, y1), max(y0, y1) + 1):
                for z in range(min(z0, z1), max(z0, z1) + 1):
                    self.set(x, y, z, name, **props)

    def top(self, x, z, ymax=80):
        for y in range(ymax, -20, -1):
            if (x, y, z) in self.b:
                return y
        return None

    def place(self, rel, origin, rot=0, air=True, ground=None):
        """Place a structure: `rel` is a vanilla one (data/minecraft/structure/<rel>.nbt) or a path to your own .nbt
        (save any build in-game with a Structure Block). Placed with its min corner at origin, rotated clockwise.
        air=True clears air cells inside the footprint. ground replaces the bottom layer's grass/dirt."""
        s = nbt.load(rel if rel.endswith('.nbt') else f'{DATA}/{rel}.nbt')
        sx, sy, sz = s['size']
        pal = s.get('palette') or s['palettes'][0]
        pal = [(blocks.strip_ns(p.get('Name') or p.get('id')), p.get('Properties') or p.get('properties') or {}) for p in pal]
        k = (rot // 90) % 4
        ox, oy, oz = origin
        for blk in s['blocks']:
            x, y, z = blk['pos']
            name, props = pal[blk['state']]
            if name == 'jigsaw':
                fs = (blk.get('nbt') or {}).get('final_state', 'minecraft:air')
                name, props = parse_state(fs)
            if name == 'structure_void' or (name == 'air' and (not air or y == 0)):
                continue   # never punch holes in the ground layer
            w, d = sx, sz
            for _ in range(k):
                x, z = d - 1 - z, x
                w, d = d, w
            self.set(ox + x, oy + y, oz + z, name, **rotate_props(props, rot))
        return (sx, sy, sz) if k % 2 == 0 else (sz, sy, sx)

    def entrance(self, rel):
        s = nbt.load(rel if rel.endswith('.nbt') else f'{DATA}/{rel}.nbt')
        pal = s.get('palette') or s['palettes'][0]
        for blk in s['blocks']:
            p = pal[blk['state']]
            if 'jigsaw' in (p.get('Name') or p.get('id')) and (blk.get('nbt') or {}).get('name') == 'minecraft:building_entrance':
                o = (p.get('Properties') or p.get('properties'))['orientation'].split('_')[0]
                return blk['pos'], o, s['size']
        raise KeyError(rel)

    def place_entrance(self, rel, at, face, air=True):
        """Place a building so its entrance doorstep lands on `at` and looks toward `face` (north/east/south/west)."""
        (jx, jy, jz), o, (sx, sy, sz) = self.entrance(rel)
        k = (_FACINGS.index(face) - _FACINGS.index(o)) % 4
        x, z, w, d = jx, jz, sx, sz
        for _ in range(k):
            x, z = d - 1 - z, x
            w, d = d, w
        origin = (at[0] - x, at[1] - jy, at[2] - z)
        self.place(rel, origin, rot=90 * k, air=air)
        return origin, (w, d), k

    # ------------------------------------------------------------ meshing
    def _opaque(self, pos):
        v = self.b.get(pos)
        if not v:
            return False
        return MODELS.is_full_opaque(v[0], v[1])

    def build(self, name='world', region=None):
        """Mesh all blocks (optionally only those within region=(x0,x1,z0,z1)). One object per texture."""
        mats = Materials.get()
        per_tex = {}
        for (x, y, z), (bn, props) in self.b.items():
            if region and not (region[0] <= x <= region[1] and region[2] <= z <= region[3]):
                continue
            if bn in ('water', 'lava'):
                self._fluid(per_tex, x, y, z, bn)
                continue
            tint = TINTS.get(bn)
            for corners, uvs, tex, cull, tinted, ndir in MODELS.quads(bn, props):
                if cull:
                    d = blocks.DIRS[cull]
                    npos = (x + d[0], y + d[1], z + d[2])
                    nb = self.b.get(npos)
                    if nb and (self._opaque(npos) or (nb[0] == bn and not any(h in bn for h in NO_CULL_SELF)
                                                      and MODELS.is_full_opaque(bn, props) is False
                                                      and 'glass' in bn)):
                        continue
                off = 0.002 if tex.endswith('_overlay') else 0.0
                pts = [(x + c[0] + ndir[0] * off, y + c[1] + ndir[1] * off, z + c[2] + ndir[2] * off) for c in corners]
                col = tint if (tinted and tint) else (1, 1, 1)
                per_tex.setdefault(tex, []).append((pts, uvs, col, ndir))
        col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
        for tex, quads in per_tex.items():
            me = bpy.data.meshes.new(f'{name}_{tex}')
            bm = bmesh.new()
            uvl = bm.loops.layers.uv.verify()
            cl = bm.loops.layers.color.new('tint')
            for pts, uvs, c, ndir in quads:
                vs = [bm.verts.new((p[0], -p[2], p[1])) for p in pts]
                # orient outward: compare geometric normal with face direction (Blender space)
                a, b_, c_ = Vector(vs[0].co), Vector(vs[1].co), Vector(vs[2].co)
                n = (b_ - a).cross(c_ - a)
                want = Vector((ndir[0], -ndir[2], ndir[1]))
                order = [0, 1, 2, 3]
                if n.dot(want) < 0:
                    order = [3, 2, 1, 0]
                try:
                    f = bm.faces.new([vs[i] for i in order])
                except ValueError:
                    continue
                for loop, i in zip(f.loops, order):
                    loop[uvl].uv = uvs[i]
                    loop[cl] = (c[0], c[1], c[2], 1.0)
            bm.to_mesh(me)
            bm.free()
            me.materials.append(mats.mat(tex))
            ob = bpy.data.objects.new(me.name, me)
            col.objects.link(ob)
        return col

    def _fluid(self, per_tex, x, y, z, bn):
        tex = f'block/{bn}_still'
        h = 14 / 16 if self.b.get((x, y + 1, z), (None,))[0] != bn else 1.0
        tint = TINTS.get(bn, (1, 1, 1))
        faces = {
            (0, 1, 0): [(0, h, 0), (1, h, 0), (1, h, 1), (0, h, 1)],
            (0, -1, 0): [(0, 0, 1), (1, 0, 1), (1, 0, 0), (0, 0, 0)],
            (0, 0, -1): [(1, h, 0), (0, h, 0), (0, 0, 0), (1, 0, 0)],
            (0, 0, 1): [(0, h, 1), (1, h, 1), (1, 0, 1), (0, 0, 1)],
            (-1, 0, 0): [(0, h, 0), (0, h, 1), (0, 0, 1), (0, 0, 0)],
            (1, 0, 0): [(1, h, 1), (1, h, 0), (1, 0, 0), (1, 0, 1)],
        }
        nf = MODELS.frames(tex)
        for d, cs in faces.items():
            nb = self.b.get((x + d[0], y + d[1], z + d[2]))
            if nb and (nb[0] == bn or self._opaque((x + d[0], y + d[1], z + d[2]))):
                continue
            pts = [(x + c[0], y + c[1], z + c[2]) for c in cs]
            uvs = [(0, 1), (1, 1), (1, 1 - 1 / nf), (0, 1 - 1 / nf)]
            per_tex.setdefault(tex, []).append((pts, uvs, tint, d))


class Materials:
    _inst = None

    @classmethod
    def get(cls):
        if cls._inst is None:
            cls._inst = cls()
        return cls._inst

    def __init__(self):
        self.cache = {}

    def mat(self, tex):
        if tex in self.cache:
            return self.cache[tex]
        m = bpy.data.materials.new('mc_' + tex.replace('block/', ''))
        m.use_nodes = True
        nt = m.node_tree
        bsdf = nt.nodes['Principled BSDF']
        bsdf.inputs['Roughness'].default_value = 0.9 if 'water' not in tex else 0.05
        bsdf.inputs['Specular IOR Level'].default_value = 0.25
        t = nt.nodes.new('ShaderNodeTexImage')
        path = TEXROOT + tex + '.png'
        img = bpy.data.images.load(path, check_existing=True) if os.path.exists(path) else None
        t.image = img
        t.interpolation = 'Closest'
        ca = nt.nodes.new('ShaderNodeVertexColor')
        ca.layer_name = 'tint'
        mix = nt.nodes.new('ShaderNodeMix')
        mix.data_type = 'RGBA'
        mix.blend_type = 'MULTIPLY'
        mix.inputs['Factor'].default_value = 1
        nt.links.new(t.outputs['Color'], mix.inputs[6])
        nt.links.new(ca.outputs['Color'], mix.inputs[7])
        nt.links.new(mix.outputs[2], bsdf.inputs['Base Color'])
        has_alpha = False
        if img is not None and img.channels == 4:
            px = img.pixels[:]
            has_alpha = min(px[3::4]) < 0.99
        if 'water' in tex:
            bsdf.inputs['Alpha'].default_value = 0.72
            m.surface_render_method = 'BLENDED'
            m.use_transparency_overlap = False
        elif has_alpha:
            nt.links.new(t.outputs['Alpha'], bsdf.inputs['Alpha'])
            m.surface_render_method = 'DITHERED'
        short = tex.split('/')[-1]
        if any(short.startswith(e) for e in EMIT_TEX):
            nt.links.new(mix.outputs[2], bsdf.inputs['Emission Color'])
            bsdf.inputs['Emission Strength'].default_value = 1.5 if 'lava' in short else 4.0 if 'fire' in short else 3.0
        self.cache[tex] = m
        return m


# ---------------------------------------------------------------- terrain helpers
def _noise(x, z, seed=0):
    def h(ix, iz):
        n = (ix * 374761393 + iz * 668265263 + seed * 1442695041) & 0xffffffff
        n = (n ^ (n >> 13)) * 1274126177 & 0xffffffff
        return (n & 0xffff) / 0xffff
    ix, iz = math.floor(x), math.floor(z)
    fx, fz = x - ix, z - iz
    sx, sz = fx * fx * (3 - 2 * fx), fz * fz * (3 - 2 * fz)
    a, b = h(ix, iz), h(ix + 1, iz)
    c, d = h(ix, iz + 1), h(ix + 1, iz + 1)
    return a + (b - a) * sx + (c - a) * sz + (a - b - c + d) * sx * sz


def height(x, z, flat_r=40, cx=0, cz=0, seed=3):
    """Flat village plateau (y=0) rising to rolling hills outside flat_r."""
    r = math.hypot(x - cx, z - cz)
    k = max(0.0, min(1.0, (r - flat_r) / 30))
    n = _noise(x / 24, z / 24, seed) * 0.65 + _noise(x / 9, z / 9, seed + 1) * 0.35
    return int(round(k * (n * 14 - 2)))


def terrain(w, x0, x1, z0, z1, flat_r=40, depth=3, seed=3, top='grass_block', under='dirt'):
    """Flat ground within flat_r of the origin, rolling hills beyond. top/under: e.g. 'sand'/'sandstone'."""
    for x in range(x0, x1 + 1):
        for z in range(z0, z1 + 1):
            h = height(x, z, flat_r, seed=seed)
            w.set(x, h, z, top, **({'snowy': 'false'} if top == 'grass_block' else {}))
            for y in range(h - depth, h):
                w.set(x, y, z, under)


def oak(w, x, y, z, h=5, rng=random):
    """Vanilla-shaped oak: trunk h, 2 wide layers of leaves + 2 small layers, random corners."""
    for i in range(h):
        w.set(x, y + i, z, 'oak_log', axis='y')
    top = y + h - 1
    for dy, r in ((-2, 2), (-1, 2), (0, 1), (1, 1)):
        for dx in range(-r, r + 1):
            for dz in range(-r, r + 1):
                if dx == 0 and dz == 0 and dy < 1:
                    continue
                if abs(dx) == r and abs(dz) == r and (dy >= 0 or rng.random() < 0.5):
                    continue
                if not w.get(x + dx, top + dy, z + dz):
                    w.set(x + dx, top + dy, z + dz, 'oak_leaves', distance='1', persistent='true', waterlogged='false')


def scatter_plants(w, x0, x1, z0, z1, density=0.12, rng=random, avoid=()):
    flowers = ['poppy', 'dandelion', 'oxeye_daisy', 'cornflower', 'azure_bluet']
    for x in range(x0, x1 + 1):
        for z in range(z0, z1 + 1):
            if any(a[0] <= x <= a[1] and a[2] <= z <= a[3] for a in avoid):
                continue
            y = w.top(x, z)
            if y is None or w.get(x, y, z)[0] != 'grass_block':
                continue
            r = rng.random()
            if r < density:
                w.set(x, y + 1, z, 'short_grass')
            elif r < density + 0.015:
                w.set(x, y + 1, z, rng.choice(flowers))
            elif r < density + 0.02:
                w.set(x, y + 1, z, 'tall_grass', half='lower')
                w.set(x, y + 2, z, 'tall_grass', half='upper')
