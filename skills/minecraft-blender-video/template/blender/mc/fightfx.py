"""Fight FX in the vanilla hit language: crit stars, sweep crescent, Glowing outline, dropped items, arrow thunk,
crop/leaf break, the totem pop. Positions are Blender world coords; `cam` is a shot.Cam or the camera object.
Particles are camera-facing emissive quads (fx._quad / fx._fade_mat), keyed every 1-2 frames, kid-safe.
"""
import math
import random

import bpy
import bmesh
from mathutils import Vector, Matrix, Euler

from . import fx, props

FPS = 30


def _co(cam):
    return cam.ob if hasattr(cam, 'ob') else cam


# ------------------------------------------------------------------------------------------- crit stars
def crit_stars(cam, pos, f0, n=18, frames=14, size=0.17, speed=(4.0, 8.0), color=(1.0, 0.97, 0.88), emit=3.5,
               up=0.6, seed=5):
    """Vanilla critical hit: white star sprites (particle/critical_hit) burst out of the hit point, slow down hard
    (vanilla drag), drift down a little and shrink. Put it on the receiver's chest at the contact frame."""
    rng = random.Random(seed)
    m = fx._fade_mat('crit_star', tex='particle/critical_hit', emit=emit)
    p0 = Vector(pos)
    obs = []
    for k in range(n):
        ob = fx._quad(size * rng.uniform(0.7, 1.35), m, cam, 'crit')
        v = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-0.3, 1.0) + up)).normalized()
        v *= rng.uniform(*speed)
        q = p0 + Vector((rng.uniform(-.15, .15), rng.uniform(-.15, .15), rng.uniform(-.2, .2)))
        L = frames + rng.randint(-3, 4)
        st = f0 + (1 if k % 4 == 3 else 0)
        for i in range(0, L + 1):
            if i % 2 == 0 or i == L:
                ob.location = q
                s = max(0.05, 1.0 - (i / L) ** 1.6)
                ob.scale = (s, s, s)
                ob.keyframe_insert('location', frame=st + i)
                ob.keyframe_insert('scale', frame=st + i)
                g = rng.uniform(0.85, 1.0)
                fx._keyc(ob, st + i, (color[0] * g, color[1] * g, color[2] * g), 1.0 if i < L * 0.6 else 0.6)
            q = q + v / FPS
            v = v * 0.8 + Vector((0, 0, -0.35))
        fx.vis(ob, st, st + L + 1)
        obs.append(ob)
    return obs


# ------------------------------------------------------------------------------------------- sweep crescent
def sweep_arc(cam, f0, pos=None, rig=None, size=2.2, frames=8, roll=0.0, emit=3.5, dist=1.0, height=0.55):
    """Vanilla sweep-attack crescent (particle/sweep_0..7 played as a sequence on a camera-facing card).
    pos: world centre, or rig: placed `dist` m in front of the attacker at `height` of his body. roll (deg)
    tilts the crescent to match the swing. Returns the card."""
    if pos is None:
        sc = bpy.context.scene
        sc.frame_set(f0)
        a = getattr(rig, 'armature', rig.arm)
        R = a.matrix_world.to_3x3().normalized()
        fwd = R @ (Vector((1, 0, 0)) if rig.kind == 'ravager' else Vector((0, -1, 0)))
        feet = rig.arm.matrix_world.translation - Vector((0, 0, rig.zoff))
        pos = feet + fwd * dist + Vector((0, 0, 1.8 * height))
    m = fx._fade_mat(f'sweep_{f0}', tex='particle/sweep_0', emit=emit, seq=(f0, 8))
    img = next(n for n in m.node_tree.nodes if n.type == 'TEX_IMAGE')
    img.image_user.frame_duration = 8
    ob = fx._quad(size, m, cam, 'sweep')
    ob.location = Vector(pos)
    if roll:                                  # track-to owns the rotation: roll the card's mesh instead
        for v in ob.data.vertices:
            v.co = Matrix.Rotation(math.radians(roll), 3, 'Z') @ v.co
    span = max(4, frames)
    for i, (a_, s) in enumerate(((1.0, 0.85), (1.0, 1.0), (0.0, 1.08))):
        f = f0 + (0, span // 2, span)[i]
        ob.scale = (s, s, s)
        ob.keyframe_insert('scale', frame=f)
        fx._keyc(ob, f, (1.0, 1.0, 1.0), a_)
    fx.vis(ob, f0, f0 + span + 1)
    return ob


# ------------------------------------------------------------------------------------------- Glowing outline
def _outline_mat(color, strength):
    name = f'glow_outline_{color}_{strength}'
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    em = nt.nodes.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*color, 1)
    em.inputs['Strength'].default_value = strength
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    nt.links.new(em.outputs[0], out.inputs['Surface'])
    m.use_backface_culling = True
    if hasattr(m, 'use_backface_culling_shadow'):
        m.use_backface_culling_shadow = True
    m.diffuse_color = (*color, 1)
    return m


