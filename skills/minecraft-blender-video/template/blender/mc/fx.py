"""In-world FX: extruded item sprites, XP orbs, poof smoke, lava pops, splash, flash."""
import math
import os
import random

import bmesh
import bpy
from mathutils import Vector, Matrix

from .blocks import ASSETS

_IMG = {}


def _image(rel):
    if rel not in _IMG:
        im = bpy.data.images.load(f'{ASSETS}/textures/{rel}.png', check_existing=True)
        _IMG[rel] = im
    return _IMG[rel]


def _tex_mat(name, rel, emit=0.0, blend=False):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes['Principled BSDF']
    t = nt.nodes.new('ShaderNodeTexImage')
    t.image = _image(rel)
    t.interpolation = 'Closest'
    nt.links.new(t.outputs['Color'], b.inputs['Base Color'])
    nt.links.new(t.outputs['Alpha'], b.inputs['Alpha'])
    b.inputs['Roughness'].default_value = 0.9
    if emit:
        nt.links.new(t.outputs['Color'], b.inputs['Emission Color'])
        b.inputs['Emission Strength'].default_value = emit
    m.surface_render_method = 'BLENDED' if blend else 'DITHERED'
    return m


def item(rel, size=0.5, name=None, emit=0.0):
    """Minecraft-style held/dropped item: the sprite's opaque pixels extruded 1px thick.
    Origin at the sprite centre, sprite in the XZ plane (faces -y)."""
    im = _image(rel)
    W, H = im.size
    px = im.pixels[:]
    nfr = max(1, H // W)
    H = W                                       # first frame of animated strips
    bm = bmesh.new()
    s = size / W
    uv = bm.loops.layers.uv.verify()
    for j in range(H):
        for i in range(W):
            row = (im.size[1] - 1 - j)          # pixels are bottom-up
            a = px[(row * W + i) * 4 + 3]
            if a < 0.5:
                continue
            x0, z0 = (i - W / 2) * s, (H / 2 - j - 1) * s
            geom = bmesh.ops.create_cube(bm, size=1, matrix=Matrix.LocRotScale(
                Vector((x0 + s / 2, 0, z0 + s / 2)), None, Vector((s, s * 1.0, s))))
            u, v = (i + 0.5) / W, 1 - ((j + 0.5) / H) / nfr
            for f in set(f for vv in geom['verts'] for f in vv.link_faces):
                for lp in f.loops:
                    lp[uv].uv = (u, v)
    me = bpy.data.meshes.new(name or rel)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name or rel.split('/')[-1], me)
    bpy.context.scene.collection.objects.link(ob)
    ob.data.materials.append(_tex_mat('item_' + rel, rel, emit=emit))
    return ob


def billboard(rel, size, name='bb', emit=0.0, blend=True):
    bpy.ops.mesh.primitive_plane_add(size=size)
    ob = bpy.context.object
    ob.name = name
    ob.rotation_euler = (math.radians(90), 0, 0)
    ob.data.materials.append(_tex_mat('bb_' + rel, rel, emit=emit, blend=blend))
    return ob


def face_camera(ob, cam):
    """Billboard toward the camera; cam may be a shot.Cam or the camera object."""
    c = ob.constraints.new('TRACK_TO')
    c.target = _cam_ob(cam)
    c.track_axis = 'TRACK_Z'
    c.up_axis = 'UP_Y'


def vis(ob, f_on, f_off=None):
    """Keyframe render visibility (hidden before f_on and from f_off)."""
    ob.hide_render = True
    ob.keyframe_insert('hide_render', frame=f_on - 1)
    ob.hide_render = False
    ob.keyframe_insert('hide_render', frame=f_on)
    if f_off is not None:
        ob.hide_render = True
        ob.keyframe_insert('hide_render', frame=f_off)
    for fc in ob.animation_data.action.fcurves:
        if fc.data_path == 'hide_render':
            for k in fc.keyframe_points:
                k.interpolation = 'CONSTANT'


def drop_items(cam, origin, f0, items, rng=None, spread=2.2, up=3.0, g=-14.0, fps=30, frames=90, ground=None):
    """Death drop: each item flies out on a ballistic arc, lands, then bobs + spins like vanilla drops."""
    rng = rng or random.Random(5)
    origin = Vector(origin)
    ground = origin.z if ground is None else ground
    obs = []
    for rel, size in items:
        ob = item(rel, size=size)
        vel = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), 0))
        vel = vel.normalized() * rng.uniform(0.4, 1.0) * spread
        vel.z = rng.uniform(0.6, 1.0) * up
        p = origin.copy() + Vector((0, 0, 0.6))
        landed = None
        spin = rng.uniform(2.5, 4.0)
        for i in range(frames):
            f = f0 + i
            t = i / fps
            if landed is None:
                q = p + vel * t + Vector((0, 0, 0.5 * g * t * t))
                if q.z <= ground + 0.25 and t > 0.1:
                    landed = (q.copy(), t)
                    q.z = ground + 0.25
            else:
                q = landed[0].copy()
                q.z = ground + 0.25 + 0.1 * (1 + math.sin((t - landed[1]) * 3.2))
            ob.location = q
            ob.rotation_euler = (0, 0, t * spin)
            ob.keyframe_insert('location', frame=f)
            ob.keyframe_insert('rotation_euler', frame=f)
        vis(ob, f0)
        obs.append(ob)
    return obs


def xp_orbs(cam, origin, f0, n=6, rng=None, frames=90, fps=30):
    rng = rng or random.Random(8)
    obs = []
    mat = bpy.data.materials.get('xp') or _xp_mat()
    for k in range(n):
        bpy.ops.mesh.primitive_plane_add(size=0.18)
        ob = bpy.context.object
        ob.data.materials.append(mat)
        face_camera(ob, cam)
        vel = Vector((rng.uniform(-1.2, 1.2), rng.uniform(-1.2, 1.2), rng.uniform(1.5, 3)))
        for i in range(0, frames, 2):
            t = i / fps
            z = max(0.12, vel.z * t - 5 * t * t) if t < 0.8 else 0.12 + 0.05 * math.sin(t * 6 + k)
            ob.location = Vector(origin) + Vector((vel.x * min(t, 0.8), vel.y * min(t, 0.8), z))
            ob.keyframe_insert('location', frame=f0 + i)
        vis(ob, f0)
        obs.append(ob)
    return obs


