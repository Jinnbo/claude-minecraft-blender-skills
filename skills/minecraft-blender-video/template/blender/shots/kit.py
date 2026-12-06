"""Shot kit, imported as K: open a set with a look, cameras, hero lights, block edits, camera check, background life.

Positions are MC tuples (x, y, z), y = feet height; a mathutils.Vector is taken as Blender coordinates.
`M(p)` converts MC -> Blender, `MC(v)` back. Call K.open(ctx, ...) first in every shot.
"""
import json
import math
import random
from pathlib import Path

import bpy
from mathutils import Vector, Matrix

from mc import env, project, sets, shot as S, world

P = {}            # named places of the open set (what its build() returned), e.g. K.P['well']
_OPEN = None      # name of the open set
_WORLDS = {}


def M(p):
    """MC tuple -> Blender Vector (Vectors pass through as copies)."""
    return p.copy() if isinstance(p, Vector) else S.mc(*p)


def MC(v):
    """Blender point -> MC tuple."""
    return (v[0], v[2], -v[1])


def off(p, dx=0.0, dy=0.0, dz=0.0):
    return (p[0] + dx, p[1] + dy, p[2] + dz)


def yaw_to(a, b):
    """Rig yaw (deg) that faces from MC point a toward b (facing at yaw is (sin, -cos) in Blender XY)."""
    d = M(b) - M(a)
    return math.degrees(math.atan2(d.x, -d.y))


# =================================================================== open a set
def open(ctx, look='sunset', set=None, motion_blur=True, **look_kw):
    """Load a built set (default: project.json "set") and apply a look from env.LOOKS: day | sunrise | sunset | dusk |
    night | night_fire | dawn_blue | interior_morning | interior_night. look_kw override any look key, e.g.
    exposure=0.2. Fills K.P with the set's named places and returns the sun/moon lamp."""
    global _OPEN
    if look not in env.LOOKS:
        raise ValueError(f'unknown look {look!r}: {sorted(env.LOOKS)}')
    from mc import fx
    getattr(fx, '_IMG', {}).clear()
    world.Materials._inst = None
    _OPEN = set or project.SET
    bpy.ops.wm.open_mainfile(filepath=project.set_blend(_OPEN))
    P.clear()
    P.update(json.loads(Path(project.set_places(_OPEN)).read_text()))
    env.render_settings(samples=ctx['samples'], pct=ctx['pct'], motion_blur=motion_blur)
    return env.look(look, **look_kw)


# =================================================================== cameras and timing
def at(N, p):
    """Frame at fraction p of a shot of N frames (kept clear of the last handle frames)."""
    return max(0, min(N - 4, int(round(N * p))))


def cam(keys, lens=40, fstop=2.4, handheld=0.0, interp='BEZIER', seed=1):
    """Level camera: keys [(frame, position, aim[, focus])] in MC coordinates. The aim is centred with lens shift
    instead of pitch, so vertical edges stay vertical. For tilted or looking-up/down shots use S.Cam directly."""
    c = S.Cam(lens=lens, fstop=fstop)
    for key in keys:
        f, p, a = key[:3]
        pos, aim = M(p), M(a)
        flat = Vector((aim.x, aim.y, pos.z))
        d = (flat - pos).length
        if d < 0.2:
            raise ValueError('camera is right above/below its aim: use S.Cam for vertical shots')
        c.key(f, pos, flat, focus=M(key[3]) if len(key) > 3 else aim, interp=interp)
        c.d.shift_y = max(-0.6, min(0.6, (aim.z - pos.z) / d * lens / c.d.sensor_width))
        c.d.keyframe_insert('shift_y', frame=f)
    if handheld:
        c.handheld(handheld, seed=seed)
    return c


def cheat(pos, look, campos, k=35.0):
    """Yaw that faces `look`, turned up to k degrees toward the camera (villager faces vanish in pure profile)."""
    y1, y2 = yaw_to(pos, look), yaw_to(pos, campos)
    d = (y2 - y1 + 180) % 360 - 180
    return y1 + max(-k, min(k, d))


