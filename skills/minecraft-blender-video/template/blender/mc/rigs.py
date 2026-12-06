"""MCprep rigs: append, skin, scale and simple procedural animation.

Blender world: x = MC east, y = MC north (-z), z = up.  All rigs face -y by default after append.
Probed on the minecraft-poc (see videos/3d/minecraft-poc/README.md):
  player   native 0.5 = 2.0 m; armature origin sits ~0.88 above its feet at 0.5 -> use z offset
  villager native 0.648 = 2.2 m; use 0.575 (1.95 m). Head yaw = Head.001 local Y, pitch = local X.
"""
import math
import os

import bpy
from mathutils import Vector, Euler

_MC_ROOT = __import__('os').environ.get('MC_ASSETS', __import__('os').path.expanduser('~/minecraft-assets'))
RIGS = _MC_ROOT + '/mcprep/MCprep_addon/MCprep_resources/rigs/'
SKINS = os.path.join(os.path.dirname(__file__), '..', 'cache', 'skins')
PLAYER_SKINS = _MC_ROOT + '/jar/assets/minecraft/textures/entity/player/wide/'
FILES = {
    'player': ('player/Player FancyFeet v2.6.0 - TheDuckCow.blend', 'Player'),
    'villager': ('friendly/villager - Boxscape.blend', 'Villager'),
    'creeper': ('hostile/creeper - TheDuckCow.blend', 'creeper'),
    'chicken': ('passive/Chicken - Trainguy.blend', 'Chicken'),
    'golem': ('friendly/Iron Golem - Trainguy.blend', 'Iron Golem'),
}
P_SCALE, V_SCALE = 0.45, 0.575


def _append(kind):
    path, coll = FILES[kind]
    before = set(bpy.data.objects)
    bpy.ops.wm.append(directory=RIGS + path + '/Collection/', filename=coll)
    new = [o for o in bpy.data.objects if o not in before]
    for o in list(new):
        if o.type in ('CAMERA', 'LIGHT'):
            bpy.data.objects.remove(o)
            new.remove(o)
    arm = next(o for o in new if o.type == 'ARMATURE' and 'MCH' not in o.name)
    ad = arm.animation_data                   # rigs ship with a demo action/NLA (Steve's stride); keep drivers
    if ad:
        ad.action = None
        for t in list(ad.nla_tracks):
            ad.nla_tracks.remove(t)
    for b in arm.pose.bones:
        b.location = (0, 0, 0)
        b.rotation_quaternion = (1, 0, 0, 0)
        b.rotation_euler = (0, 0, 0)
        b.scale = (1, 1, 1)
    return arm, new


def _own_materials(objs):
    """Give this rig private copies of its materials so skins can differ per character."""
    done = {}
    for o in objs:
        if o.type != 'MESH':
            continue
        for slot in o.material_slots:
            m = slot.material
            if not m:
                continue
            if m.name not in done:
                done[m.name] = m.copy()
            slot.link = 'OBJECT' if slot.link == 'OBJECT' else slot.link
            slot.material = done[m.name]
    return list(done.values())


def _img(path):
    im = bpy.data.images.load(path, check_existing=True)
    return im


class Rig:
    def __init__(self, kind, arm, objs, scale, zoff=0.0):
        self.kind, self.arm, self.objs, self.zoff = kind, arm, objs, zoff
        self.scale = scale
        arm.scale = (scale,) * 3
        self.pb = arm.pose.bones

    # -------------------------------------------------- placement
    def at(self, pos, yaw_deg=0.0, frame=None):
        """pos = feet position (Blender coords); yaw 0 = facing -y (toward MC north... toward camera in -y)."""
        self.arm.location = Vector(pos) + Vector((0, 0, self.zoff))
        self.arm.rotation_euler = (0, 0, math.radians(yaw_deg))
        if frame is not None:
            self.arm.keyframe_insert('location', frame=frame)
            self.arm.keyframe_insert('rotation_euler', frame=frame)
        return self

    def hide(self, hidden=True, frame=None):
        for o in self.objs:
            act = o.animation_data.action if o.animation_data else None
            has_vis = act is not None and any(fc.data_path == 'hide_render' for fc in act.fcurves)
            if frame is not None and not has_vis:            # first switch: key the opposite state before it
                                                             # (other mesh actions, e.g. the C.hurt tint, don't count)
                o.hide_render = not hidden                     # opposite state before the switch
                o.keyframe_insert('hide_render', frame=max(0, frame - 1))
            o.hide_render = hidden
            if frame is not None:
                o.keyframe_insert('hide_render', frame=frame)
                for fc in o.animation_data.action.fcurves:
                    if fc.data_path == 'hide_render':
                        for k in fc.keyframe_points:
                            k.interpolation = 'CONSTANT'

    def key(self, bone, path, value, frame):
        b = self.pb[bone]
        if path == 'rotation_euler':
            b.rotation_mode = 'XYZ'
        setattr(b, path, value)
        b.keyframe_insert(path, frame=frame)