def _xp_mat():
    m = bpy.data.materials.new('xp')
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes['Principled BSDF']
    t = nt.nodes.new('ShaderNodeTexImage')
    t.image = _image('entity/experience/experience_orb')
    t.interpolation = 'Closest'
    # orb sheet is 4x4 frames of 16px on 64px; map the first frame
    mapn = nt.nodes.new('ShaderNodeMapping')
    mapn.inputs['Scale'].default_value = (0.25, 0.25, 1)
    mapn.inputs['Location'].default_value = (0, 0.75, 0)
    tc = nt.nodes.new('ShaderNodeTexCoord')
    nt.links.new(tc.outputs['UV'], mapn.inputs['Vector'])
    nt.links.new(mapn.outputs[0], t.inputs['Vector'])
    nt.links.new(t.outputs['Color'], b.inputs['Base Color'])
    nt.links.new(t.outputs['Color'], b.inputs['Emission Color'])
    b.inputs['Emission Strength'].default_value = 4
    nt.links.new(t.outputs['Alpha'], b.inputs['Alpha'])
    m.surface_render_method = 'BLENDED'
    return m


def poof(cam, pos, f0, n=14, rng=None, size=0.35, frames=24, color_tex='particle/generic_7'):
    """Vanilla death poof: grey square particles that drift up and shrink."""
    rng = rng or random.Random(3)
    obs = []
    for k in range(n):
        bpy.ops.mesh.primitive_plane_add(size=size * rng.uniform(0.7, 1.3))
        ob = bpy.context.object
        m = bpy.data.materials.get('poof') or _flat_mat('poof', (0.8, 0.8, 0.8), alpha=0.9, emit=0.25)
        ob.data.materials.append(m)
        face_camera(ob, cam)
        d = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(0.2, 1))).normalized() * rng.uniform(0.6, 1.4)
        for i in range(0, frames + 1, 2):
            t = i / frames
            ob.location = Vector(pos) + d * (0.6 * t ** 0.5) + Vector((0, 0, 0.4 + 0.5 * t))
            s = max(0.01, 1 - t)
            ob.scale = (s, s, s)
            ob.keyframe_insert('location', frame=f0 + i)
            ob.keyframe_insert('scale', frame=f0 + i)
        vis(ob, f0, f0 + frames)
        obs.append(ob)
    return obs


def _flat_mat(name, col, alpha=1.0, emit=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*col, 1)
    b.inputs['Alpha'].default_value = alpha
    b.inputs['Roughness'].default_value = 1
    if emit:
        b.inputs['Emission Color'].default_value = (*col, 1)
        b.inputs['Emission Strength'].default_value = emit
    m.surface_render_method = 'BLENDED' if alpha < 1 else 'DITHERED'
    return m


def lava_pops(pos_list, f0, f1, rng=None, cam=None):
    """Lava surface 'pop' particles: small orange squares hop and fall."""
    rng = rng or random.Random(11)
    m = _flat_mat('lavapop', (1.0, 0.45, 0.05), emit=12)
    for (x, y, z) in pos_list:
        for burst in range(f0 + rng.randint(0, 20), f1, rng.randint(25, 45)):
            for k in range(3):
                bpy.ops.mesh.primitive_cube_add(size=0.06)
                ob = bpy.context.object
                ob.data.materials.append(m)
                v = Vector((rng.uniform(-.6, .6), rng.uniform(-.6, .6), rng.uniform(1.5, 2.6)))
                for i in range(0, 20, 2):
                    t = i / 30
                    ob.location = Vector((x, y, z)) + Vector((v.x * t, v.y * t, v.z * t - 6 * t * t))
                    ob.keyframe_insert('location', frame=burst + i)
                vis(ob, burst, burst + 20)


def splash(cam, pos, f0, n=26, rng=None):
    rng = rng or random.Random(2)
    m = _flat_mat('splash', (0.45, 0.62, 1.0), alpha=0.9, emit=0.5)
    for k in range(n):
        bpy.ops.mesh.primitive_plane_add(size=rng.uniform(0.06, 0.12))
        ob = bpy.context.object
        ob.data.materials.append(m)
        face_camera(ob, cam)
        v = Vector((rng.uniform(-1.5, 1.5), rng.uniform(-1.5, 1.5), rng.uniform(2, 4)))
        for i in range(0, 24, 2):
            t = i / 30
            ob.location = Vector(pos) + Vector((v.x * t, v.y * t, max(0, v.z * t - 9 * t * t)))
            ob.keyframe_insert('location', frame=f0 + i)
        vis(ob, f0, f0 + 24)


def flash(cam, f0, f1, color=(1, 1, 1), strength=30, dist=0.2):
    """Full-frame white flash: emissive plane parented in front of the lens."""
    bpy.ops.mesh.primitive_plane_add(size=1)
    ob = bpy.context.object
    ob.data.materials.append(_flat_mat('flash', color, emit=strength))
    ob.parent = _cam_ob(cam)
    ob.location = (0, 0, -dist)
    ob.scale = (2, 2, 1)
    vis(ob, f0, f1)
    return ob


# =================================================================== given-tnt FX (positions are Blender coords)
def _plight(pos, energy, color, radius, name, shadow=False):
    d = bpy.data.lights.new(name, 'POINT')
    d.energy, d.color, d.shadow_soft_size, d.use_shadow = energy, color, radius, shadow
    ob = bpy.data.objects.new(name, d)
    ob.location = pos
    bpy.context.scene.collection.objects.link(ob)
    return ob


def _cam_ob(cam):
    return cam.ob if hasattr(cam, 'ob') else cam


def _clamp_screen(cam, p, f, size, frac):
    """Clamp a world size so it spans at most `frac` of the frame height at the camera's distance at f."""
    co = _cam_ob(cam)
    if frac is None or co is None or co.type != 'CAMERA':
        return size
    sc = bpy.context.scene
    fr = sc.frame_current
    sc.frame_set(f)
    dist = (co.matrix_world.inverted() @ Vector(p)).z * -1
    sc.frame_set(fr)
    if dist <= 0:
        return size
    r = sc.render
    rx, ry = r.resolution_x * r.pixel_aspect_x, r.resolution_y * r.pixel_aspect_y
    side = dist * co.data.sensor_width / co.data.lens       # the fitted side
    fit = co.data.sensor_fit
    if fit == 'VERTICAL':
        height = side
    elif fit == 'HORIZONTAL':
        height = side * ry / rx
    else:
        height = side if ry >= rx else side * ry / rx
    return min(size, frac * height)


