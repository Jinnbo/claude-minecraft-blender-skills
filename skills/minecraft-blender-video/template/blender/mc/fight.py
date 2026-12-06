"""Fight kit: eased combat moves on the MCprep rigs (Steve 'player', illagers, iron golem, ravager).

Every move keys anticipation -> strike -> overshoot -> settle on Bezier (auto-clamped) keys, never linear slides.
Each takes a START frame f0 and returns a dict of beat frames, always with 'contact' (or the move's peak) and 'end',
so a builder can cut on the action:  b = swing(st, 10); hit_frame = b['contact'].
To land a contact on a known frame use `LEAD`:  swing(st, F - LEAD['swing']).

Conventions
- Positions/directions are Blender world coords (wrap MC tuples with shots.kit.M()).
- Rig-relative offsets are metres in the rig's frame: fwd (its facing), left, up.
- Moves clear their own channels inside their window first, so call them AFTER locomotion (walk/sprint_jump/
  path moves) that keys the same bones; whole-body motion goes on the rig's ROOT BONE (object keys stay free).
- Root-bone offsets are relative to the evaluated pose at f0, so a knockback's displacement carries into the
  next move. Root rotations are absolute (each move returns to 0 unless it ends tipped over).
- hit_stop() must run after every actor is keyed and BEFORE fx/camera impulses at that contact (see its doc).
"""
import math
import random

import bpy
from mathutils import Vector, Matrix, Euler

from . import rigs, cast as C, props, fx

FPS = 30

# ------------------------------------------------------------------------------------------- per-kind tables
ROOT = {'player': 'MAIN', 'illager': 'Base', 'villager': 'Base', 'golem': 'MAIN', 'ravager': 'Root'}
BODY = {'player': 'BodyCenter', 'illager': 'Pelvis', 'villager': 'Pelvis', 'golem': 'Body:Lower',
        'ravager': 'Body.lower'}
TORSO = {'player': 'upperBody', 'illager': 'TorsoBend', 'villager': 'TorsoBend', 'golem': 'Body:Upper',
         'ravager': 'body.upper'}
HEAD = {'player': 'neck', 'illager': 'Head.001', 'villager': 'Head.001', 'golem': 'Head', 'ravager': 'head'}
FEET_Z = {'player': -1.76, 'illager': 0.0, 'villager': 0.0, 'golem': -1.42, 'ravager': 0.0}   # armature units
HEIGHT = {'player': 1.8, 'illager': 1.9, 'villager': 1.9, 'golem': 2.7, 'ravager': 2.2}       # metres
KB_RESIST = {'golem': 0.25, 'ravager': 0.35}       # knockback scale (vanilla: golem/ravager barely move)

# frames from f0 to the contact/peak of each move at default timing
LEAD = {'swing': 7, 'sweep': 8, 'jab': 4, 'jump_crit': 15, 'axe_chop': 2, 'axe_swing': 8, 'golem_uppercut': 9,
        'ram': 8, 'roar': 12, 'place_block': 5, 'duck': 3, 'crossbow_aim': 5}

# Steve's IK hand channels are keyed raw (local axes: +x his right, +y forward, +z up; armature units, 0.45 m)
HAND = {'R': 'IK Hand.R', 'L': 'IK hand.L'}
GUARD_R = (0.1, 0.7, 0.35)       # sword ready in front of the chest
GUARD_L = (0.15, 0.35, 0.0)
REST_R = C.REST_R


# ------------------------------------------------------------------------------------------- frames / units
def _fwd(rig):
    return Vector((1, 0, 0)) if rig.kind == 'ravager' else Vector((0, -1, 0))


def _left(rig):
    return Vector((0, 1, 0)) if rig.kind == 'ravager' else Vector((1, 0, 0))


UP = Vector((0, 0, 1))


def _nat(rig):
    """Armature units per metre."""
    return 1.0 / rig.scale


def _rvec(rig, fwd=0.0, left=0.0, up=0.0):
    """Rig-frame metres -> armature-space vector (armature units)."""
    return (_fwd(rig) * fwd + _left(rig) * left + UP * up) * _nat(rig)


def _arma(rig):
    return getattr(rig, 'armature', rig.arm)


def _world_to_arma_dir(rig, d, f):
    """World direction -> horizontal unit direction in armature space at frame f."""
    sc = bpy.context.scene
    sc.frame_set(f)
    R = _arma(rig).matrix_world.to_3x3().normalized().inverted()
    v = R @ Vector(d)
    v.z = 0
    return v.normalized() if v.length > 1e-6 else _fwd(rig) * -1


# ------------------------------------------------------------------------------------------- key helpers
def _path(bone, chan):
    return f'pose.bones["{bone}"].{chan}'


def _fcs(rig, bone, chan):
    ad = _arma(rig).animation_data
    if not ad or not ad.action:
        return []
    p = _path(bone, chan)
    return [fc for fc in ad.action.fcurves if fc.data_path == p]


def _clear(rig, bone, chan, fa, fb):
    """Delete keys of a bone channel strictly inside (fa, fb] so a move owns its window."""
    for fc in _fcs(rig, bone, chan):
        for k in sorted([k for k in fc.keyframe_points if fa + 0.5 <= k.co.x <= fb + 0.5], key=lambda k: -k.co.x):
            fc.keyframe_points.remove(k)


def _eval(rig, bone, chan, f):
    """Evaluated local channel value at f (rest value when unkeyed)."""
    pb = rig.pb[bone]
    cur = list(getattr(pb, chan))
    for fc in _fcs(rig, bone, chan):
        cur[fc.array_index] = fc.evaluate(f)
    return cur


def _hold(rig, bone, chan, f):
    """Key the channel's evaluated value at f (a move starts from wherever the body is)."""
    v = _eval(rig, bone, chan, f)
    pb = rig.pb[bone]
    if chan == 'rotation_euler':
        pb.rotation_mode = 'XYZ'
    setattr(pb, chan, v)
    pb.keyframe_insert(chan, frame=f)