GLOW_MAX_WIDTH, GLOW_MAX_STRENGTH = 0.016, 1.4


def glow_outline(targets, f_on=None, f_off=None, width=0.016, color=(1.0, 1.0, 1.0), strength=1.4):
    """The bell's Glowing effect: a white emissive inverted-hull outline (Solidify, flipped normals, back-face
    culled) on every mesh of the given rigs/objects, readable against a night sky. width in metres.
    f_on/f_off key it on/off. NOTE: vanilla Glowing shows through walls; this one is occluded like any mesh
    (do the through-wall reveal as a Remotion overlay or with a dedicated plate). Returns the modifiers."""
    if not isinstance(targets, (list, tuple)):
        targets = [targets]
    # wider/brighter outlines bloomed and washed mobs to white; cap every caller to a thin rim
    width = min(width, GLOW_MAX_WIDTH)
    strength = min(strength, GLOW_MAX_STRENGTH)
    objs = []
    for t in targets:
        objs += [o for o in getattr(t, 'objs', [t]) if o.type == 'MESH']
    m = _outline_mat(tuple(color), strength)
    mods = []
    for o in objs:
        if m.name not in [mm.name for mm in o.data.materials if mm]:
            o.data.materials.append(m)
        idx = [mm.name if mm else '' for mm in o.data.materials].index(m.name)
        ws = o.matrix_world.to_scale()
        sc_ = max(1e-4, (abs(ws[0]) + abs(ws[1]) + abs(ws[2])) / 3)
        md = o.modifiers.new('glow_outline', 'SOLIDIFY')
        md.thickness = width / sc_
        md.offset = 1.0
        md.use_flip_normals = True
        md.use_rim = False
        md.material_offset = idx
        md.use_quality_normals = True
        mods.append(md)
        if f_on is not None or f_off is not None:
            keys = []
            if f_on is not None:
                keys += [(f_on - 1, False), (f_on, True)]
            else:
                keys += [(-1000, True)]
            if f_off is not None:
                keys += [(f_off - 1, True), (f_off, False)]
            for ff, v in keys:
                md.show_render = md.show_viewport = v
                o.keyframe_insert(f'modifiers["{md.name}"].show_render', frame=ff)
                o.keyframe_insert(f'modifiers["{md.name}"].show_viewport', frame=ff)
            for fc in o.animation_data.action.fcurves:
                if 'glow_outline' in fc.data_path:
                    for k in fc.keyframe_points:
                        k.interpolation = 'CONSTANT'
    return mods


# ------------------------------------------------------------------------------------------- dropped item
DROP = {'totem': 'item/totem_of_undying', 'bottle': 'ominous_bottle', 'ominous_bottle': 'ominous_bottle',
        'poppy': 'poppy', 'arrow': 'arrow'}


def item_on_ground(name, pos, f0=0, f1=None, size=None, spin=1.6, bob=0.1, emit=None, phase=0.0):
    """A dropped item entity: hovers `bob` m above the ground and bobs (vanilla sin(age/10)), spinning at `spin`
    rad/s (vanilla 1.0; 1.6 reads better in a short shot). name: 'totem', 'bottle', 'banner', any props.ITEMS key
    or texture path. pos = ground point (world). f1 = picked up (hidden). Returns the object."""
    if name == 'banner':
        ob = props.banner_cloth(scale=0.28, wave=False, name='banner_drop')
        size = size or 0.6
    else:
        rel = DROP.get(name, name)
        size = size or (0.42 if name == 'totem' else props.SIZES.get(name, 0.42))
        ob = props.item(rel, size=size, emit=(0.5 if name == 'totem' else emit))
    p = Vector(pos)
    end = f1 if f1 is not None else f0 + 240
    for f in range(f0, end + 1, 2):
        t = (f - f0) / FPS
        ob.location = p + Vector((0, 0, size * 0.5 + bob + bob * math.sin(t * 2.0 + phase)))
        ob.rotation_euler = (0, 0, phase + t * spin)
        ob.keyframe_insert('location', frame=f)
        ob.keyframe_insert('rotation_euler', frame=f)
    if f1 is not None:
        fx.show([ob] + list(ob.children), f0, f1)
    return ob