def show(objs, f_on=None, f_off=None):
    """Constant-keyed render visibility: hidden before f_on (if given), hidden from f_off (if given)."""
    for o in objs:
        ad = o.animation_data
        if ad and ad.action:
            for fc in [fc for fc in ad.action.fcurves if fc.data_path == 'hide_render']:
                ad.action.fcurves.remove(fc)
        keys = [(f_on - 1, True), (f_on, False)] if f_on is not None else [(-10000, False)]
        if f_off is not None:
            keys += [(f_off - 1, False), (f_off, True)]
        for ff, h in keys:
            o.hide_render = h
            o.keyframe_insert('hide_render', frame=ff)
        for fc in o.animation_data.action.fcurves:
            if fc.data_path == 'hide_render':
                for k in fc.keyframe_points:
                    k.interpolation = 'CONSTANT'


def _full_uv(me, rect=(0, 0, 1, 1)):
    uvl = me.uv_layers.active or me.uv_layers.new()
    u0, v0, u1, v1 = rect
    for poly in me.polygons:
        for j, li in enumerate(poly.loop_indices):
            uvl.data[li].uv = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)][j % 4]


def _cube_uv_mesh(name):
    me = bpy.data.meshes.get(name)
    if me:
        return me
    bpy.ops.mesh.primitive_cube_add(size=1)
    ob = bpy.context.object
    me = ob.data
    me.name = name
    _full_uv(me)
    bpy.data.objects.remove(ob)
    return me


def _fade_mat(name, rgb=(1, 1, 1), tex=None, emit=0.0, seq=None):
    """Blended billboard material; alpha and tint follow the object's color (key ob.color per particle).
    tex: texture path (its alpha is used); seq: (start_frame, n) plays tex '<name>_0..n-1' as an image sequence."""
    m = bpy.data.materials.get(name)
    if m and seq is None:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes['Principled BSDF']
    oi = nt.nodes.new('ShaderNodeObjectInfo')
    mul = nt.nodes.new('ShaderNodeMath')
    mul.operation = 'MULTIPLY'
    nt.links.new(oi.outputs['Alpha'], mul.inputs[0])
    col = nt.nodes.new('ShaderNodeMix')
    col.data_type = 'RGBA'
    col.blend_type = 'MULTIPLY'
    col.inputs['Factor'].default_value = 1
    nt.links.new(oi.outputs['Color'], col.inputs[7])
    if tex:
        t = nt.nodes.new('ShaderNodeTexImage')
        im = _image(tex)
        if seq is not None:
            im = bpy.data.images.load(im.filepath, check_existing=False)
            im.source = 'SEQUENCE'
            t.image_user.frame_start = seq[0]
            t.image_user.frame_duration = seq[1]
            t.image_user.frame_offset = -1
            t.image_user.use_auto_refresh = True
            t.image_user.use_cyclic = False
        t.image = im
        t.interpolation = 'Closest'
        nt.links.new(t.outputs['Alpha'], mul.inputs[1])
        nt.links.new(t.outputs['Color'], col.inputs[6])
    else:
        mul.inputs[1].default_value = 1.0
        col.inputs[6].default_value = (*rgb, 1)
    nt.links.new(col.outputs[2], b.inputs['Base Color'])
    nt.links.new(mul.outputs[0], b.inputs['Alpha'])
    b.inputs['Roughness'].default_value = 1.0
    if emit:
        nt.links.new(col.outputs[2], b.inputs['Emission Color'])
        b.inputs['Emission Strength'].default_value = emit
    m.surface_render_method = 'BLENDED'
    return m


def _quad(size, mat, cam, name='p', rect=None):
    bpy.ops.mesh.primitive_plane_add(size=size)
    ob = bpy.context.object
    ob.name = name
    if rect:
        _full_uv(ob.data, rect)
    ob.data.materials.append(mat)
    ob.visible_shadow = False
    if cam is not None:
        face_camera(ob, _cam_ob(cam))
    return ob


def _keyc(ob, f, rgb, a):
    ob.color = (*rgb, a)
    ob.keyframe_insert('color', frame=f)


def dust(cam, pos, f0, n=8, size=1.0, radius=1.0, frames=40, color=(1.0, 0.9, 0.7), seed=1, alpha=0.7):
    """Low dust cloud bursting out along the floor at pos (MC/Vector), growing and fading over `frames`."""
    rng = random.Random(seed)
    p0 = Vector(pos)
    mats = [_fade_mat(f'dust{i}', tex=f'particle/big_smoke_{i}', emit=0.6) for i in (2, 4, 6)]
    obs = []
    for k in range(n):
        ob = _quad(size * rng.uniform(0.8, 1.4), mats[k % 3], cam, 'dust')
        a = rng.uniform(0, 6.28)
        d = Vector((math.cos(a), math.sin(a), 0)) * radius * rng.uniform(0.5, 1.0)
        st = f0 + rng.randint(0, 3)
        for i in range(0, frames + 1, 4):
            t = i / frames
            e = 1 - (1 - t) ** 3
            ob.location = p0 + d * e + Vector((0, 0, 0.25 + 0.6 * e))
            s = 0.5 + 1.2 * e
            ob.scale = (s, s, s)
            ob.keyframe_insert('location', frame=st + i)
            ob.keyframe_insert('scale', frame=st + i)
            _keyc(ob, st + i, color, alpha * (1 - t) ** 1.5 * min(1, t * 6 + 0.3))
        vis(ob, st, st + frames)
        obs.append(ob)
    return obs


