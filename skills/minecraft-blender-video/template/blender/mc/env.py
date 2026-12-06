"""Sky, sun/moon, Minecraft voxel clouds, haze, render settings."""
import math
import os
import random

import bmesh
import bpy
from mathutils import Vector

from . import project
from .blocks import ASSETS


def render_settings(samples=32, pct=100, motion_blur=True):
    sc = bpy.context.scene
    sc.render.engine = 'BLENDER_EEVEE_NEXT'
    ee = sc.eevee
    ee.taa_render_samples = samples
    ee.use_raytracing = True
    ee.ray_tracing_method = 'SCREEN'
    ee.ray_tracing_options.resolution_scale = '2'
    ee.use_shadows = True
    for k, v in (('shadow_ray_count', 2), ('shadow_step_count', 8)):
        if hasattr(ee, k):
            setattr(ee, k, v)
    ee.volumetric_tile_size = '4'
    ee.volumetric_end = 200
    ee.use_volumetric_shadows = True
    if hasattr(ee, 'fast_gi_method'):
        ee.fast_gi_method = 'GLOBAL_ILLUMINATION'
    sc.render.use_motion_blur = motion_blur
    sc.render.motion_blur_shutter = 0.5
    import os
    if os.environ.get('MC_FAST'):          # final-plate speed profile: coarser volumes, cheaper shadow rays
        ee.volumetric_tile_size = '8'
        ee.use_volumetric_shadows = os.environ.get('MC_FAST') != '2'
        for k, v in (('shadow_ray_count', 1), ('shadow_step_count', 6)):
            if hasattr(ee, k):
                setattr(ee, k, v)
        ee.ray_tracing_options.resolution_scale = '2'
    if os.environ.get('MC_NOMB'):
        sc.render.use_motion_blur = False
    if os.environ.get('MC_NORT'):
        ee.use_raytracing = False
    sc.render.resolution_x, sc.render.resolution_y = project.WIDTH, project.HEIGHT
    sc.render.resolution_percentage = pct
    sc.render.fps = project.FPS
    sc.view_settings.view_transform = 'AgX'
    sc.view_settings.look = 'AgX - Punchy'
    sc.render.image_settings.file_format = 'JPEG'
    sc.render.image_settings.quality = 93
    bpy.context.preferences.system.use_gpu_subdivision = False   # GPU subdivision caused stray spike geometry on some drivers


def _world():
    w = bpy.data.worlds.get('sky') or bpy.data.worlds.new('sky')
    bpy.context.scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    for n in list(nt.nodes):
        if n.type != 'OUTPUT_WORLD':
            nt.nodes.remove(n)
    return w, nt


def sky_day(sun_elev=35, sun_az=140, strength=1.0, sun_energy=4.5, warm=0.0):
    """Nishita sky + matching sun lamp. warm 0..1 tints toward golden hour."""
    w, nt = _world()
    out = next(n for n in nt.nodes if n.type == 'OUTPUT_WORLD')
    sky = nt.nodes.new('ShaderNodeTexSky')
    sky.sky_type = 'NISHITA'
    sky.sun_elevation = math.radians(sun_elev)
    sky.sun_rotation = math.radians(sun_az)
    sky.sun_size = math.radians(1.2)
    sky.air_density = 1.0
    sky.dust_density = 0.6 + warm
    sky.ozone_density = 1.4
    bg = nt.nodes.new('ShaderNodeBackground')
    bg.inputs['Strength'].default_value = strength * 0.18
    nt.links.new(sky.outputs['Color'], bg.inputs['Color'])
    nt.links.new(bg.outputs[0], out.inputs['Surface'])
    sun = _sun(sun_elev, sun_az, sun_energy, (1.0, 0.93 - 0.25 * warm, 0.82 - 0.45 * warm))
    return sun


def _sun(elev, az, energy, color):
    d = bpy.data.lights.get('sun') or bpy.data.lights.new('sun', 'SUN')
    ob = bpy.data.objects.get('sun') or bpy.data.objects.new('sun', d)
    if ob.name not in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.link(ob)
    # Nishita sun_rotation is measured from +Y toward -X?  Point the lamp from the same azimuth.
    ob.rotation_euler = (math.radians(90 - elev), 0, math.radians(az + 180))
    d.energy = energy
    d.color = color
    d.angle = math.radians(1.5)
    return ob