# ------------------------------------------------------------------------------------------- arrow thunk
def arrow_thunk(cam, start, hit, f0, frames=4, block='dirt', wobble=12.0, decay=12, embed=0.12, crumbs=True):
    """An arrow flies start -> hit in `frames` frames and THUNKS into a block: it embeds `embed` m, wobbles
    (decaying +-wobble deg about the axis across its flight), block crumbs pop. Returns (arrow_root, hit_frame)."""
    p0, p1 = Vector(start), Vector(hit)
    d = (p1 - p0).normalized()
    root = fx.arrow_streak(cam, p0, p1 + d * embed, f0, frames=frames)
    fh = f0 + frames
    ax = d.cross(Vector((0, 0, 1)))
    if ax.length < 1e-3:
        ax = Vector((1, 0, 0))
    ax.normalize()
    for i in range(0, decay * 2 + 1):
        t = i / 2.0
        a = math.radians(wobble) * math.exp(-3.0 * t / decay) * math.sin(2 * math.pi * t / 3.2) if i else 0.0
        root.delta_rotation_euler = Matrix.Rotation(a, 3, ax).to_euler()
        root.keyframe_insert('delta_rotation_euler', frame=fh + t)
    root.delta_rotation_euler = (0, 0, 0)
    root.keyframe_insert('delta_rotation_euler', frame=fh - 1)
    if crumbs and block:
        fx.block_break(cam, p1 - d * 0.05, block, fh, n=7, spread=0.45, frames=14, size=(0.05, 0.09), seed=fh)
    return root, fh


# ------------------------------------------------------------------------------------------- crop / leaf break
TINT = {'oak_leaves': (0.42, 0.66, 0.2), 'leaves': (0.42, 0.66, 0.2), 'birch_leaves': (0.5, 0.65, 0.3),
        'spruce_leaves': (0.32, 0.48, 0.3)}
CROP_TEX = {'wheat': 'block/wheat_stage7', 'leaves': 'block/oak_leaves', 'oak_leaves': 'block/oak_leaves',
            'hay': 'block/hay_block_side', 'carrots': 'block/carrots_stage3', 'potatoes': 'block/potatoes_stage3'}


def crop_leaf_break(cam, pos, f0, kind='wheat', n=18, spread=1.0, frames=24, size=(0.07, 0.13), seed=8, ground=None):
    """Block-break particles for crops and leaves (the ravager ploughing a wheat row / an oak's canopy): squares
    cut from the block texture (leaves tinted foliage green) pop out; wheat falls fast, leaves flutter down."""
    rng = random.Random(seed)
    tex = CROP_TEX.get(kind, 'block/' + kind)
    m = fx._fade_mat(f'crop_{kind}', tex=tex, emit=0.4)
    tint = TINT.get(kind, (1.0, 1.0, 1.0))
    leafy = 'leaves' in kind
    p0 = Vector(pos)
    g = (p0.z - 0.6) if ground is None else ground
    for k in range(n):
        u, v = rng.randint(1, 11) / 16, rng.randint(1, 11) / 16
        ob = fx._quad(rng.uniform(*size), m, cam, 'crop', rect=(u, v, u + 4 / 16, v + 4 / 16))
        vel = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(0.4, 1.8))) * 2.4 * spread
        q0 = p0 + Vector((rng.uniform(-.4, .4), rng.uniform(-.4, .4), rng.uniform(-.3, .3)))
        st = f0 + rng.randint(0, 2)
        L = frames + rng.randint(-4, 8)
        ph = rng.uniform(0, 6.28)
        for i in range(0, L + 1, 2):
            t = i / FPS
            if leafy:
                drag = (1 - math.exp(-3 * t)) / 3
                q = q0 + Vector((vel.x * drag + 0.25 * math.sin(6 * t + ph), vel.y * drag + 0.25 * math.cos(5 * t + ph),
                                 vel.z * drag - 1.6 * t * t))
            else:
                q = q0 + Vector((vel.x * t, vel.y * t, vel.z * t - 8 * t * t))
            q.z = max(q.z, g)
            ob.location = q
            ob.keyframe_insert('location', frame=st + i)
            fx._keyc(ob, st + i, tint, 1.0 if i < L * 0.75 else 0.0)
        fx.vis(ob, st, st + L + 1)


