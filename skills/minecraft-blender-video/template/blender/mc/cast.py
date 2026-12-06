"""cast: character factories and acting helpers for shot authors (API doc: references/cast.md).

Conventions (same as rigs.py): Blender coords (shot.mc() converts MC), every character faces -y at yaw 0,
`pos` is the feet position, frames are plate frames at 30 fps. Acting helpers key the rig and return it.
Bone offsets are given in each rig's ARMATURE space (front -y, up +z, native units) via rigs.key_loc/key_rot.
"""
import json
import math
import os
import random
import sys

import bpy
from mathutils import Matrix, Vector

from . import fx, props, rigs, shot as S

HERE = S.HERE
SKINS = rigs.SKINS
TRACKS = f'{HERE}/cache/track'
ENT = rigs.ENT


# =================================================================== shared
def _meshes(rig):
    return [o for o in rig.objs if o.type == 'MESH']


def _arma(rig):
    return getattr(rig, 'armature', rig.arm)


def _const(idb, path_prefix=None):
    ad = getattr(idb, 'animation_data', None)
    if ad and ad.action:
        for fc in ad.action.fcurves:
            if path_prefix is None or fc.data_path.startswith(path_prefix):
                for k in fc.keyframe_points:
                    k.interpolation = 'CONSTANT'


def _hurt_mats(rig):
    """Route every skin texture through a red-tint mix driven by the OBJECT colour (1 - green channel), so each
    object (also linked crowd duplicates) can flash independently by keying ob.color."""
    for o in _meshes(rig):
        for sl in o.material_slots:
            m = sl.material
            if not m or not m.use_nodes or m.get('hurt_tint'):
                continue
            nt = m.node_tree
            texs = [n for n in nt.nodes if n.type == 'TEX_IMAGE' and n.image and n.label != 'nohurt'
                    and n.outputs['Color'].links]
            if not texs:
                continue
            oi = nt.nodes.new('ShaderNodeObjectInfo')
            sep = nt.nodes.new('ShaderNodeSeparateColor')
            nt.links.new(oi.outputs['Color'], sep.inputs[0])
            inv = nt.nodes.new('ShaderNodeMath')
            inv.operation = 'SUBTRACT'
            inv.inputs[0].default_value = 1.0
            nt.links.new(sep.outputs[1], inv.inputs[1])
            # a flat-red mix at ~0.45 turned blue jeans magenta and hid who was hit. The tint is
            # now the texture's own luminance in red (detail kept), mixed in harder: fac = min(0.85, 1.8 * amount)
            gain = nt.nodes.new('ShaderNodeMath')
            gain.operation = 'MULTIPLY'
            gain.use_clamp = True
            gain.inputs[1].default_value = 2.2
            nt.links.new(inv.outputs[0], gain.inputs[0])
            cap = nt.nodes.new('ShaderNodeMath')
            cap.operation = 'MINIMUM'
            cap.inputs[1].default_value = 0.75
            nt.links.new(gain.outputs[0], cap.inputs[0])
            inv = cap
            aov = nt.nodes.new('ShaderNodeOutputAOV')   # env.grade: red_fix skips flashed pixels
            aov.aov_name = 'hurt'
            nt.links.new(cap.outputs[0], aov.inputs['Value'])
            for t in texs:
                links = [(l.to_node, l.to_socket) for l in t.outputs['Color'].links]
                mx = nt.nodes.new('ShaderNodeMix')
                mx.data_type = 'RGBA'
                mx.label = 'hurt'
                nt.links.new(inv.outputs[0], mx.inputs[0])
                nt.links.new(t.outputs['Color'], mx.inputs[6])
                bw = nt.nodes.new('ShaderNodeRGBToBW')
                nt.links.new(t.outputs['Color'], bw.inputs[0])
                red = nt.nodes.new('ShaderNodeMix')
                red.data_type = 'RGBA'
                red.blend_type = 'MULTIPLY'
                red.inputs[0].default_value = 1.0
                nt.links.new(bw.outputs[0], red.inputs[6])
                red.inputs[7].default_value = (2.2, 0.12, 0.08, 1)
                nt.links.new(red.outputs[2], mx.inputs[7])
                # the 0.75 mix left 25 % of blue cloth, so jeans read violet (hue 289). Pull the
                # green and blue channels down after the mix too: out *= (1, 1 - 0.6k, 1 - 1.1k).
                gb = nt.nodes.new('ShaderNodeMath')
                gb.operation = 'MULTIPLY_ADD'
                gb.inputs[1].default_value = -0.6
                gb.inputs[2].default_value = 1.0
                nt.links.new(inv.outputs[0], gb.inputs[0])
                cc = nt.nodes.new('ShaderNodeCombineColor')
                cc.inputs[0].default_value = 1.0
                bb = nt.nodes.new('ShaderNodeMath')     # blue pulled harder: night grades lift shadow blue
                bb.operation = 'MULTIPLY_ADD'
                bb.inputs[1].default_value = -1.1
                bb.inputs[2].default_value = 1.0
                bb.use_clamp = True
                nt.links.new(inv.outputs[0], bb.inputs[0])
                nt.links.new(gb.outputs[0], cc.inputs[1])
                nt.links.new(bb.outputs[0], cc.inputs[2])
                pull = nt.nodes.new('ShaderNodeMix')
                pull.data_type = 'RGBA'
                pull.blend_type = 'MULTIPLY'
                pull.inputs[0].default_value = 1.0
                nt.links.new(mx.outputs[2], pull.inputs[6])
                nt.links.new(cc.outputs[0], pull.inputs[7])
                for tn, ts in links:
                    if tn is mx:
                        continue
                    nt.links.new(pull.outputs[2], ts)
            m['hurt_tint'] = 1


HURT_AMOUNT = {'golem': 0.3}      # the iron golem's bright texture reads too red at the default


def hurt(rig, f, frames=8, amount=None):
    """Vanilla damage flash: the whole rig tints red from f for `frames` frames (constant keys).
    amount: tint strength (default 0.6, golem 0.3)."""
    if amount is None:
        amount = HURT_AMOUNT.get(getattr(rig, 'kind', ''), 0.6)
    for o in _meshes(rig):
        for ff, a in ((f - 1, 0.0), (f, amount), (f + frames, 0.0)):
            o.color = (1, 1 - a, 1 - a, 1)
            o.keyframe_insert('color', frame=ff)
        _const(o, 'color')
    return rig


def _strip_junk(rig):
    keep = []
    for o in rig.objs:
        if o.type == 'MESH' and o.parent is None:
            bpy.data.objects.remove(o)
        else:
            keep.append(o)
    rig.objs = keep


def hold_item(rig, name, bone, offset=(0, 0, 0), rot=(0, 0, 0), size=None):
    """Bone-parent a props.item(name) to any rig bone (offset in the bone's space, rot in degrees)."""
    ob = props.item(name, size=size)
    ob.parent = _arma(rig)
    ob.parent_type = 'BONE'
    ob.parent_bone = bone
    ob.location = offset
    ob.rotation_euler = tuple(math.radians(a) for a in rot)
    return ob


def bone_world(rig, bone, f=None, tail=True):
    """World position of a bone's tail (or head) at frame f (evaluates the scene)."""
    if f is not None:
        bpy.context.scene.frame_set(f)
    a = _arma(rig)
    pb = a.pose.bones[bone]
    return a.matrix_world @ (pb.tail if tail else pb.head)


def look_at(rig, target, f, frames=None, amount=1.0, limit=1.2):
    """Turn the head toward a world point, arriving at f (from the pose `frames` earlier if given).
    Works for golem, villager, illager and Steve."""
    bone = {'golem': 'Head', 'villager': 'Head.001', 'illager': 'Head.001', 'player': 'neck'}[rig.kind]
    sc = bpy.context.scene
    sc.frame_set(f)
    a = _arma(rig)
    pb = a.pose.bones[bone]
    eye = a.matrix_world @ (pb.head + (pb.tail - pb.head) * 0.4)
    d = a.matrix_world.to_3x3().normalized().inverted() @ (Vector(target) - eye)
    yaw = max(-limit, min(limit, math.atan2(d.x, -d.y))) * amount
    down = -math.atan2(d.z, math.hypot(d.x, d.y)) * amount
    if frames:
        sc.frame_set(f - frames)
        pb.rotation_mode = 'XYZ'
        pb.keyframe_insert('rotation_euler', frame=f - frames)
    if rig.kind == 'player':
        rig.key('neck', 'rotation_euler', (-down, yaw, 0), f)
    else:
        rigs.key_rot(rig, bone, (max(-0.6, min(0.7, down)), 0, yaw), f)
    return rig


def _ease(t):
    return t * t * (3 - 2 * t)


# =================================================================== IRON GOLEM 
CRACK = ['base', 'low', 'medium', 'high']