def sky_night(moon_elev=40, moon_az=200, moon_energy=0.6, stars=True):
    w, nt = _world()
    out = next(n for n in nt.nodes if n.type == 'OUTPUT_WORLD')
    tc = nt.nodes.new('ShaderNodeTexCoord')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(tc.outputs['Generated'], sep.inputs[0])
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.035, 0.05, 0.16, 1)
    ramp.color_ramp.elements[1].position = 0.35
    ramp.color_ramp.elements[1].color = (0.004, 0.008, 0.035, 1)
    nt.links.new(sep.outputs['Z'], ramp.inputs[0])
    add = nt.nodes.new('ShaderNodeMix')
    add.data_type = 'RGBA'
    add.blend_type = 'ADD'
    add.inputs['Factor'].default_value = 1
    nt.links.new(ramp.outputs['Color'], add.inputs[6])
    if stars:
        vor = nt.nodes.new('ShaderNodeTexVoronoi')
        vor.feature = 'DISTANCE_TO_EDGE' if False else 'F1'
        vor.inputs['Scale'].default_value = 420
        nt.links.new(tc.outputs['Generated'], vor.inputs['Vector'])
        r2 = nt.nodes.new('ShaderNodeValToRGB')
        r2.color_ramp.elements[0].position = 0.0
        r2.color_ramp.elements[0].color = (1.6, 1.6, 1.8, 1)
        r2.color_ramp.elements[1].position = 0.035
        r2.color_ramp.elements[1].color = (0, 0, 0, 1)
        nt.links.new(vor.outputs['Distance'], r2.inputs[0])
        nt.links.new(r2.outputs['Color'], add.inputs[7])
    bg = nt.nodes.new('ShaderNodeBackground')
    bg.inputs['Strength'].default_value = 1.0
    nt.links.new(add.outputs[2], bg.inputs['Color'])
    nt.links.new(bg.outputs[0], out.inputs['Surface'])
    return _sun(moon_elev, moon_az, moon_energy, (0.55, 0.68, 1.0))


def billboard(tex, loc, size, emit=3.0, face_to=None, name='bb'):
    """Square textured emissive plane (sun.png / moon), e.g. placed far away in the sky."""
    bpy.ops.mesh.primitive_plane_add(size=size, location=loc)
    ob = bpy.context.object
    ob.name = name
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes['Principled BSDF']
    t = nt.nodes.new('ShaderNodeTexImage')
    t.image = bpy.data.images.load(f'{ASSETS}/textures/{tex}.png', check_existing=True)
    t.interpolation = 'Closest'
    nt.links.new(t.outputs['Color'], bsdf.inputs['Emission Color'])
    nt.links.new(t.outputs['Color'], bsdf.inputs['Alpha'])
    bsdf.inputs['Base Color'].default_value = (0, 0, 0, 1)
    bsdf.inputs['Emission Strength'].default_value = emit
    m.surface_render_method = 'BLENDED'
    ob.data.materials.append(m)
    if face_to is not None:
        d = Vector(face_to) - Vector(loc)
        ob.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
    return ob


def clouds(center=(0, 0), radius=260, height=70, cell=6, thick=4, seed=1, coverage=0.42):
    """Vanilla-style flat-shaded voxel clouds using clouds.png as the coverage map."""
    img = bpy.data.images.load(f'{ASSETS}/textures/environment/clouds.png', check_existing=True)
    W, H = img.size
    px = img.pixels[:]
    rng = random.Random(seed)
    ox, oy = rng.randrange(W), rng.randrange(H)
    bm = bmesh.new()
    n = int(radius * 2 / cell)
    cells = set()
    for i in range(n):
        for j in range(n):
            u, v = (ox + i) % W, (oy + j) % H
            if px[(v * W + u) * 4 + 3] > 0.5:
                cells.add((i, j))
    cx, cy = center
    for (i, j) in cells:
        x0 = cx - radius + i * cell
        y0 = cy - radius + j * cell
        bmesh.ops.create_cube(bm, size=1, matrix=__import__('mathutils').Matrix.LocRotScale(
            Vector((x0 + cell / 2, y0 + cell / 2, height + thick / 2)), None, Vector((cell, cell, thick))))
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.01)
    me = bpy.data.meshes.new('clouds')
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new('clouds', me)
    bpy.context.scene.collection.objects.link(ob)
    m = bpy.data.materials.new('cloud')
    m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (1, 1, 1, 1)
    b.inputs['Roughness'].default_value = 1
    b.inputs['Alpha'].default_value = 0.85
    b.inputs['Emission Color'].default_value = (1, 1, 1, 1)
    b.inputs['Emission Strength'].default_value = 0.35
    m.surface_render_method = 'BLENDED'
    ob.data.materials.append(m)
    ob.visible_shadow = False
    return ob


def haze(density=0.004, color=(0.8, 0.88, 1.0), size=600, z=40):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, z))
    ob = bpy.context.object
    ob.name = 'haze'
    ob.scale = (size, size, z * 2 + 20)
    m = bpy.data.materials.new('haze')
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.remove(nt.nodes['Principled BSDF'])
    v = nt.nodes.new('ShaderNodeVolumePrincipled')
    v.inputs['Density'].default_value = density
    v.inputs['Color'].default_value = (*color, 1)
    nt.links.new(v.outputs[0], nt.nodes['Material Output'].inputs['Volume'])
    ob.data.materials.append(m)
    return ob


