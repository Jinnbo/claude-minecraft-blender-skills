"""Vanilla blockstate + block-model resolver -> textured quads (pure Python, no bpy).

Coordinates here are Minecraft block-local (x east, y up, z south), 0..1 per block.
Each quad: (corners[4] as (x,y,z), uvs[4] as (u,v) Blender-style 0..1, texture name,
cull direction or None, tinted bool, outward face direction).
"""
import json
import math
import os

_MC_ROOT = __import__('os').environ.get('MC_ASSETS', __import__('os').path.expanduser('~/minecraft-assets'))
ASSETS = _MC_ROOT + '/jar/assets/minecraft'
DIRS = {'down': (0, -1, 0), 'up': (0, 1, 0), 'north': (0, 0, -1), 'south': (0, 0, 1),
        'west': (-1, 0, 0), 'east': (1, 0, 0)}
DIR_NAMES = {v: k for k, v in DIRS.items()}

# blocks whose faces never hide their neighbours' faces
TRANSPARENT_HINTS = ('glass', 'leaves', 'ice', 'slime', 'honey_block', 'barrier', 'spawner', 'scaffolding')


def strip_ns(s):
    return s.split(':', 1)[1] if ':' in s else s


class Models:
    def __init__(self):
        self._model = {}
        self._state = {}
        self._quads = {}
        self._anim = {}

    # ---------------------------------------------------------------- json
    def model(self, name):
        name = strip_ns(name)
        if name in self._model:
            return self._model[name]
        p = f'{ASSETS}/models/{name}.json'
        m = json.load(open(p)) if os.path.exists(p) else {}
        parent = m.get('parent')
        if parent and not strip_ns(parent).startswith('builtin/'):
            base = self.model(parent)
            merged = {'textures': dict(base.get('textures', {})), 'elements': base.get('elements')}
            merged['textures'].update(m.get('textures', {}))
            if 'elements' in m:
                merged['elements'] = m['elements']
            m = merged
        self._model[name] = m
        return m

    def blockstate(self, block):
        if block not in self._state:
            p = f'{ASSETS}/blockstates/{block}.json'
            self._state[block] = json.load(open(p)) if os.path.exists(p) else None
        return self._state[block]

    def frames(self, tex):
        """Animated textures are vertical strips; return how many frames (use frame 0)."""
        if tex not in self._anim:
            meta = f'{ASSETS}/textures/{tex}.png.mcmeta'
            n = 1
            if os.path.exists(meta):
                try:
                    import struct
                    with open(f'{ASSETS}/textures/{tex}.png', 'rb') as f:
                        head = f.read(24)
                    w, h = struct.unpack('>II', head[16:24])
                    n = max(1, h // w)
                except OSError:
                    n = 1
            self._anim[tex] = n
        return self._anim[tex]

    # ---------------------------------------------------------------- state -> models
    @staticmethod
    def _match(cond, props):
        if 'OR' in cond:
            return any(Models._match(c, props) for c in cond['OR'])
        if 'AND' in cond:
            return all(Models._match(c, props) for c in cond['AND'])
        for k, v in cond.items():
            if str(props.get(k, '')).lower() not in str(v).lower().split('|'):
                return False
        return True

    def variants(self, block, props):
        bs = self.blockstate(block)
        if not bs:
            return []
        out = []
        if 'variants' in bs:
            best = None
            for key, val in bs['variants'].items():
                conds = dict(kv.split('=') for kv in key.split(',') if kv)
                if all(str(props.get(k, '')) == v for k, v in conds.items()):
                    best = val
                    break
            if best is None:
                best = next(iter(bs['variants'].values()))
            out.append(best[0] if isinstance(best, list) else best)
        else:
            for part in bs.get('multipart', []):
                if 'when' not in part or self._match(part['when'], props):
                    a = part['apply']
                    out.append(a[0] if isinstance(a, list) else a)
        return out

    # ---------------------------------------------------------------- geometry
    def quads(self, block, props):
        key = (block, tuple(sorted(props.items())))
        if key in self._quads:
            return self._quads[key]
        quads = []
        for v in self.variants(block, props):
            m = self.model(v['model'])
            quads += self._model_quads(m, v.get('x', 0), v.get('y', 0))
        self._quads[key] = quads
        return quads

    def is_full_opaque(self, block, props):
        if any(h in block for h in TRANSPARENT_HINTS):
            return False
        vs = self.variants(block, props)
        if len(vs) != 1:
            return False
        els = self.model(vs[0]['model']).get('elements') or []
        return any(e['from'] == [0, 0, 0] and e['to'] == [16, 16, 16] for e in els)

    def _tex(self, m, ref):
        seen = 0
        if isinstance(ref, dict):
            ref = ref.get('sprite')
        while ref and ref.startswith('#') and seen < 10:
            ref = m.get('textures', {}).get(ref[1:])
            if isinstance(ref, dict):
                ref = ref.get('sprite')
            seen += 1
        return strip_ns(ref) if ref else None

    def _model_quads(self, m, rx, ry):
        out = []
        for el in m.get('elements') or []:
            f, t = el['from'], el['to']
            rot = el.get('rotation')
            for face, spec in el.get('faces', {}).items():
                tex = self._tex(m, spec.get('texture'))
                if not tex:
                    continue
                corners = _face_corners(face, f, t)
                d_uv = [_default_uv(face, c) for c in corners]
                uvr = spec.get('uv') or _default_rect(face, f, t)
                us = [p[0] for p in d_uv]
                vs = [p[1] for p in d_uv]
                u0, u1, v0, v1 = min(us), max(us), min(vs), max(vs)
                uv = []
                for (du, dv) in d_uv:
                    s = (du - u0) / (u1 - u0) if u1 > u0 else 0
                    tt = (dv - v0) / (v1 - v0) if v1 > v0 else 0
                    r = spec.get('rotation', 0) % 360
                    for _ in range(r // 90):
                        s, tt = tt, 1 - s
                    uv.append((uvr[0] + s * (uvr[2] - uvr[0]), uvr[1] + tt * (uvr[3] - uvr[1])))
                if rot:
                    corners = [_rot_el(c, rot) for c in corners]
                corners = [_rot_block(c, rx, ry) for c in corners]
                cull = spec.get('cullface')
                if cull:
                    cull = DIR_NAMES[_rot_dir(DIRS[cull], rx, ry)]
                nf = self.frames(tex)
                buv = [(u / 16.0, 1.0 - (v / 16.0) / nf) for (u, v) in uv]
                ndir = _rot_dir(DIRS[face], rx, ry)
                out.append(([(c[0] / 16, c[1] / 16, c[2] / 16) for c in corners], buv, tex, cull,
                            'tintindex' in spec, ndir))
        return out


def _face_corners(face, f, t):
    x0, y0, z0 = f
    x1, y1, z1 = t
    return {
        'up': [(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)],
        'down': [(x0, y0, z1), (x1, y0, z1), (x1, y0, z0), (x0, y0, z0)],
        'north': [(x1, y1, z0), (x0, y1, z0), (x0, y0, z0), (x1, y0, z0)],
        'south': [(x0, y1, z1), (x1, y1, z1), (x1, y0, z1), (x0, y0, z1)],
        'west': [(x0, y1, z0), (x0, y1, z1), (x0, y0, z1), (x0, y0, z0)],
        'east': [(x1, y1, z1), (x1, y1, z0), (x1, y0, z0), (x1, y0, z1)],
    }[face]


def _default_uv(face, c):
    x, y, z = c
    return {
        'up': (x, z), 'down': (x, 16 - z), 'north': (16 - x, 16 - y), 'south': (x, 16 - y),
        'west': (z, 16 - y), 'east': (16 - z, 16 - y),
    }[face]


def _default_rect(face, f, t):
    us = [_default_uv(face, c) for c in _face_corners(face, f, t)]
    return [min(p[0] for p in us), min(p[1] for p in us), max(p[0] for p in us), max(p[1] for p in us)]


def _rot_el(c, rot):
    ox, oy, oz = rot.get('origin', [8, 8, 8])
    a = math.radians(rot.get('angle', 0))
    x, y, z = c[0] - ox, c[1] - oy, c[2] - oz
    ca, sa = math.cos(a), math.sin(a)
    ax = rot.get('axis', 'y')
    if ax == 'y':
        x, z = x * ca + z * sa, -x * sa + z * ca
    elif ax == 'x':
        y, z = y * ca - z * sa, y * sa + z * ca
    else:
        x, y = x * ca - y * sa, x * sa + y * ca
    if rot.get('rescale'):
        k = 1 / max(abs(ca), 1e-6)
        if ax == 'y':
            x, z = x * k, z * k
        elif ax == 'x':
            y, z = y * k, z * k
        else:
            x, y = x * k, y * k
    return (x + ox, y + oy, z + oz)


def _rot_block(c, rx, ry):
    x, y, z = c[0] - 8, c[1] - 8, c[2] - 8
    for _ in range((rx // 90) % 4):      # x: up -> north... (y,z) -> (-z?, y)
        y, z = -z, y
    for _ in range((ry // 90) % 4):      # y: clockwise from above, north -> east
        x, z = -z, x
    return (x + 8, y + 8, z + 8)


def _rot_dir(d, rx, ry):
    c = _rot_block((d[0] * 8 + 8, d[1] * 8 + 8, d[2] * 8 + 8), rx, ry)
    return (round((c[0] - 8) / 8), round((c[1] - 8) / 8), round((c[2] - 8) / 8))