def wisps(cam, pos, N, every=9, spread=0.3, rise=3.0, size=0.5, alpha=0.5, color=(0.9, 0.88, 0.9), life=80, seed=5, start=None):
    """Continuous smoke wisps rising from pos for the whole shot (already running at frame 0, or born from `start`)."""
    rng = random.Random(seed)
    p0 = Vector(pos)
    mats = [_fade_mat(f'wisp{i}', tex=f'particle/big_smoke_{i}', emit=0.3) for i in (1, 3, 5)]
    for f0 in range(-life if start is None else start, N, every):
        ob = _quad(size * 1.3, mats[(f0 // every) % 3], cam, 'wisp')
        d = Vector((rng.uniform(-spread, spread), rng.uniform(-spread, spread), 0))
        drift = Vector((rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4), 0))
        for i in range(0, life + 1, 10):
            t = i / life
            ob.location = p0 + d + drift * t + Vector((0, 0, rise * t))
            s = 0.6 + 1.8 * t
            ob.scale = (s, s, s)
            ob.keyframe_insert('location', frame=f0 + i)
            ob.keyframe_insert('scale', frame=f0 + i)
            _keyc(ob, f0 + i, color, alpha * math.sin(math.pi * t))




def embers(cam, region, N, n=30, seed=3, rise=(1.2, 3.0), life=(40, 80), size=(0.035, 0.07), emit=18.0,
           color=(1.0, 0.45, 0.08)):
    """Rising lava sparks from an MC floor box region=(x0, x1, y0, y1, z) in Blender coords for frames 0..N (looping lifetimes)."""
    rng = random.Random(seed)
    x0, x1, z0, z1, y = region
    m = _flat_mat('ember_spark', color, emit=emit)
    for k in range(n):
        bpy.ops.mesh.primitive_plane_add(size=rng.uniform(*size))
        ob = bpy.context.object
        ob.name = 'ember'
        ob.data.materials.append(m)
        ob.visible_shadow = False
        face_camera(ob, _cam_ob(cam))
        f = -rng.randint(0, life[1])
        while f < N:
            L = rng.randint(*life)
            p = Vector((rng.uniform(x0, x1), rng.uniform(z0, z1), y))
            h = rng.uniform(*rise)
            ph = rng.uniform(0, 6.28)
            ob.scale = (0, 0, 0)
            ob.location = p
            ob.keyframe_insert('scale', frame=f)
            ob.keyframe_insert('location', frame=f)
            for i in range(3, L + 1, 3):
                t = i / L
                ob.location = p + Vector((0.12 * math.sin(ph + t * 7), 0.12 * math.cos(ph + t * 5), h * t))
                s = (1 - t) * (0.7 + 0.3 * math.sin(i * 1.7 + ph))
                ob.scale = (s, s, s)
                ob.keyframe_insert('location', frame=f + i)
                ob.keyframe_insert('scale', frame=f + i)
            f += L + 1
        for fc in ob.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = 'LINEAR'


def _block_tex(block):
    base = f'{ASSETS}/textures/block/'
    for suf in ('', '_side', '_top', '_front'):
        if os.path.exists(base + block + suf + '.png'):
            return 'block/' + block + suf
    return 'block/stone'


def block_break(cam, pos, block, f0, n=16, spread=1.0, frames=20, size=(0.06, 0.11), seed=2, ground=None):
    """Vanilla block-break particles: little squares cut from the block's texture pop out and fall (pos MC/Vector)."""
    rng = random.Random(seed)
    m = _tex_mat('brk_' + block, _block_tex(block))
    p0 = Vector(pos)
    g = (p0.z - 0.6) if ground is None else ground
    for k in range(n):
        u, v = rng.randint(0, 12) / 16, rng.randint(0, 12) / 16
        ob = _quad(rng.uniform(*size), m, cam, 'brk', rect=(u, v, u + 4 / 16, v + 4 / 16))
        vel = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(0.3, 1.6))) * 2.2 * spread
        q0 = p0 + Vector((rng.uniform(-.3, .3), rng.uniform(-.3, .3), rng.uniform(-.3, .3)))
        for i in range(0, frames + 1, 2):
            t = i / 30
            q = q0 + Vector((vel.x * t, vel.y * t, vel.z * t - 7 * t * t))
            q.z = max(q.z, g)
            ob.location = q
            ob.keyframe_insert('location', frame=f0 + i)
        vis(ob, f0, f0 + frames + rng.randint(0, 6))


def debris(cam, pos, f0, n=22, blocks_=('gravel', 'dirt', 'cobbled_deepslate'), speed=(4, 9), size=(0.12, 0.3),
           floor_z=1.0, seed=6, frames=60, up=0.55):
    """Flying block chunks: textured mini-cubes on ballistic arcs, one bounce, then they rest on floor_z (Blender)."""
    rng = random.Random(seed)
    p0 = Vector(pos)
    me = _cube_uv_mesh('debris_cube')
    obs = []
    for k in range(n):
        bn = blocks_[k % len(blocks_)]
        ob = bpy.data.objects.new('debris', me.copy())
        bpy.context.scene.collection.objects.link(ob)
        ob.data.materials.append(_tex_mat('deb_' + bn, _block_tex(bn)))
        obs.append(ob)
        s = rng.uniform(*size)
        ob.scale = (s, s, s)
        a = rng.uniform(0, 6.28)
        d = Vector((math.cos(a), math.sin(a), rng.uniform(up * 0.4, up * 2.0))).normalized()
        v = d * rng.uniform(*speed)
        spin = Vector((rng.uniform(-14, 14), rng.uniform(-14, 14), rng.uniform(-8, 8)))
        q = p0 + d * 0.3
        rot = Vector((0, 0, 0))
        rest = False
        for i in range(frames + 1):
            if not rest:
                v.z -= 22 / 30
                q = q + v / 30
                rot = rot + spin / 30
                if q.z < floor_z + s / 2:
                    q.z = floor_z + s / 2
                    if abs(v.z) > 2.5:
                        v = Vector((v.x * 0.45, v.y * 0.45, -v.z * 0.3))
                        spin *= 0.4
                    else:
                        rest = True
            if i % 2 == 0 or i == frames:
                ob.location = q
                ob.rotation_euler = rot
                ob.keyframe_insert('location', frame=f0 + i)
                ob.keyframe_insert('rotation_euler', frame=f0 + i)
        vis(ob, f0)
    return obs