# ---------------------------------------------------------------- look presets (settled on l3 test 11-26)
def _grad_world(stops, amb_color, amb, stars=0.0):
    """Camera sees a saturated gradient sky; everything else is lit by a dim flat ambient."""
    w, nt = _world()
    o = next(n for n in nt.nodes if n.type == 'OUTPUT_WORLD')
    tc = nt.nodes.new('ShaderNodeTexCoord')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(tc.outputs['Generated'], sep.inputs[0])
    r = nt.nodes.new('ShaderNodeValToRGB')
    e = r.color_ramp.elements
    for i, (pos, col) in enumerate(stops):
        el = e[i] if i < 2 else e.new(pos)
        el.position = pos
        el.color = (*col, 1)
    nt.links.new(sep.outputs['Z'], r.inputs[0])
    sky = r.outputs[0]
    if stars:
        vor = nt.nodes.new('ShaderNodeTexVoronoi')
        vor.inputs['Scale'].default_value = 380
        nt.links.new(tc.outputs['Generated'], vor.inputs['Vector'])
        r2 = nt.nodes.new('ShaderNodeValToRGB')
        r2.color_ramp.elements[0].color = (stars, stars, stars * 1.1, 1)
        r2.color_ramp.elements[1].position = 0.03
        r2.color_ramp.elements[1].color = (0, 0, 0, 1)
        nt.links.new(vor.outputs['Distance'], r2.inputs[0])
        add = nt.nodes.new('ShaderNodeMix')
        add.data_type = 'RGBA'
        add.blend_type = 'ADD'
        add.inputs['Factor'].default_value = 1
        nt.links.new(sky, add.inputs[6])
        nt.links.new(r2.outputs[0], add.inputs[7])
        sky = add.outputs[2]
    cam_bg = nt.nodes.new('ShaderNodeBackground')
    nt.links.new(sky, cam_bg.inputs[0])
    amb_bg = nt.nodes.new('ShaderNodeBackground')
    amb_bg.inputs['Color'].default_value = (*amb_color, 1)
    amb_bg.inputs['Strength'].default_value = amb
    lp = nt.nodes.new('ShaderNodeLightPath')
    mx = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(lp.outputs['Is Camera Ray'], mx.inputs[0])
    nt.links.new(amb_bg.outputs[0], mx.inputs[1])
    nt.links.new(cam_bg.outputs[0], mx.inputs[2])
    nt.links.new(mx.outputs[0], o.inputs['Surface'])
    return w


def _sun_dir(elev, az_deg, energy, color, angle=1.5):
    """Sun lamp: az measured in Blender XY from +x counter-clockwise, the direction the light COMES FROM."""
    d = bpy.data.lights.get('sun') or bpy.data.lights.new('sun', 'SUN')
    ob = bpy.data.objects.get('sun') or bpy.data.objects.new('sun', d)
    if ob.name not in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.link(ob)
    src = Vector((math.cos(math.radians(elev)) * math.cos(math.radians(az_deg)),
                  math.cos(math.radians(elev)) * math.sin(math.radians(az_deg)),
                  math.sin(math.radians(elev))))
    ob.rotation_euler = (-src).to_track_quat('-Z', 'Y').to_euler()
    d.energy, d.color, d.angle = energy, color, math.radians(angle)
    return ob


GRADE_EXTRA = ('red_fix', 'green_boost', 'agx_look', 'mid_range', 'cool_hi', 'neutral', 'neutral_s')


def _hue_pts(pts):
    """Piecewise-linear target over hue 0..1 from (x, y) points (0.5 = unchanged); the ends wrap (red)."""
    pts = sorted(pts)
    if not pts or pts[0][0] > 0.0:
        pts = [(0.0, pts[-1][1] if pts and pts[-1][0] >= 1.0 else 0.5)] + pts
    if pts[-1][0] < 1.0:
        pts = pts + [(1.0, pts[0][1])]

    def target(x):
        for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
            if xa <= x <= xb:
                return ya + (yb - ya) * (x - xa) / max(1e-6, xb - xa)
        return 0.5
    return pts, target


def _set_hue_curve(c, pts):
    pts, target = _hue_pts(pts)
    # the node ships control points every 1/6 hue that can't be removed: move them onto the target curve, else they
    # pin it back to 0.5 right at yellow and blue (look pass 2 finding)
    for pt in c.points:
        pt.location = (pt.location[0], target(pt.location[0]))
    have = {round(pt.location[0], 3) for pt in c.points}
    for x, y in pts:
        if round(x, 3) not in have:
            c.points.new(x, y)
            have.add(round(x, 3))


