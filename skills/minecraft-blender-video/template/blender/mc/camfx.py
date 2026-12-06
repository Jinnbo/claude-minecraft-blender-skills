"""Fight camera: impulses (shake, jolt, roll, whip) layered on top of a keyed camera, plus follow / POV / worm's-eye
placements and the motion-blur shutter.

Layering: impulses live on the camera's delta_location / delta_rotation_euler channels, converted every frame into
the camera's OWN axes (pitch = local X, yaw = local Y, roll = local Z = around the lens axis), and summed. So:
  1. key the base move first (S.Cam.key / orbit / follow / pov / worm_eye, handheld noise),
  2. then add any number of shake/jolt/roll/whip calls (each call re-bakes the sum).
Re-keying the base move afterwards needs `rebake(cam)`. `cam` is a shot.Cam or a camera object everywhere.
"""
import math
import random

import bpy
from mathutils import Vector, Matrix, Euler

FPS = 30
_IMP = {}        # camera object name -> [(f0, f1, fn(f) -> (rot Vector rad (pitch, yaw, roll), loc Vector m))]


def _ob(cam):
    return cam.ob if hasattr(cam, 'ob') else cam


def _eval_rot(ob, f):
    e = list(ob.rotation_euler)
    ad = ob.animation_data
    if ad and ad.action:
        for fc in ad.action.fcurves:
            if fc.data_path == 'rotation_euler':
                e[fc.array_index] = fc.evaluate(f)
    return Euler(e, ob.rotation_mode if ob.rotation_mode in ('XYZ', 'XZY', 'YXZ', 'YZX', 'ZXY', 'ZYX') else 'XYZ')


def rebake(cam):
    """Re-key the summed impulses on delta_* (call after changing the camera's base keys)."""
    ob = _ob(cam)
    imps = _IMP.get(ob.name, [])
    ad = ob.animation_data or ob.animation_data_create()
    if ad.action:
        for fc in [fc for fc in ad.action.fcurves if fc.data_path in ('delta_location', 'delta_rotation_euler')]:
            ad.action.fcurves.remove(fc)
    if not imps:
        return
    fa = min(i[0] for i in imps) - 1
    fb = max(i[1] for i in imps) + 1
    bpy.context.view_layer.update()
    ps = (ob.matrix_world.to_scale()[0] / ob.scale[0]) if ob.parent is not None and ob.scale[0] else 1.0
    for f in range(fa, fb + 1):
        rot, loc = Vector((0, 0, 0)), Vector((0, 0, 0))
        for f0, f1, fn in imps:
            if f0 <= f <= f1:
                r, l = fn(f)
                rot += r
                loc += l
        R = _eval_rot(ob, f).to_matrix()
        L = Euler((rot.x, rot.y, rot.z), 'XYZ').to_matrix()
        D = R @ L @ R.inverted()
        ob.delta_rotation_euler = D.to_euler('XYZ')
        ob.delta_location = (R @ loc) / (ps or 1.0)
        ob.keyframe_insert('delta_rotation_euler', frame=f)
        ob.keyframe_insert('delta_location', frame=f)


def _add(cam, f0, f1, fn):
    ob = _ob(cam)
    _IMP.setdefault(ob.name, []).append((f0, f1, fn))
    rebake(cam)
    return cam


def shake(cam, frame, strength=1.0, decay=8, seed=1, freq=3.2):
    """Impact shake at `frame`: a decaying jitter (strength 1 = ~1.6 deg pitch/yaw, 0.6 deg roll, 2.5 cm) that dies
    out over `decay` frames. freq = frames per wobble. Stack several for big hits."""
    rng = random.Random(seed)
    ph = [rng.uniform(0, 6.28) for _ in range(6)]
    sg = [rng.choice((-1, 1)) for _ in range(6)]
    A = strength

    def fn(f):
        t = f - frame
        if t < 0:
            return Vector((0, 0, 0)), Vector((0, 0, 0))
        env = math.exp(-3.0 * t / max(1, decay)) * (1.0 if t > 0 else 0.6)
        w = 2 * math.pi / freq
        r = Vector((sg[0] * math.sin(w * t + ph[0]), sg[1] * math.sin(w * 0.83 * t + ph[1]),
                    0.4 * sg[2] * math.sin(w * 1.21 * t + ph[2]))) * math.radians(1.6) * A * env
        l = Vector((sg[3] * math.sin(w * 0.9 * t + ph[3]), sg[4] * math.sin(w * 1.1 * t + ph[4]),
                    0.5 * sg[5] * math.sin(w * t + ph[5]))) * 0.025 * A * env
        return r, l
    return _add(cam, frame, frame + decay + 2, fn)