def iron_golem(pos=None, yaw=0.0, f=0, scale=0.95, rest=True):
    """Iron golem (MCprep Trainguy rig, vanilla iron_golem.png incl. vines, ~2.75 m).
    Adds: crack(g, stage, f), red hurt tint, golem_hand items. Faces -y at yaw 0.
    rest=False skips the frame-f placement/arm keys (for shots that key their own pre-roll). Either way, a later
    golem_fall that ends before f removes those rest keys so the fallen pose holds."""
    g = rigs.golem(scale=scale)
    _strip_junk(g)
    rigs._retex(g.objs, {'iron_golem.png': ENT + 'iron_golem/iron_golem.png'}, rough=0.45)
    rigs.cap_subsurf(g.objs)
    for o in g.objs:                        # metal sheen without going chrome
        for sl in getattr(o, 'material_slots', []):
            m = sl.material
            if m and m.use_nodes:
                b = next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
                if b:
                    b.inputs['Metallic'].default_value = 0.35
    _crack_nodes(g)
    _hurt_mats(g)
    g.items = {}
    g.arms_busy = False
    g._rest_frame = f if rest else None
    if pos is not None:
        if rest:
            g.at(pos, yaw, frame=f)
        else:
            g.at(pos, yaw)
    if rest:
        rigs.key_loc(g, 'Arm-R:IK', (0, 0, 0), f)
        rigs.key_loc(g, 'Arm-L:IK', (0, 0, 0), f)
    return g


_REST_PATHS = ('location', 'rotation_euler', 'pose.bones["Arm-R:IK"]', 'pose.bones["Arm-L:IK"]',
               'pose.bones["Head"]', 'pose.bones["Body:Upper"]')


def _drop_rest_keys(g, after):
    """Remove iron_golem()'s default keys if they sit after frame `after` (they would pull a fallen golem back up)."""
    rf = getattr(g, '_rest_frame', None)
    if rf is None or rf <= after:
        return
    ad = _arma(g).animation_data
    if ad and ad.action:
        for fc in ad.action.fcurves:
            if fc.data_path.startswith(_REST_PATHS):
                for k in [k for k in fc.keyframe_points if abs(k.co.x - rf) < 0.01]:
                    fc.keyframe_points.remove(k)
    g._rest_frame = None


def _crack_nodes(g):
    mats = set()
    for o in g.objs:
        for sl in getattr(o, 'material_slots', []):
            if sl.material and sl.material.use_nodes:
                mats.add(sl.material)
    g.crack_vals = {s: [] for s in CRACK[1:]}
    g.crack_emit = []
    for m in mats:
        nt = m.node_tree
        base = next((n for n in nt.nodes if n.type == 'TEX_IMAGE' and n.image
                     and os.path.basename(n.image.filepath) == 'iron_golem.png'), None)
        if base is None:
            continue
        links = [(l.to_node, l.to_socket) for l in base.outputs['Color'].links]
        vec = base.inputs['Vector'].links[0].from_socket if base.inputs['Vector'].links else None
        col = base.outputs['Color']
        hi_alpha = None
        for s in CRACK[1:]:
            t = nt.nodes.new('ShaderNodeTexImage')
            t.image = rigs._img(ENT + f'iron_golem/iron_golem_crackiness_{s}.png')
            t.interpolation = 'Closest'
            t.label = 'nohurt'
            if vec:
                nt.links.new(vec, t.inputs['Vector'])
            val = nt.nodes.new('ShaderNodeValue')
            val.label = 'crack_' + s
            val.outputs[0].default_value = 0.0
            mul = nt.nodes.new('ShaderNodeMath')
            mul.operation = 'MULTIPLY'
            nt.links.new(t.outputs['Alpha'], mul.inputs[0])
            nt.links.new(val.outputs[0], mul.inputs[1])
            mx = nt.nodes.new('ShaderNodeMix')
            mx.data_type = 'RGBA'
            nt.links.new(mul.outputs[0], mx.inputs[0])
            nt.links.new(col, mx.inputs[6])
            nt.links.new(t.outputs['Color'], mx.inputs[7])
            col = mx.outputs[2]
            g.crack_vals[s].append((nt, val))
            if s == 'high':
                hi_alpha = mul.outputs[0]
        for tn, ts in links:
            nt.links.new(col, ts)
        b = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if b is not None and hi_alpha is not None:
            em = nt.nodes.new('ShaderNodeMath')
            em.operation = 'MULTIPLY'
            em.label = 'crack_glow'
            em.inputs[1].default_value = 0.0
            nt.links.new(hi_alpha, em.inputs[0])
            b.inputs['Emission Color'].default_value = (1.0, 0.55, 0.22, 1)
            nt.links.new(em.outputs[0], b.inputs['Emission Strength'])
            g.crack_emit.append((nt, em))


def crack(g, stage, f, glow=6.0):
    """Swap the golem's crack texture at frame f: stage 'base' | 'low' | 'medium' | 'high' (or 0..3). Constant keys, so
    it works in both directions (raid: low->medium->high; repair: high->medium->low->base). 'high' also lights the
    cracks with a faint warm emission (glow). Call crack(g, 'base', 0) first when a shot starts uncracked."""
    if isinstance(stage, int):
        stage = CRACK[stage]
    for s, lst in g.crack_vals.items():
        for nt, val in lst:
            val.outputs[0].default_value = 1.0 if s == stage else 0.0
            val.outputs[0].keyframe_insert('default_value', frame=f)
    for nt, em in g.crack_emit:
        em.inputs[1].default_value = glow if stage == 'high' else 0.0
        em.inputs[1].keyframe_insert('default_value', frame=f)
    for lst in list(g.crack_vals.values()) + [g.crack_emit]:
        for nt, _ in lst:
            _const(nt)
    return g


def golem_hand(g, name='poppy', f_on=None, f_off=None, side='R'):
    """Put an item in the golem's hand (between the fingers), visible f_on..f_off."""
    ob = hold_item(g, name, f'Arm-{side}:Bend3', offset=(0, 0.55, -0.15), rot=(90, 0, 0), size=0.5)
    fx.show([ob], f_on, f_off)
    g.items[name] = ob
    return ob


def golem_walk(g, pts, f0, f1, period=40, stride=0.55):
    """Heavy patrol walk (feet IK + body drop on each strike = the clank; arms swing unless g.arms_busy)."""
    rigs.path_walk(g, pts, f0, f1, period=period, stride=stride, lift=0.2, bob=0.06)
    return g


def golem_idle(g, f0, f1, seed=1):
    """Slow breathing sway so a standing golem is never frozen (frame 0 already moving)."""
    rng = random.Random(seed)
    for f in range(f0, f1 + 1, 30):
        rigs.key_rot(g, 'Body:Upper', (0.02 * math.sin(f / 9), 0, 0.03 * math.sin(f / 13 + rng.random())), f)
    return g