def grade(sat=1.15, glow=0.6, exposure=0.0, gain=(1, 1, 1), offset=(0, 0, 0), power=(1, 1, 1), threshold=0.85,
          size=7, bloom=0.0, yellow_dip=0.0, sat_shadow=1.0, sat_mid=1.0, cool_boost=0.0, red_fix=0.0, green_boost=0.0,
          agx_look='AgX - Punchy', mid_range=(0.15, 0.6), cool_hi=0.78, neutral=0.0, neutral_s=(0.1, 0.35),
          src=None):
    """Compositor grade (scene-linear, before the AgX view transform):
    fog glow (threshold/size/glow) [+ wide BLOOM glare `bloom` 0..1] -> global saturation `sat` -> shadow/midtone
    saturation (`sat_shadow`, `sat_mid`, midtones = `mid_range`) -> hue-selective HueCorrect:
      `red_fix` 0..1   hue ~0.94-0.07 (skin in pink light, red robes, composter wood) nudged toward orange and
                       desaturated, so they stop going maroon/crimson under a high global `sat`
      `yellow_dip` 0..1 value/saturation dip around yellow (hue ~0.13-0.2)
      `green_boost` 0..3 saturation lift (x1.24 per unit, max x1.9) on grass/leaf greens (hue ~0.17-0.42)
      `cool_boost` 0..3 saturation (x1.24 per unit, max x1.9) + a little value on teal/blue/violet/magenta sky
                       (hue ~0.47 to `cool_hi`, default 0.78; 0.87 also lifts violet)
    -> offset/power/slope colour balance (offset adds mostly to the shadows: blue offset = cool shadows).
    `neutral` 0..1 (applied first, before any saturation): pixels whose linear saturation is below neutral_s[0]
                     (fading out by neutral_s[1]) lose that fraction of their tint, so greys and whites (iron,
                     cobblestone, chickens, clouds) stop picking up the violet/pink light; saturated colours and the
                     sky gradient are untouched. The gain/offset tilt (warm lit, slightly cool shade) still applies.
    agx_look: 'AgX - Punchy' (old default) or 'AgX - Base Contrast' etc. src: an Image datablock instead of the
    render layers (offline regrading). All older kwargs keep their meaning."""
    sc = bpy.context.scene
    sc.view_settings.view_transform = 'AgX'
    sc.view_settings.look = agx_look
    sc.view_settings.exposure = exposure
    sc.use_nodes = True
    sc.render.use_compositing = True
    ct = sc.node_tree
    for n in list(ct.nodes):
        ct.nodes.remove(n)
    if src is not None:
        rl = ct.nodes.new('CompositorNodeImage')
        rl.image = src
    else:
        vl = sc.view_layers[0]                      # 'hurt' AOV (cast._hurt_mats writes the tint amount): red_fix
        if 'hurt' not in [a.name for a in vl.aovs]:  # skips hurt-flashed pixels so the flash stays vanilla red
            a = vl.aovs.add()
            a.name, a.type = 'hurt', 'VALUE'
        rl = ct.nodes.new('CompositorNodeRLayers')
    hurt_out = rl.outputs.get('hurt') if src is None else None
    g = ct.nodes.new('CompositorNodeGlare')
    g.glare_type = 'FOG_GLOW'
    g.threshold = threshold
    g.size = size
    g.mix = -1 + glow * 0.7
    ct.links.new(rl.outputs[0], g.inputs[0])
    img = g.outputs[0]
    if bloom > 0:
        b = ct.nodes.new('CompositorNodeGlare')
        b.glare_type = 'BLOOM'
        b.threshold = max(1.0, threshold * 1.3)
        b.size = 9
        b.quality = 'MEDIUM'
        b.mix = -1 + bloom
        ct.links.new(img, b.inputs[0])
        img = b.outputs[0]
    if neutral > 0:                               # neutral protect: desaturate low-saturation pixels only
        sep = ct.nodes.new('CompositorNodeSeparateColor')
        sep.mode = 'HSV'
        ct.links.new(img, sep.inputs[0])
        mr = ct.nodes.new('CompositorNodeMapRange')
        mr.use_clamp = True
        mr.inputs['From Min'].default_value, mr.inputs['From Max'].default_value = neutral_s
        mr.inputs['To Min'].default_value, mr.inputs['To Max'].default_value = neutral, 0.0
        ct.links.new(sep.outputs[1], mr.inputs['Value'])
        grey = ct.nodes.new('CompositorNodeHueSat')
        grey.inputs['Saturation'].default_value = 0.0
        ct.links.new(img, grey.inputs['Image'])
        mx = ct.nodes.new('CompositorNodeMixRGB')
        ct.links.new(mr.outputs[0], mx.inputs[0])
        ct.links.new(img, mx.inputs[1])
        ct.links.new(grey.outputs[0], mx.inputs[2])
        img = mx.outputs[0]
    hs = ct.nodes.new('CompositorNodeHueSat')
    hs.inputs['Saturation'].default_value = sat
    ct.links.new(img, hs.inputs['Image'])
    img = hs.outputs[0]
    if sat_shadow != 1.0 or sat_mid != 1.0:       # extra saturation below the highlights (glows stay as they are)
        cc = ct.nodes.new('CompositorNodeColorCorrection')
        cc.shadows_saturation = sat_shadow
        cc.midtones_saturation = sat_mid
        cc.midtones_start, cc.midtones_end = mid_range
        ct.links.new(img, cc.inputs['Image'])
        img = cc.outputs[0]
    if yellow_dip > 0 or cool_boost > 0 or red_fix > 0 or green_boost > 0:
        hc = ct.nodes.new('CompositorNodeHueCorrect')
        H, Sp, V = [], [], []
        if red_fix > 0:                             # crimson/maroon (hue ~0.95-0.06) -> a touch orange, less saturated
            r = red_fix
            H += [(0.0, 0.5 + 0.025 * r), (0.05, 0.5 + 0.012 * r), (0.09, 0.5), (0.93, 0.5), (0.965, 0.5 + 0.018 * r),
                  (1.0, 0.5 + 0.025 * r)]
            Sp += [(0.0, 0.5 - 0.15 * r), (0.055, 0.5 - 0.05 * r), (0.09, 0.5), (0.94, 0.5), (0.97, 0.5 - 0.1 * r),
                   (1.0, 0.5 - 0.15 * r)]
            V += [(0.0, 0.5 + 0.04 * r), (0.08, 0.5), (0.93, 0.5), (1.0, 0.5 + 0.04 * r)]
        if yellow_dip > 0:                          # dip around yellow (hue ~0.13-0.2), red/orange/skin untouched
            Sp += [(0.10, 0.5), (0.155, 0.5 - 0.06 * yellow_dip), (0.2, 0.5 - 0.036 * yellow_dip)]
            V += [(0.10, 0.5), (0.155, 0.5 - 0.07 * yellow_dip), (0.2, 0.5 - 0.042 * yellow_dip)]
        if green_boost > 0:                         # grass/leaves (yellow-green ~0.17 under warm light .. green 0.42)
            gb = min(0.45, 0.12 * green_boost)
            Sp += [(0.12, 0.5), (0.19, 0.5 + gb), (0.36, 0.5 + gb), (0.44, 0.5)]
        if cool_boost > 0:                          # teal/blue/violet/magenta-pink sky (hue ~0.47-0.75)
            cb_ = min(0.45, 0.12 * cool_boost)
            Sp += [(0.45, 0.5), (0.52, 0.5 + cb_), (cool_hi - 0.08, 0.5 + cb_), (cool_hi, 0.5)]   # default stops before violet/pink: iron, stone stay grey
            V += [(0.42, 0.5), (0.52, 0.5 + 0.025 * cool_boost), (cool_hi - 0.08, 0.5 + 0.025 * cool_boost), (cool_hi, 0.5)]
        for ci, pts in ((0, H), (1, Sp), (2, V)):
            if pts:
                # keep only the first point per x (overlapping segments: the earlier band wins), sorted
                seen, clean = set(), []
                for x, y in pts:
                    if round(x, 3) not in seen:
                        seen.add(round(x, 3))
                        clean.append((x, y))
                _set_hue_curve(hc.mapping.curves[ci], clean)
        hc.mapping.update()
        if red_fix > 0 and hurt_out is not None:
            hinv = ct.nodes.new('CompositorNodeMath')
            hinv.operation = 'SUBTRACT'
            hinv.inputs[0].default_value = 1.0
            ct.links.new(hurt_out, hinv.inputs[1])
            ct.links.new(hinv.outputs[0], hc.inputs['Fac'])
        ct.links.new(img, hc.inputs['Image'])
        img = hc.outputs[0]
    cb = ct.nodes.new('CompositorNodeColorBalance')
    cb.correction_method = 'OFFSET_POWER_SLOPE'
    cb.slope = gain
    cb.offset = offset
    cb.power = power
    out = ct.nodes.new('CompositorNodeComposite')
    ct.links.new(img, cb.inputs['Image'])
    ct.links.new(cb.outputs[0], out.inputs[0])