def explosion(cam, pos, f0, scale=1.0, n_puffs=16, flash_frames=2, shake=True, debris_n=24,
              debris_blocks=('gravel', 'dirt', 'cobbled_deepslate'), light=True, seed=7, floor_z=1.0):
    """Kid-safe vanilla BOOM at pos (MC/Vector) on frame f0: full-frame white flash (flash_frames), a white light
    pulse, vanilla explosion_0..15 sprite puffs (warm-white first, then grey), flying block debris, a dust ring,
    crumbs and a camera shake (when cam is a shot.Cam). Returns dict(light=, puffs=[], debris=[])."""
    rng = random.Random(seed)
    p0 = Vector(pos)
    camob = _cam_ob(cam)
    out = dict(puffs=[], debris=[], light=None)
    if flash_frames:
        flash(camob, f0, f0 + flash_frames, strength=40)
    if light:
        lt = _plight(p0 + Vector((0, 0, 0.6)), 0, (1.0, 0.9, 0.75), 0.6, 'boom_light', shadow=True)
        for ff, e in ((f0 - 1, 0), (f0, 20000 * scale), (f0 + 2, 6000 * scale), (f0 + 6, 1500 * scale),
                      (f0 + 14, 300 * scale), (f0 + 26, 0)):
            lt.data.energy = e
            lt.data.keyframe_insert('energy', frame=ff)
        out['light'] = lt
    for k in range(n_puffs):
        st = f0 + (0 if k < n_puffs // 2 else rng.randint(1, 6))
        m = _fade_mat(f'boom{k}', tex='particle/explosion_0', emit=4.0, seq=(st, 16))
        ob = _quad(rng.uniform(1.4, 2.4) * scale, m, cam, 'boom')
        r = 0 if k == 0 else rng.uniform(0.3, 1.5) * scale
        a = rng.uniform(0, 6.28)
        ob.location = p0 + Vector((math.cos(a) * r, math.sin(a) * r, rng.uniform(0.1, 1.6) * scale))
        em = m.node_tree.nodes['Principled BSDF'].inputs['Emission Strength']
        for ff, e, c in ((st, 8.0, (1.0, 0.85, 0.6)), (st + 5, 2.5, (1.0, 0.95, 0.9)), (st + 15, 0.9, (0.78, 0.78, 0.8))):
            em.default_value = e
            em.keyframe_insert('default_value', frame=ff)
            _keyc(ob, ff, c, 1.0)
        vis(ob, st, st + 16)
        out['puffs'].append(ob)
    if debris_n:
        out['debris'] = debris(cam, p0, f0, n=debris_n, blocks_=debris_blocks, floor_z=floor_z, seed=seed)
    ground = p0.copy()
    ground.z = floor_z
    dust(cam, ground, f0 + 2, n=12, size=2.2 * scale, radius=3.0 * scale, frames=70, seed=seed, alpha=0.55)
    block_break(cam, p0 + Vector((0, 0, 0.5)), debris_blocks[0], f0, n=20, spread=2.5, frames=26, ground=floor_z)
    if shake and hasattr(cam, 'shake'):
        cam.shake(f0, frames=16, amount=4.0 * scale)
    return out


def glint(cam, pos, f0, size=0.35, frames=9, emit=40.0, max_frac=0.07):
    """A white star glint (crossed thin bars) that flares and turns: the shears blade glint (pos MC/Vector).
    The star is clamped to `max_frac` of the frame height at the camera's distance at f0 (so a close 24 mm shot
    doesn't fill the frame); max_frac=None disables the clamp."""
    p0 = Vector(pos)
    size = _clamp_screen(cam, p0, f0, size, max_frac)
    m = _flat_mat('glint_star', (1.0, 0.97, 0.9), emit=emit)
    piv = bpy.data.objects.new('glint', None)
    bpy.context.scene.collection.objects.link(piv)
    piv.location = p0
    c = piv.constraints.new('TRACK_TO')
    c.target = _cam_ob(cam)
    c.track_axis = 'TRACK_Z'
    c.up_axis = 'UP_Y'
    bars = []
    for ang in (0, 90, 45, 135):
        bpy.ops.mesh.primitive_plane_add(size=1)
        ob = bpy.context.object
        ob.data.materials.append(m)
        ob.visible_shadow = False
        ob.parent = piv
        ob.location = (0, 0, 0)
        L = 1.0 if ang in (0, 90) else 0.5
        ob.scale = (size * L, size * 0.07, 1)
        ob.rotation_euler = (0, 0, math.radians(ang))
        bars.append(ob)
    for ff, s in ((f0, 0.001), (f0 + 3, 1.0), (f0 + frames, 0.001)):
        piv.scale = (s,) * 3
        piv.keyframe_insert('scale', frame=ff)
    show(bars, f_on=f0, f_off=f0 + frames + 1)
    lt = _plight(p0, 0, (1, 1, 1), 0.05, 'glint_light')
    for ff, e in ((f0, 0), (f0 + 3, 20), (f0 + frames, 0)):
        lt.data.energy = e
        lt.data.keyframe_insert('energy', frame=ff)
    return piv


def sparkles(cam, center, f0, n=12, r=0.4, frames=24, size=0.12, emit=14.0, seed=9):
    """Small white twinkles (vanilla particle/spark_0) around a point (MC/Vector)."""
    rng = random.Random(seed)
    m = _tex_mat('spark_px', 'particle/spark_0', emit=emit, blend=True)
    for k in range(n):
        ob = _quad(size * rng.uniform(0.7, 1.3), m, cam, 'sparkle')
        a = rng.uniform(0, 6.28)
        p0 = Vector(center) + Vector((math.cos(a) * r * rng.uniform(.3, 1), math.sin(a) * r * rng.uniform(.3, 1),
                                 rng.uniform(-r, r) * 0.7))
        st = f0 + rng.randint(0, frames // 2)
        for i in range(0, frames // 2 + 1, 2):
            t = i / (frames / 2)
            ob.location = p0 + Vector((0, 0, 0.15 * t))
            s = max(0.01, math.sin(math.pi * t))
            ob.scale = (s, s, s)
            ob.keyframe_insert('location', frame=st + i)
            ob.keyframe_insert('scale', frame=st + i)
        vis(ob, st, st + frames // 2 + 1)


def magma_heat(cube, cam, N, n=8, seed=4):
    """Ember's heat: her glow light flickers and a few sparks rise off her top (parented: they follow her)."""
    rng = random.Random(seed)
    if cube.light:
        e0 = cube.light.data.energy
        for f in range(0, N + 1, 6):
            cube.light.data.energy = e0 * rng.uniform(0.8, 1.25)
            cube.light.data.keyframe_insert('energy', frame=f)
    m = _flat_mat('ember_spark', (1.0, 0.45, 0.08), emit=18)
    for k in range(n):
        bpy.ops.mesh.primitive_plane_add(size=rng.uniform(0.03, 0.06))
        ob = bpy.context.object
        ob.data.materials.append(m)
        ob.visible_shadow = False
        face_camera(ob, _cam_ob(cam))
        ob.parent = cube.root
        L = rng.randint(30, 55)
        x, y = rng.uniform(-.4, .4) * cube.W, rng.uniform(-.4, .4) * cube.W
        f = -rng.randint(0, L)
        while f < N:
            for i in range(0, L + 1, 3):
                t = i / L
                ob.location = (x + 0.05 * math.sin(t * 9 + k), y, cube.W + 1.2 * t)
                ob.scale = (1 - t,) * 3
                ob.keyframe_insert('location', frame=f + i)
                ob.keyframe_insert('scale', frame=f + i)
            f += L + 1




# =================================================================== FX (CAST builder; Blender coords)
def _jaw_mesh(name):
    """One evoker-fang jaw: 4x14x8 px box from entity/illager/evoker_fangs.png (64x32, uv 40,0), bottom at z=0."""
    me = bpy.data.meshes.get(name)
    if me:
        return me
    from . import props
    ob = props.mc_box(name, (4, 14, 8), 'entity/illager/evoker_fangs', (40, 0), (64, 32),
                      mat=_fang_mat())
    me = ob.data
    bpy.data.objects.remove(ob)
    return me


FANG_GLOW = (0.22, 0.85, 0.82)      # vanilla spell teal
FANG_EMIT_SCALE = 0.3               # emit (legacy 0..3) -> emission strength; keeps the pale texture below the glare


def _fang_mat():
    """Fang jaws: the vanilla texture as base colour (pixel-crisp, alpha CLIPPED so the cut-outs show), plus a teal
    emission = texture x FANG_GLOW, so the glow keeps the sprite's detail instead of clipping the pale bone to white."""
    m = bpy.data.materials.get('fangs_emit')
    if m and m.get('fang_v2'):
        return m
    if m is None:
        m = bpy.data.materials.new('fangs_emit')
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    b = nt.nodes.new('ShaderNodeBsdfPrincipled')
    b.name = 'Principled BSDF'
    t = nt.nodes.new('ShaderNodeTexImage')
    t.image = _image('entity/illager/evoker_fangs')
    t.interpolation = 'Closest'
    tint = nt.nodes.new('ShaderNodeMix')
    tint.data_type = 'RGBA'
    tint.blend_type = 'MULTIPLY'
    tint.inputs[0].default_value = 1.0
    tint.inputs[7].default_value = (*FANG_GLOW, 1)
    cut = nt.nodes.new('ShaderNodeMath')
    cut.operation = 'GREATER_THAN'
    cut.inputs[1].default_value = 0.5
    nt.links.new(t.outputs['Color'], b.inputs['Base Color'])
    nt.links.new(t.outputs['Color'], tint.inputs[6])
    nt.links.new(tint.outputs[2], b.inputs['Emission Color'])
    nt.links.new(t.outputs['Alpha'], cut.inputs[0])
    nt.links.new(cut.outputs[0], b.inputs['Alpha'])
    nt.links.new(b.outputs[0], out.inputs['Surface'])
    b.inputs['Roughness'].default_value = 0.8
    b.inputs['Emission Strength'].default_value = 2.5 * FANG_EMIT_SCALE
    m.surface_render_method = 'DITHERED'
    m['fang_v2'] = 1
    return m


def evoker_fangs(cam, start, target, f0, n=8, spacing=0.9, every=2, life=22, emit=1.0, light=False, scale=1.0,
                 light_energy=25.0):
    """Evoker fang line: n fangs snap up out of the ground in sequence from `start` toward `target` (Blender points
    on the ground), one every `every` frames. Each fang: two emissive jaws rise (4 f), open, snap shut (f+8),
    then sink and vanish (life). light=True adds a soft cyan glow light (light_energy W, wide radius) riding the
    leading fang. Returns the fang roots."""
    p0, p1 = Vector(start), Vector(target)
    d = p1 - p0
    d.z = 0
    L = d.length or 1.0
    d.normalize()
    yaw = math.atan2(d.x, -d.y)
    me = _jaw_mesh('fang_jaw')
    m = _fang_mat()
    # emit keeps its old meaning (3.0 = 'teeth must glow') but is scaled so the glow stays teal, not white
    m.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = emit * FANG_EMIT_SCALE
    roots = []
    for i in range(n):
        t = min(L, 0.6 + i * spacing)
        pos = p0 + d * t
        pos.z = p0.z + (p1.z - p0.z) * (t / L)
        st = f0 + i * every
        root = bpy.data.objects.new('fang', None)
        bpy.context.scene.collection.objects.link(root)
        root.location = pos
        root.rotation_euler = (0, 0, yaw + random.Random(i).uniform(-0.3, 0.3))
        root.scale = (scale,) * 3
        jaws = []
        for side in (-1, 1):
            hinge = bpy.data.objects.new('fang_hinge', None)
            bpy.context.scene.collection.objects.link(hinge)
            hinge.parent = root
            hinge.location = (side * 0.06, 0, 0)
            jaw = bpy.data.objects.new('fang_jaw', me)
            bpy.context.scene.collection.objects.link(jaw)
            jaw.parent = hinge
            jaw.location = (side * 0.125, 0, 0)
            jaw.rotation_euler = (0, 0, 0)
            jaws.append((hinge, jaw, side))
        # rise from under ground, open wide, snap shut, sink
        keys = [(st - 1, -0.9, 0.0), (st, -0.75, 0.0), (st + 4, 0.0, 0.0), (st + 6, 0.0, 0.0),
                (st + 8, 0.0, 1.0), (st + 14, 0.0, 1.0), (st + life, -0.95, 1.0)]
        for ff, z, closed in keys:
            for hinge, jaw, side in jaws:
                hinge.location = (side * 0.06, 0, z)
                ang = (1 - closed) * math.radians(38) * (1 if ff > st + 1 else 0.3)
                hinge.rotation_euler = (0, -side * ang, 0)
                hinge.keyframe_insert('location', frame=ff)
                hinge.keyframe_insert('rotation_euler', frame=ff)
        show([j for _, j, _ in jaws], st, st + life + 1)
        roots.append(root)
    if light:
        lt = _plight(p0, 0, (0.75, 0.9, 1.0), 0.9, 'fang_light')
        for i in range(n):
            t = min(L, 0.6 + i * spacing)
            q = p0 + d * t + Vector((0, 0, 0.5))
            st = f0 + i * every
            lt.location = q
            lt.keyframe_insert('location', frame=st + 4)
            lt.data.energy = light_energy
            lt.data.keyframe_insert('energy', frame=st + 4)
        lt.data.energy = 0
        lt.data.keyframe_insert('energy', frame=f0)
        lt.data.keyframe_insert('energy', frame=f0 + (n - 1) * every + life)
    return roots


def _streak_mat(color, emit):
    name = f'streak_{color}_{emit}'
    return bpy.data.materials.get(name) or _fade_mat(name, rgb=color, emit=emit)


def arrow_streak(cam, start, end, f0, frames=4, stick_to=None, trail=True, color=(1.0, 0.92, 0.75), emit=6.0,
                 hold=None, size=0.5):
    """An arrow flies start -> end in `frames` frames, leaving an emissive streak, and sticks at end.
    stick_to: None (stays where it hit), an object, or (rig, bone_name): from the hit frame the arrow follows that
    object/bone (CHILD_OF with the inverse at impact), so arrows stay stuck in a walking golem. Returns the arrow root."""
    p0, p1 = Vector(start), Vector(end)
    d = (p1 - p0).normalized()
    root = bpy.data.objects.new('arrow', None)
    bpy.context.scene.collection.objects.link(root)
    root.rotation_euler = d.to_track_quat('X', 'Z').to_euler()
    from . import props
    spr = props.item('arrow', size=size)
    spr.parent = root
    spr.rotation_euler = (0, 0, 0)
    spr.rotation_euler = (math.radians(0), math.radians(45), 0)       # sprite tip (top-right) -> root +X
    spr.location = (-size * 0.25, 0, 0)
    f_hit = f0 + frames
    for ff, q in ((f0, p0), (f_hit, p1)):
        root.location = q
        root.keyframe_insert('location', frame=ff)
    for fc in root.animation_data.action.fcurves:
        for k in fc.keyframe_points:
            k.interpolation = 'LINEAR'
    show([spr], f0, hold)
    if trail:
        L = (p1 - p0).length
        ob = _quad(1.0, _streak_mat(color, emit), None, 'streak')
        ob.rotation_euler = d.to_track_quat('X', 'Z').to_euler()
        for ff, a, sx, c in ((f0, 0.9, 0.15, p0), (f_hit, 0.9, L, (p0 + p1) / 2), (f_hit + 4, 0.0, L * 0.6, p1 - d * L * 0.3)):
            ob.location = c if ff != f0 else p0
            ob.scale = (sx, 0.035, 1)
            ob.keyframe_insert('location', frame=ff)
            ob.keyframe_insert('scale', frame=ff)
            _keyc(ob, ff, color, a)
        # streak plane faces up; rotate it about its long axis so it faces the camera roughly
        camob = _cam_ob(cam) if cam is not None else None
        if camob is not None:
            v = (camob.matrix_world.translation - p1)
            ob.rotation_euler = d.to_track_quat('X', 'Z').to_euler()
            up = v - d * v.dot(d)
            if up.length > 1e-4:
                from mathutils import Matrix as _M
                x = d
                z = up.normalized()
                y = z.cross(x)
                ob.rotation_euler = _M((x, y, z)).transposed().to_euler()
        show([ob], f0, f_hit + 5)
    if stick_to is not None:
        if isinstance(stick_to, tuple):
            rig, bone = stick_to
            tgt = getattr(rig, 'armature', getattr(rig, 'arm', rig))
        else:
            tgt, bone = stick_to, None
        sc = bpy.context.scene
        sc.frame_set(f_hit)
        M = tgt.matrix_world.copy()
        if bone:
            M = M @ tgt.pose.bones[bone].matrix
        c = root.constraints.new('CHILD_OF')
        c.target = tgt
        if bone:
            c.subtarget = bone
        c.inverse_matrix = M.inverted()
        c.influence = 0.0
        c.keyframe_insert('influence', frame=f_hit - 1)
        c.influence = 1.0
        c.keyframe_insert('influence', frame=f_hit)
        for fc in root.animation_data.action.fcurves:
            if 'influence' in fc.data_path:
                for k in fc.keyframe_points:
                    k.interpolation = 'CONSTANT'
    return root


def sparks(cam, pos, f0, n=14, speed=(3, 7), frames=12, color=(1.0, 0.8, 0.45), emit=30.0, size=0.05, seed=4, g=-12.0):
    """Hot metal sparks: tiny emissive squares shooting out and falling (iron hits, the evoker's spell)."""
    rng = random.Random(seed)
    m = _flat_mat(f'spark_{color}', color, emit=emit)
    p0 = Vector(pos)
    for k in range(n):
        ob = _quad(size * rng.uniform(0.6, 1.4), m, cam, 'spark')
        v = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-0.2, 1.2))).normalized() * rng.uniform(*speed)
        L = frames + rng.randint(-3, 3)
        for i in range(0, L + 1, 2):
            t = i / 30
            ob.location = p0 + v * t + Vector((0, 0, 0.5 * g * t * t))
            s = max(0.05, 1 - i / L)
            ob.scale = (s, s, s)
            ob.keyframe_insert('location', frame=f0 + i)
            ob.keyframe_insert('scale', frame=f0 + i)
        vis(ob, f0, f0 + L + 1)


def iron_chips(cam, pos, f0, n=12, sparks_n=14, ground=None, seed=7):
    """Golem takes a hit: iron-block chips fly and bounce, plus a burst of hot sparks and a 2-frame white glint."""
    p0 = Vector(pos)
    floor = (p0.z - 1.6) if ground is None else ground
    debris(cam, p0, f0, n=n, blocks_=('iron_block',), speed=(2.5, 5.5), size=(0.05, 0.11), floor_z=floor, seed=seed,
           frames=50, up=0.8)
    sparks(cam, p0, f0, n=sparks_n, seed=seed + 1)
    lt = _plight(p0, 0, (1, 0.85, 0.6), 0.1, 'chip_flash')
    for ff, e in ((f0 - 1, 0), (f0, 300), (f0 + 3, 0)):
        lt.data.energy = e
        lt.data.keyframe_insert('energy', frame=ff)


def compost_particles(cam, pos, f0, n=12, frames=20, seed=3):
    """Composter fill: little green squares pop up out of the bin and fall back (vanilla 'composter' particles)."""
    rng = random.Random(seed)
    mats = [_flat_mat('compost_g', (0.35, 0.62, 0.18), emit=0.4), _flat_mat('compost_b', (0.45, 0.32, 0.15), emit=0.2)]
    p0 = Vector(pos)
    for k in range(n):
        ob = _quad(rng.uniform(0.04, 0.08), mats[k % 2], cam, 'compost_px')
        v = Vector((rng.uniform(-0.6, 0.6), rng.uniform(-0.6, 0.6), rng.uniform(1.5, 2.6)))
        st = f0 + rng.randint(0, 4)
        for i in range(0, frames + 1, 2):
            t = i / 30
            q = p0 + Vector((rng.uniform(-0.3, 0.3) * 0 + v.x * t, v.y * t, max(-0.2, v.z * t - 9 * t * t)))
            ob.location = q
            ob.keyframe_insert('location', frame=st + i)
        vis(ob, st, st + frames)


def potion_swirl(cam, center, f0, f1, color=(0.1, 0.35, 0.4), n_per=3, every=3, r=0.35, rise=1.2, life=24,
                 emit=3.0, seed=6):
    """Potion-effect swirl: vanilla particle/effect_* sprites spiral up around `center` from f0 to f1
    (ominous bottle = dark teal (default), Bad Omen; pass another color for other potions). Pass f0 < 0 to have
    it already running at frame 0."""
    rng = random.Random(seed)
    mats = [_fade_mat(f'effect{i}', tex=f'particle/effect_{i}', emit=emit) for i in (1, 3, 5, 7)]
    c0 = Vector(center)
    k = 0
    for st in range(f0, f1, every):
        for j in range(n_per):
            ob = _quad(rng.uniform(0.1, 0.16), mats[k % 4], cam, 'swirl')
            k += 1
            a0 = rng.uniform(0, 6.28)
            for i in range(0, life + 1, 3):
                t = i / life
                a = a0 + t * 4.5
                ob.location = c0 + Vector((math.cos(a) * r * (1 - 0.4 * t), math.sin(a) * r * (1 - 0.4 * t), rise * t))
                ob.keyframe_insert('location', frame=st + i)
                _keyc(ob, st + i, color, math.sin(math.pi * t))
            vis(ob, st, st + life + 1)


def heal_sparkle(cam, center, f0, n=16, r=0.6, frames=28, seed=12):
    """Repair / heal: green-and-white vanilla 'happy villager' glints rising around `center` (iron ingot repair)."""
    rng = random.Random(seed)
    m_g = _fade_mat('heal_green', tex='particle/glint', emit=10.0)
    m_w = _fade_mat('heal_white', tex='particle/spark_0', emit=14.0)
    c0 = Vector(center)
    for k in range(n):
        green = k % 3 != 2
        ob = _quad(rng.uniform(0.12, 0.2), m_g if green else m_w, cam, 'heal')
        a = rng.uniform(0, 6.28)
        p0 = c0 + Vector((math.cos(a) * r * rng.uniform(0.3, 1), math.sin(a) * r * rng.uniform(0.3, 1), rng.uniform(-r, r)))
        st = f0 + rng.randint(0, frames // 3)
        L = frames - (st - f0)
        rgb = (0.45, 1.0, 0.45) if green else (1, 1, 1)
        for i in range(0, L + 1, 2):
            t = i / L
            ob.location = p0 + Vector((0, 0, 0.35 * t))
            s = max(0.05, math.sin(math.pi * min(1, t * 1.3)))
            ob.scale = (s, s, s)
            ob.keyframe_insert('location', frame=st + i)
            ob.keyframe_insert('scale', frame=st + i)
            _keyc(ob, st + i, rgb, 1.0)
        vis(ob, st, st + L + 1)


def mob_poof(cam, pos, f0, scale=1.0, seed=3):
    """Vanilla mob death: a cloud of white/grey generic_* smoke sprites puffing out and up (bigger than poof())."""
    rng = random.Random(seed)
    mats = [_fade_mat(f'mpoof{i}', tex=f'particle/generic_{i}', emit=0.8) for i in (7, 5, 3)]
    p0 = Vector(pos)
    for k in range(int(20 * scale)):
        ob = _quad(0.28 * scale * rng.uniform(0.7, 1.3), mats[k % 3], cam, 'mpoof')
        d = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-0.2, 1))).normalized() * rng.uniform(0.4, 1.1) * scale
        q0 = p0 + Vector((rng.uniform(-.25, .25), rng.uniform(-.25, .25), rng.uniform(0.1, 1.5))) * scale
        L = 24 + rng.randint(-4, 6)
        for i in range(0, L + 1, 3):
            t = i / L
            ob.location = q0 + d * (1 - (1 - t) ** 2) * 0.6 + Vector((0, 0, 0.35 * t))
            s = 0.6 + 0.8 * t
            ob.scale = (s, s, s)
            ob.keyframe_insert('location', frame=f0 + i)
            ob.keyframe_insert('scale', frame=f0 + i)
            g = rng.uniform(0.85, 1.0)
            _keyc(ob, f0 + i, (g, g, g), 0.95 * (1 - t))
        vis(ob, f0, f0 + L + 1)