def golem_offer(g, f, frames=14, side='R', low=False, bend=0.22, hold=None, item='poppy'):
    """Arm raise / offer: the arm comes up and forward (to a baby's height with low=True, chest height otherwise),
    the body bends forward by `bend` and the head looks down, arriving at f. Adds the item to the hand if missing.
    hold: frame to lower the arm again (golem_lower) or None to hold to the end."""
    sx = -1 if side == 'R' else 1
    if item and item not in g.items:
        golem_hand(g, item, side=side)
    ik = f'Arm-{side}:IK'
    rigs.key_loc(g, ik, (0, 0, 0), f - frames)
    rigs.key_loc(g, ik, (-sx * 0.15, -0.5, 0.25), f - frames // 2)
    target = (-sx * 0.2, -1.4, 1.0) if low else (-sx * 0.18, -1.5, 1.45)
    rigs.key_loc(g, ik, target, f)
    rigs.key_rot(g, 'Body:Upper', (0, 0, 0), f - frames)
    rigs.key_rot(g, 'Body:Upper', (bend * (0.8 if low else 1.0), 0, sx * 0.06), f)
    rigs.key_rot(g, 'Head', (0, 0, 0), f - frames)
    rigs.key_rot(g, 'Head', (0.35 if low else 0.15, 0, 0), f)
    g.arms_busy = True
    if hold is not None:
        golem_lower(g, hold, side=side)
    return g


def golem_lower(g, f, frames=12, side='R'):
    """Lower the offering arm back to rest, arriving at f."""
    ik = f'Arm-{side}:IK'
    bpy.context.scene.frame_set(f - frames)
    g.pb[ik].keyframe_insert('location', frame=f - frames)
    g.pb['Body:Upper'].keyframe_insert('rotation_euler', frame=f - frames)
    rigs.key_loc(g, ik, (0, 0, 0), f)
    rigs.key_rot(g, 'Body:Upper', (0, 0, 0), f)
    return g


def golem_fling(g, f, target=None, height=7.0, both=True):
    """Vanilla iron-golem attack: both arms whip up from low-forward, contact at f; `target` (a rig or object) is
    launched straight up from where it stands (height m, ballistic). Returns g."""
    sides = ('R', 'L') if both else ('R',)
    for s in sides:
        sx = -1 if s == 'R' else 1
        ik = f'Arm-{s}:IK'
        rigs.key_loc(g, ik, (0, 0, 0), f - 10)
        rigs.key_loc(g, ik, (-sx * 0.1, -0.9, 0.3), f - 3)           # wind: hands low-forward
        rigs.key_loc(g, ik, (-sx * 0.15, -1.2, 2.4), f + 1)           # whip up over the head
        rigs.key_loc(g, ik, (-sx * 0.1, -0.6, 1.2), f + 8)
        rigs.key_loc(g, ik, (0, 0, 0), f + 18)
    rigs.key_rot(g, 'Body:Upper', (0, 0, 0), f - 10)
    rigs.key_rot(g, 'Body:Upper', (0.22, 0, 0), f - 3)
    rigs.key_rot(g, 'Body:Upper', (-0.12, 0, 0), f + 2)
    rigs.key_rot(g, 'Body:Upper', (0, 0, 0), f + 16)
    if target is not None:
        launch(target, f, height=height)
    return g


def launch(target, f, height=7.0, frames=None, drift=(0, 0, 0), spin=0.0):
    """Throw a rig/object straight up from its position at f (v0 = sqrt(2 g h), g = 32 m/s^2 MC-ish gravity);
    keys up and back down to the start (or `frames` frames)."""
    ob = target.arm if hasattr(target, 'arm') else target
    sc = bpy.context.scene
    sc.frame_set(f)
    p0 = ob.location.copy()
    gr = 32.0
    v0 = math.sqrt(2 * gr * height)
    T = int(2 * v0 / gr * 30) if frames is None else frames
    dr = Vector(drift)
    for i in range(0, T + 1):
        t = i / 30
        ob.location = p0 + dr * t + Vector((0, 0, max(0.0, v0 * t - 0.5 * gr * t * t)))
        ob.keyframe_insert('location', frame=f + i)
        if spin:
            ob.rotation_euler.x = spin * t
            ob.keyframe_insert('rotation_euler', frame=f + i)
    return ob


def golem_punch(g, f, side='R', recoil=10):
    """A straight heavy punch: the arm winds back, contact forward at shoulder height at f, then returns."""
    sx = -1 if side == 'R' else 1
    ik = f'Arm-{side}:IK'
    rigs.key_loc(g, ik, (0, 0, 0), f - 9)
    rigs.key_loc(g, ik, (0, 0.6, 0.6), f - 4)
    rigs.key_loc(g, ik, (-sx * 0.25, -1.7, 1.55), f)
    rigs.key_loc(g, ik, (-sx * 0.2, -1.4, 1.3), f + 3)
    rigs.key_loc(g, ik, (0, 0, 0), f + recoil + 6)
    rigs.key_rot(g, 'Body:Upper', (0, 0, 0), f - 9)
    rigs.key_rot(g, 'Body:Upper', (-0.05, 0, -sx * 0.25), f - 4)
    rigs.key_rot(g, 'Body:Upper', (0.15, 0, sx * 0.3), f)
    rigs.key_rot(g, 'Body:Upper', (0, 0, 0), f + recoil + 6)
    return g


def get_hit(rig, f, back=0.12, frames=8):
    """Any rig takes a hit at f: red tint plus a small recoil of the upper body (golem/villager/illager/Steve)."""
    hurt(rig, f, frames=frames)
    bone = {'golem': 'Body:Upper', 'villager': 'TorsoBend', 'illager': 'TorsoBend', 'player': 'upperBody'}.get(rig.kind)
    if bone and bone in rig.pb:
        rigs.key_rot(rig, bone, (0, 0, 0), f - 1)
        rigs.key_rot(rig, bone, (-back * 2, 0, 0), f + 1)
        rigs.key_rot(rig, bone, (0, 0, 0), f + frames)
    return rig


def _golem_pose_world(g, feet, yaw, tilt, lift=0.0):
    """Armature loc/rot for a golem pivoting forward by `tilt` (rad) about its feet; lift raises the body by
    lift*sin(tilt) so a prone golem rests ON the ground instead of half inside it."""
    R = Matrix.Rotation(math.radians(yaw), 4, 'Z') @ Matrix.Rotation(tilt, 4, 'X')    # +x tilt = tip toward -y
    loc = Vector(feet) + (R.to_3x3() @ Vector((0, 0, g.zoff))) + Vector((0, 0, lift * math.sin(tilt)))
    return loc, R.to_euler('XYZ')


def golem_fall(g, f0, f1, over=None, yaw=None, lift=0.0, body_lift=0.33, side=0.8):
    """The golem drops forward and ends fully prone, face-down on the ground (90 deg, body resting on its front),
    pivoting about his feet from f0 (standing) to f1, gravity ease-in. Keeps the pose after f1 (lying).
    over: a world point (e.g. comp.rim()) that ends up under his RIGHT arm: he lies beside it (chest `side` m to
    its left) with the right arm draped over its top ("the composter under his arm"). Without `over` he falls in
    place. lift: extra height; body_lift: half the body depth (keeps the chest out of the ground).
    iron_golem()'s default frame-f keys are removed when they come after f1 (pre-roll falls)."""
    sc = bpy.context.scene
    sc.frame_set(f0)
    yaw = math.degrees(g.arm.rotation_euler.z) if yaw is None else yaw
    start_feet = g.arm.location - Vector((0, 0, g.zoff))
    feet = start_feet.copy()
    tilt = math.radians(90)
    yr = math.radians(yaw)
    fwd = Vector((math.sin(yr), -math.cos(yr), 0))
    right = Vector((-math.cos(yr), -math.sin(yr), 0))          # rig's right = -x local
    chest = 1.5 * g.scale / 0.95
    if over is not None:
        o = Vector(over)
        c = o - right * side * g.scale / 0.95
        feet = c - fwd * chest
        feet.z = start_feet.z
    bl = body_lift * g.scale / 0.95 + lift
    g.arm.keyframe_insert('location', frame=f0)
    g.arm.keyframe_insert('rotation_euler', frame=f0)
    n = max(1, f1 - f0)
    for i in range(1, n + 1):
        t = i / n
        fp = start_feet.lerp(feet, _ease(t))
        loc, rot = _golem_pose_world(g, fp, yaw, tilt * t * t, bl)
        g.arm.location, g.arm.rotation_euler = loc, rot
        g.arm.keyframe_insert('location', frame=f0 + i)
        g.arm.keyframe_insert('rotation_euler', frame=f0 + i)
    # prone, armature space: local +z = world forward (toward the head), local +y = world UP, -x = his right
    arms = {'R': (-0.5, 0.75 if over is not None else 0.1, 1.15), 'L': (0.55, 0.05, 0.9)}
    for s in ('R', 'L'):
        rigs.key_loc(g, f'Arm-{s}:IK', (0, 0, 0), f0)
        rigs.key_loc(g, f'Arm-{s}:IK', arms[s], f1)
    rigs.key_rot(g, 'Head', (0, 0, 0), f0)
    rigs.key_rot(g, 'Head', (-0.15, 0, -0.6 if over is not None else 0.5), f1)   # face turned toward the composter
    rigs.key_rot(g, 'Body:Upper', (0, 0, 0), f0)
    rigs.key_rot(g, 'Body:Upper', (0, 0, 0), f1)
    g.arms_busy = True
    g._lying = (feet, yaw, tilt, bl)
    _drop_rest_keys(g, f1)
    return g


def golem_get_up(g, f0, f1, stand=None):
    """Reverse of golem_fall: from lying (at f0) to standing at `stand` (feet; default the lying feet) at f1."""
    ly = getattr(g, '_lying', None) or (g.arm.location - Vector((0, 0, g.zoff)), 0.0, math.radians(90), 0.33)
    feet, yaw, tilt = ly[:3]
    bl = ly[3] if len(ly) > 3 else 0.0
    stand = Vector(stand) if stand is not None else feet
    n = max(1, f1 - f0)
    for i in range(0, n + 1):
        t = _ease(i / n)
        loc, rot = _golem_pose_world(g, feet.lerp(stand, t), yaw, tilt * (1 - t), bl)
        g.arm.location, g.arm.rotation_euler = loc, rot
        g.arm.keyframe_insert('location', frame=f0 + i)
        g.arm.keyframe_insert('rotation_euler', frame=f0 + i)
    for s in ('R', 'L'):
        bpy.context.scene.frame_set(f0)
        g.pb[f'Arm-{s}:IK'].keyframe_insert('location', frame=f0)
        rigs.key_loc(g, f'Arm-{s}:IK', (0, -0.6, -0.2), f0 + n // 2)       # push off the ground
        rigs.key_loc(g, f'Arm-{s}:IK', (0, 0, 0), f1)
    bpy.context.scene.frame_set(f0)
    g.pb['Head'].keyframe_insert('rotation_euler', frame=f0)
    rigs.key_rot(g, 'Head', (0, 0, 0), f1)
    g.pb['Body:Upper'].keyframe_insert('rotation_euler', frame=f0)
    rigs.key_rot(g, 'Body:Upper', (0, 0, 0), f1)
    g.arms_busy = False
    return g


def hand_twitch(g, f, side='R'):
    """The lying golem's hand twitches (the hand lifts a little, fingers curl)."""
    ik = f'Arm-{side}:IK'
    bpy.context.scene.frame_set(f)
    g.pb[ik].keyframe_insert('location', frame=f)
    base = g.pb[ik].location.copy()
    g.pb[ik].location = base + rigs.arma_vec(g, ik, Vector((0, 0, 0.15)))
    g.pb[ik].keyframe_insert('location', frame=f + 3)
    g.pb[ik].location = base
    g.pb[ik].keyframe_insert('location', frame=f + 7)
    for fn in ('Finger1', 'Finger2', 'Finger3'):
        b = f'Arm-{side}:{fn}'
        if b in g.pb:
            g.key(b, 'rotation_euler', (0, 0, 0), f)
            g.key(b, 'rotation_euler', (0, 0, 0.6), f + 3)
            g.key(b, 'rotation_euler', (0, 0, 0), f + 8)
    return g


def nametag_anchor(g):
    """(rig, bone, offset) of the vanilla nameplate anchor: head top + 0.5 block."""
    return (g, 'Head', (0, 0, 0.5))


# =================================================================== VILLAGERS
SKIN = {'plains': 'plain', 'farmer': 'farmer', 'fletcher': 'fletcher', 'priest': 'cleric', 'cleric': 'cleric',
        'librarian': 'librarian', 'kid': 'baby_plains', 'toddler': 'baby_plains', 'baby': 'baby_plains',
        'shepherd': 'shepherd', 'armorer': 'armorer', 'toolsmith': 'toolsmith', 'nitwit': 'nitwit'}


def villager(kind='plains', pos=None, yaw=0.0, f=0):
    """Villager factory. kind: plains | farmer | fletcher | priest | librarian | kid (baby plains)
    | toddler (smaller baby, bigger head) | baby | any profession in cache/skins. Returns a rigs.Rig (kind 'villager')
    with .vkind, .baby, .head_scale."""
    if not os.path.exists(f'{SKINS}/plain.png'):
        raise FileNotFoundError(f'{SKINS}/plain.png missing: run python3 blender/tools/make_skins.py')
    baby = kind in ('kid', 'toddler', 'baby')
    scale = rigs.V_SCALE * (0.5 if kind == 'toddler' else 0.55) if baby else None
    v = rigs.villager(SKIN.get(kind, kind), baby=baby, scale=scale)
    v.vkind, v.baby = kind, baby
    v.head_scale = 1.55 if kind == 'toddler' else (1.4 if baby else 1.0)
    if baby:
        v.pb['Head.001'].scale = (v.head_scale,) * 3
    _hurt_mats(v)
    v.items = {}
    if pos is not None:
        v.at(pos, yaw, frame=f)
    for s in ('Left', 'Right'):
        rigs.key_loc(v, f'{s}Arm.IK', (0, 0, 0), f)
    return v


def eye_height(v):
    """Eye height above the feet (m) for a villager-family rig, honouring the baby head scale."""
    return v.scale * (2.4 + 0.42 * getattr(v, 'head_scale', 1.0))


def villager_hand(v, name, f_on=None, f_off=None, side='Right'):
    """Item in a villager/illager hand (wrist bone), visible f_on..f_off."""
    ob = hold_item(v, name, f'{side}Arm.Wrist', offset=(0, 0.25, -0.12), rot=(90, 0, 0), size=0.5)
    fx.show([ob], f_on, f_off)
    v.items[name] = ob
    return ob


def vwalk(v, pts, f0, f1, run=False):
    """Walk (period 22) or run (period 12, longer stride, leaning forward) along feet points."""
    rigs.path_walk(v, pts, f0, f1, period=12 if run else 22, stride=0.8 if run else 0.5, lift=0.3 if run else 0.2,
                   bob=0.07 if run else 0.04)
    if run:
        rigs.key_rot(v, 'TorsoBend', (0.18, 0, 0), f0)
        rigs.key_rot(v, 'TorsoBend', (0.18, 0, 0), f1)
    return v


def scatter(vs, center, f0, f1, dist=9.0, seed=3, delay=(0, 10)):
    """Everyone ran: each villager bolts radially away from `center` with a little zig-zag, panicked head turns."""
    rng = random.Random(seed)
    c = Vector(center)
    for v in vs:
        bpy.context.scene.frame_set(f0)
        p = v.arm.location - Vector((0, 0, v.zoff))
        d = p - c
        d.z = 0
        if d.length < 1e-3:
            d = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), 0))
        d.normalize()
        side = Vector((-d.y, d.x, 0)) * rng.uniform(-1.2, 1.2)
        st = f0 + rng.randint(*delay)
        pts = [p, p + d * dist * 0.45 + side, p + d * dist]
        v.at(p, math.degrees(math.atan2(d.x, -d.y)), frame=st - 1)
        vwalk(v, pts, st, f1, run=True)
        for f in range(st, f1, rng.randint(8, 14)):
            rigs.key_rot(v, 'Head.001', (-0.15, 0, rng.uniform(-0.6, 0.6)), f)
    return vs