# ---------------------------------------------------------------- looks
# Sun/moon azimuth: Blender degrees, the direction the light COMES FROM (0 = MC east +x, 90 = MC north -z,
# 180 = MC west -x, 270 = MC south +z). Practical lights in the set carry custom props kind (lantern | torch | house)
# and e0 (base watts); `lights` scales them per kind. Window glow cards / emissive blocks scale by `window` / `emit`.
_SKY_GOLD = [(0.0, (1.0, 0.52, 0.28)), (0.06, (1.0, 0.42, 0.5)), (0.2, (0.62, 0.34, 0.85)), (0.5, (0.16, 0.16, 0.5))]
_SKY_NIGHT = [(0.0, (0.16, 0.13, 0.42)), (0.12, (0.08, 0.08, 0.32)), (0.45, (0.015, 0.02, 0.1))]
LOOKS = {
    # golden low sun from the east. 'sunset' is the same light from the west.
    'sunrise': dict(sky=_SKY_GOLD, sky_strength=1.0, sun_elev=7.0, sun_az=-15.0, sun_energy=6.0,
                    sun_color=(1.0, 0.6, 0.32), sun_glow=6.0, horizon_glow=0.7, glow_color=(1.0, 0.8, 0.55), stars=0.0,
                    amb=0.85, amb_color=(0.62, 0.5, 0.95), haze=0.006, haze_color=(1.0, 0.74, 0.8),
                    lights=dict(lantern=0.5, torch=0.6, house=0.6), window=0.6, emit=1.0, fog=0.0, wet=None,
                    sat=1.65, glow=1.0, exposure=0.8, gain=(1.03, 0.99, 1.0), offset=(0.0, -0.004, 0.012),
                    power=(1.0, 1.0, 1.0), threshold=1.0, size=8, bloom=0.4, yellow_dip=0.0, cool_boost=0.0,
                    sat_shadow=1.0, sat_mid=1.0, vol_end=180.0),
    # violet dusk: sun just under the west horizon, lanterns and windows on, first stars
    'dusk': dict(sky=[(0.0, (0.9, 0.45, 0.58)), (0.08, (0.62, 0.34, 0.78)), (0.28, (0.26, 0.2, 0.62)),
                      (0.6, (0.06, 0.07, 0.26))], sun_elev=2.0, sun_az=185.0, sun_energy=1.6,
                 sun_color=(1.0, 0.5, 0.55), sun_glow=2.0, horizon_glow=0.6, glow_color=(1.0, 0.6, 0.6), stars=0.5,
                 amb=0.85, amb_color=(0.45, 0.42, 0.95), haze=0.007, haze_color=(0.78, 0.62, 0.95),
                 lights=dict(lantern=1.0, torch=1.0, house=0.8), window=1.0, sat=1.6, glow=1.1, bloom=0.5, exposure=1.2,
                 gain=(1.0, 0.98, 1.04), offset=(0.0, -0.004, 0.016)),
    # night: navy/violet sky, blue moon rim, lanterns blooming
    'night': dict(sky=_SKY_NIGHT, sun_elev=35.0, sun_az=200.0, sun_energy=1.3, sun_color=(0.55, 0.66, 1.0),
                       sun_glow=1.5, horizon_glow=0.25, glow_color=(0.6, 0.7, 1.0), stars=1.5, amb=0.5,
                       amb_color=(0.3, 0.36, 1.0), haze=0.01, haze_color=(0.5, 0.55, 1.0),
                       lights=dict(lantern=2.4, torch=2.2, house=1.0), window=1.6, emit=1.6, fog=1.0, sat=1.35,
                       glow=1.4, bloom=0.7, threshold=0.9, exposure=1.05, gain=(0.98, 0.98, 1.08),
                       offset=(0.0, -0.002, 0.02)),
    # blue dawn: cool and wet, the first warm sun on the horizon
    'dawn_blue': dict(sky=[(0.0, (1.0, 0.68, 0.52)), (0.05, (0.62, 0.66, 0.96)), (0.28, (0.3, 0.45, 0.92)),
                           (0.6, (0.12, 0.2, 0.56))], sun_elev=3.0, sun_az=-10.0, sun_energy=2.2,
                      sun_color=(1.0, 0.7, 0.45), sun_glow=4.0, horizon_glow=0.5, glow_color=(1.0, 0.75, 0.55),
                      stars=0.0, amb=1.0, amb_color=(0.55, 0.62, 1.0), haze=0.011, haze_color=(0.72, 0.8, 1.0),
                      lights=dict(lantern=1.0, torch=1.0, house=0.7), window=0.7, wet=0.3, sat=1.7, glow=0.9, exposure=0.9,
                      bloom=0.35, gain=(1.0, 1.0, 1.02), offset=(0.0, 0.0, 0.008)),
    # interior by day: warm sun through the east window, sky visible in the windows
    'interior_morning': dict(sky=_SKY_GOLD, sun_elev=9.0, sun_az=-8.0, sun_energy=7.0, sun_color=(1.0, 0.66, 0.38),
                             sun_glow=6.0, horizon_glow=0.7, glow_color=(1.0, 0.8, 0.55), amb=0.9,
                             amb_color=(0.5, 0.55, 1.0), haze=0.0, lights=dict(lantern=0.6, torch=0.7, house=1.0),
                             window=0.6, sat=1.4, glow=1.1, bloom=0.45, exposure=0.95, gain=(1.0, 0.99, 1.03),
                             offset=(0.0, -0.002, 0.016)),
    # inside at night: torches ~12 W, blue moon rim through the west window, blue gain
    'interior_night': dict(sky=_SKY_NIGHT, sun_elev=18.0, sun_az=180.0, sun_energy=2.4, sun_color=(0.55, 0.66, 1.0),
                           sun_glow=1.5, horizon_glow=0.25, glow_color=(0.6, 0.7, 1.0), stars=1.5, amb=0.35,
                           amb_color=(0.3, 0.38, 1.0), haze=0.0, lights=dict(lantern=0.9, torch=0.85, house=0.35),
                           window=1.0, emit=1.3, sat=1.35, glow=1.3, bloom=0.6, threshold=0.9, exposure=1.45,
                           gain=(0.95, 0.97, 1.1), offset=(0.0, -0.002, 0.02)),
}
LOOKS['sunset'] = dict(LOOKS['sunrise'], sun_az=185.0, sat=1.65)
# Grade: saturation goes into shadows (sat_shadow), sky (cool_boost) and grass (green_boost) instead of a global boost,
# and red_fix keeps skin and red robes from turning maroon.
_G3 = dict(red_fix=0.7, green_boost=2.5, cool_boost=3.0, agx_look='AgX - Punchy')
LOOKS['sunrise'].update(_G3, sat=1.25, sat_shadow=2.0, exposure=0.6)
LOOKS['sunset'].update(_G3, sat=1.35, sat_shadow=2.2, exposure=0.5)
LOOKS['dusk'].update(_G3, sat=1.25, sat_shadow=2.1, exposure=1.1)
LOOKS['night'].update(_G3, red_fix=0.8, cool_boost=0.7, green_boost=1.5, sat=1.3, sat_shadow=1.3,
                                     exposure=1.15, gain=(0.95, 0.97, 1.03), power=(1.15, 1.04, 0.8),
                                     offset=(0.0, 0.0, 0.004))