def fk_arm(rig, side='Right'):
    """Villager arms are IK-driven (folded); mute the IK so RightArm/LeftArm rotations actually show."""
    for pb in rig.arm.pose.bones:
        if pb.name.startswith(side + 'Arm'):
            for con in pb.constraints:
                if con.type in ('IK', 'COPY_ROTATION', 'DAMPED_TRACK', 'TRACK_TO', 'COPY_LOCATION'):
                    con.mute = True
                    if rig.arm.animation_data:
                        for d in list(rig.arm.animation_data.drivers):
                            if d.data_path.startswith(f'pose.bones["{pb.name}"].constraints'):
                                rig.arm.animation_data.drivers.remove(d)


# ---------------------------------------------------------------- characters
def steve(skin='steve'):
    """Player rig. skin: a vanilla name (steve, alex, ari, kai, noor...) or the path of a 64x64 skin PNG with the
    classic wide-arm layout."""
    arm, objs = _append('player')
    skin = _img(os.path.abspath(skin) if skin.endswith('.png') else f'{PLAYER_SKINS}{skin}.png')
    for m in _own_materials(objs):
        if m.use_nodes:
            for n in m.node_tree.nodes:
                if n.type == 'TEX_IMAGE' and n.image and 'steve' in n.image.name.lower():
                    n.image = skin
                    n.interpolation = 'Closest'
    z0 = arm.location.z * 0.9
    r = Rig('player', arm, objs, P_SCALE, zoff=z0)
    for s in ('L', 'R'):
        r.pb[f'arm.{s}.IKcont'].location = (0, 0, -0.28)   # IK arms (FK default has them raised)
    return r


def villager(skin='farmer', baby=False, scale=None):
    arm, objs = _append('villager')
    tex = _img(f'{SKINS}/{skin}.png')
    base = _img(f'{SKINS}/plain.png') if not skin.startswith('baby') else tex
    for m in _own_materials(objs):
        if not m.use_nodes:
            continue
        for n in m.node_tree.nodes:
            if n.type == 'TEX_IMAGE' and n.image:
                fp = n.image.filepath.lower()
                if fp.endswith('farmer.png'):
                    n.image = tex
                elif fp.endswith('villager.png'):
                    n.image = base
                else:
                    continue
                n.interpolation = 'Closest'
    s = scale or (V_SCALE * (0.55 if baby else 1.0))
    import os
    cap = int(os.environ.get('MC_SUBSURF', '1'))     # MCprep ships render level 4: ~100k faces per head, re-evaluated every frame
    for o in objs:
        for md in getattr(o, 'modifiers', []):
            if md.type == 'SUBSURF':
                md.render_levels = min(md.render_levels, cap)
                md.levels = min(md.levels, cap)
    r = Rig('villager', arm, objs, s)
    if baby:
        # baby villagers: big head. Scale the head bone up so the silhouette reads as a kid.
        r.pb['Head.001'].scale = (1.4, 1.4, 1.4)
    return r


def creeper(scale=0.8):
    arm, objs = _append('creeper')
    return Rig('creeper', arm, objs, scale)


def chicken(scale=0.8):
    arm, objs = _append('chicken')
    return Rig('chicken', arm, objs, scale)


def golem(scale=0.95):
    arm, objs = _append('golem')
    return Rig('golem', arm, objs, scale, zoff=arm.location.z * 0.95)


# ---------------------------------------------------------------- motion
def path_walk(rig, pts, f0, f1, period=18, stride=0.55, lift=0.22, turn=True, bob=0.06):
    """Move along polyline pts (feet positions) between frames f0..f1 with a walk cycle."""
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
        yaw = math.degrees(math.atan2(d.x, -d.y)) if turn and d.length > 1e-4 else None
        rig.arm.location = p + Vector((0, 0, rig.zoff))
        rig.arm.keyframe_insert('location', frame=f)
        if yaw is not None:
            rig.arm.rotation_euler = (0, 0, math.radians(yaw))
            rig.arm.keyframe_insert('rotation_euler', frame=f)
        walk_pose(rig, f, phase=2 * math.pi * (f - f0) / period, stride=stride, lift=lift, bob=bob)