def _seq(rig, bone, chan, keys, space='local', clear=True):
    """keys [(f, value)]. space 'local' = raw pose channel; 'loc' = armature-space offset (rigs.key_loc);
    'rot' = armature-space euler (rigs.key_rot). The first key holds the evaluated pose when value is None."""
    keys = sorted(keys, key=lambda k: k[0])
    if clear:
        _clear(rig, bone, chan, keys[0][0], keys[-1][0])
    for f, v in keys:
        if v is None:
            _hold(rig, bone, chan, f)
        elif space == 'local':
            rig.key(bone, chan, tuple(v), f)
        elif space == 'loc':
            rigs.key_loc(rig, bone, Vector(v), f)
        else:
            rigs.key_rot(rig, bone, tuple(v), f)
    for fc in _fcs(rig, bone, chan):
        for k in fc.keyframe_points:
            if keys[0][0] - 0.5 <= k.co.x <= keys[-1][0] + 0.5:
                k.interpolation = 'BEZIER'
                k.handle_left_type = k.handle_right_type = 'AUTO_CLAMPED'
        fc.update()


def _body_dz(rig, keys):
    """Body-bone drop/raise (metres, + up) without moving the feet: crouch, squash, breathing."""
    b = BODY[rig.kind]
    _seq(rig, b, 'location', [(f, None if v is None else UP * v * _nat(rig)) for f, v in keys], space='loc')


def _torso(rig, keys):
    """Torso keys [(f, (lean_fwd, roll_left, twist_left))] radians (rig frame)."""
    _seq(rig, TORSO[rig.kind], 'rotation_euler', [(f, None if v is None else _arm_euler(rig, *v)) for f, v in keys],
         space='rot')


def _head(rig, keys):
    """Head keys [(f, (pitch_down, 0, yaw_left))]."""
    _seq(rig, HEAD[rig.kind], 'rotation_euler', [(f, None if v is None else _arm_euler(rig, *v)) for f, v in keys],
         space='rot')


def _arm_rot(rig, pitch=0.0, roll=0.0, yaw=0.0):
    """Rig-frame rotation (pitch = tip forward, roll = tip to its left, yaw = turn left) -> armature 3x3."""
    return (Matrix.Rotation(yaw, 3, UP) @ Matrix.Rotation(-roll, 3, _fwd(rig))
            @ Matrix.Rotation(pitch, 3, _left(rig)))


def _arm_euler(rig, pitch=0.0, roll=0.0, yaw=0.0):
    return tuple(_arm_rot(rig, pitch, roll, yaw).to_euler('XYZ'))


def _root_base(rig, f):
    """Armature-space root offset evaluated at f."""
    rb = ROOT[rig.kind]
    b = rig.pb[rb].bone
    return b.matrix_local.to_3x3() @ Vector(_eval(rig, rb, 'location', f))


def _root(rig, keys, base=None, clear=True):
    """Whole-body keys on the root bone: keys [(f, dict(fwd, left, up, pitch, roll, yaw, ph, pf, R, T))].
    fwd/left/up metres (rig frame) added to `base` (armature offset, default: evaluated at the first key);
    pitch/roll/yaw radians or R (armature 3x3) about a pivot ph m above the feet and pf m forward. T: extra
    armature-space translation (armature units). A None value holds the evaluated pose."""
    rb = ROOT[rig.kind]
    keys = sorted(keys, key=lambda k: k[0])
    if base is None:
        base = _root_base(rig, keys[0][0])
    if clear:
        _clear(rig, rb, 'location', keys[0][0], keys[-1][0])
        _clear(rig, rb, 'rotation_euler', keys[0][0], keys[-1][0])
    b = rig.pb[rb].bone
    H = b.head_local.copy()
    nat = _nat(rig)
    for f, k in keys:
        if k is None:
            _hold(rig, rb, 'location', f)
            _hold(rig, rb, 'rotation_euler', f)
            continue
        Ra = k.get('R') or _arm_rot(rig, k.get('pitch', 0.0), k.get('roll', 0.0), k.get('yaw', 0.0))
        P = Vector((0, 0, FEET_Z[rig.kind])) + UP * k.get('ph', 0.0) * nat + _fwd(rig) * k.get('pf', 0.0) * nat
        T = _rvec(rig, k.get('fwd', 0.0), k.get('left', 0.0), k.get('up', 0.0)) + Vector(k.get('T', (0, 0, 0)))
        v = base + T + (P - H) - Ra @ (P - H)
        rigs.key_loc(rig, rb, v, f)
        rigs.key_rot(rig, rb, tuple(Ra.to_euler('XYZ')), f)
    for chan in ('location', 'rotation_euler'):
        for fc in _fcs(rig, rb, chan):
            for kp in fc.keyframe_points:
                if keys[0][0] - 0.5 <= kp.co.x <= keys[-1][0] + 0.5:
                    kp.interpolation = 'BEZIER'
                    kp.handle_left_type = kp.handle_right_type = 'AUTO_CLAMPED'
            fc.update()
    return base


def _hand(st, side, keys):
    _seq(st, HAND[side], 'location', keys, space='local')


def _ik(rig, bone, keys):
    _seq(rig, bone, 'location', keys, space='loc')


def ease_out_back(t, s=1.7):
    t -= 1
    return t * t * ((s + 1) * t + s) + 1


def smooth(t):
    return t * t * (3 - 2 * t)


def beats(**kw):
    return dict(kw)


# =========================================================================================== STEVE (player)
def swing(st, f0, wind=5, strike=2, settle=8, lunge=0.12):
    """Vanilla sword chop (right arm): wind up-and-back with the torso twisted right, a 2-frame strike forward-down,
    overshoot across the body, settle in guard. Returns {start, wind, contact, end}."""
    fw, c = f0 + wind, f0 + wind + strike
    _hand(st, 'R', [(f0, None), (fw, (0.45, 0.05, 2.3)), (c, (-0.15, 2.0, 0.75)), (c + 2, (-0.45, 1.6, 0.05)),
                    (c + settle, GUARD_R)])
    _hand(st, 'L', [(f0, None), (fw, (0.2, -0.3, 0.1)), (c, (0.1, 0.5, 0.2)), (c + settle, GUARD_L)])
    _torso(st, [(f0, None), (fw, (-0.12, 0, -0.35)), (c, (0.18, 0, 0.25)), (c + 2, (0.28, 0, 0.4)),
                (c + settle, (0.05, 0, 0.05))])
    _body_dz(st, [(f0, None), (fw, 0.04), (c, -0.07), (c + 2, -0.1), (c + settle, 0.0)])
    _root(st, [(f0, None), (fw, dict(fwd=-0.05)), (c, dict(fwd=lunge)), (c + 2, dict(fwd=lunge * 1.25)),
               (c + settle, dict(fwd=lunge))])
    return beats(start=f0, wind=fw, contact=c, end=c + settle)