# 'night_fire': night, about 1 stop darker, for scenes full of fire, embers and explosions.
LOOKS['night_fire'] = dict(LOOKS['night'], sat_shadow=1.9, exposure=0.2)
LOOKS['dawn_blue'].update(_G3, red_fix=0.6, cool_boost=0.5, sat=1.3, sat_shadow=1.7, exposure=0.6,
                                    gain=(1.02, 1.0, 1.0), offset=(0.0, 0.0, 0.006))
LOOKS['interior_morning'].update(_G3, red_fix=0.5, cool_hi=0.87, sat=1.2, sat_shadow=1.8, exposure=0.1,
                                           gain=(0.95, 0.98, 1.1))
LOOKS['interior_night'].update(_G3, red_fix=0.6, cool_hi=0.92, sat=1.15, sat_shadow=1.55, exposure=0.85,
                                         gain=(0.92, 0.96, 1.16), offset=(0.0, 0.0, 0.006))
# Neutral protect: keep iron, stone and white wool grey under coloured light.
_NEUTRAL = not __import__('os').environ.get('MC_NO_NEUTRAL')   # test hook: MC_NO_NEUTRAL=1 renders the pre-pass look
if _NEUTRAL:
    LOOKS['sunrise'].update(amb_color=(0.6, 0.64, 0.88), haze_color=(1.0, 0.8, 0.68), gain=(1.03, 1.0, 0.98),
                                      offset=(0.0, 0.0, 0.005))
    LOOKS['sunset'].update(amb_color=(0.6, 0.64, 0.88), haze_color=(1.0, 0.8, 0.68), gain=(1.03, 1.0, 0.98),
                                     offset=(0.0, 0.0, 0.005))
    LOOKS['dusk'].update(amb_color=(0.46, 0.54, 0.92), haze_color=(0.72, 0.7, 0.9), sun_color=(1.0, 0.6, 0.45),
                                   gain=(1.02, 1.0, 1.0), offset=(0.0, 0.0, 0.006))
    for _p in LOOKS.values():         # neutral protect: low-saturation pixels lose most of their tint
        _p.update(neutral=0.85, neutral_s=(0.2, 0.5))
    for _k in ('night', 'night_fire'):
        LOOKS[_k].update(amb_color=(0.36, 0.46, 0.95), haze_color=(0.5, 0.58, 0.95), sun_color=(0.62, 0.72, 1.0))
    # retune after neutral protect (it lowers measured sat/cool): back onto luma .28-.32 / sat .60-.66
    _PW = (1.1, 1.02, 0.82)
    LOOKS['sunrise'].update(sat=1.6, sat_shadow=2.4, exposure=0.3, power=_PW, cool_hi=0.9)
    LOOKS['sunset'].update(sat=1.4, sat_shadow=2.2, exposure=0.15, power=_PW, cool_hi=0.92)
    LOOKS['dusk'].update(sat=1.25, exposure=0.4, power=_PW, cool_hi=0.92)
    LOOKS['night'].update(neutral=0.4, sat_shadow=2.1, exposure=0.3)
    LOOKS['night_fire'].update(neutral=0.4, sat_shadow=1.2, exposure=0.35)
    LOOKS['interior_morning'].update(sat=1.3, sat_shadow=2.4, exposure=-0.05)
    LOOKS['interior_night'].update(sat_shadow=2.0, exposure=0.7)