def jolt(cam, frame, pitch=-4.0, yaw=0.0, roll=0.0, push=(0, 0, 0), frames=7):
    """A directional knock (degrees; push = local metres, +z = backwards away from the scene): snaps there in
    1 frame, springs back past zero (overshoot) and settles over `frames`. POV hits, a body slamming the lens."""
    a = Vector((math.radians(pitch), math.radians(yaw), math.radians(roll)))
    p = Vector(push)

    def fn(f):
        t = f - frame
        if t < 0:
            return Vector((0, 0, 0)), Vector((0, 0, 0))
        k = 1.0 if t == 1 else (0.0 if t == 0 else math.exp(-3.2 * (t - 1) / frames) * math.cos(math.pi * (t - 1) / (frames * 0.7)))
        return a * k, p * k
    return _add(cam, frame, frame + frames + 3, fn)


def roll(cam, f0, angle=20.0, frames=4, hold=True, back=10, overshoot=0.18, end=None):
    """Knocked into a roll of `angle` deg around the lens axis (20 = a hit, 180 with frames~12 = a tumble):
    ease-out-back into it over `frames`; hold=True keeps it to `end` (default +60), else returns over `back`."""
    A = math.radians(angle)
    end = end if end is not None else f0 + frames + (60 if hold else back)

    def fn(f):
        t = (f - f0) / max(1, frames)
        if t <= 0:
            return Vector((0, 0, 0)), Vector((0, 0, 0))
        if t <= 1:
            s = overshoot * 9.7
            u = t - 1
            k = u * u * ((s + 1) * u + s) + 1
        elif hold:
            k = 1.0
        else:
            u = min(1.0, (f - f0 - frames) / max(1, back))
            k = 1 - u * u * (3 - 2 * u)
        return Vector((0, 0, A * k)), Vector((0, 0, 0))
    return _add(cam, f0, end, fn)


def whip(cam, start, dir='L', frames=5, angle=40.0, mode='out', shutter_peak=1.0, end=None):
    """Whip pan. mode 'out': from `start` the camera accelerates away (ease-in, cubic) by `angle` deg in `dir`
    (L/R/U/D) over `frames` -> cut there. mode 'in': the shot opens `angle` deg off and decelerates onto its framing
    by start+frames. The motion-blur shutter is keyed up to shutter_peak during the whip."""
    s = {'L': (0, 1, 0), 'R': (0, -1, 0), 'U': (1, 0, 0), 'D': (-1, 0, 0)}[dir]
    ax = Vector(s) * math.radians(angle)
    end = end if end is not None else start + frames + 40

    def fn(f):
        t = (f - start) / max(1, frames)
        if mode == 'out':
            k = 0.0 if t <= 0 else (t ** 3 if t < 1 else 1 + 3 * (t - 1))
        else:
            k = 1.0 if t <= 0 else ((1 - t) ** 3 if t < 1 else 0.0)
            k = -k
        return ax * k, Vector((0, 0, 0))
    a = start - 1 if mode == 'out' else start - 40
    _add(cam, a, end, fn)
    base = bpy.context.scene.render.motion_blur_shutter
    ks = ([(start, base), (start + frames - 1, shutter_peak), (start + frames + 1, shutter_peak)] if mode == 'out'
          else [(start, shutter_peak), (start + frames, base)])
    for f, v in ks:
        shutter(v, f)
    return cam


def shutter(value=0.5, f=None):
    """Motion blur on with this shutter (0.5 = fight default; whips go to 1.0). With f, keys it at that frame."""
    sc = bpy.context.scene
    sc.render.use_motion_blur = True
    sc.render.motion_blur_shutter = value
    if f is not None:
        sc.keyframe_insert('render.motion_blur_shutter', frame=f)
    return value


def _target_pos(target, f, bone=None):
    sc = bpy.context.scene
    sc.frame_set(f)
    if bone and hasattr(target, 'pb'):
        a = getattr(target, 'armature', target.arm)
        return a.matrix_world @ a.pose.bones[bone].head
    ob = getattr(target, 'arm', getattr(target, 'ob', target))
    p = ob.matrix_world.translation.copy()
    if hasattr(target, 'zoff'):
        p.z -= target.zoff
    return p