def sweep(st, f0, wind=6, strike=2, settle=9):
    """Vanilla sweep attack: the sword goes wide right-back, slices flat across at chest height, overshoots far
    left with a big torso twist. Pair with fightfx.sweep_arc at 'contact'. Returns {start, wind, contact, end}."""
    fw, c = f0 + wind, f0 + wind + strike
    _hand(st, 'R', [(f0, None), (fw, (1.3, 0.2, 0.95)), (c, (0.0, 2.0, 0.8)), (c + 2, (-1.5, 1.1, 0.65)),
                    (c + settle, GUARD_R)])
    _hand(st, 'L', [(f0, None), (fw, (0.5, 0.4, 0.2)), (c, (0.1, -0.1, 0.1)), (c + settle, GUARD_L)])
    _torso(st, [(f0, None), (fw, (-0.05, 0, -0.6)), (c, (0.12, 0, 0.15)), (c + 2, (0.16, 0, 0.7)),
                (c + settle, (0.05, 0, 0.05))])
    _body_dz(st, [(f0, None), (fw, -0.08), (c, -0.12), (c + 2, -0.14), (c + settle, 0.0)])
    _root(st, [(f0, None), (fw, dict(yaw=-0.12)), (c, dict(fwd=0.15, yaw=0.05)), (c + 2, dict(fwd=0.2, yaw=0.18)),
               (c + settle, dict(fwd=0.18))])
    return beats(start=f0, wind=fw, contact=c, end=c + settle)


def jab(st, f0, wind=3, settle=6, hand='R'):
    """Fast straight hit (fist or sword point): short pull-back, 1-frame strike, small overshoot."""
    fw, c = f0 + wind, f0 + wind + 1
    sx = 1 if hand == 'R' else -1
    _hand(st, hand, [(f0, None), (fw, (0.1 * sx, -0.3, 0.9)), (c, (0.0, 2.2, 1.0)), (c + 1, (0.0, 2.35, 0.95)),
                     (c + settle, GUARD_R if hand == 'R' else GUARD_L)])
    _torso(st, [(f0, None), (fw, (-0.05, 0, -0.25 * sx)), (c, (0.1, 0, 0.2 * sx)), (c + settle, (0.04, 0, 0))])
    _root(st, [(f0, None), (c, dict(fwd=0.1)), (c + 1, dict(fwd=0.13)), (c + settle, dict(fwd=0.1))])
    return beats(start=f0, wind=fw, contact=c, end=c + settle)


def jump_crit(st, f0, height=1.25, dist=0.9, crouch=3, air=16, settle=7, hit_at=0.72):
    """Vanilla critical hit: crouch, jump (1.25 m), sword raised at the apex, the chop lands WHILE FALLING
    (hit_at of the airtime), heavy landing squash. Pair with fightfx.crit_stars + hit_stop at 'contact'.
    Returns {start, takeoff, apex, contact, land, end}."""
    t0 = f0 + crouch + 1
    L = t0 + air
    apex = t0 + air // 2
    c = t0 + int(round(air * hit_at))
    # body: crouch -> extend on takeoff -> tuck -> squash on landing
    _body_dz(st, [(f0, None), (f0 + crouch, -0.2), (t0, 0.05), (apex, -0.05), (L, -0.05), (L + 1, -0.24),
                  (L + settle, 0.0)])
    # root: the hop itself is ballistic (physics, keyed per frame); the run-up is eased
    keys = [(f0, None), (f0 + crouch, dict(fwd=-0.04))]
    for i in range(0, air + 1):
        u = i / air
        keys.append((t0 + i, dict(fwd=dist * u, up=4 * height * u * (1 - u), pitch=0.18 * math.sin(math.pi * u))))
    keys.append((L + settle, dict(fwd=dist)))
    _root(st, keys)
    for s in ('L', 'R'):
        _ik(st, f'foot_IK.{s}', [(t0, (0, 0, 0)), (apex, (0, 0.15 * (1 if s == 'L' else -1) * _nat(st), 0.35 * _nat(st))),
                                 (L, (0, 0, 0))])
    _hand(st, 'R', [(f0, None), (f0 + crouch, (0.3, -0.35, -0.05)), (apex - 1, (0.35, 0.25, 2.45)),
                    (c - 2, (0.3, 0.1, 2.55)), (c, (-0.1, 2.0, 0.55)), (c + 2, (-0.35, 1.5, -0.1)),
                    (L + settle, GUARD_R)])
    _hand(st, 'L', [(f0, None), (f0 + crouch, (0.2, -0.4, -0.1)), (apex, (0.3, 0.6, 1.0)), (c, (0.2, -0.2, 0.4)),
                    (L + settle, GUARD_L)])
    _torso(st, [(f0, None), (f0 + crouch, (0.25, 0, 0)), (apex, (-0.2, 0, -0.1)), (c, (0.35, 0, 0.1)),
                (c + 2, (0.45, 0, 0.15)), (L + 1, (0.3, 0, 0)), (L + settle, (0.05, 0, 0))])
    return beats(start=f0, takeoff=t0, apex=apex, contact=c, land=L, end=L + settle)