def throw(v, name, f, target, flight=16, height=1.4, side='Right', frames=60):
    """Villager throws an item: arm winds up and flings forward at f, the item flies from the hand to `target`
    (world point) and then lies bobbing. Returns the item entity."""
    ik = f'{side}Arm.IK'
    rigs.key_loc(v, ik, (0, 0, 0), f - 10)
    rigs.key_loc(v, ik, (0, 0.2, 1.1), f - 4)
    rigs.key_loc(v, ik, (0, -0.95, 0.85), f)
    rigs.key_loc(v, ik, (0, 0, 0), f + 12)
    villager_hand(v, name, f - 10, f)
    p0 = bone_world(v, f'{side}Arm.Wrist', f)
    return props.item_pop(name, p0, f, land=target, flight=flight, height=height, frames=frames)


def take(v, f, ob, name='poppy', side='Right', reach=(0, -0.8, 0.6), frames=8):
    """Reach out and take an object (the poppy): the arm extends, arriving at f; from f a held copy is shown in the
    hand and `ob` is hidden. Returns the held copy."""
    ik = f'{side}Arm.IK'
    rigs.key_loc(v, ik, (0, 0, 0), f - frames)
    rigs.key_loc(v, ik, reach, f)
    rigs.key_loc(v, ik, (0, -0.5, 0.45), f + 10)
    held = hold_item(v, name, f'{side}Arm.Wrist', offset=(0, 0.25, -0.12), rot=(90, 0, 0), size=0.42)
    fx.show([held], f, None)
    if ob is not None:
        fx.show([ob], None, f)
    return held