def follow(cam, target, f0, f1, offset=(0, -4, 1.5), look=(0, 0, 1.0), lag=4, look_lag=1, lens=None, dutch=0.0,
           bone=None, every=1):
    """Chase-cam keyed per frame: camera at the target's feet (or `bone` head) + `offset` (world m), looking at
    target + `look`, both smoothed (lag = frames of exponential lag; the camera trails the action, the aim leads
    it). cam: shot.Cam. Call before impulses. Returns cam."""
    pts = [(_target_pos(target, f, bone)) for f in range(f0, f1 + 1)]
    off, lk = Vector(offset), Vector(look)
    a = 1.0 / max(1.0, lag)
    b = 1.0 / max(1.0, look_lag)
    cp, tp = pts[0].copy(), pts[0].copy()
    for i, p in enumerate(pts):
        cp = cp.lerp(p, a) if i else p.copy()
        tp = tp.lerp(p, b) if i else p.copy()
        if i % every == 0 or i == len(pts) - 1:
            cam.key(f0 + i, cp + off, tp + lk, lens=lens, dutch=dutch, focus=tp + lk)
    rebake(cam)
    return cam


def pov(cam, rig, f=0, fwd=0.08, fstop=5.6, focus=4.0, hits=(), clip=0.04):
    """First-person camera glued to Steve's head (bone-parented to 'neck': follows every head turn, duck, jump and
    knockback), at eye height just in front of the face, looking where he looks. hits: [(frame, strength)] add a
    jolt + shake each (strength 1 = a solid hit). Remotion adds the hotbar/hearts/offhand overlays.
    Returns cam."""
    ob = _ob(cam)
    ad = ob.animation_data
    if ad and ad.action:
        for fc in [fc for fc in ad.action.fcurves if fc.data_path in ('location', 'rotation_euler')]:
            ad.action.fcurves.remove(fc)
    sc = bpy.context.scene
    sc.frame_set(f)
    bpy.context.view_layer.update()
    arm = getattr(rig, 'armature', rig.arm)
    eye = arm.matrix_world @ Vector((0, -0.52 - fwd / rig.scale, 1.6))
    Rc = Matrix(((-1, 0, 0), (0, 0, 1), (0, 1, 0)))       # camera -Z = rig forward (-y), camera +Y = up
    R = arm.matrix_world.to_3x3().normalized() @ Rc
    ob.parent = arm
    ob.parent_type = 'BONE'
    ob.parent_bone = 'neck'
    bpy.context.view_layer.update()
    ob.matrix_world = Matrix.LocRotScale(eye, R.to_quaternion(), None)
    bpy.context.view_layer.update()
    ob.keyframe_insert('location', frame=f)
    ob.keyframe_insert('rotation_euler', frame=f)
    d = ob.data
    d.clip_start = clip
    d.dof.focus_object = None
    d.dof.focus_distance = focus
    d.dof.aperture_fstop = fstop
    for i, h in enumerate(hits):
        fr, s = h[0], h[1]
        jolt(cam, fr, pitch=-4 * s, yaw=(5 * s if i % 2 else -5 * s), roll=3 * s, push=(0, 0, 0.04 * s))
        shake(cam, fr, strength=0.8 * s, decay=7, seed=40 + i)
    return cam


def worm_eye(cam, f, target, dist=2.2, az=-90.0, height=0.12, lens=16, dutch=8.0, look_up=1.3, focus=None):
    """Worm's-eye: lens `height` m off the ground `dist` m from target (world feet point) at azimuth `az` (deg,
    0 = +x), 14-18 mm, looking up at target + look_up, canted `dutch`. Keys at f; key again for a move.
    Returns cam."""
    t = Vector(target)
    p = t + Vector((math.cos(math.radians(az)) * dist, math.sin(math.radians(az)) * dist, 0))
    p.z = t.z + height
    cam.key(f, p, t + Vector((0, 0, look_up)), lens=lens, dutch=dutch, focus=focus if focus is not None else t + Vector((0, 0, look_up * 0.6)))
    rebake(cam)
    return cam


def fight_camera(cam, lens=18, shutter_value=0.5, handheld=0.6, seed=1):
    """The fight-camera exception in one call: wide lens, shutter 0.5, handheld noise (<= 1.0). Call after the
    base keys (handheld needs them) and before impulses."""
    o = _ob(cam)
    o.data.lens = lens
    shutter(shutter_value)
    if handheld and hasattr(cam, 'handheld'):
        cam.handheld(min(1.0, handheld), seed=seed, speed=1.4)
    rebake(cam)
    return cam