_SKY_SUNRISE = [(0.0, (1.0, 0.45, 0.12)), (0.07, (1.0, 0.58, 0.22)), (0.2, (1.0, 0.7, 0.38)),
                (0.42, (0.42, 0.58, 1.0)), (0.75, (0.18, 0.36, 0.92))]
LOOKS['sunrise'].update(sky=_SKY_SUNRISE, sky_strength=0.55,
                                  sun_color=(1.0, 0.68, 0.32), glow_color=(1.0, 0.84, 0.5),
                                  sun_glow=8.0, haze_color=(1.0, 0.84, 0.66))
# 'day': clear daytime with a high warm sun and blue sky
LOOKS['day'] = dict(LOOKS['sunrise'], sky=[(0.0, (0.62, 0.8, 1.0)), (0.12, (0.36, 0.62, 1.0)), (0.5, (0.12, 0.34, 0.9))],
                    sky_strength=0.9, sun_elev=42.0, sun_az=230.0, sun_energy=4.5, sun_color=(1.0, 0.93, 0.8), sun_glow=3.0,
                    horizon_glow=0.1, glow_color=(1.0, 0.95, 0.85), amb=0.8, amb_color=(0.6, 0.72, 0.95), haze=0.002,
                    haze_color=(0.75, 0.86, 1.0), lights=dict(lantern=0.2, torch=0.3, house=0.3), window=0.15, sat=1.2,
                    sat_shadow=1.4, exposure=0.55, bloom=0.2, cool_boost=1.0, green_boost=1.0)
_BASE = LOOKS['sunrise']
WET_TEX = ('grass_block_top', 'dirt', 'dirt_path_top', 'mud', 'coarse_dirt', 'packed_mud', 'farmland', 'cobblestone')