def cheer(v, f0, f1, height=0.45, period=14, arms=True):
    """Celebration jumps (Hero of the Village): hops in place with arms thrown up."""
    bpy.context.scene.frame_set(f0)
    base = v.arm.location.copy()
    f = f0
    while f + period <= f1 + 1:
        for i in range(0, period + 1, 2):
            t = i / period
            v.arm.location = base + Vector((0, 0, height * 4 * t * (1 - t)))
            v.arm.keyframe_insert('location', frame=f + i)
        if arms:
            for s, sx in (('Left', 1), ('Right', -1)):
                rigs.key_loc(v, f'{s}Arm.IK', (sx * 0.2, -0.2, 0.6), f)
                rigs.key_loc(v, f'{s}Arm.IK', (sx * 0.4, -0.2, 1.7), f + period // 2)
        f += period
    return v


def nod(v, f, depth=0.25):
    """Small villager nod (the 'hmm')."""
    rigs.key_rot(v, 'Head.001', (0, 0, 0), f)
    rigs.key_rot(v, 'Head.001', (depth, 0, 0), f + 5)
    rigs.key_rot(v, 'Head.001', (0, 0, 0), f + 11)
    return v


# ---------------------------------------------------------------- A baby villager and the composter
def _sunk_feet(m, comp, peek):
    """Feet height so that the eyes sit `peek` m above the composter rim."""
    return comp.rim().z + peek - eye_height(m)


def composter_hop_in(m, comp, f, frames=12, peek=0.07, cam=None):
    """A baby villager hops from where he stands (at f - frames) up and into the composter, landing sunk to eye level at f,
    compost particles if cam is given."""
    sc = bpy.context.scene
    f0 = f - frames
    sc.frame_set(f0)
    p0 = m.arm.location - Vector((0, 0, m.zoff))
    c = comp.root.matrix_world.translation.copy()
    c.z = _sunk_feet(m, comp, peek)
    top = comp.rim().z + 0.45
    m.arm.keyframe_insert('location', frame=f0)
    for i in range(1, frames + 1):
        t = i / frames
        q = p0.lerp(c, t)
        q.z = (1 - t) ** 2 * p0.z + 2 * (1 - t) * t * (2 * top - 0.5 * (p0.z + c.z)) + t * t * c.z
        m.arm.location = q + Vector((0, 0, m.zoff))
        m.arm.keyframe_insert('location', frame=f0 + i)
    for s in ('Left', 'Right'):
        rigs.key_loc(m, f'{s}Leg.IK', (0, 0, 0), f0)
        rigs.key_loc(m, f'{s}Leg.IK', (0, 0.1, 0.35), f0 + frames // 2)
        rigs.key_loc(m, f'{s}Leg.IK', (0, 0, 0), f)
    if cam is not None:
        fx.compost_particles(cam, comp.rim(), f, n=14)
    return m


def composter_sink(m, comp, f0, f1, peek=0.07):
    """Sink from wherever he is at f0 to eyes-and-nose over the rim (peek m above it) at f1."""
    sc = bpy.context.scene
    sc.frame_set(f0)
    m.arm.keyframe_insert('location', frame=f0)
    q = m.arm.location.copy()
    q.z = _sunk_feet(m, comp, peek) + m.zoff
    m.arm.location = q
    m.arm.keyframe_insert('location', frame=f1)
    return m


def composter_peek(m, comp, f, up=0.18, frames=14, peek=0.07, hold=None):
    """The rim peek: from eyes-only, slowly rise `up` m (more face shows) arriving at f; sink back by `hold`."""
    c = comp.root.matrix_world.translation.copy()
    z0 = _sunk_feet(m, comp, peek) + m.zoff
    for ff, z in ((f - frames, z0), (f, z0 + up)):
        m.arm.location = Vector((c.x, c.y, z))
        m.arm.keyframe_insert('location', frame=ff)
    if hold is not None:
        m.arm.location = Vector((c.x, c.y, z0))
        m.arm.keyframe_insert('location', frame=hold)
    return m


def composter_climb_out(m, comp, f0, f1, out, yaw=None):
    """Climb out: rises with hands on the rim (f0..mid), then hops down to `out` (feet) at f1."""
    sc = bpy.context.scene
    sc.frame_set(f0)
    p0 = m.arm.location.copy()
    m.arm.keyframe_insert('location', frame=f0)
    mid = f0 + int((f1 - f0) * 0.55)
    rim = comp.rim()
    q = p0.copy()
    q.z = rim.z - 0.1 + m.zoff
    m.arm.location = q
    m.arm.keyframe_insert('location', frame=mid)
    o = Vector(out)
    top = rim.z + 0.15 + m.zoff
    for i in range(1, f1 - mid + 1):
        t = i / (f1 - mid)
        r = q.lerp(o + Vector((0, 0, m.zoff)), t)
        r.z = (1 - t) ** 2 * q.z + 2 * (1 - t) * t * top + t * t * (o.z + m.zoff)
        m.arm.location = r
        m.arm.keyframe_insert('location', frame=mid + i)
    for s, sx in (('Left', 1), ('Right', -1)):
        rigs.key_loc(m, f'{s}Arm.IK', (0, 0, 0), f0)
        rigs.key_loc(m, f'{s}Arm.IK', (sx * 0.1, -0.55, 1.0), mid - 4)
        rigs.key_loc(m, f'{s}Arm.IK', (0, 0, 0), f1)
    if yaw is not None:
        m.arm.rotation_euler = (0, 0, math.radians(yaw))
        m.arm.keyframe_insert('rotation_euler', frame=mid)
    return m


def composter_take(m, f, ob):
    """A baby villager takes the poppy: a small reach up, held from f."""
    return take(m, f, ob, reach=(0, -0.85, 0.9), frames=10)


def _eye_objs(v):
    return [o for o in v.objs if o.type == 'MESH' and ('Pupil' in o.name or 'EyeWhite' in o.name)]


def blink(v, f, frames=3):
    """Villager blink: the eye whites/pupils squash for `frames` frames."""
    for o in _eye_objs(v):
        for ff, s in ((f - 1, 1.0), (f, 0.1), (f + frames, 1.0)):
            o.scale = (o.scale.x, o.scale.y, s)
            o.keyframe_insert('scale', frame=ff)
    return v


def eyes_wide(v, f, amount=1.6, frames=4):
    """Eyes go wide: pupils + whites grow."""
    for o in _eye_objs(v):
        o.keyframe_insert('scale', frame=f - frames)
        o.scale = (o.scale.x * 1.15, o.scale.y, o.scale.z * amount)
        o.keyframe_insert('scale', frame=f)
    return v


# =================================================================== STEVE
STEVE_ITEMS = {'sword': 'sword', 'bread': 'bread', 'torch': 'torch', 'name_tag': 'name_tag', 'iron_ingot': 'iron_ingot',
               'ominous_bottle': 'ominous_bottle', 'poppy': 'poppy', 'dirt': 'dirt', 'water_bottle': 'water_bottle'}
HOLD = dict(offset=(0, 0.35, 0.0), rot=(0, 0, -45), scale=2.0)
# Tools (sword, pickaxe, axe, shovel, hoe) use vanilla's thirdperson_righthand transform from the jar's
# models/item/handheld.json (rotation [0,-90,55], translation [0,4,0.5], scale 0.85) through ItemInHandLayer
# (arm Rx(-90) Ry(180), translate (1/16, 0.125, -0.625)): the handle passes through the fist at the bottom of the arm,
# the sprite plane is vertical along the facing and the blade points straight forward (~4 deg down) from a hanging
# arm, so it rises with the arm. The generic HOLD hung tools by their middle, blade back/down.
TOOL_HOLD = dict(offset=(-0.125, -0.0625, -0.7514), rot=(0.01, 125.0, 90.0), scale=4.47)   # vanilla size: sprite 0.85 block = 0.765 m (arm scale 0.45, item 0.38)
TOOLS = ('sword', 'pickaxe', '_axe', 'shovel', '_hoe', 'hoe')


def _is_tool(name):
    return any(t in name for t in TOOLS)
REST_R = (0, -0.15, -0.35)


def face_fill(st, energy=22.0, color=(1.0, 0.9, 0.8)):
    """Warm-white fill 0.9 m in front of Steve's face, riding with him (no maroon skin in the sunset grade)."""
    d = bpy.data.lights.new('steve_fill', 'POINT')
    d.energy, d.color, d.shadow_soft_size, d.use_shadow = energy, color, 0.45, False
    lt = bpy.data.objects.new('steve_fill', d)
    bpy.context.scene.collection.objects.link(lt)
    lt.parent = st.arm
    lt.location = Vector((0.15, -0.9, 1.62 - st.zoff + 0.1)) / st.arm.scale[0]
    return lt


def steve(pos=None, yaw=0.0, f=0, item=None, fill=True, fill_energy=22.0, skin='steve'):
    """A player (FancyFeet rig, 1.8 m), arms down. skin: vanilla name ('alex', 'kai'...) or a 64x64 classic skin PNG. item: held from f (see give). fill: face fill light."""
    st = rigs.steve(skin)
    rigs.stand_pose(st, f)
    _hurt_mats(st)
    st.items, st.held = {}, [(-100000, None)]
    if pos is not None:
        st.at(pos, yaw, frame=f)
    if item:
        give(st, item, f)
    st.fill = face_fill(st, fill_energy) if fill else None
    return st


def _steve_item(st, name):
    if name not in st.items:
        ob = props.item(STEVE_ITEMS.get(name, name), size=0.38)
        rigs.hold(st, ob, **(TOOL_HOLD if _is_tool(STEVE_ITEMS.get(name, name)) else HOLD))
        st.items[name] = ob
    return st.items[name]


def give(st, name, f=0):
    """Switch Steve's held item at frame f (None = empty hand): sword, bread, torch, name_tag, iron_ingot,
    ominous_bottle, poppy, dirt, water_bottle (or any props.ITEMS key)."""
    if name:
        _steve_item(st, name)
    st.held = sorted([e for e in st.held if e[0] != f] + [(f, name)], key=lambda e: e[0])
    for nm, ob in st.items.items():
        ad = ob.animation_data
        if ad and ad.action:
            for fc in [fc for fc in ad.action.fcurves if fc.data_path in ('hide_render', 'hide_viewport')]:
                ad.action.fcurves.remove(fc)
        for ff, it in st.held:
            ob.hide_render = ob.hide_viewport = it != nm
            ob.keyframe_insert('hide_render', frame=max(ff, -1000))
            ob.keyframe_insert('hide_viewport', frame=max(ff, -1000))
        _const(ob, 'hide')
    return st.items.get(name)


def _move(st, pts, f0, f1, period=18, stride=0.55, lift=0.22, bob=0.06, arms=True, face=None, jump=None):
    """Feet along pts with a walk cycle. face: fixed yaw (strafing) or None (face travel). jump: (every, height,
    air_frames) for sprint-jumping."""
    pts = [Vector(p) for p in pts]
    segs = [(pts[i + 1] - pts[i]).length for i in range(len(pts) - 1)]
    total = sum(segs) or 1
    for f in range(f0, f1 + 1):
        t = (f - f0) / max(1, f1 - f0) * total
        i, acc = 0, 0
        while i < len(segs) - 1 and acc + segs[i] < t:
            acc += segs[i]
            i += 1
        k = (t - acc) / (segs[i] or 1)
        p = pts[i].lerp(pts[i + 1], min(1, k))
        d = pts[i + 1] - pts[i]
        z = 0.0
        if jump:
            every, h, air = jump
            ph = (f - f0) % every
            if ph < air:
                u = ph / air
                z = 4 * h * u * (1 - u)
        st.arm.location = p + Vector((0, 0, st.zoff + z))
        st.arm.keyframe_insert('location', frame=f)
        yaw = face if face is not None else (math.degrees(math.atan2(d.x, -d.y)) if d.length > 1e-4 else None)
        if yaw is not None:
            st.arm.rotation_euler = (0, 0, math.radians(yaw))
            st.arm.keyframe_insert('rotation_euler', frame=f)
        rigs.walk_pose(st, f, phase=2 * math.pi * (f - f0) / period, stride=stride, lift=lift, bob=bob, arms=arms)
    return st


def walk(st, pts, f0, f1, period=18, arms=True):
    """Walk along feet points, then stand."""
    _move(st, pts, f0, f1, period=period, arms=arms)
    rigs.stand_pose(st, f1 + 1)
    return st


def sprint_jump(st, pts, f0, f1, every=16, height=1.15, air=12, arms=True):
    """Vanilla sprint-jumping: fast stride (period 10), a 1.15 m hop every `every` frames, body leaning in."""
    _move(st, pts, f0, f1, period=10, stride=0.95, lift=0.35, bob=0.05, arms=arms, jump=(every, height, air))
    st.key('upperBody', 'rotation_euler', (-0.18, 0, 0), f0)
    st.key('upperBody', 'rotation_euler', (-0.18, 0, 0), f1)
    return st


def strafe(st, a, b, f0, f1, face_yaw, hop_every=None, back_and_forth=1):
    """Strafe sideways between a and b while facing `face_yaw` (deg); back_and_forth > 1 ping-pongs; optional hops."""
    pts = ([Vector(a), Vector(b)] * (back_and_forth + 1))[:back_and_forth + 1]
    _move(st, pts, f0, f1, period=12, stride=0.6, lift=0.25, face=face_yaw,
          jump=(hop_every, 1.1, 12) if hop_every else None)
    return st


def punch(st, f, hand='R'):
    """Punch / attack swing (sword or fist): arm chops from up-back to forward-down, contact at f."""
    name = 'IK Hand.R' if hand == 'R' else 'IK hand.L'
    for ff, loc in ((f - 6, (0, 0.2, 0.2)), (f - 3, (0, 0.6, 2.2)), (f, (0.05, 2.0, 0.7)), (f + 7, REST_R)):
        st.key(name, 'location', loc, ff)
    return st


def swing(st, f0, f1, period=8):
    """Repeated punch/mine loop between f0 and f1."""
    rigs.swing(st, f0, f1, period=period, up=(0, 0.5, 2.3), down=(0, 2.0, 0.6))
    st.key('IK Hand.R', 'location', REST_R, f1 + 6)
    return st


def place(st, f, up=0.6):
    """Place a block / torch: the right arm punches forward, contact at f."""
    for ff, loc in ((f - 6, (0.0, 0.3, 0.0)), (f - 2, (0.05, 1.4, up + 1.0)), (f, (0.05, 2.0, up)), (f + 7, REST_R)):
        st.key('IK Hand.R', 'location', loc, ff)
    return st


use = place      # right-click use (name tag on the golem, iron ingot repair) is the same reach


def raise_item(st, f, frames=6, up=(0, 1.0, 2.0)):
    """Hold the item up in front of him (name tag / ingot reveal), arriving at f; holds until the next key."""
    st.key('IK Hand.R', 'location', REST_R, f - frames)
    st.key('IK Hand.R', 'location', up, f)
    return st


def eat(st, f0, f1, cam=None, item='bread', every=10):
    """Eating: hand to mouth, head down, munch every `every` frames, item-texture crumbs (cam given). Combine with
    walk/sprint_jump(arms=False)."""
    if st.held[-1][1] != item:
        give(st, item, f0 - 4)
    for f in range(f0, f1 + 1, every):
        st.key('IK Hand.R', 'location', (-0.3, 0.55, 1.05), f)
        st.key('IK Hand.R', 'location', (-0.3, 0.5, 0.95), f + every // 2)
        st.key('neck', 'rotation_euler', (-0.3, 0, 0), f)
        if cam is not None:
            mouth = bone_world(st, 'neck', f + 2)
            fx.item_crumbs(cam, mouth + Vector((0, 0, 0.1)), f + 2, tex=props.ITEMS.get(item, item), seed=f)
    st.key('IK Hand.R', 'location', REST_R, f1 + 8)
    st.key('neck', 'rotation_euler', (0, 0, 0), f1 + 8)
    return st


def drink(st, f0, f1, cam=None, item='ominous_bottle', swirl=(0.1, 0.35, 0.4)):
    """Drinking: bottle up to the mouth, head tipped back; potion swirl around him (cam given) from the end."""
    give(st, item, f0 - 6)
    st.key('IK Hand.R', 'location', REST_R, f0 - 6)
    for f in range(f0, f1 + 1, 8):
        st.key('IK Hand.R', 'location', (-0.35, 0.4, 1.25), f)
        st.key('IK Hand.R', 'location', (-0.35, 0.4, 1.2), f + 4)
        st.key('neck', 'rotation_euler', (0.35, 0, 0), f)
    st.key('IK Hand.R', 'location', REST_R, f1 + 8)
    st.key('neck', 'rotation_euler', (0, 0, 0), f1 + 8)
    give(st, None, f1 + 4)
    if cam is not None and swirl is not None:
        bpy.context.scene.frame_set(f1)
        c = st.arm.location - Vector((0, 0, st.zoff)) + Vector((0, 0, 0.3))
        fx.potion_swirl(cam, c, f1 - 4, f1 + 60, color=swirl)
    return st


def idle(st, f0, f1, seed=1):
    """Standing idle: breathing bob, small head look-arounds (he never fully stands still)."""
    rng = random.Random(seed)
    for f in range(f0, f1 + 1, 12):
        st.key('BodyCenter', 'location', (0, 0.015 * math.sin(f / 6), 0), f)
    for f in range(f0, f1 + 1, rng.randint(24, 40)):
        st.key('neck', 'rotation_euler', (rng.uniform(-0.1, 0.15), rng.uniform(-0.5, 0.5), 0), f)
    return st


# =================================================================== RAIDERS
def _illager_common(r, pos, yaw, f):
    _hurt_mats(r)
    r.items = {}
    if pos is not None:
        r.at(pos, yaw, frame=f)
    for s in ('Left', 'Right'):
        rigs.key_loc(r, f'{s}Arm.IK', (0, 0, 0), f)
    return r


def _arm_crossbow(p, f):
    p.free_arms = True
    p.items['crossbow'] = hold_item(p, 'crossbow', 'RightArm.Wrist', offset=(0, 0.3, -0.15), rot=(90, 0, 90), size=0.5)
    rigs.key_loc(p, 'RightArm.IK', (0.3, -0.55, 0.45), f)
    rigs.key_loc(p, 'LeftArm.IK', (-0.3, -0.6, 0.55), f)


def _arm_axe(v):
    v.free_arms = True
    v.items['axe'] = hold_item(v, 'iron_axe', 'RightArm.Wrist', offset=(0, 0.3, -0.1), rot=(90, 0, 0), size=0.6)


def pillager(pos=None, yaw=0.0, f=0, crossbow=True):
    """Pillager with crossbow (held across the body, ready). aim()/fire() act."""
    p = _illager_common(rigs.illager('pillager'), pos, yaw, f)
    if crossbow:
        _arm_crossbow(p, f)
    return p


def vindicator(pos=None, yaw=0.0, f=0, axe=True):
    """Vindicator with an iron axe in the right hand."""
    v = _illager_common(rigs.illager('vindicator'), pos, yaw, f)
    if axe:
        _arm_axe(v)
    return v


def evoker(pos=None, yaw=0.0, f=0):
    """Evoker (robe). cast_spell() raises the arms."""
    return _illager_common(rigs.illager('evoker'), pos, yaw, f)


def captain(pos=None, yaw=0.0, f=0, kind='pillager'):
    """Raid captain: a pillager (or vindicator) wearing the ominous banner on its head (vanilla head slot)."""
    c = pillager(pos, yaw, f) if kind == 'pillager' else vindicator(pos, yaw, f)
    cloth = props.banner_cloth(scale=0.45, name='captain_banner')
    a = _arma(c)
    bpy.context.scene.frame_set(f)
    bpy.context.view_layer.update()
    top = bone_world(c, 'Head.001')
    R = a.matrix_world.to_3x3().normalized()
    # vanilla head slot: the banner stands up out of the head, its face band (black fess + cyan) above the hat
    want = Matrix.Translation(top + R @ Vector((0, 0.1, 0.98))) @ R.to_4x4()
    cloth.parent = a
    cloth.parent_type = 'BONE'
    cloth.parent_bone = 'Head.001'
    bpy.context.view_layer.update()
    cloth.matrix_world = want
    c.items['banner'] = cloth
    return c


def aim(p, f, target=None, frames=6):
    """Pillager raises the crossbow to the eye (both hands up at the face), arriving at f; head toward target."""
    rigs.key_loc(p, 'RightArm.IK', (0.3, -0.55, 0.45), f - frames)
    rigs.key_loc(p, 'RightArm.IK', (0.45, -0.95, 0.95), f)
    rigs.key_loc(p, 'LeftArm.IK', (-0.2, -1.0, 1.0), f)
    if target is not None:
        look_at(p, target, f, frames=frames)
    return p


def fire(p, f, target, cam, stick_to=None, frames=4):
    """Crossbow shot at f: recoil kick, and an arrow streak from the bow to `target` that sticks (stick_to: obj or
    (rig, bone)). Returns the arrow root."""
    rigs.key_loc(p, 'RightArm.IK', (0.45, -0.95, 0.95), f)
    rigs.key_loc(p, 'RightArm.IK', (0.45, -0.75, 1.1), f + 2)
    rigs.key_loc(p, 'RightArm.IK', (0.45, -0.95, 0.95), f + 7)
    p0 = bone_world(p, 'RightArm.Wrist', f) + Vector((0, 0, 0.1))
    return fx.arrow_streak(cam, p0, target, f, frames=frames, stick_to=stick_to)


def axe_run(v, pts, f0, f1):
    """Vindicator charge: running with the axe raised high."""
    vwalk(v, pts, f0, f1, run=True)
    rigs.key_loc(v, 'RightArm.IK', (0.1, -0.35, 1.55), f0)
    rigs.key_loc(v, 'RightArm.IK', (0.1, -0.35, 1.55), f1)
    rigs.key_loc(v, 'LeftArm.IK', (0, -0.3, 0.3), f0)
    return v


def axe_chop(v, f0, f1, period=10):
    """Repeated overhead chops (door chop, contact every `period` frames). Pair with props Door.chop."""
    f = f0
    while f <= f1:
        rigs.key_loc(v, 'RightArm.IK', (0.1, 0.1, 1.6), f)
        rigs.key_loc(v, 'RightArm.IK', (0.05, -0.95, 0.55), f + period // 2)
        f += period
    rigs.key_loc(v, 'RightArm.IK', (0.1, -0.35, 1.0), f1 + 6)
    return v


def cast_spell(e, f0, f1, cam=None, color=(0.65, 0.55, 0.85)):
    """Evoker casting: both arms raised and swaying (vanilla), spell swirl around it (cam given)."""
    rigs.key_loc(e, 'RightArm.IK', (0, 0, 0), f0 - 6)
    rigs.key_loc(e, 'LeftArm.IK', (0, 0, 0), f0 - 6)
    for f in range(f0, f1 + 1, 10):
        w = 0.12 * math.sin(f / 4)
        rigs.key_loc(e, 'RightArm.IK', (-0.35 + w, -0.25, 1.7), f)
        rigs.key_loc(e, 'LeftArm.IK', (0.35 - w, -0.25, 1.7), f)
    rigs.key_rot(e, 'Head.001', (-0.2, 0, 0), f0)
    if cam is not None:
        bpy.context.scene.frame_set(f0)
        c = e.arm.location - Vector((0, 0, e.zoff)) + Vector((0, 0, 0.4))
        fx.potion_swirl(cam, c, f0, f1, color=color)
    return e


def crowd(src, spots, yaws=None, f=0):
    """Cheap crowd: linked duplicates of `src` (items are not copied) placed at `spots` (feet) with yaws (deg).
    Keep a shot at <= 16 characters. Returns the clones (not src)."""
    out = []
    for i, p in enumerate(spots):
        c = rigs.clone(src)
        c.items = {}
        c.at(p, (yaws[i] if yaws else 0.0), frame=f)
        out.append(c)
    return out


def raider_crowd(spots, kinds=None, f=0, yaws=None):
    """A raid line: one source per kind (pillager / vindicator) cloned for the rest, each with its weapon.
    kinds: list per spot (default alternate pillager/vindicator)."""
    kinds = kinds or [('pillager', 'vindicator')[i % 2] for i in range(len(spots))]
    src, out = {}, []
    for i, (p, k) in enumerate(zip(spots, kinds)):
        y = yaws[i] if yaws else 0.0
        if k not in src:
            r = pillager(p, y, f) if k == 'pillager' else vindicator(p, y, f)
            src[k] = r
        else:
            r = rigs.clone(src[k])
            r.items = {}
            r.at(p, y, frame=f)
            if k == 'pillager':
                _arm_crossbow(r, f)
            else:
                _arm_axe(r)
        r.raider = k
        out.append(r)
    return out


# ---------------------------------------------------------------- ravager (armature native front +x; root faces -y)
def ravager(pos=None, yaw=0.0, f=0, scale=0.8):
    """Ravager (MCprep rig on a root Empty, faces -y)."""
    r = rigs.ravager(scale=scale)
    _hurt_mats(r)
    r.items = {}
    if pos is not None:
        r.at(pos, yaw, frame=f)
    return r


def _rv_legs(r, f0, f1, period=24, stride=0.45, lift=0.25):
    for f in range(f0, f1 + 1):
        ph = 2 * math.pi * (f - f0) / period
        for name, off in (('IK l front', 0.0), ('ik r back', 0.0), ('IK r front', math.pi), ('ik l back', math.pi)):
            if name not in r.pb:
                continue
            s = math.sin(ph + off)
            up = max(0.0, math.cos(ph + off)) * lift
            rigs.key_loc(r, name, (stride * s, 0, up), f)          # native front = +x


def rv_walk(r, pts, f0, f1, period=26):
    """Heavy walk along feet points."""
    rigs.path_walk(r, pts, f0, f1, period=period)
    _rv_legs(r, f0, f1, period=period)
    return r


def rv_charge(r, pts, f0, f1):
    """Charge: fast gallop, head lowered, horns forward."""
    rigs.path_walk(r, pts, f0, f1, period=12)
    _rv_legs(r, f0, f1, period=12, stride=0.7, lift=0.35)
    rigs.key_rot(r, 'head', (0, 0.3, 0), f0)
    rigs.key_rot(r, 'head', (0, 0.3, 0), f1)
    return r


def rv_roar(r, f, frames=24):
    """Roar: head swings up, mouth opens wide (mouth bone, limited 0..-0.87), shake, close. Peak at f."""
    rigs.key_rot(r, 'head', (0, 0, 0), f - 8)
    rigs.key_rot(r, 'head', (0, -0.45, 0), f)
    rigs.key_rot(r, 'head', (0, -0.4, 0.08), f + frames // 2)
    rigs.key_rot(r, 'head', (0, 0, 0), f + frames)
    for ff, a in ((f - 8, 0.0), (f - 2, -0.85), (f + frames - 4, -0.85), (f + frames, 0.0)):
        r.key('mouth', 'rotation_euler', (a, 0, 0), ff)
    return r


def rv_stun(r, f0, f1):
    """Stunned: rapid head shake side to side."""
    for i, f in enumerate(range(f0, f1 + 1, 3)):
        a = 0.35 * (1 if i % 2 else -1) * (1 - (f - f0) / max(1, f1 - f0) * 0.5)
        rigs.key_rot(r, 'head', (0, 0.15, a), f)
    rigs.key_rot(r, 'head', (0, 0, 0), f1 + 4)
    return r


def rv_stagger(r, f, back=1.2, frames=10):
    """Knocked back by the golem's punch at f: slides back `back` m (along its facing) with a hurt flash."""
    hurt(r, f)
    sc = bpy.context.scene
    sc.frame_set(f)
    p = r.arm.location.copy()
    yaw = r.arm.rotation_euler.z
    fwd = Vector((math.sin(yaw), -math.cos(yaw), 0))
    r.arm.keyframe_insert('location', frame=f)
    r.arm.location = p - fwd * back
    r.arm.keyframe_insert('location', frame=f + frames)
    return r


# ---------------------------------------------------------------- vex
class Vex:
    """Box-model vex. root = Empty to animate; parts parented to it; wings = hinge empties."""

    def __init__(self, root, parts, wings):
        self.root, self.parts, self.wings = root, parts, wings
        self.kind = 'vex'


def _vex_mat(glow):
    mix = bpy.data.materials.get('vex_mix')
    if mix is not None:
        return mix
    mix = bpy.data.materials.new('vex_mix')
    mix.use_nodes = True
    nt = mix.node_tree
    b = nt.nodes['Principled BSDF']
    t0 = nt.nodes.new('ShaderNodeTexImage')
    t0.image = rigs._img(ENT + 'illager/vex.png')
    t1 = nt.nodes.new('ShaderNodeTexImage')
    t1.image = rigs._img(ENT + 'illager/vex_charging.png')
    for t in (t0, t1):
        t.interpolation = 'Closest'
    oi = nt.nodes.new('ShaderNodeObjectInfo')
    sep = nt.nodes.new('ShaderNodeSeparateColor')
    nt.links.new(oi.outputs['Color'], sep.inputs[0])
    mx = nt.nodes.new('ShaderNodeMix')
    mx.data_type = 'RGBA'
    nt.links.new(sep.outputs[2], mx.inputs[0])          # object colour BLUE: 0 = normal, 1 = charging
    nt.links.new(t0.outputs['Color'], mx.inputs[6])
    nt.links.new(t1.outputs['Color'], mx.inputs[7])
    nt.links.new(mx.outputs[2], b.inputs['Base Color'])
    nt.links.new(mx.outputs[2], b.inputs['Emission Color'])
    b.inputs['Emission Strength'].default_value = glow
    mx2 = nt.nodes.new('ShaderNodeMix')
    mx2.data_type = 'FLOAT'
    nt.links.new(sep.outputs[2], mx2.inputs[0])
    nt.links.new(t0.outputs['Alpha'], mx2.inputs[2])
    nt.links.new(t1.outputs['Alpha'], mx2.inputs[3])
    nt.links.new(mx2.outputs[0], b.inputs['Alpha'])
    return mix


def vex(pos=None, f=0, scale=1.25, glow=0.8, sword=True):
    """Vex (~0.7 m), floating; vex_charge(vx, f_on) swaps to the charging skin. Faces -y at yaw 0."""
    mix = _vex_mat(glow)
    root = bpy.data.objects.new('vex', None)
    bpy.context.scene.collection.objects.link(root)
    root.scale = (scale,) * 3
    tex = 'entity/illager/vex'
    parts = []

    def box(nm, size, uv, org):
        o = props.mc_box(nm, size, tex, uv, (32, 32), mat=mix, origin_px=org)
        o.parent = root
        o.color = (1, 1, 0, 1)
        parts.append(o)
        return o
    box('vex_head', (5, 5, 5), (0, 0), (0, 0, 8))
    box('vex_body', (3, 4, 2), (0, 10), (0, 0, 4))
    box('vex_legs', (3, 5, 2), (0, 16), (0, 0, -0.5))
    for nm, uv, x in (('vex_armR', (23, 0), -2.5), ('vex_armL', (23, 6), 2.5)):
        box(nm, (2, 4, 2), uv, (x, 0, 4))
    wings = []
    for side in (-1, 1):
        me = bpy.data.meshes.new('vex_wing')
        vs = [(0, 0, 0), (side * 0.5, 0, 0), (side * 0.5, 0, 5 / 16), (0, 0, 5 / 16)]
        me.from_pydata(vs, [], [(0, 1, 2, 3)])
        uvl = me.uv_layers.new()
        for li, (u, v) in zip(range(4), ((16, 27), (24, 27), (24, 22), (16, 22))):
            uvl.data[li].uv = (u / 32, 1 - v / 32)
        me.materials.append(mix)
        w = bpy.data.objects.new('vex_wing', me)
        bpy.context.scene.collection.objects.link(w)
        w.color = (1, 1, 0, 1)
        hinge = bpy.data.objects.new('vex_wing_hinge', None)
        bpy.context.scene.collection.objects.link(hinge)
        hinge.parent = root
        hinge.location = (0, 1.2 / 16, 6 / 16)
        w.parent = hinge
        wings.append(hinge)
        parts.append(w)
    vx = Vex(root, parts, wings)
    if sword:
        s = props.item('sword', size=0.3)
        s.parent = root
        s.location = (-2.5 / 16, -0.05, 2.5 / 16)
        s.rotation_euler = (0, math.radians(-45), 0)
        parts.append(s)
    if pos is not None:
        root.location = Vector(pos)
        root.keyframe_insert('location', frame=f)
    return vx


def vex_charge(vx, f_on, f_off=None):
    """Charging skin (red) from f_on (until f_off)."""
    for o in vx.parts:
        if o.type == 'MESH' and o.data.materials and o.data.materials[0].name == 'vex_mix':
            keys = [(f_on - 1, 0.0), (f_on, 1.0)] + ([(f_off, 0.0)] if f_off else [])
            for ff, c in keys:
                o.color = (1, 1, c, 1)
                o.keyframe_insert('color', frame=ff)
            _const(o, 'color')
    return vx


def vex_fly(vx, pts, f0, f1, cam=None, trail=True, bob=0.12, flap_period=6, face=True, charging=False):
    """Fly a vex through world points (polyline), bobbing, wings flapping, facing travel; vanilla vexes pass
    through walls, so pts can go through houses. trail: fx.vex_trail (needs cam)."""
    pts = [Vector(p) for p in pts]
    segs = [(pts[i + 1] - pts[i]).length for i in range(len(pts) - 1)]
    total = sum(segs) or 1
    for f in range(f0, f1 + 1):
        t = (f - f0) / max(1, f1 - f0) * total
        i, acc = 0, 0
        while i < len(segs) - 1 and acc + segs[i] < t:
            acc += segs[i]
            i += 1
        k = min(1, (t - acc) / (segs[i] or 1))
        p = pts[i].lerp(pts[i + 1], k)
        vx.root.location = p + Vector((0, 0, bob * math.sin(f / 5)))
        vx.root.keyframe_insert('location', frame=f)
        if face:
            d = pts[i + 1] - pts[i]
            vx.root.rotation_euler = (math.radians(-12), 0, math.atan2(d.x, -d.y))
            vx.root.keyframe_insert('rotation_euler', frame=f)
        for side, h in zip((-1, 1), vx.wings):
            a = math.radians(-side * (20 + 30 * math.sin(2 * math.pi * f / flap_period)))
            h.rotation_euler = (0, 0, a)
            h.keyframe_insert('rotation_euler', frame=f)
    if trail and cam is not None:
        fx.vex_trail(cam, vx.root, f0, f1, charging=charging)
    return vx


# =================================================================== SCREEN TRACKS (overlay anchors)
def _sid_from_argv():
    if '--' in sys.argv:
        a = sys.argv[sys.argv.index('--') + 1:]
        if a:
            return a[0]
    return 'track'


def _target_point(target, offset):
    """World point for an object, (rig, bone[, offset]) or a Rig (golem: nameplate anchor)."""
    off = Vector(offset)
    if isinstance(target, tuple):
        rig, bone = target[0], target[1]
        if len(target) > 2:
            off = off + Vector(target[2])
        a = _arma(rig) if hasattr(rig, 'arm') else rig
        return a.matrix_world @ a.pose.bones[bone].tail + off
    if hasattr(target, 'kind') and hasattr(target, 'arm'):
        if target.kind == 'golem':
            return _target_point(nametag_anchor(target), offset)
        return target.arm.matrix_world.translation + off
    return target.matrix_world.translation + off


def export_track(target, key='track', path=None, N=None, offset=(0, 0, 0), occlusion=True, sid=None):
    """Write per-frame screen positions of `target` for the Remotion overlay, without rendering.

    target: a Rig (golem -> the vanilla nameplate anchor, head top + 0.5 block), an object, or (rig, bone[, offset]).
    key: 'track' writes blender/cache/track/<sid>.json (what the overlay reads); other keys write <sid>.<key>.json.
    path overrides the file. N: plate frames (default: the shot's EDL plate count, else scene frame_end + 1).
    occlusion: frames where other solid geometry hides the point are marked not visible (scene ray cast).
    Schema: {"fps": 30, "frames": [{"x", "y", "visible", "pxPerBlock"}]}, x/y normalised 0..1 in the 1080x1920
    frame, top-left origin (y down); plate frame i = shot-local frame 2i at 60 fps."""
    from bpy_extras.object_utils import world_to_camera_view
    sc = bpy.context.scene
    cam = sc.camera
    sid = sid or _sid_from_argv()
    if N is None:
        N = sc.frame_end + 1
        try:
            sys.path.insert(0, HERE)
            import edl
            pl = edl.plates()
            n = pl.get(sid) if isinstance(pl, dict) else None
            if isinstance(n, dict):
                n = n.get('frames') or n.get('N')
            if isinstance(n, int):
                N = n
        except Exception:
            pass
    os.makedirs(TRACKS, exist_ok=True)
    if path is None:
        path = f'{TRACKS}/{sid}.json' if key == 'track' else f'{TRACKS}/{sid}.{key}.json'
    H = 1920
    rig = target[0] if isinstance(target, tuple) else target
    hide = set(o.name for o in getattr(rig, 'objs', []))
    frames = []
    for f in range(N):
        sc.frame_set(f)
        p = _target_point(target, offset)
        co = world_to_camera_view(sc, cam, p)
        vis = co.z > cam.data.clip_start and 0.0 <= co.x <= 1.0 and 0.0 <= co.y <= 1.0
        cm = cam.matrix_world
        cpos = cm.translation
        if vis and occlusion:
            d = p - cpos
            dg = bpy.context.evaluated_depsgraph_get()
            hit, loc, nrm, idx, ob, mat = sc.ray_cast(dg, cpos, d.normalized(), distance=max(0.0, d.length - 0.6))
            if hit and ob is not None and ob.name not in hide and not ob.name.startswith(('item_', 'trail', 'dust', 'fx')):
                vis = False
        up = cm.to_3x3() @ Vector((0, 1, 0))
        co2 = world_to_camera_view(sc, cam, p + up)          # one block (1 m) at that depth, in output pixels
        ppb = abs(co2.y - co.y) * H if co.z > 0 else 0.0
        frames.append(dict(x=round(co.x, 5), y=round(1 - co.y, 5), visible=bool(vis), pxPerBlock=round(ppb, 2)))
    with open(path, 'w') as fh:
        json.dump(dict(fps=30, frames=frames), fh)
    print('export_track', path, len(frames), sum(1 for x in frames if x['visible']), 'visible')
    return path