def item_crumbs(cam, pos, f0, tex='item/bread', n=6, frames=14, seed=2):
    """Eating particles: tiny squares cut from the item's own texture spill from the mouth (vanilla)."""
    rng = random.Random(seed)
    m = _tex_mat('crumb_' + tex, tex)
    p0 = Vector(pos)
    for k in range(n):
        u, v = rng.randint(3, 10) / 16, rng.randint(3, 10) / 16
        ob = _quad(rng.uniform(0.035, 0.06), m, cam, 'crumb', rect=(u, v, u + 3 / 16, v + 3 / 16))
        vel = Vector((rng.uniform(-0.8, 0.8), rng.uniform(-0.8, 0.8), rng.uniform(0.3, 1.4)))
        st = f0 + rng.randint(0, 3)
        for i in range(0, frames + 1, 2):
            t = i / 30
            ob.location = p0 + Vector((vel.x * t, vel.y * t, vel.z * t - 7 * t * t))
            ob.keyframe_insert('location', frame=st + i)
        vis(ob, st, st + frames)


def light_trail(cam, ob, f0, f1, every=1, life=10, size=0.16, color=(0.7, 0.85, 1.0), emit=10.0, alpha=0.8, offset=(0, 0, 0)):
    """A fading emissive ribbon of dots behind a moving object (vex light trail): every `every` frames a dot is
    dropped at the object's world position and fades/shrinks over `life` frames. Evaluates the object's animation,
    so call it after the motion is keyed."""
    sc = bpy.context.scene
    m = _fade_mat(f'trail_{color}', rgb=color, emit=emit)
    off = Vector(offset)
    pts = []
    for f in range(f0, f1 + 1, every):
        sc.frame_set(f)
        pts.append((f, ob.matrix_world.translation + off))
    for (f, p) in pts:
        q = _quad(size, m, cam, 'trail')
        q.location = p
        for ff, a, s in ((f, alpha, 1.0), (f + life, 0.0, 0.25)):
            q.scale = (s, s, s)
            q.keyframe_insert('scale', frame=ff)
            _keyc(q, ff, color, a)
        vis(q, f, f + life + 1)
    return len(pts)


def vex_trail(cam, vex_root, f0, f1, charging=False):
    """The vex's light trail (pale blue; red-white while charging)."""
    col = (1.0, 0.55, 0.5) if charging else (0.7, 0.85, 1.0)
    return light_trail(cam, vex_root, f0, f1, every=1, life=9, size=0.14, color=col, emit=12.0)
