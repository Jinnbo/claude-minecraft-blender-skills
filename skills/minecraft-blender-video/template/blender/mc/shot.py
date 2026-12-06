"""Shot helpers: camera with handheld drift, quick block edits, rendering."""
import math
import os
import random

import bpy
from mathutils import Vector

from . import world
from .project import FPS, HERE  # noqa: F401



def bl(x, y, z):
    """MC block min-corner -> Blender point (centre of the block's top face is bl(x+.5, y+1, z+.5))."""
    return Vector((x, -z, y))


def mc(x, y, z):
    """MC continuous coords (e.g. 3.5, 1, -11.5) -> Blender."""
    return Vector((x, -z, y))


class Cam:
    def __init__(self, lens=24, fstop=2.0, name='cam'):
        self.d = bpy.data.cameras.new(name)
        self.ob = bpy.data.objects.new(name, self.d)
        bpy.context.scene.collection.objects.link(self.ob)
        bpy.context.scene.camera = self.ob
        self.d.lens = lens
        self.d.sensor_width = 36
        self.d.sensor_fit = 'HORIZONTAL'
        self.d.clip_start = 0.05
        self.d.clip_end = 600
        self.d.dof.use_dof = True
        self.d.dof.aperture_fstop = fstop
        self.focus = bpy.data.objects.new(name + '_focus', None)
        bpy.context.scene.collection.objects.link(self.focus)
        self.d.dof.focus_object = self.focus

    def key(self, f, pos, target, lens=None, dutch=0.0, focus=None, interp='BEZIER'):
        pos, target = Vector(pos), Vector(target)
        self.ob.location = pos
        e = (target - pos).to_track_quat('-Z', 'Y').to_euler()
        e.rotate_axis('Z', math.radians(dutch))
        prev = getattr(self, '_prev_e', None)
        if prev is not None:                       # stay on the same euler branch as the previous key (no 360 deg spins)
            e = e.to_quaternion().to_euler('XYZ', prev)
        self._prev_e = e.copy()
        self.ob.rotation_euler = e
        self.ob.keyframe_insert('location', frame=f)
        self.ob.keyframe_insert('rotation_euler', frame=f)
        self.focus.location = Vector(focus) if focus is not None else target
        self.focus.keyframe_insert('location', frame=f)
        if lens:
            self.d.lens = lens
            self.d.keyframe_insert('lens', frame=f)
        for fc in _fcurves(self.ob) + _fcurves(self.focus) + _fcurves(self.d):
            for k in fc.keyframe_points:
                k.interpolation = interp
        return self

    def orbit(self, f, target, dist, az, dz=0.0, dutch=0.0, lens=None, focus=None, look_dz=0.0):
        """Place camera `dist` m from target at Blender azimuth `az` (deg, 0=+x, 90=+y), `dz` above target."""
        t = Vector(target)
        pos = t + Vector((math.cos(math.radians(az)) * dist, math.sin(math.radians(az)) * dist, dz))
        return self.key(f, pos, t + Vector((0, 0, look_dz)), lens=lens, dutch=dutch, focus=focus if focus is not None else t)

    def handheld(self, amount=1.0, seed=1, speed=1.0):
        """Noise on rotation (degrees ~ amount*0.6) and location (cm)."""
        ad = self.ob.animation_data or self.ob.animation_data_create()
        if not ad.action:
            self.ob.keyframe_insert('rotation_euler', frame=1)
            self.ob.keyframe_insert('location', frame=1)
        for fc in ad.action.fcurves:
            if fc.data_path not in ('rotation_euler', 'location'):
                continue
            m = fc.modifiers.new('NOISE')
            m.scale = 26 / speed
            m.strength = (math.radians(0.9) if fc.data_path == 'rotation_euler' else 0.025) * amount
            m.phase = seed * 13 + fc.array_index * 7.3
            m.depth = 1
        return self

    def shake(self, f, frames=8, amount=2.5, seed=3):
        """Impact shake: decaying jitter added on rotation keys between f and f+frames."""
        rng = random.Random(seed)
        base = self.ob.rotation_euler.copy()
        ad = self.ob.animation_data
        for i in range(frames + 1):
            ff = f + i
            bpy.context.scene.frame_set(ff)
            r = self.ob.rotation_euler.copy()
            k = (1 - i / frames) * math.radians(amount)
            self.ob.rotation_euler = (r.x + rng.uniform(-k, k), r.y + rng.uniform(-k, k) * 0.5, r.z + rng.uniform(-k, k))
            self.ob.keyframe_insert('rotation_euler', frame=ff)
        return self


def _fcurves(idb):
    ad = getattr(idb, 'animation_data', None)
    return list(ad.action.fcurves) if ad and ad.action else []


def blocks(name, cells, collection='edits'):
    """Mesh a few extra blocks [(x,y,z,blockname,props)] as their own objects (for per-shot set dressing)."""
    w = world.World()
    for c in cells:
        x, y, z, bn = c[:4]
        w.set(x, y, z, bn, **(c[4] if len(c) > 4 else {}))
    col = w.build(name)
    return col


def light_point(pos, energy=60, color=(1, 0.6, 0.3), radius=0.1, name='lamp'):
    d = bpy.data.lights.new(name, 'POINT')
    d.energy, d.color, d.shadow_soft_size = energy, color, radius
    ob = bpy.data.objects.new(name, d)
    ob.location = pos
    bpy.context.scene.collection.objects.link(ob)
    return ob


def spot(pos, target, energy=500, color=(1, 0.9, 0.7), size=30, blend=0.3, name='spot'):
    d = bpy.data.lights.new(name, 'SPOT')
    d.energy, d.color = energy, color
    d.spot_size, d.spot_blend = math.radians(size), blend
    ob = bpy.data.objects.new(name, d)
    ob.location = pos
    ob.rotation_euler = (Vector(target) - Vector(pos)).to_track_quat('-Z', 'Y').to_euler()
    bpy.context.scene.collection.objects.link(ob)
    return ob


def cull_shadows(max_dist):
    """Practical point lights farther than max_dist (m) from the camera stop casting shadows (big per-sample saving)."""
    sc = bpy.context.scene
    cam = sc.camera.matrix_world.translation if sc.camera else None
    if cam is None:
        return 0
    n = 0
    for ob in sc.objects:
        if ob.type == 'LIGHT' and ob.data.type == 'POINT' and (ob.matrix_world.translation - cam).length > max_dist:
            ob.data.use_shadow = False
            n += 1
    return n


def render(out, f0, f1, step=1):
    sc = bpy.context.scene
    os.makedirs(out, exist_ok=True)
    if os.environ.get('MC_SHADOW_DIST'):
        sc.frame_set(f0)
        print('cull_shadows', cull_shadows(float(os.environ['MC_SHADOW_DIST'])))
    for f in range(f0, f1 + 1, step):
        sc.frame_set(f)
        sc.render.filepath = f'{out}/f{f:04d}.jpg'
        bpy.ops.render.render(write_still=True)