def walk_pose(rig, f, phase, stride=0.55, lift=0.22, bob=0.06, arms=True):
    pb = rig.pb
    if rig.kind == 'player':
        for side, sgn in (('L', 1), ('R', -1)):
            s = math.sin(phase) * sgn
            foot = pb[f'foot_IK.{side}']
            foot.location = (0, -max(0, math.cos(phase) * sgn) * lift, stride * s)
            foot.keyframe_insert('location', frame=f)
        if arms:
            for name, sgn in (('IK Hand.R', 1), ('IK hand.L', -1)):
                h = pb[name]
                h.location = (0, stride * 0.6 * math.sin(phase) * sgn, 0.08 * abs(math.sin(phase)))
                h.keyframe_insert('location', frame=f)
        bc = pb['BodyCenter']
        bc.location = (0, bob * abs(math.cos(phase)), 0)
        bc.keyframe_insert('location', frame=f)
    elif rig.kind in ('villager', 'illager'):
        # Boxscape legs are IK (rotating LeftLeg does nothing): swing the foot targets, front = -y
        k = stride / 0.55
        for name, sgn in (('LeftLeg.IK', 1), ('RightLeg.IK', -1)):
            s = math.sin(phase) * sgn
            up = max(0.0, math.cos(phase) * sgn) * lift * 1.1 * k
            key_loc(rig, name, (0, -0.38 * k * s, up), f)
        key_loc(rig, 'Pelvis', (0, 0, bob * 1.2 * abs(math.cos(phase))), f)
        if arms and rig.kind == 'illager' and getattr(rig, 'free_arms', False):
            for name, sgn in (('LeftArm.IK', -1), ('RightArm.IK', 1)):
                key_loc(rig, name, (0, -0.3 * k * math.sin(phase) * sgn, 0.05), f)
    elif rig.kind == 'chicken':
        for name, sgn in (('LegL', 1), ('LegR', -1)):
            b = pb[name]
            b.rotation_mode = 'XYZ'
            b.rotation_euler = (0.6 * math.sin(phase) * sgn, 0, 0)
            b.keyframe_insert('rotation_euler', frame=f)
    elif rig.kind == 'golem':
        # Trainguy legs/arms are IK: swing the foot targets; heavy 'clank' = body drops on each foot strike
        k = stride / 0.55
        for name, sgn in (('Leg-L:IK', 1), ('Leg-R:IK', -1)):
            s = math.sin(phase) * sgn
            up = max(0.0, math.cos(phase) * sgn) * lift * 0.9 * k
            key_loc(rig, name, (0, -0.42 * k * s, up), f)
        key_loc(rig, 'Body:Lower', (0, 0, -bob * 1.6 * (1 - abs(math.cos(phase)))), f)
        if arms and not getattr(rig, 'arms_busy', False):
            for name, sgn in (('Arm-L:IK', -1), ('Arm-R:IK', 1)):
                key_loc(rig, name, (0, -0.32 * k * math.sin(phase) * sgn, 0.06 * abs(math.sin(phase))), f)


def look(rig, target, f, eye_h=None, limit=1.2, amount=1.0):
    """Turn the head toward a world point at frame f (villager Head.001 / player head)."""
    arm = rig.arm
    inv = arm.rotation_euler.to_matrix().inverted()
    eye = arm.location - Vector((0, 0, rig.zoff)) + Vector((0, 0, eye_h or (1.65 * rig.scale / V_SCALE if rig.kind == 'villager' else 1.62)))
    d = inv @ (Vector(target) - eye)
    yaw = max(-limit, min(limit, math.atan2(d.x, -d.y))) * amount
    pitch = math.atan2(d.z, math.hypot(d.x, d.y)) * amount
    if rig.kind == 'villager':
        rig.key('Head.001', 'rotation_euler', (-pitch * 0.8, yaw, 0), f)
    elif rig.kind == 'player':
        hb = 'head' if 'head' in rig.pb else None
        if hb:
            rig.key(hb, 'rotation_euler', (pitch * 0.8, 0, yaw), f)