def look(preset='sunrise', **kw):
    """Apply a look: gradient sky + sun glow + stars (camera rays), flat ambient (everything else), sun/moon lamp,
    practical lights scaled by kind, glow cards, haze ('set_haze'), wet ground,
    then grade(). Returns the sun/moon lamp. Env MC_LOOK='{json}' overrides for tests."""
    import json, os
    p = dict(_BASE)
    p.update(LOOKS[preset])
    for k in ('lights',):
        if k in kw:
            p[k] = dict(p[k], **kw.pop(k))
    drop = set(filter(None, os.environ.get('MC_LOOK_IGNORE', '').split(',')))   # test hook: ignore shot overrides
    p.update({k: v for k, v in kw.items() if k not in drop})
    if os.environ.get('MC_LOOK'):
        p.update(json.loads(os.environ['MC_LOOK']))
    w = _grad_world(p['sky'], p['amb_color'], p['amb'], stars=0.0)
    nt = w.node_tree
    mx = next(n for n in nt.nodes if n.type == 'MIX_SHADER')
    cam_bg = mx.inputs[2].links[0].from_node
    sky = cam_bg.inputs['Color'].links[0].from_socket
    tc = next(n for n in nt.nodes if n.type == 'TEX_COORD')
    el, az = math.radians(p['sun_elev']), math.radians(p['sun_az'])
    sdir = (math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))
    nrm = nt.nodes.new('ShaderNodeVectorMath')
    nrm.operation = 'NORMALIZE'
    nt.links.new(tc.outputs['Generated'], nrm.inputs[0])
    dot = nt.nodes.new('ShaderNodeVectorMath')
    dot.operation = 'DOT_PRODUCT'
    nt.links.new(nrm.outputs[0], dot.inputs[0])
    dot.inputs[1].default_value = sdir

    def add(src, col_socket=None, color=None, fac_socket=None):
        a = nt.nodes.new('ShaderNodeMix')
        a.data_type = 'RGBA'
        a.blend_type = 'ADD'
        a.inputs['Factor'].default_value = 1
        nt.links.new(src, a.inputs[6])
        if col_socket is not None:
            nt.links.new(col_socket, a.inputs[7])
        if fac_socket is not None:
            nt.links.new(fac_socket, a.inputs['Factor'])
        if color is not None:
            a.inputs[7].default_value = (*color, 1)
        return a.outputs[2]

    gc = p['glow_color']
    for lo, hi, gain, col in ((0.9994, 0.9999, p['sun_glow'], gc), (0.96, 1.0, p['sun_glow'] * 0.12, (gc[0], gc[1] * 0.75, gc[2] * 0.65)),
                              (0.55, 1.0, p['horizon_glow'], (gc[0], gc[1] * 0.62, gc[2] * 0.8))):
        mr = nt.nodes.new('ShaderNodeMapRange')
        mr.inputs['From Min'].default_value, mr.inputs['From Max'].default_value = lo, hi
        mr.inputs['To Max'].default_value = gain
        mr.interpolation_type = 'SMOOTHSTEP'
        nt.links.new(dot.outputs['Value'], mr.inputs['Value'])
        sky = add(sky, color=col, fac_socket=mr.outputs['Result'])
    if p['stars'] > 0:
        vor = nt.nodes.new('ShaderNodeTexVoronoi')
        vor.inputs['Scale'].default_value = 380
        nt.links.new(nrm.outputs[0], vor.inputs['Vector'])
        r2 = nt.nodes.new('ShaderNodeValToRGB')
        r2.color_ramp.elements[0].color = (p['stars'], p['stars'], p['stars'] * 1.1, 1)
        r2.color_ramp.elements[1].position = 0.025
        r2.color_ramp.elements[1].color = (0, 0, 0, 1)
        nt.links.new(vor.outputs['Distance'], r2.inputs[0])
        sep = nt.nodes.new('ShaderNodeSeparateXYZ')
        nt.links.new(nrm.outputs[0], sep.inputs[0])
        hm = nt.nodes.new('ShaderNodeMapRange')
        hm.inputs['From Min'].default_value, hm.inputs['From Max'].default_value = 0.25, 0.55
        nt.links.new(sep.outputs['Z'], hm.inputs['Value'])
        sky = add(sky, col_socket=r2.outputs[0], fac_socket=hm.outputs['Result'])
    cam_bg.inputs['Strength'].default_value = p['sky_strength']
    nt.links.new(sky, cam_bg.inputs['Color'])
    lk = p['lights']
    for ob in bpy.context.scene.objects:
        if ob.type == 'LIGHT' and 'kind' in ob.keys() and 'e0' in ob.keys():
            ob.data.energy = ob['e0'] * lk.get(ob['kind'], 1.0)
    for m in bpy.data.materials:
        if 'e0' in m.keys() and m.node_tree:
            b = m.node_tree.nodes.get('Principled BSDF')
            if b is not None:
                k = p['window'] if m.get('ekind') == 'window' else p['emit']
                b.inputs['Emission Strength'].default_value = m['e0'] * k
        if m.get('r0') is not None and m.node_tree:
            b = m.node_tree.nodes.get('Principled BSDF')
            if b is not None:
                b.inputs['Roughness'].default_value = p['wet'] if (p['wet'] is not None and m.get('wettable')) else m['r0']
    hz = bpy.data.objects.get('set_haze')
    if hz is not None:
        v = hz.active_material.node_tree.nodes.get('haze')
        v.inputs['Density'].default_value = p['haze']
        v.inputs['Color'].default_value = (*p.get('haze_color', (0.8, 0.8, 1.0)), 1)
        hz.hide_render = p['haze'] <= 0
    ee = bpy.context.scene.eevee
    ee.volumetric_end = p['vol_end']
    ee.volumetric_start = 0.1
    grade(sat=p['sat'], glow=p['glow'], exposure=p['exposure'], gain=p['gain'], offset=p['offset'], power=p['power'],
          threshold=p['threshold'], size=p['size'], bloom=p['bloom'], yellow_dip=p['yellow_dip'],
          sat_shadow=p['sat_shadow'], sat_mid=p['sat_mid'], cool_boost=p['cool_boost'],
          **{k: p[k] for k in GRADE_EXTRA if k in p})
    return _sun_dir(p['sun_elev'], p['sun_az'], p['sun_energy'], p['sun_color'], angle=2.5 if p['sun_elev'] < 12 else 1.0)