def _vis(ob, on, f=None):
    if f is None:
        ob.hide_render = ob.hide_viewport = not on
        return
    for ff, v in ((f - 1, not on), (f, on)):
        ob.hide_render = not v
        ob.hide_viewport = not v
        ob.keyframe_insert('hide_render', frame=ff)
        ob.keyframe_insert('hide_viewport', frame=ff)
    ad = ob.animation_data
    if ad and ad.action:
        for fc in ad.action.fcurves:
            for k in fc.keyframe_points:
                k.interpolation = 'CONSTANT'


def window_sun(cell, toward, energy=900.0, color=(1.0, 0.72, 0.42), spot_deg=34.0, shadow=True,
               name='window_sun'):
    """Fake low sun through a window: a warm shadowed spot
    from outside the pane aimed into the room. Counts as one shadow-casting light."""
    p = M(cell)
    t = M(toward)
    ld = bpy.data.lights.new(name, 'SPOT')
    ld.energy, ld.color, ld.spot_size, ld.spot_blend = energy, color, math.radians(spot_deg), 0.35
    ld.shadow_soft_size = 0.15
    ld.use_shadow = shadow
    ob = bpy.data.objects.new(name, ld)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = p
    ob.rotation_euler = (t - p).to_track_quat('-Z', 'Y').to_euler()
    return ob


def lights_near(p, r=6.0, kind=None):
    """Practical lights within r m of an MC point (to brighten/dim around a subject)."""
    c = M(p)
    return [o for o in bpy.context.scene.objects if o.type == 'LIGHT' and 'e0' in o.keys()
            and (kind is None or o['kind'] == kind) and (o.location - c).length < r]


def bell_swing(cell, f0, frames=36, amp=0.6, cycles=2.5):
    """Ring the set bell in block `cell`: a damped swing about the bar starting at f0 (rings once per hit)."""
    b = bpy.data.objects['bell_%d_%d_%d' % tuple(cell)]
    r0 = b.rotation_euler.copy()
    for i in range(0, frames + 1, 2):
        t = i / frames
        a = amp * math.exp(-2.5 * t) * math.sin(2 * math.pi * cycles * t)
        b.rotation_euler = (r0.x + a, r0.y, r0.z)
        b.keyframe_insert('rotation_euler', frame=f0 + i)
    b.rotation_euler = r0
    b.keyframe_insert('rotation_euler', frame=f0 - 1)
    return b


def set_mats(col_or_objs):
    """Swap freshly meshed 'mc_x.001' materials for the set's dressed 'mc_x' (sheen, emissive tags)."""
    objs = col_or_objs.objects if hasattr(col_or_objs, 'objects') else col_or_objs
    for o in objs:
        for sl in getattr(o, 'material_slots', []):
            m = sl.material
            if m and '.' in m.name and m.name.startswith('mc_'):
                base = bpy.data.materials.get(m.name.split('.')[0])
                if base:
                    sl.material = base
    return col_or_objs


def blocks(name, cells):
    """S.blocks with the set's materials. cells: [(x, y, z, block[, props])] MC."""
    return set_mats(S.blocks(name, cells))


def block_obj(name, x, y, z, bn, props=None, pivot=None, edge=1.0):
    """One block as its own object(s) under a pivot Empty (default: block centre). Returns (pivot, objs)."""
    col = blocks(name, [(x, y, z, bn, props or {})])
    piv = Vector(pivot) if pivot is not None else S.mc(x + 0.5, y + 0.5, z + 0.5)
    e = bpy.data.objects.new(name + '_piv', None)
    bpy.context.scene.collection.objects.link(e)
    e.location = piv
    for o in col.objects:
        o.parent = e
        o.matrix_parent_inverse = Matrix.Translation(-piv)
    e.scale = (edge,) * 3
    return e, list(col.objects)