def lie(rig, head_dir, feet_pos, f=None):
    """Lay a rig on its back: body axis along head_dir ('+x','-x','+y','-y' in Blender), face up."""
    zr = {'+y': 0, '+x': -90, '-y': 180, '-x': 90}[head_dir]
    e = Euler((math.radians(-90), 0, math.radians(zr)), 'XYZ')
    rig.arm.rotation_euler = e
    rig.arm.location = Vector(feet_pos) + e.to_matrix() @ Vector((0, 0, rig.zoff))
    if f is not None:
        rig.arm.keyframe_insert('location', frame=f)
        rig.arm.keyframe_insert('rotation_euler', frame=f)


def stand_pose(rig, f):
    """Arms hanging, feet together (player)."""
    if rig.kind == 'player':
        for b in ('foot_IK.L', 'foot_IK.R', 'BodyCenter'):
            rig.key(b, 'location', (0, 0, 0), f)
        rig.key('IK Hand.R', 'location', (0, -0.15, -0.35), f)
        rig.key('IK hand.L', 'location', (0, -0.15, -0.35), f)


def key_hold(fcurve_owner, f):
    pass


def hold(rig, ob, hand='R', offset=(0, 0.0, 0.0), rot=(0, 0, 0), scale=1.0):
    """Bone-parent an item object to the player's wrist."""
    bone = f'wrist.{hand}' if f'wrist.{hand}' in rig.pb else f'lower.{hand}'
    ob.parent = rig.arm
    ob.parent_type = 'BONE'
    ob.parent_bone = bone
    ob.location = offset
    ob.rotation_euler = tuple(math.radians(a) for a in rot)
    ob.scale = (scale,) * 3
    return ob