def knockback(rig, f, source=None, direction=None, dist=0.7, up=0.45, frames=8, tilt=0.3, red=True, amount=None):
    """The hit reaction every receiver gets: red hurt tint plus a hop back and up, tilting away from the hit,
    with an overshoot on landing. source: world point of the attacker (or direction: world vector of the push).
    Golem/ravager knockback is scaled by KB_RESIST. Returns {contact, apex, land, end}."""
    k = KB_RESIST.get(rig.kind, 1.0)
    if direction is None:
        bpy.context.scene.frame_set(f)
        p = rig.arm.matrix_world.translation
        direction = (p - Vector(source)) if source is not None else None
    d = _world_to_arma_dir(rig, direction, f) if direction is not None else -_fwd(rig)
    axis = UP.cross(d)
    nat = _nat(rig)
    T = lambda s, h: d * dist * k * s * nat + UP * up * k * h * nat
    Rt = lambda a: Matrix.Rotation(a * k, 3, axis)
    ap, L = f + max(2, int(frames * 0.45)), f + frames
    _root(rig, [(f - 1, None), (f + 1, dict(T=T(0.35, 0.55), R=Rt(tilt))), (ap, dict(T=T(0.75, 1.0), R=Rt(tilt * 0.8))),
                (L, dict(T=T(1.0, 0.0), R=Rt(-tilt * 0.25))), (L + 4, dict(T=T(1.0, 0.0), R=Rt(0.0)))])
    _body_dz(rig, [(f - 1, None), (L, 0.0), (L + 1, -0.12 * k), (L + 5, 0.0)])
    if red:
        C.hurt(rig, f, frames=8, amount=amount)
    return beats(contact=f, apex=ap, land=L, end=L + 4)


def duck(st, f0, down=0.5, drop=3, hold=6, rise=5):
    """Duck under a swing: snap down in `drop` frames with an overshoot, lean forward, head down, hold, spring up.
    Returns {start, down, up, end}."""
    fd = f0 + drop
    fu = fd + hold
    e = fu + rise
    _body_dz(st, [(f0, None), (fd, -down * 1.15), (fd + 2, -down), (fu, -down * 0.95), (e - 1, 0.04), (e + 2, 0.0)])
    _torso(st, [(f0, None), (fd, (0.5, 0, 0)), (fd + 2, (0.42, 0, 0)), (fu, (0.4, 0, 0)), (e, (0.0, 0, 0))])
    _head(st, [(f0, None), (fd, (0.35, 0, 0)), (fu, (0.25, 0, 0)), (e, (0, 0, 0))])
    dz = down * _nat(st)
    _hand(st, 'R', [(f0, None), (fd, (0.25, 0.9, 0.35 - dz)), (fu, (0.2, 0.9, 0.35 - dz)), (e, GUARD_R)])
    _hand(st, 'L', [(f0, None), (fd, (0.1, 0.6, 0.1 - dz)), (fu, (0.1, 0.6, 0.1 - dz)), (e, GUARD_L)])
    return beats(start=f0, down=fd, up=fu, end=e + 2)