def pop_in(e, objs, f, frames=4, over=1.15):
    """Block snaps into existence at f with a little overshoot (placing a block)."""
    for o in list(objs) + [e]:
        _vis(o, True, f)
    s0 = e.scale[0]
    for (ff, s) in ((f, 0.35), (f + frames // 2 + 1, over), (f + frames + 1, 1.0)):
        e.scale = (s * s0,) * 3
        e.keyframe_insert('scale', frame=ff)


def place_block(cell, bn, f, props=None, name='placed'):
    """A block placed into an MC cell at frame f (pop-in). Returns (pivot, objs)."""
    e, objs = block_obj(name, *cell, bn, props)
    pop_in(e, objs, f)
    return e, objs


def place_torch(cell, facing, f, energy=14.0, name='torch'):
    """A wall torch that pops in at f on cell (facing away from its wall) with its light. Returns (pivot, objs, light)."""
    e, objs = place_block(cell, 'wall_torch', f, dict(facing=facing), name=name)
    d = {'east': (0.2, 0), 'west': (-0.2, 0), 'south': (0, 0.2), 'north': (0, -0.2)}[facing]
    L = S.light_point(M((cell[0] + 0.5 + d[0], cell[1] + 0.8, cell[2] + 0.5 + d[1])), energy=energy,
                      color=(1.0, 0.55, 0.25), radius=0.08, name=name + '_L')
    L.data.use_shadow = False
    _vis(L, True, f)
    return e, objs, L


RIM_COL, FILL_COL = (0.55, 0.68, 1.0), (1.0, 0.86, 0.72)


def _cam_ob(cam):
    return cam.ob if hasattr(cam, 'ob') else cam


def _cam_pos(cam, f):
    sc = bpy.context.scene
    keep = sc.frame_current
    sc.frame_set(f)
    p = _cam_ob(cam).matrix_world.translation.copy()
    sc.frame_set(keep)
    return p


def _light(pos, energy, color, radius, name, shadow=False):
    ob = S.light_point(pos, energy=energy, color=color, radius=radius, name=name)
    ob.data.use_shadow = shadow
    return ob


def hero_light(subject, cam, height=1.9, rim=1.0, fill=1.0, f=0, follow=True, rim_side=0.45, name='hero',
               rim_col=RIM_COL, fill_col=FILL_COL):
    """Cool rim/back light (behind + above the subject as seen from cam at frame f) + warm fill toward the lens.
    subject: an object (armature/root), a cast Rig (uses rig.arm), anything with .root, or a point (MC tuple /
    Vector). height: subject height in m (golem 2.7,
    villager 1.95, baby 1.1). Defaults ~ rim 90 W, fill 14 W for a 1.9 m subject. Shadowless; follows an animated
    object (translation only). Re-call per camera."""
    sc = bpy.context.scene
    tgt = None
    if hasattr(subject, 'matrix_world'):
        sc.frame_set(f)
        p, tgt = subject.matrix_world.translation.copy(), subject
    elif hasattr(subject, 'arm') and hasattr(subject.arm, 'matrix_world'):     # cast Rig (rigs.Rig)
        sc.frame_set(f)
        tgt = subject.arm
        p = tgt.matrix_world.translation.copy() - Vector((0, 0, getattr(subject, 'zoff', 0.0)))
    elif hasattr(subject, 'root'):
        sc.frame_set(f)
        p, tgt = subject.root.matrix_world.translation.copy(), subject.root
    else:
        p = M(subject)
    H = height
    c = p + Vector((0, 0, H * 0.6))
    v = c - _cam_pos(cam, f)
    v.z = 0
    v = v.normalized() if v.length > 1e-4 else Vector((0, 1, 0))
    side = Vector((-v.y, v.x, 0))
    k = (H / 1.9) ** 2
    r = _light(c + v * (0.6 + 0.4 * H) + side * rim_side * H + Vector((0, 0, 0.45 * H + 0.2)), 90 * rim * k, rim_col,
               0.25, name + '_rim')
    fl = _light(c - v * (0.6 + 0.3 * H) - side * 0.3 * H + Vector((0, 0, 0.15 * H)), 14 * fill * k, fill_col, 0.5,
                name + '_fill')
    if follow and tgt is not None and tgt.animation_data and tgt.animation_data.action:
        for L in (r, fl):
            L.location = L.location - tgt.matrix_world.translation
            cc = L.constraints.new('COPY_LOCATION')
            cc.target = tgt
            cc.use_offset = True
    return r, fl


def face_fill(face, toward, energy=20, color=(1.0, 0.88, 0.75), dist=0.9):
    """Static warm-white fill `dist` m from a face toward a point (usually the camera). Steve's skin needs it in
    sunrise/sunset/dusk or it goes maroon."""
    face, toward = M(face), M(toward)
    d = toward - face
    d.z = max(d.z, 0.2)
    return _light(face + d.normalized() * dist, energy, color, 0.5, 'facefill')


def check_cam(cam, frames=None, extra_solid=(), posts=True):
    """Check the keyed camera at frames (default first/mid/last): a solid block within 0.25 m of the lens or the focus
    target occluded; with posts=True also fence posts, lantern posts, walls, bars, lanterns and torches (lens within
    0.3 m, or one crossing the line of sight). extra_solid: MC cells to count as solid. Prints CHECK_CAM ok | problems."""
    if _OPEN not in _WORLDS:
        _WORLDS[_OPEN] = sets.load(_OPEN)[0]
    w = _WORLDS[_OPEN]
    for c in extra_solid:
        w.set(*c[:3], c[3] if len(c) > 3 else 'stone')
    ob = _cam_ob(cam)
    sc = bpy.context.scene
    frames = frames or [sc.frame_start, (sc.frame_start + sc.frame_end) // 2, sc.frame_end]
    cams = {}
    for f in frames:
        sc.frame_set(f)
        p = ob.matrix_world.translation.copy()
        tgt = cam.focus.matrix_world.translation.copy() if hasattr(cam, 'focus') else p + ob.matrix_world.to_3x3() @ Vector((0, 0, -3))
        cams[f'f{f}'] = dict(pos=list(MC(p)), target=list(MC(tgt)))
    bad = {k: v for k, v in sets.check_cams(w, cams, posts=posts).items() if v}
    print('CHECK_CAM', 'ok' if not bad else bad)
    return bad


def decal(png, center, size, normal='-y', name='decal', emit=0.0):
    """Alpha image plane at a Blender point. normal (Blender axis the plane faces): '-y' (MC south), '+y' (MC north),
    '+x', '-x', '+z'."""
    bpy.ops.mesh.primitive_plane_add(size=1, location=center)
    ob = bpy.context.object
    ob.name = name
    ob.scale = (size[0], size[1], 1)
    ob.rotation_euler = {'-y': (math.radians(90), 0, 0), '+y': (math.radians(90), 0, math.radians(180)),
                         '+x': (math.radians(90), 0, math.radians(90)), '-x': (math.radians(90), 0, math.radians(-90)),
                         '+z': (0, 0, 0)}[normal]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes['Principled BSDF']
    t = nt.nodes.new('ShaderNodeTexImage')
    t.image = bpy.data.images.load(png, check_existing=True)
    nt.links.new(t.outputs['Color'], b.inputs['Base Color'])
    nt.links.new(t.outputs['Alpha'], b.inputs['Alpha'])
    b.inputs['Roughness'].default_value = 1
    if emit:
        nt.links.new(t.outputs['Color'], b.inputs['Emission Color'])
        b.inputs['Emission Strength'].default_value = emit
    m.surface_render_method = 'BLENDED'
    ob.data.materials.append(m)
    return ob


def walker(skin, pts, f0, f1, period=22, baby=False):
    from mc import rigs
    v = rigs.villager(skin, baby=baby)
    rigs.path_walk(v, [M(p) for p in pts], f0, f1, period=period)
    return v


def chickens(spots, N, seed=1):
    """spots: [(x, z)] MC; pecking chickens wandering ~1 m."""
    from mc import rigs
    rng = random.Random(seed)
    out = []
    for (x, z) in spots:
        ch = rigs.chicken()
        a = rng.uniform(0, 6.28)
        p0 = S.mc(x, 1, z)
        p1 = p0 + Vector((math.cos(a), math.sin(a), 0)) * rng.uniform(0.4, 1.2)
        rigs.path_walk(ch, [p0, p1], 0, N, period=8)
        for f in range(rng.randint(0, 20), N, rng.randint(25, 40)):
            ch.key('Head', 'rotation_euler', (0, 0, 0), f)
            ch.key('Head', 'rotation_euler', (0.7, 0, 0), f + 4)
            ch.key('Head', 'rotation_euler', (0, 0, 0), f + 8)
        out.append(ch)
    return out