def swing(rig, f0, f1, period=8, hand='R', up=(0, 0.9, 1.0), down=(0, 1.2, 0.25)):
    """Mining / punching swing loop with the IK hand between up and down."""
    name = 'IK Hand.R' if hand == 'R' else 'IK hand.L'
    f = f0
    while f <= f1:
        rig.key(name, 'location', up, f)
        rig.key(name, 'location', down, min(f1, f + period // 2))
        f += period


def skin_switch(rig, skin2):
    """Cross-switch a villager's profession layer to another composed skin. Returns key(f, on) (CONSTANT)."""
    im2 = _img(f'{SKINS}/{skin2}.png')
    mixes = []
    seen = set()
    for o in rig.objs:
        if o.type != 'MESH':
            continue
        for sl in o.material_slots:
            m = sl.material
            if not m or not m.use_nodes or m.name in seen:
                continue
            seen.add(m.name)
            nt = m.node_tree
            for n in list(nt.nodes):
                if n.type != 'TEX_IMAGE' or not n.image or n.image.filepath.lower().endswith(('plain.png', 'ef.png')):
                    continue
                if 'Pupils' in o.name or 'eyes' in m.name:
                    continue
                links = [(l.to_node, l.to_socket) for l in n.outputs['Color'].links]
                if not links:
                    continue
                n2 = nt.nodes.new('ShaderNodeTexImage')
                n2.image, n2.interpolation = im2, 'Closest'
                if n.inputs['Vector'].links:
                    nt.links.new(n.inputs['Vector'].links[0].from_socket, n2.inputs['Vector'])
                mx = nt.nodes.new('ShaderNodeMix')
                mx.data_type = 'RGBA'
                nt.links.new(n.outputs['Color'], mx.inputs[6])
                nt.links.new(n2.outputs['Color'], mx.inputs[7])
                for (tn, ts) in links:
                    nt.links.new(mx.outputs[2], ts)
                mixes.append((nt, mx))

    def key(f, on):
        for nt, mx in mixes:
            mx.inputs[0].default_value = 1.0 if on else 0.0
            mx.inputs[0].keyframe_insert('default_value', frame=f)
            ad = nt.animation_data
            if ad and ad.action:
                for fc in ad.action.fcurves:
                    for k in fc.keyframe_points:
                        k.interpolation = 'CONSTANT'
    key(0, False)
    return key


# ---------------------------------------------------------------- sheep (given-tnt surface, look2 11-27)
SHEEP_FILE = 'passive/Sheep - HissingCreeper.blend'
SHEEP_HEAD = 'Bone.009'          # head control (Bone.004 copies its rotation); local X pitches the head down


class SheepRig(Rig):
    """MCprep sheep under a root Empty (the armature ships rotated 90 deg on X, so `arm` here is the Empty:
    at()/path_walk()/hide() work as for the other rigs). Faces -y at yaw 0 like every rig; feet at pos."""

    def __init__(self, root, armature, objs, scale):
        self.kind, self.arm, self.objs, self.zoff, self.scale = 'sheep', root, objs, 0.0, scale
        self.armature = armature
        root.scale = (scale,) * 3
        self.pb = armature.pose.bones


def sheep(sheared=False, scale=1.0):
    """Vanilla sheep (MCprep HissingCreeper rig, ~1.25 m tall at scale 1 like MC's 1.3 blocks).
    sheared=True hides the wool layer (the vanilla sheared look: bare sheep.png body). Returns a SheepRig;
    place with rig.at(pos_bl, yaw); animate with graze() / path_walk()."""
    before = set(bpy.data.objects)
    bpy.ops.wm.append(directory=RIGS + SHEEP_FILE + '/Collection/', filename='sheep')
    new = [o for o in bpy.data.objects if o not in before]
    arm = next(o for o in new if o.type == 'ARMATURE')
    objs = []
    for o in new:
        if o.type in ('CAMERA', 'LIGHT') or (o.type == 'MESH' and o.parent is None):   # lamps + bone widgets
            bpy.data.objects.remove(o)
        elif o.type == 'MESH':
            objs.append(o)
            for md in list(o.modifiers):
                if md.type == 'SUBSURF':                  # blocky vanilla look, and no per-frame subsurf cost
                    o.modifiers.remove(md)
    ad = arm.animation_data
    if ad:
        ad.action = None
        for t in list(ad.nla_tracks):
            ad.nla_tracks.remove(t)
    _own_materials(objs)
    for o in objs:
        for sl in o.material_slots:
            m = sl.material
            if m and m.use_nodes:
                for n in m.node_tree.nodes:
                    if n.type == 'TEX_IMAGE':
                        n.interpolation = 'Closest'
                b = m.node_tree.nodes.get('Principled BSDF')
                if b is not None:
                    b.inputs['Roughness'].default_value = 0.8
    wool = [o for o in objs if any(sl.material and 'fur' in sl.material.name for sl in o.material_slots)]
    root = bpy.data.objects.new('sheep_root', None)
    bpy.context.scene.collection.objects.link(root)
    # centre the body on the root (rig origin sits off the body: body centre ~(0.09, 0.25) at scale 1)
    arm.parent = root
    arm.location = arm.location - Vector((0.09, 0.25, 0.0))
    r = SheepRig(root, arm, objs, scale)
    r.wool = wool
    if sheared:
        for o in wool:
            o.hide_render = True
            o.hide_viewport = True
    return r


def graze(rig, f0, f1, period=48, down=0.55, seed=0):
    """Sheep grazing: head dips to the grass and back up, with a little chew bob and random holds.
    down = head pitch in radians at the bottom."""
    import random as _r
    rng = _r.Random(seed)
    f = f0
    rig.key(SHEEP_HEAD, 'rotation_euler', (0, 0, 0), f)
    while f < f1:
        a = f + int(period * (0.25 + 0.1 * rng.random()))
        b = a + int(period * (0.35 + 0.2 * rng.random()))
        c = b + int(period * 0.2)
        for k, ff in enumerate(range(a, min(b, f1) + 1, 6)):
            rig.key(SHEEP_HEAD, 'rotation_euler', (down * (1.0 if k % 2 == 0 else 0.85), 0, 0), ff)
        if c <= f1:
            rig.key(SHEEP_HEAD, 'rotation_euler', (0, 0, 0), c)
        f = c + int(period * 0.2 * rng.random())


# ================================================================ cast additions (CAST builder)
# Bone-space helpers: every MCprep rig here mixes bone axes (Boxscape IK targets point down, the ravager's
# bones point along +x).  These convert ARMATURE-space vectors/rotations (rig's own frame: front = -y, up = +z,
# in the rig's native units before arm.scale) to the bone's local channels, so acting code reads the same on
# every rig.

def arma_vec(rig, bone, v):
    """Armature-space offset -> pose-bone location channels (exact for bones whose parents are unposed)."""
    b = rig.pb[bone].bone
    return b.matrix_local.to_3x3().inverted() @ Vector(v)


def key_loc(rig, bone, v, f, interp=None):
    """Key pose-bone `bone` displaced by armature-space vector v (native rig units) at frame f."""
    pb = rig.pb[bone]
    pb.location = arma_vec(rig, bone, v)
    pb.keyframe_insert('location', frame=f)
    if interp:
        _interp(_rig_arm(rig), f'pose.bones["{bone}"].location', interp)


def key_rot(rig, bone, euler, f, interp=None):
    """Key pose-bone `bone` rotated by an armature-space XYZ euler (radians) about its head at frame f.
    Armature frame (all rigs here): -y = the rig's front, +z = up, +x = the rig's left hand side.
    For a bone pointing up, +x rotation tips its tail forward (-y); +z turns it toward the rig's left (+x)... yaw."""
    from mathutils import Euler, Matrix
    b = rig.pb[bone].bone
    R0 = b.matrix_local.to_3x3()
    Ra = Euler(euler, 'XYZ').to_matrix()
    Rl = R0.inverted() @ Ra @ R0
    pb = rig.pb[bone]
    pb.rotation_mode = 'XYZ'
    prev = pb.rotation_euler.copy()
    pb.rotation_euler = Rl.to_euler('XYZ', prev)
    pb.keyframe_insert('rotation_euler', frame=f)
    if interp:
        _interp(_rig_arm(rig), f'pose.bones["{bone}"].rotation_euler', interp)


def _interp(idb, path, interp):
    ad = idb.animation_data
    if ad and ad.action:
        for fc in ad.action.fcurves:
            if fc.data_path == path:
                for k in fc.keyframe_points:
                    k.interpolation = interp


def cap_subsurf(objs, cap=None):
    """MCprep ships SUBSURF render levels up to 4 (~100k faces per head, re-evaluated per frame): cap at MC_SUBSURF."""
    cap = int(os.environ.get('MC_SUBSURF', '1')) if cap is None else cap
    for o in objs:
        for md in getattr(o, 'modifiers', []):
            if md.type == 'SUBSURF':
                md.render_levels = min(md.render_levels, cap)
                md.levels = min(md.levels, cap)


def _strip_widgets(new):
    """Drop cameras/lamps and the unparented bone-widget meshes some MCprep files append."""
    keep = []
    for o in new:
        if o.type in ('CAMERA', 'LIGHT') or (o.type == 'MESH' and o.parent is None):
            bpy.data.objects.remove(o)
        else:
            keep.append(o)
    return keep


def _append_coll(path, coll):
    before = set(bpy.data.objects)
    bpy.ops.wm.append(directory=RIGS + path + '/Collection/', filename=coll)
    new = _strip_widgets([o for o in bpy.data.objects if o not in before])
    arm = next(o for o in new if o.type == 'ARMATURE')
    ad = arm.animation_data
    if ad:
        ad.action = None
        for t in list(ad.nla_tracks):
            ad.nla_tracks.remove(t)
    for b in arm.pose.bones:
        b.location = (0, 0, 0)
        b.rotation_quaternion = (1, 0, 0, 0)
        b.rotation_euler = (0, 0, 0)
        b.scale = (1, 1, 1)
    return arm, new


def _retex(objs, mapping, rough=None):
    """Point every image node whose file name matches a key in mapping to that new image path (Closest)."""
    for m in _own_materials(objs):
        if not m.use_nodes:
            continue
        for n in m.node_tree.nodes:
            if n.type == 'TEX_IMAGE' and n.image:
                fn = os.path.basename(n.image.filepath).lower()
                for k, path in mapping.items():
                    if fn == k:
                        n.image = _img(path)
                        n.interpolation = 'Closest'
            if rough is not None and n.type == 'BSDF_PRINCIPLED':
                n.inputs['Roughness'].default_value = rough


ENT = _MC_ROOT + '/jar/assets/minecraft/textures/entity/'
ILLAGER_FILE = 'hostile/illagers - Boxscape.blend'


def illager(kind='pillager', scale=None):
    """Pillager / vindicator / evoker (Boxscape illager rig = the villager rig's bones, kind 'illager').
    The pillager is the vindicator rig re-skinned with pillager.png. Feet at pos, faces -y at yaw 0, 1.9 m."""
    coll = 'Evoker' if kind == 'evoker' else 'Vindicator'
    arm, objs = _append_coll(ILLAGER_FILE, coll)
    tex = ENT + f'illager/{kind}.png'
    _retex(objs, {'vindicator.png': tex, 'evoker.png': tex}, rough=0.75)
    cap_subsurf(objs)
    arm.location = (0, 0, 0)
    r = Rig('illager', arm, objs, scale or V_SCALE)
    r.ill_kind = kind
    return r


RAVAGER_FILE = 'hostile/ravager - Boxscape.blend'


class RootRig(Rig):
    """Rig under a root Empty (used when the armature's native front isn't -y). `arm` is the Empty, so
    at()/path_walk()/hide() work; bones live on `armature` (pb)."""

    def __init__(self, kind, root, armature, objs, scale, zoff=0.0):
        self.kind, self.arm, self.objs, self.zoff, self.scale = kind, root, objs, zoff, scale
        self.armature = armature
        root.scale = (scale,) * 3
        self.pb = armature.pose.bones

    def key(self, bone, path, value, frame):
        b = self.pb[bone]
        if path == 'rotation_euler':
            b.rotation_mode = 'XYZ'
        setattr(b, path, value)
        b.keyframe_insert(path, frame=frame)


def ravager(scale=0.8):
    """Ravager (Boxscape). Native front is +x; wrapped in a root Empty turned so it faces -y at yaw 0 like every rig.
    ~2.3 m tall / 2.8 m long at the default 0.8. Bones on r.armature; use key_loc/key_rot (they take r)."""
    arm, objs = _append_coll(RAVAGER_FILE, 'Ravager')
    _retex(objs, {'ravager.png': ENT + 'illager/ravager.png'}, rough=0.8)
    cap_subsurf(objs)
    root = bpy.data.objects.new('ravager_root', None)
    bpy.context.scene.collection.objects.link(root)
    arm.parent = root
    arm.location = (0, 0, 0)
    arm.rotation_euler = (0, 0, math.radians(-90))       # +x front -> -y front
    r = RootRig('ravager', root, arm, objs + [root], scale)
    return r


def _rig_arm(rig):
    return getattr(rig, 'armature', rig.arm)


def clone(rig, name=None):
    """Linked duplicate of a rig (mesh/armature data shared, own pose + action): ~10x cheaper to build than an append.
    Use for crowds (<= 16 characters a shot). Returns a Rig of the same kind (copied attributes: kind, scale, zoff)."""
    src_arm = _rig_arm(rig)
    mapping = {}
    coll = bpy.context.scene.collection
    for o in rig.objs + ([src_arm] if src_arm not in rig.objs else []):
        if o in mapping:
            continue
        o2 = o.copy()
        if o2.animation_data:
            o2.animation_data.action = None
        coll.objects.link(o2)
        mapping[o] = o2
    for o, o2 in mapping.items():
        if o.parent in mapping:
            o2.parent = mapping[o.parent]
        for md in o2.modifiers:
            if getattr(md, 'object', None) in mapping:
                md.object = mapping[md.object]
        for c in getattr(o2, 'constraints', []):
            if getattr(c, 'target', None) in mapping:
                c.target = mapping[c.target]
        if o2.type == 'ARMATURE':
            for pb in o2.pose.bones:
                for c in pb.constraints:
                    if getattr(c, 'target', None) in mapping:
                        c.target = mapping[c.target]
                    if getattr(c, 'pole_target', None) in mapping:
                        c.pole_target = mapping[c.pole_target]
        ad = o2.animation_data
        if ad:
            for d in ad.drivers:
                for var in d.driver.variables:
                    for t in var.targets:
                        if t.id in mapping:
                            t.id = mapping[t.id]
    arm2 = mapping[src_arm]
    for pb in arm2.pose.bones:
        pb.location = (0, 0, 0)
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.rotation_euler = (0, 0, 0)
    objs2 = [mapping[o] for o in rig.objs]
    if isinstance(rig, RootRig):
        r = RootRig(rig.kind, mapping[rig.arm], arm2, objs2, rig.scale, rig.zoff)
    else:
        r = Rig(rig.kind, arm2, objs2, rig.scale, rig.zoff)
    for k in ('ill_kind', 'free_arms', 'baby', 'skin'):
        if hasattr(rig, k):
            setattr(r, k, getattr(rig, k))
    for pb_src, pb_dst in zip(_rig_arm(rig).pose.bones, arm2.pose.bones):
        pb_dst.scale = pb_src.scale.copy()
    return r