# ------------------------------------------------------------------------------------------- totem pop
def _ray_mesh(name, length=3.0, width=0.22):
    me = bpy.data.meshes.get(name)
    if me:
        return me
    bm = bmesh.new()
    a = bm.verts.new((0, 0, 0))
    b = bm.verts.new((-width / 2, length, 0))
    c = bm.verts.new((width / 2, length, 0))
    bm.faces.new((a, b, c))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return me


GREEN_YELLOW = [(0.25, 0.95, 0.2), (0.55, 1.0, 0.25), (0.95, 0.95, 0.25), (1.0, 0.8, 0.15), (0.35, 0.85, 0.15)]


def totem_pop(cam, f0, subject=None, frames=30, fill=0.55, rays=True, n_world=60, n_screen=28, seed=11,
              flash=True):
    """The vanilla Totem of Undying activation, kid-safe and readable:
    - the gold totem (item/totem_of_undying, emissive) zooms from far to fill `fill` of the frame width, spinning
      (ease-out-back), hovers with a wobble, then lifts up past the lens and is gone at f0+frames;
    - a green/yellow glitter burst sprays from `subject` (world point: Steve's chest) up and out, falling back,
      plus a screen-space ring of sparks around the totem;
    - god rays: gold wedges radiating behind the totem, turning slowly, fading in and out;
    - a soft gold flash frame + a warm light on the subject.
    Everything screen-space is parented to the camera (immune to hit_stop). Returns {totem, peak, end}."""
    rng = random.Random(seed)
    co = _co(cam)
    lens = co.data.lens
    tan = 18.0 / lens                     # half frame width per metre of distance (36 mm horizontal sensor)
    size = 0.4
    near = size / (fill * 2 * tan)
    peak, out_ = f0 + 8, f0 + frames - 8
    pivot = bpy.data.objects.new('totem_pivot', None)
    bpy.context.scene.collection.objects.link(pivot)
    pivot.parent = co
    tot = props.item('item/totem_of_undying', size=size, emit=1.6)
    tot.parent = pivot
    tot.location = (0, 0, 0)
    tot.rotation_euler = (math.radians(-90), 0, 0)
    tot.visible_shadow = False
    keys = [(f0, Vector((0, -0.25 * near, -near * 7)), 0.0),
            (f0 + 3, Vector((0, -0.12 * near, -near * 2.6)), 2.6),
            (peak, Vector((0, 0.02 * near, -near * 0.93)), 2 * math.pi * 2 + 0.25),
            (peak + 3, Vector((0, 0.0, -near)), 2 * math.pi * 2 - 0.12),
            (out_, Vector((0, 0.06 * near, -near * 1.03)), 2 * math.pi * 2 + 0.1),
            (f0 + frames, Vector((0.05 * near, 0.9 * near, -near * 0.45)), 2 * math.pi * 3)]
    for f, p, a in keys:
        pivot.location = p
        pivot.rotation_euler = (0, a, 0)
        pivot.keyframe_insert('location', frame=f)
        pivot.keyframe_insert('rotation_euler', frame=f)
    for f in range(peak + 4, out_, 3):
        pivot.rotation_euler = (math.radians(4) * math.sin(f * 0.7), 2 * math.pi * 2 + 0.1 * math.sin(f * 0.5),
                                math.radians(5) * math.sin(f * 0.45))
        pivot.keyframe_insert('rotation_euler', frame=f)
    fx.show([tot], f0, f0 + frames)
    # god rays (screen space, behind the totem)
    if rays:
        rm = fx._fade_mat('totem_ray', rgb=(1.0, 0.82, 0.35), emit=2.2)
        rr = bpy.data.objects.new('totem_rays', None)
        bpy.context.scene.collection.objects.link(rr)
        rr.parent = co
        rr.location = (0, 0, -near * 1.6)
        L = near * 1.6 * tan * 2.6
        me = _ray_mesh('totem_ray_mesh', length=L, width=L * 0.16)
        nr = 12
        rays_ = []
        for i in range(nr):
            o = bpy.data.objects.new('ray', me)
            bpy.context.scene.collection.objects.link(o)
            if not o.data.materials:
                o.data.materials.append(rm)
            o.parent = rr
            o.rotation_euler = (0, 0, 2 * math.pi * i / nr + rng.uniform(-0.1, 0.1))
            o.visible_shadow = False
            s = rng.uniform(0.7, 1.15)
            for f, a, k in ((peak - 3, 0.0, 0.3), (peak + 1, 0.55, 1.0 * s), (out_, 0.35, 1.05 * s),
                            (f0 + frames + 2, 0.0, 1.1 * s)):
                o.scale = (1, k, 1)
                o.keyframe_insert('scale', frame=f)
                fx._keyc(o, f, (1.0, 0.85, 0.4), a)
            rays_.append(o)
        for f, a in ((f0, 0.0), (f0 + frames + 2, math.radians(40))):
            rr.rotation_euler = (0, 0, a)
            rr.keyframe_insert('rotation_euler', frame=f)
        fx.show(rays_, peak - 3, f0 + frames + 3)
    # screen-space spark ring around the totem
    gm = [fx._fade_mat(f'totem_glit{i}', tex=f'particle/glitter_{i}', emit=5.0) for i in (1, 3, 5, 7)]
    for k in range(n_screen):
        o = fx._quad(near * rng.uniform(0.05, 0.1), gm[k % 4], None, 'tglit')
        o.parent = co
        a = rng.uniform(0, 2 * math.pi)
        sp = rng.uniform(0.6, 1.3) * near * 1.4
        st = peak - 2 + rng.randint(0, 4)
        Lf = rng.randint(12, 20)
        col = GREEN_YELLOW[k % len(GREEN_YELLOW)]
        for i in range(0, Lf + 1, 2):
            t = i / Lf
            r_ = sp * (1 - (1 - t) ** 2.2)
            o.location = (math.cos(a) * r_, math.sin(a) * r_ - 0.4 * near * t * t, -near * 0.98)
            o.keyframe_insert('location', frame=st + i)
            fx._keyc(o, st + i, col, 1.0 if t < 0.65 else 0.25)
        fx.vis(o, st, st + Lf + 1)
    # world burst from the subject
    if subject is not None:
        p0 = Vector(subject)
        for k in range(n_world):
            o = fx._quad(rng.uniform(0.09, 0.17), gm[k % 4], cam, 'tburst')
            v = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), 0)).normalized() * rng.uniform(1.5, 5.0)
            v.z = rng.uniform(4.0, 10.0)
            st = f0 + rng.randint(0, 10)
            Lf = rng.randint(22, 34)
            col = GREEN_YELLOW[k % len(GREEN_YELLOW)]
            q = p0 + Vector((rng.uniform(-.3, .3), rng.uniform(-.3, .3), rng.uniform(-.5, .5)))
            for i in range(0, Lf + 1):
                if i % 2 == 0 or i == Lf:
                    o.location = q
                    o.keyframe_insert('location', frame=st + i)
                    fx._keyc(o, st + i, col, 1.0 if i < Lf * 0.7 else 0.3)
                q = q + v / FPS
                v = v * 0.9 + Vector((0, 0, -0.55))
            fx.vis(o, st, st + Lf + 1)
        lt = fx._plight(p0 + Vector((0, 0, 0.4)), 0, (1.0, 0.85, 0.45), 0.5, 'totem_light')
        for f, e in ((f0 - 1, 0), (f0 + 2, 400), (peak + 6, 160), (f0 + frames + 6, 0)):
            lt.data.energy = e
            lt.data.keyframe_insert('energy', frame=f)
    if flash:
        fx.flash(cam, f0 + 1, f0 + 2, color=(1.0, 0.92, 0.6), strength=2.5)
    return dict(totem=tot, pivot=pivot, peak=peak, end=f0 + frames)