def sidestep(rig, f0, side=1, dist=0.9, frames=6, settle=4):
    """Quick hop sideways (side +1 = its left, -1 = right) with a low arc, leaning into the move, landing squash.
    Any rig. Returns {start, land, end}."""
    L = f0 + frames
    _root(rig, [(f0, None), (f0 + 1, dict(left=-0.05 * side)), (f0 + frames // 2, dict(left=dist * 0.55 * side, up=0.18, roll=0.18 * side)),
                (L, dict(left=dist * side, roll=0.06 * side)), (L + settle, dict(left=dist * side))])
    _body_dz(rig, [(f0, None), (f0 + 1, -0.1), (f0 + frames // 2, 0.0), (L + 1, -0.12), (L + settle, 0.0)])
    return beats(start=f0, land=L, end=L + settle)


def dodge_roll(rig, f0, side=1, dist=1.8, frames=12, settle=4):
    """Combat roll sideways (side +1 = its left): crouch, a low dive with a full barrel roll about its facing axis
    (pivot at mid-body), back on its feet. Keyed per frame. Returns {start, takeoff, land, end}."""
    t0 = f0 + 2
    L = t0 + frames
    h = HEIGHT[rig.kind] * 0.35
    keys = [(f0, None), (t0, dict(left=-0.05 * side))]
    for i in range(1, frames + 1):
        u = i / frames
        keys.append((t0 + i, dict(left=dist * side * smooth(u), up=0.35 * math.sin(math.pi * u),
                                  roll=2 * math.pi * side * smooth(u), ph=h)))
    keys.append((L + settle, dict(left=dist * side)))
    _root(rig, keys)
    _body_dz(rig, [(f0, None), (t0, -0.25), (t0 + frames // 2, -0.4), (L, -0.2), (L + settle, 0.0)])
    _torso(rig, [(f0, None), (t0, (0.35, 0, 0)), (L, (0.3, 0, 0)), (L + settle, (0.05, 0, 0))])
    return beats(start=f0, takeoff=t0, land=L, end=L + settle)


def place_block(st, f0, pos, block='dirt', wind=4, settle=7, give=True):
    """Place a block: Steve switches to it, reaches, and the block pops into existence at `pos` (Blender, bottom
    centre) at contact with a 1.15 overshoot. Returns {start, contact, end, block: props.Prop}."""
    c = f0 + wind + 1
    if give:
        C.give(st, block if block in props.ITEMS else None, f0)
    _hand(st, 'R', [(f0, None), (f0 + wind, (0.05, 0.35, 0.45)), (c, (0.05, 2.0, 0.7)), (c + 2, (0.05, 2.2, 0.6)),
                    (c + settle, GUARD_R)])
    _torso(st, [(f0, None), (f0 + wind, (-0.05, 0, -0.1)), (c, (0.15, 0, 0.05)), (c + settle, (0.05, 0, 0))])
    pr = props.block(block)
    pr.at(Vector(pos))
    r = pr.root
    for ff, s in ((c - 1, 0.001), (c, 0.4), (c + 2, 1.15), (c + 4, 0.97), (c + 6, 1.0)):
        r.scale = (s, s, s)
        r.keyframe_insert('scale', frame=ff)
    pr.show(c)
    return beats(start=f0, contact=c, end=c + settle, block=pr)


def death_tip(rig, f0, side=1, frames=15, cam=None, poof_after=3, hide=True, seed=3):
    """Vanilla death: red the whole time, tips 90 deg onto its side (side +1 = its left) on the vanilla sqrt
    curve over `frames`, lying ON the ground, then the white poof and the body is gone.
    Returns {start, down, poof}."""
    lift = {'ravager': 0.7, 'golem': 0.45}.get(rig.kind, 0.25)
    keys = [(f0 - 1, None)]
    for i in range(0, frames + 1):
        u = min(1.0, math.sqrt(i / frames))
        a = u * math.pi / 2
        keys.append((f0 + i, dict(roll=a * side, up=lift * math.sin(a))))
    _root(rig, keys)
    pf = f0 + frames + poof_after
    C.hurt(rig, f0, frames=pf - f0 + 2)
    if cam is not None:
        sc = bpy.context.scene
        sc.frame_set(f0 + frames)
        bpy.context.view_layer.update()
        h = HEIGHT[rig.kind]
        a3 = _arma(rig).matrix_world.to_3x3().normalized()
        centre = _arma(rig).matrix_world @ (Vector((0, 0, FEET_Z[rig.kind])) + UP * 0.15 * _nat(rig))
        centre += a3 @ (_left(rig) * side) * h * 0.4
        fx.mob_poof(cam, centre, pf, scale=max(1.0, h / 1.8), seed=seed)
    if hide:
        rig.hide(True, frame=pf + 1)
        for it in getattr(rig, 'items', {}).values():
            try:
                fx.show([it], None, pf + 1)
            except Exception:
                pass
    return beats(start=f0, down=f0 + frames, poof=pf)


def hit_stop(f, frames=3, exclude=()):
    """Freeze every animated object (rigs, props, particles, lights, materials' node values) for `frames` frames at
    f: each curve holds its value at f, and every key after f moves `frames` later. Call AFTER all actors are keyed;
    the camera (scene camera + its focus/children and anything in `exclude`) keeps running, so add the impact
    shake/flash/crit fx AFTER this call, at f. Everything you keyed for > f now happens `frames` later.
    Returns f + frames (the first frame that moves again)."""
    sc = bpy.context.scene
    skip = set()
    cam = sc.camera
    if cam is not None:
        skip.add(cam)
        skip.update(cam.children)
        if cam.data.dof.focus_object:
            skip.add(cam.data.dof.focus_object)
    for e in exclude:
        skip.add(getattr(e, 'ob', e))
    idbs = []
    for ob in sc.objects:
        if ob in skip:
            continue
        idbs.append(ob)
        if ob.data is not None and hasattr(ob.data, 'animation_data'):
            if ob.type != 'CAMERA':
                idbs.append(ob.data)
    for m in bpy.data.materials:
        idbs.append(m)
        if m.node_tree:
            idbs.append(m.node_tree)
    done = set()
    for idb in idbs:
        ad = getattr(idb, 'animation_data', None)
        if not ad or not ad.action or ad.action.name in done:
            continue
        done.add(ad.action.name)
        for fc in ad.action.fcurves:
            if fc.data_path.startswith('motion_blur'):
                continue
            pts = fc.keyframe_points
            if not len(pts) or max(k.co.x for k in pts) <= f:
                continue
            v = fc.evaluate(f)
            const = any(k.interpolation == 'CONSTANT' for k in pts)
            for k in pts:
                if k.co.x > f + 1e-3:
                    k.co.x += frames
                    k.handle_left.x += frames
                    k.handle_right.x += frames
            k0 = pts.insert(f, v, options={'FAST'})
            k1 = pts.insert(f + frames, v, options={'FAST'})
            if const or fc.data_path in ('hide_render', 'hide_viewport'):
                k0.interpolation = 'CONSTANT'
            else:
                k0.interpolation = 'CONSTANT'
                k1.interpolation = 'BEZIER'
            fc.update()
    return f + frames


# =========================================================================================== IRON GOLEM
def launch_arc(target, f, height=5.0, drift=(0, 0, 0), spin=300.0, frames=None, red=True):
    """Ballistic launch of a rig from where it stands at f: up `height` m with a world-space `drift` (m/s) and a
    tumble (`spin` deg/s) about its sideways axis; falls back to the start height (or stops after `frames`).
    Object location keyed per frame (physics). Returns {contact, apex, land}."""
    ob = target.arm
    sc = bpy.context.scene
    sc.frame_set(f)
    p0 = ob.location.copy()
    gr = 32.0
    v0 = math.sqrt(2 * gr * height)
    T = int(2 * v0 / gr * FPS) if frames is None else frames
    dr = Vector(drift)
    for i in range(0, T + 1):
        t = i / FPS
        ob.location = p0 + dr * t + Vector((0, 0, max(0.0, v0 * t - 0.5 * gr * t * t)))
        ob.keyframe_insert('location', frame=f + i)
    if spin and hasattr(target, 'pb'):
        keys = [(f - 1, None)]
        for i in range(0, T + 1, 2):
            keys.append((f + i, dict(pitch=-math.radians(spin) * i / FPS, ph=HEIGHT[target.kind] * 0.5)))
        _root(target, keys)
    if red and hasattr(target, 'objs'):
        C.hurt(target, f, frames=8)
    return beats(contact=f, apex=f + int(v0 / gr * FPS), land=f + T)


def golem_uppercut(g, f0, target=None, height=5.0, drift=(0, 0, 0), spin=300.0, wind=7, strike=2, settle=14):
    """Vanilla iron-golem attack, weighted: crouch with both arms low-back, a 2-frame two-arm swing UP, arms
    overshoot over the head, heavy settle. target (a rig) is launched via launch_arc at contact.
    Returns {start, wind, contact, end, apex, land}."""
    fw, c = f0 + wind, f0 + wind + strike
    g.arms_busy = True
    for s in ('R', 'L'):
        sx = -1 if s == 'R' else 1
        _ik(g, f'Arm-{s}:IK', [(f0, None), (fw, (-sx * 0.05, 0.35, 0.05)), (c, (-sx * 0.15, -1.3, 2.5)),
                               (c + 2, (-sx * 0.1, -0.8, 2.95)), (c + 6, (-sx * 0.1, -0.7, 2.6)),
                               (c + settle, (0, 0, 0))])
    _torso(g, [(f0, None), (fw, (0.32, 0, 0)), (c, (-0.12, 0, 0)), (c + 2, (-0.2, 0, 0)), (c + settle, (0, 0, 0))])
    _body_dz(g, [(f0, None), (fw, -0.16), (c, 0.06), (c + 3, -0.04), (c + settle, 0.0)])
    out = beats(start=f0, wind=fw, contact=c, end=c + settle)
    if target is not None:
        out.update({k: v for k, v in launch_arc(target, c, height, drift, spin).items() if k != 'contact'})
    return out


# =========================================================================================== RAVAGER
def charge(r, f0, pts, frames, wind=6, period=10):
    """Ravager charge: anticipation (rocks back, head up), then gallops along pts (Blender feet points) with an
    accelerating ease-in, head down, body bobbing. Object location keyed per frame. Returns {start, go, arrive}."""
    go = f0 + wind
    _root(r, [(f0, None), (go - 1, dict(fwd=-0.3, pitch=-0.08)), (go + 3, dict(fwd=0.0, pitch=0.06)),
              (go + 8, dict(pitch=0.0))])
    _head(r, [(f0, None), (go - 1, (-0.3, 0, 0)), (go + 3, (0.35, 0, 0)), (go + frames, (0.3, 0, 0))])
    pts = [Vector(p) for p in pts]
    segs = [(pts[i + 1] - pts[i]).length for i in range(len(pts) - 1)]
    tot = sum(segs) or 1
    for i in range(0, frames + 1):
        u = i / frames
        s = (u * u * 1.6 if u < 0.3125 else 0.15625 + (u - 0.3125) * 1.0) / 0.84375 * tot   # ease-in then constant
        j, acc = 0, 0.0
        while j < len(segs) - 1 and acc + segs[j] < s:
            acc += segs[j]
            j += 1
        p = pts[j].lerp(pts[j + 1], min(1.0, (s - acc) / (segs[j] or 1)))
        d = pts[j + 1] - pts[j]
        r.arm.location = p + Vector((0, 0, r.zoff))
        r.arm.keyframe_insert('location', frame=go + i)
        if d.length > 1e-4:
            r.arm.rotation_euler = (0, 0, math.atan2(d.x, -d.y))
            r.arm.keyframe_insert('rotation_euler', frame=go + i)
    C._rv_legs(r, go, go + frames, period=period, stride=0.75, lift=0.4)
    _body_dz(r, [(go + i, -0.12 * abs(math.sin(math.pi * i / (period / 2)))) for i in range(0, frames + 1, 2)])
    return beats(start=f0, go=go, arrive=go + frames)


def ram(r, f0, wind=6, strike=2, settle=10, lunge=0.7):
    """Ravager head-butt: head pulls up and back, slams down-forward in 2 frames with a body lunge, overshoots,
    recovers. Returns {start, wind, contact, end}."""
    fw, c = f0 + wind, f0 + wind + strike
    _head(r, [(f0, None), (fw, (-0.4, 0, 0)), (c, (0.45, 0, 0)), (c + 2, (0.6, 0, 0)), (c + settle, (0.1, 0, 0))])
    _root(r, [(f0, None), (fw, dict(fwd=-0.2, pitch=-0.06)), (c, dict(fwd=lunge, pitch=0.08)),
              (c + 2, dict(fwd=lunge * 1.15, pitch=0.1)), (c + settle, dict(fwd=lunge * 0.9))])
    _body_dz(r, [(f0, None), (fw, 0.05), (c, -0.1), (c + settle, 0.0)])
    return beats(start=f0, wind=fw, contact=c, end=c + settle)


def roar(r, f0, frames=24, cam=None):
    """Ravager roar: head dips (anticipation), swings up with the mouth wide, the body shudders, closes.
    Returns {start, peak, end}."""
    pk = f0 + 12
    _head(r, [(f0, None), (f0 + 5, (0.3, 0, 0))])
    C.rv_roar(r, pk, frames=frames)
    sh = [(f0, None), (f0 + 5, dict(pitch=0.05, fwd=-0.1))]
    for i, f in enumerate(range(pk, pk + frames - 4, 2)):
        a = 0.035 * (1 if i % 2 else -1) * (1 - (f - pk) / frames)
        sh.append((f, dict(pitch=-0.1, roll=a, fwd=-0.05)))
    sh.append((pk + frames, dict()))
    _root(r, sh)
    return beats(start=f0, peak=pk, end=pk + frames)


def rear(r, f0, angle=32.0, up=8, hold=8, down=5, cam=None):
    """Ravager rears up on its hind legs (pivot at the back legs), front legs pawing, then slams down with an
    overshoot (dust ring if cam). Returns {start, top, slam, end}."""
    a = math.radians(angle)
    top, slam = f0 + up, f0 + up + hold + down
    pf = -1.0
    _root(r, [(f0, None), (f0 + 2, dict(pitch=0.05, pf=pf)), (top, dict(pitch=-a * 1.08, pf=pf)),
              (top + 2, dict(pitch=-a, pf=pf)), (top + hold, dict(pitch=-a * 0.95, pf=pf)),
              (slam, dict(pitch=0.06, pf=pf)), (slam + 4, dict(pitch=0.0, pf=pf))])
    for nm, ph in (('IK l front', 0.0), ('IK r front', math.pi)):
        if nm in r.pb:
            ks = [(f0, None)]
            for f in range(top - 2, top + hold + 1, 2):
                s = math.sin(ph + (f - top) * 0.9)
                ks.append((f, (0.35 + 0.25 * s, 0, 0.45 + 0.25 * max(0, s))))
            ks.append((slam, (0, 0, 0)))
            _ik(r, nm, ks)
    _head(r, [(f0, None), (top, (-0.35, 0, 0)), (slam, (0.3, 0, 0)), (slam + 6, (0.05, 0, 0))])
    if cam is not None:
        sc = bpy.context.scene
        sc.frame_set(slam)
        p = r.arm.matrix_world @ Vector((0, -1.2, 0))
        fx.dust(cam, p, slam, n=10, size=1.3, radius=1.8, frames=26, color=(0.75, 0.78, 1.0), seed=17)
    return beats(start=f0, top=top, slam=slam, end=slam + 4)


def mount(r, rider, f=0, fwd=-0.15, sit=0.0):
    """Seat an illager (the evoker) on the ravager's back: a CHILD_OF on the ravager's body bone (follows every
    bob, rear and ram), legs straddling. fwd: metres along the ravager's back; sit raises/lowers the seat.
    dismount(rider, f) releases it. Returns rider."""
    sc = bpy.context.scene
    sc.frame_set(f)
    bpy.context.view_layer.update()
    top = max((o.matrix_world @ Vector(c)).z for o in r.objs if o.type == 'MESH' for c in o.bound_box)
    R = r.arm.matrix_world.to_3x3().normalized()
    base = r.arm.matrix_world.translation
    seat = base + R @ Vector((0, -fwd, 0))
    pelvis = 0.69 if rider.kind in ('illager', 'villager') else 0.9
    seat.z = top - pelvis - 0.12 + sit
    yaw = r.arm.matrix_world.to_euler().z
    rider.arm.location = seat + Vector((0, 0, rider.zoff))
    rider.arm.rotation_euler = (0, 0, yaw)
    rider.arm.keyframe_insert('location', frame=f)
    rider.arm.keyframe_insert('rotation_euler', frame=f)
    bpy.context.view_layer.update()
    arm = _arma(r)
    bone = 'body.upper' if 'body.upper' in arm.pose.bones else ROOT[r.kind]
    con = rider.arm.constraints.new('CHILD_OF')
    con.name = 'ride'
    con.target = arm
    con.subtarget = bone
    for ax in ('x', 'y', 'z'):
        setattr(con, f'use_scale_{ax}', False)
    Mb = (arm.matrix_world @ arm.pose.bones[bone].matrix)
    loc, rot, _ = Mb.decompose()
    con.inverse_matrix = Matrix.LocRotScale(loc, rot, None).inverted()
    con.influence = 1.0
    for s, sx in (('Left', 1), ('Right', -1)):
        rigs.key_loc(rider, f'{s}Leg.IK', (sx * 0.35, -0.45, 0.75), f)
    rider.ride = (r, con)
    return rider


def dismount(rider, f):
    """Release a mounted rider at f: it keeps its world pose from f-1 and is free for knockback/launch_arc/death_tip."""
    r, con = rider.ride
    sc = bpy.context.scene
    sc.frame_set(f - 1)
    bpy.context.view_layer.update()
    Mw = rider.arm.matrix_world.copy()
    ob = rider.arm
    ob.keyframe_insert('location', frame=f - 1)
    ob.keyframe_insert('rotation_euler', frame=f - 1)
    loc, rot, _ = Mw.decompose()
    ob.location = loc
    ob.rotation_euler = rot.to_euler('XYZ', ob.rotation_euler)
    ob.keyframe_insert('location', frame=f)
    ob.keyframe_insert('rotation_euler', frame=f)
    for ff, v in ((f - 1, 1.0), (f, 0.0)):
        con.influence = v
        con.keyframe_insert('influence', frame=ff)
    for fc in ob.animation_data.action.fcurves:
        if 'influence' in fc.data_path or fc.data_path in ('location', 'rotation_euler'):
            for k in fc.keyframe_points:
                if k.co.x in (f - 1, f):
                    k.interpolation = 'CONSTANT'
    return rider


# =========================================================================================== ILLAGERS
def axe_windup(v, f0, frames=6, style='overhead'):
    """Vindicator anticipation: the axe goes high behind the head (overhead) or wide to its right at head height
    (horizontal, for an over-the-head whoosh), torso coiled. Hold it as long as you like, then axe_chop.
    Returns {start, cocked}."""
    fc = f0 + frames
    if style == 'overhead':
        R = [(f0, None), (fc - 1, (0.15, 0.55, 1.85)), (fc, (0.15, 0.45, 1.75))]
        tor = [(f0, None), (fc - 1, (-0.2, 0, -0.1)), (fc, (-0.17, 0, -0.08))]
    else:
        R = [(f0, None), (fc - 1, (-0.7, 0.55, 1.35)), (fc, (-0.65, 0.5, 1.3))]
        tor = [(f0, None), (fc - 1, (-0.05, 0, -0.6)), (fc, (-0.05, 0, -0.55))]
    _ik(v, 'RightArm.IK', R)
    _ik(v, 'LeftArm.IK', [(f0, None), (fc, (0.15, -0.45, 0.6))])
    _torso(v, tor)
    _head(v, [(f0, None), (fc, (-0.1, 0, 0))])
    v._axe_style = style
    return beats(start=f0, cocked=fc)


def axe_chop(v, f0, strike=2, settle=8, lunge=0.15, style=None):
    """The axe strike from the cocked pose at f0: 2-frame strike, overshoot, recover to ready.
    overhead: down onto the target; horizontal: a flat slice across at head height (duck it).
    Returns {start, contact, end}."""
    style = style or getattr(v, '_axe_style', 'overhead')
    c = f0 + strike
    if style == 'overhead':
        R = [(f0, None), (c, (0.05, -1.0, 0.5)), (c + 2, (0.05, -0.85, 0.15)), (c + settle, (0.1, -0.35, 1.0))]
        tor = [(f0, None), (c, (0.3, 0, 0.05)), (c + 2, (0.38, 0, 0.05)), (c + settle, (0.05, 0, 0))]
    else:
        R = [(f0, None), (c, (0.0, -1.15, 1.25)), (c + 2, (0.75, -0.6, 1.15)), (c + settle, (0.1, -0.35, 1.0))]
        tor = [(f0, None), (c, (0.1, 0, 0.25)), (c + 2, (0.12, 0, 0.65)), (c + settle, (0.05, 0, 0.05))]
    _ik(v, 'RightArm.IK', R)
    _torso(v, tor)
    _root(v, [(f0, None), (c, dict(fwd=lunge)), (c + 2, dict(fwd=lunge * 1.3)), (c + settle, dict(fwd=lunge))])
    return beats(start=f0, contact=c, end=c + settle)


def crossbow_aim(p, f0, target=None, frames=5):
    """Pillager snaps the crossbow up to the eye with a small overshoot; head turns to target (world point)."""
    fa = f0 + frames
    _ik(p, 'RightArm.IK', [(f0, None), (fa - 1, (0.45, -1.05, 1.05)), (fa, (0.45, -0.95, 0.95))])
    _ik(p, 'LeftArm.IK', [(f0, None), (fa - 1, (-0.2, -1.1, 1.1)), (fa, (-0.2, -1.0, 1.0))])
    _torso(p, [(f0, None), (fa - 1, (0.08, 0, 0)), (fa, (0.05, 0, 0))])
    if target is not None:
        C.look_at(p, Vector(target), fa, frames=frames)
    return beats(start=f0, aimed=fa, contact=fa)


def crossbow_fire(p, f, target, cam, stick_to=None, flight=4):
    """Release at f: recoil kick up-back, torso rocks, an arrow streak to `target` that sticks (stick_to as in
    fx.arrow_streak). For a block hit with wobble use fightfx.arrow_thunk instead and pass arrow=False.
    Returns {release, hit, end, arrow}."""
    _ik(p, 'RightArm.IK', [(f - 1, None), (f + 1, (0.45, -0.7, 1.2)), (f + 7, (0.45, -0.95, 0.95))])
    _ik(p, 'LeftArm.IK', [(f - 1, None), (f + 1, (-0.2, -0.8, 1.2)), (f + 7, (-0.2, -1.0, 1.0))])
    _torso(p, [(f - 1, None), (f + 1, (-0.12, 0, 0)), (f + 7, (0.05, 0, 0))])
    arrow = None
    if cam is not None and target is not None:
        p0 = C.bone_world(p, 'RightArm.Wrist', f) + Vector((0, 0, 0.1))
        arrow = fx.arrow_streak(cam, p0, Vector(target), f, frames=flight, stick_to=stick_to)
    return beats(release=f, hit=f + flight, end=f + 7, arrow=arrow)


def bow_start(p, f):
    """World position of the pillager's crossbow at f (for fightfx.arrow_thunk)."""
    return C.bone_world(p, 'RightArm.Wrist', f) + Vector((0, 0, 0.1))


# =========================================================================================== STEVE: survival beats
def sneak_pant(st, f0, f1, depth=0.3, period=16, lean=0.35, drop=4):
    """Low crouch (vanilla sneak, deeper), leaning in, hands low, with a heavy breathing bob (body + shoulders)
    every `period` frames until f1, then stands. Returns {start, low, end}."""
    fl = f0 + drop
    ks = [(f0, None), (fl, -depth * 1.15), (fl + 2, -depth)]
    ts = [(f0, None), (fl, (lean + 0.08, 0, 0))]
    for f in range(fl + 3, f1, max(2, period // 2)):
        i = (f - fl) // max(1, period // 2)
        ks.append((f, -depth + (0.035 if i % 2 else -0.01)))
        ts.append((f, (lean + (0.06 if i % 2 else -0.02), 0, 0)))
    ks.append((f1 + 6, 0.0))
    ts.append((f1 + 6, (0.0, 0, 0)))
    _body_dz(st, ks)
    _torso(st, ts)
    dz = depth * _nat(st)
    _hand(st, 'R', [(f0, None), (fl, (0.25, 0.8, 0.0 - dz)), (f1, (0.25, 0.8, 0.0 - dz)), (f1 + 6, GUARD_R)])
    _hand(st, 'L', [(f0, None), (fl, (0.1, 0.4, -0.2 - dz)), (f1, (0.1, 0.4, -0.2 - dz)), (f1 + 6, GUARD_L)])
    _head(st, [(f0, None), (fl, (-0.15, 0, 0)), (f1, (-0.15, 0, 0)), (f1 + 6, (0, 0, 0))])
    return beats(start=f0, low=fl, end=f1 + 6)


def catch_offhand(st, f_catch, name='totem', src=None, flight=12, height=1.2, size=0.42, spin=3.0, emit=0.6):
    """An item flies on an arc from `src` (world) into Steve's LEFT hand, which reaches out, closes on it at
    f_catch with a pull-back overshoot and keeps holding it (the offhand). Returns {start, catch, end, flyer, held}."""
    rel = {'totem': 'item/totem_of_undying'}.get(name, name)
    f0 = f_catch - flight
    _hand(st, 'L', [(f0, None), (f_catch - 3, (-0.45, 1.5, 1.0)), (f_catch, (-0.3, 1.25, 0.85)),
                    (f_catch + 3, (-0.05, 0.6, 0.45)), (f_catch + 8, (-0.1, 0.75, 0.55))])
    _torso(st, [(f0, None), (f_catch - 3, (0.05, 0, 0.2)), (f_catch + 3, (-0.05, 0, -0.05)), (f_catch + 8, (0.02, 0, 0))])
    hand = C.bone_world(st, 'wrist.L', f_catch)
    fly = props.item(rel, size=size, emit=emit)
    p0 = Vector(src) if src is not None else hand + Vector((3, 0, 1))
    top = max(p0.z, hand.z) + height
    for i in range(0, flight + 1):
        t = i / flight
        q = p0.lerp(hand, t)
        q.z = (1 - t) ** 2 * p0.z + 2 * (1 - t) * t * (2 * top - 0.5 * (p0.z + hand.z)) + t * t * hand.z
        fly.location = q
        fly.rotation_euler = (0, 0, t * spin * 2)
        fly.keyframe_insert('location', frame=f0 + i)
        fly.keyframe_insert('rotation_euler', frame=f0 + i)
    fx.show([fly], f0, f_catch)
    held = props.item(rel, size=size, emit=emit)
    rigs.hold(st, held, hand='L', offset=(0, 0.35, 0.0), rot=(0, 0, 45), scale=2.0)
    fx.show([held], f_catch)
    return beats(start=f0, catch=f_catch, end=f_catch + 8, flyer=fly, held=held)
