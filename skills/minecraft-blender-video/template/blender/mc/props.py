"""Props: extruded item sprites, single vanilla blocks as movable props, the bell, the ominous
banner, the breakable door, and thrown/dropped item entities.  Every texture is read from the jar at runtime
(composites such as the ominous banner and the water bottle are written to blender/cache/props/, gitignored).

Coordinates are Blender (use shot.mc()/bl() to convert).  A Prop's `root` is an Empty at the block's
bottom centre; move it with prop.at(pos, yaw_deg).
"""
import math
import os
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

from . import fx, shot as S
from .blocks import ASSETS

CACHE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'cache', 'props')

# item name -> texture path (relative to textures/, without .png)
ITEMS = {
    'poppy': 'block/poppy', 'iron_ingot': 'item/iron_ingot', 'bread': 'item/bread', 'name_tag': 'item/name_tag',
    'ominous_bottle': 'item/ominous_bottle', 'steak': 'item/cooked_beef', 'arrow': 'item/arrow',
    'carrot': 'item/carrot', 'crossbow': 'item/crossbow_standby', 'crossbow_loaded': 'item/crossbow_arrow',
    'iron_axe': 'item/iron_axe', 'hoe': 'item/iron_hoe', 'book': 'item/book',
    'experience_bottle': 'item/experience_bottle', 'sword': 'item/iron_sword', 'torch': 'block/torch',
    'dead_bush': 'block/dead_bush', 'water_bottle': 'cache/water_bottle', 'glass_bottle': 'item/glass_bottle',
    'wheat': 'item/wheat', 'emerald': 'item/emerald', 'dirt': 'block/dirt',
}
# sprite edge length (m) that reads at vanilla held/dropped scale
SIZES = {'poppy': 0.42, 'torch': 0.45, 'sword': 0.6, 'iron_axe': 0.6, 'crossbow': 0.62, 'crossbow_loaded': 0.62,
         'hoe': 0.6, 'arrow': 0.5}
EMIT = {'experience_bottle': 1.5, 'ominous_bottle': 0.4}


# ------------------------------------------------------------------ composited textures (cache/props)
def _save_px(name, w, h, px):
    os.makedirs(CACHE, exist_ok=True)
    path = f'{CACHE}/{name}.png'
    im = bpy.data.images.new(name + '_tmp', w, h, alpha=True)
    im.pixels = px
    im.filepath_raw = path
    im.file_format = 'PNG'
    im.save()
    bpy.data.images.remove(im)
    return path


def _px(path):
    im = bpy.data.images.load(path, check_existing=True)
    return im.size[0], im.size[1], list(im.pixels[:])


def _register(rel, path):
    """Make fx.item()/fx._tex_mat() find a cache texture under the key `rel`."""
    if rel not in fx._IMG:
        fx._IMG[rel] = bpy.data.images.load(path, check_existing=True)
    return rel


def _water_bottle():
    path = f'{CACHE}/water_bottle.png'
    if not os.path.exists(path):
        w, h, ov = _px(f'{ASSETS}/textures/item/potion_overlay.png')
        _, _, gl = _px(f'{ASSETS}/textures/item/potion.png')
        tint = (0.25, 0.42, 0.95)
        out = []
        for i in range(0, len(ov), 4):
            a_o, a_g = ov[i + 3], gl[i + 3]
            rgb = [ov[i + c] * tint[c] for c in range(3)] if a_o > 0.5 else [0, 0, 0]
            if a_g > 0.5:
                rgb = gl[i:i + 3] if a_o < 0.5 else [0.5 * rgb[c] + 0.5 * gl[i + c] for c in range(3)]
            out += rgb + [max(a_o, a_g)]
        _save_px('water_bottle', w, h, out)
    return _register('cache/water_bottle', path)


def item(name, size=None, emit=None):
    """Extruded 1-px-thick item sprite (vanilla held/dropped look). name: a key of props.ITEMS or any
    'item/<x>' / 'block/<x>' texture path. Origin at the sprite centre, sprite in the XZ plane facing -y."""
    if name == 'water_bottle':
        _water_bottle()
    rel = ITEMS.get(name, name)
    size = size or SIZES.get(name, 0.5)
    emit = EMIT.get(name, 0.0) if emit is None else emit
    ob = fx.item(rel, size=size, name='item_' + name.split('/')[-1], emit=emit)
    ob.visible_shadow = True
    return ob


# ------------------------------------------------------------------ single blocks as props
class Prop:
    def __init__(self, name, root, objs):
        self.name, self.root, self.objs = name, root, objs

    def at(self, pos, yaw_deg=0.0, frame=None):
        self.root.location = Vector(pos)
        self.root.rotation_euler = (0, 0, math.radians(yaw_deg))
        if frame is not None:
            self.root.keyframe_insert('location', frame=frame)
            self.root.keyframe_insert('rotation_euler', frame=frame)
        return self

    def show(self, f_on=None, f_off=None):
        fx.show(self.all_objs(), f_on, f_off)
        return self

    def all_objs(self):
        out = []

        def rec(o):
            if o.type != 'EMPTY':
                out.append(o)
            for c in o.children:
                rec(c)
        rec(self.root)
        return out


def _world(ob):
    """Current world matrix computed from the parent chain's basis matrices (no depsgraph update needed;
    ignores constraints/drivers, which props roots don't use)."""
    m = ob.matrix_basis.copy()
    while ob.parent is not None:
        m = ob.parent.matrix_basis @ ob.matrix_parent_inverse @ m
        ob = ob.parent
    return m


def _root(name, loc=(0, 0, 0)):
    e = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(e)
    e.location = loc
    e.empty_display_size = 0.3
    return e


def block(bn, props=None, name=None, cells=None):
    """One vanilla block (blockstate + model from the jar) as a movable Prop, bottom centre at the root.
    cells: optional extra [(dx, dy, dz, bn, props)] in MC offsets from the block (e.g. a door's top half)."""
    name = name or bn
    cl = [(0, 0, 0, bn, props or {})] + list(cells or [])
    col = S.blocks(name, cl)
    root = _root(name + '_root')
    piv = Vector((0.5, -0.5, 0.0))
    objs = list(col.objects)
    for o in objs:
        o.parent = root
        o.matrix_parent_inverse = Matrix.Translation(-piv)
    return Prop(name, root, objs)


def hay_bale(axis='y'):
    return block('hay_block', {'axis': axis}, name='hay_bale')


def flower_pot(plant='dead_bush'):
    """plant: 'dead_bush' | 'poppy' | None (empty pot)."""
    bn = {'dead_bush': 'potted_dead_bush', 'poppy': 'potted_poppy', None: 'flower_pot'}[plant]
    return block(bn, name='pot_' + str(plant))


def pot_swap(pot_a, pot_b, f):
    """Cut from one pot to another at frame f (e.g. dead bush -> poppy)."""
    pot_a.show(None, f)
    pot_b.show(f, None)


# ------------------------------------------------------------------ composter with a fill level
class Composter(Prop):
    """Composter block plus keyable contents. Inner floor at 2/16, walls 2 px thick, rim at 1.0 (block units).
    level 0..8: the compost surface sits at (1 + 2*level)/16 (vanilla), level 8 shows composter_ready."""

    def set_level(self, level, f):
        z = (1 + 2 * max(1, min(8, level))) / 16.0 if level else 0.0
        self.fill.location = (0, 0, z)
        self.fill.keyframe_insert('location', frame=f)
        for fc in self.fill.animation_data.action.fcurves:
            if fc.data_path == 'location':
                for k in fc.keyframe_points:
                    k.interpolation = 'CONSTANT'
        self._vis.append((f, level))
        self._vis.sort()
        for ob, want in ((self.fill_c, lambda l: 0 < l < 8), (self.fill_r, lambda l: l >= 8)):
            ad = ob.animation_data
            if ad and ad.action:
                for fc in [fc for fc in ad.action.fcurves if fc.data_path == 'hide_render']:
                    ad.action.fcurves.remove(fc)
            for ff, l in [(-100000, self._vis[0][1])] + self._vis:
                ob.hide_render = not want(l)
                ob.keyframe_insert('hide_render', frame=ff)
            for fc in ob.animation_data.action.fcurves:
                if fc.data_path == 'hide_render':
                    for k in fc.keyframe_points:
                        k.interpolation = 'CONSTANT'
        return self

    def rim(self):
        """World position of the rim centre (top of the block); valid right after at() (no scene update needed)."""
        return _world(self.root) @ Vector((0, 0, 1.0))

    def inside(self, depth=0.0):
        """World point inside the bin at height (2/16 + depth) above the block bottom."""
        return _world(self.root) @ Vector((0, 0, 2 / 16 + depth))


def composter(level=0):
    """Composter Prop with set_level(level, f). A baby villager can hide in it: see cast.composter_*."""
    p = block('composter', {'level': '0'}, name='composter')
    c = Composter(p.name, p.root, p.objs)
    c.fill = _root('composter_fill')
    c.fill.parent = c.root
    planes = []
    for tex in ('block/composter_compost', 'block/composter_ready'):
        bpy.ops.mesh.primitive_plane_add(size=12 / 16)
        pl = bpy.context.object
        pl.name = 'compost_' + tex.split('_')[-1]
        pl.data.materials.append(fx._tex_mat('tex_' + tex, tex))
        pl.parent = c.fill
        pl.location = (0, 0, 0)
        planes.append(pl)
    c.fill_c, c.fill_r = planes
    c._vis = []
    c.set_level(level, 0)
    return c


# ------------------------------------------------------------------ MC-style UV boxes (entity models)
def mc_box(name, size_px, tex_rel, uv, tex_wh, mat=None, origin_px=(0, 0, 0), px=1 / 16):
    """A Minecraft entity-model cuboid with the standard box UV unwrap.
    size_px (w, h, d) in pixels, uv = texture offset (u, v) in pixels, tex_wh = texture size.
    Geometry: centred on x/y, bottom at z=0 offset by origin_px; front (MC north) faces -y. Returns the mesh object."""
    w, h, d = size_px
    u, v = uv
    TW, TH = tex_wh
    X, Y, Z = w * px, d * px, h * px
    ox, oy, oz = (o * px for o in origin_px)
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.verify()

    def quad(corners, rect, flip=False):
        vs = [bm.verts.new(c) for c in corners]
        f = bm.faces.new(vs)
        (u0, v0, u1, v1) = rect
        uvs = [(u0, v1), (u1, v1), (u1, v0), (u0, v0)]
        if flip:
            uvs = [(u1, v1), (u0, v1), (u0, v0), (u1, v0)]
        for lp, (a, b) in zip(f.loops, uvs):
            lp[uvl].uv = (a / TW, 1 - b / TH)
    x0, x1 = ox - X / 2, ox + X / 2
    y0, y1 = oy - Y / 2, oy + Y / 2
    z0, z1 = oz, oz + Z
    # rects in texture pixels (u0, v0 top, u1, v1 bottom)
    front = (u + d, v + d, u + d + w, v + d + h)
    right = (u, v + d, u + d, v + d + h)               # model -x side (the figure's right)
    left = (u + d + w, v + d, u + 2 * d + w, v + d + h)
    back = (u + 2 * d + w, v + d, u + 2 * d + 2 * w, v + d + h)
    top = (u + d, v, u + d + w, v + d)
    bot = (u + d + w, v, u + d + 2 * w, v + d)
    quad([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], front)                 # -y
    quad([(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)], back)                  # +y
    quad([(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)], right)                 # -x
    quad([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], left)                  # +x
    quad([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], (top[0], top[3], top[2], top[1]))   # +z
    quad([(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)], bot)                   # -z
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.data.materials.append(mat or fx._tex_mat('ent_' + tex_rel, tex_rel))
    return ob


# ------------------------------------------------------------------ bell
class Bell(Prop):
    def ring(self, f, swings=4, amp=28.0, period=10):
        """Vanilla ring: the bell body swings about its hanging pin, decaying (and a glint is up to the shot)."""
        hinge = self.hinge
        hinge.rotation_euler = (0, 0, 0)
        hinge.keyframe_insert('rotation_euler', frame=f)
        for i in range(1, swings * 2 + 1):
            a = amp * (1 - (i - 1) / (swings * 2)) * (1 if i % 2 else -1)
            hinge.rotation_euler = (math.radians(a), 0, 0)
            hinge.keyframe_insert('rotation_euler', frame=f + i * period // 2)
        hinge.rotation_euler = (0, 0, 0)
        hinge.keyframe_insert('rotation_euler', frame=f + (swings * 2 + 1) * period // 2)
        return self


def bell(stand=True, facing='north'):
    """Village bell: optional vanilla floor stand (two posts + bar) and the bell body (entity bell_body.png) on a hinge
    at 13/16. bell.ring(f) swings it. Root at the block's bottom centre."""
    if stand:
        p = block('bell', {'attachment': 'floor', 'facing': facing}, name='bell')
        root, objs = p.root, p.objs
    else:
        root, objs = _root('bell_root'), []
    b = Bell('bell', root, objs)
    hinge = _root('bell_hinge')
    hinge.parent = root
    hinge.location = (0, 0, 13 / 16)
    tex = 'entity/bell/bell_body'
    body = mc_box('bell_body', (6, 7, 6), tex, (0, 0), (32, 32), origin_px=(0, 0, -11))
    lip = mc_box('bell_lip', (8, 2, 8), tex, (0, 13), (32, 32), origin_px=(0, 0, -13))
    for o in (body, lip):
        o.parent = hinge
        for m in o.data.materials:
            bs = m.node_tree.nodes['Principled BSDF']
            bs.inputs['Metallic'].default_value = 0.6
            bs.inputs['Roughness'].default_value = 0.35
    b.hinge, b.body = hinge, [body, lip]
    return b


# ------------------------------------------------------------------ ominous banner
OMINOUS = [('base', (1, 1, 1)), ('rhombus', (0.09, 0.61, 0.61)), ('stripe_bottom', (0.62, 0.62, 0.59)),
           ('stripe_center', (0.28, 0.31, 0.32)), ('border', (0.62, 0.62, 0.59)), ('stripe_middle', (0.11, 0.11, 0.13)),
           ('half_horizontal', (0.62, 0.62, 0.59)), ('circle', (0.62, 0.62, 0.59)), ('border', (0.11, 0.11, 0.13))]


def _ominous_png():
    path = f'{CACHE}/ominous_banner.png'
    if os.path.exists(path):
        return path
    B = f'{ASSETS}/textures/entity/banner/'
    w, h, base = _px(B + 'banner_base.png')
    out = [0.0] * len(base)
    for i in range(0, len(base), 4):
        out[i:i + 4] = [base[i] * 0.95, base[i + 1] * 0.95, base[i + 2] * 0.92, base[i + 3]]
    for pat, col in OMINOUS:
        _, _, px = _px(B + pat + '.png')
        for i in range(0, len(px), 4):
            a = px[i + 3]
            if a > 0.01:
                lum = px[i]
                for c in range(3):
                    out[i + c] = out[i + c] * (1 - a) + lum * col[c] * a
    return _save_px('ominous_banner', w, h, out)


def _banner_mat():
    m = bpy.data.materials.get('ominous_banner')
    if m:
        return m
    rel = _register('cache/ominous_banner', _ominous_png())
    m = fx._tex_mat('ominous_banner', rel)
    m.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value = 0.85
    return m


def banner_cloth(scale=2 / 3, wave=True, name='banner_cloth'):
    """The ominous banner flag alone (20x40 px cloth, vanilla 2/3 scale = 0.83 x 1.67 m), hanging from its top edge
    at the object's origin, front facing -y. Optional gentle wave (modifier, cheap)."""
    W, H = 20 / 16 * scale, 40 / 16 * scale
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=2, y_subdivisions=10, size=1)
    ob = bpy.context.object
    ob.name = name
    ob.scale = (W, H, 1)
    bpy.ops.object.transform_apply(scale=True)
    me = ob.data
    for v in me.vertices:                       # grid in XY -> XZ hanging down from the origin
        x, y = v.co.x, v.co.y
        v.co = Vector((x, 0, y - H / 2))
    uvl = me.uv_layers.active
    for poly in me.polygons:
        for li in poly.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            u = (co.x / W + 0.5)
            t = -co.z / H
            uvl.data[li].uv = ((1 + 20 * u) / 64, 1 - (1 + 40 * t) / 64)
    me.materials.append(_banner_mat())
    if wave:
        md = ob.modifiers.new('wave', 'WAVE')
        md.use_x, md.use_y = False, True
        md.use_normal = False
        md.height = 0.03
        md.width = 0.6
        md.speed = 0.06
        md.narrowness = 1.2
    return ob


def banner(standing=True, name='ominous_banner'):
    """Standing ominous banner (pole + bar + cloth). Root at the bottom centre; ~2 m tall."""
    root = _root(name + '_root')
    pole_m = fx._tex_mat('tex_block/dark_oak_planks', 'block/dark_oak_planks')
    s = 2 / 3
    objs = []
    if standing:
        bpy.ops.mesh.primitive_cube_add(size=1)
        pole = bpy.context.object
        pole.scale = (2 / 16 * s, 2 / 16 * s, 42 / 16 * s)
        pole.location = (0, 0.05, 21 / 16 * s)
        pole.data.materials.append(pole_m)
        pole.parent = root
        objs.append(pole)
    bpy.ops.mesh.primitive_cube_add(size=1)
    bar = bpy.context.object
    bar.scale = (20 / 16 * s, 2 / 16 * s, 2 / 16 * s)
    bar.location = (0, 0, 42 / 16 * s)
    bar.data.materials.append(pole_m)
    bar.parent = root
    cloth = banner_cloth(scale=s)
    cloth.parent = root
    cloth.location = (0, -0.07, 41 / 16 * s)
    objs += [bar, cloth]
    return Prop(name, root, objs)


# ------------------------------------------------------------------ door that can break
class Door(Prop):
    def open(self, f, frames=4, angle=90.0, closed_from=None):
        """Swing the door open on its hinge, reaching `angle` at f (from closed `frames` earlier)."""
        h = self.hinge
        h.rotation_euler = (0, 0, 0)
        h.keyframe_insert('rotation_euler', frame=closed_from if closed_from is not None else f - frames)
        h.rotation_euler = (0, 0, math.radians(angle))
        h.keyframe_insert('rotation_euler', frame=f)
        return self

    def close(self, f, frames=3):
        """Slam shut, reaching closed at f."""
        h = self.hinge
        h.keyframe_insert('rotation_euler', frame=f - frames)
        h.rotation_euler = (0, 0, 0)
        h.keyframe_insert('rotation_euler', frame=f)
        return self

    def chop(self, f0, f1, cam=None):
        """Vindicator chopping: vanilla destroy_stage_0..9 crack decals grow on both faces from f0 to f1, with a
        shudder on each hit; then break_(f1)."""
        hits = 5
        for i in range(hits):
            ff = f0 + int((f1 - f0) * i / hits)
            self.hinge.rotation_euler = (0, 0, 0)
            self.hinge.keyframe_insert('rotation_euler', frame=ff)
            self.hinge.rotation_euler = (0, 0, math.radians(-4))
            self.hinge.keyframe_insert('rotation_euler', frame=ff + 1)
            self.hinge.rotation_euler = (0, 0, 0)
            self.hinge.keyframe_insert('rotation_euler', frame=ff + 3)
        for st in range(10):
            fa = f0 + int((f1 - f0) * st / 10)
            fb = f0 + int((f1 - f0) * (st + 1) / 10)
            for dec in self._decals(st):
                fx.show([dec], fa, fb)
        if cam is not None:
            self.break_(f1, cam)
        return self

    def _decals(self, st):
        m = fx._tex_mat(f'destroy_{st}', f'block/destroy_stage_{st}', blend=True)
        out = []
        for side in (-1, 1):
            bpy.ops.mesh.primitive_plane_add(size=1)
            d = bpy.context.object
            d.name = f'door_crack{st}'
            d.scale = (1, 2, 1)
            d.rotation_euler = (math.radians(90), 0, 0)
            d.location = (0.5, side * (3 / 32 + 0.004) + 3 / 32 * 0, 1.0)
            d.data.materials.append(m)
            d.parent = self.hinge
            d.visible_shadow = False
            out.append(d)
        return out

    def break_(self, f, cam, wood='oak_planks'):
        """The door vanishes at f with vanilla block-break chips and a dust puff."""
        fx.show(self.panel, None, f)
        p = self.root.matrix_world @ Vector((0, 0, 1.0))
        fx.block_break(cam, p, wood, f, n=26, spread=1.6, frames=24, ground=self.root.matrix_world.translation.z)
        fx.block_break(cam, p + Vector((0, 0, 0.6)), wood, f, n=14, spread=1.2, frames=22,
                       ground=self.root.matrix_world.translation.z, seed=5)
        fx.dust(cam, self.root.matrix_world.translation, f, n=6, size=0.9, radius=0.9, frames=30)
        return self


def door(wood='oak', hinge='left'):
    """Two-block vanilla door in a 1-wide doorway, closed, facing -y (MC north). Root at the bottom centre of the
    doorway; the panel swings on a hinge Empty at the doorway edge. door.open(f) / close(f) / chop(f0, f1, cam) /
    break_(f, cam)."""
    bn = f'{wood}_door'
    pr = dict(facing='south', half='lower', hinge=hinge, open='false', powered='false')
    pu = dict(pr, half='upper')
    p = block(bn, pr, name='door', cells=[(0, 1, 0, bn, pu)])
    hx = -0.5 if hinge == 'left' else 0.5
    h = _root('door_hinge')
    h.parent = p.root
    h.location = (hx, 0, 0)
    for o in p.objs:
        o.parent = h
        o.matrix_parent_inverse = Matrix.Translation(-Vector((0.5, -0.5, 0.0)) - Vector((hx, 0, 0)))
    d = Door(p.name, p.root, p.objs)
    d.hinge, d.panel = h, p.objs
    return d


def free_door(cell, hinge='left', name='set_door', mesh_filter='door'):
    """Cut one set door (both halves, merged into the set's door meshes) out into its own swingable Door.
    cell: MC (x, y, z) of the door's LOWER block. The faces inside that 1x2x1 cell are separated (not deleted)
    into a new object, so the set's exact texture/lighting stays; it is parented to a hinge Empty on the slab's
    vertical edge. hinge: 'left' | 'right' = the low | high end of the slab's long horizontal axis (flip if the
    door swings the wrong way) or an explicit Blender (x, y). Returns a Door (open/close/chop/break_ work; the
    hinge's open angle sign may need angle=-90 for doors that open the other way), or None if nothing was found."""
    x, y, z = cell
    a, b = S.mc(x - 0.02, y - 0.02, z + 1.02), S.mc(x + 1.02, y + 2.02, z - 0.02)
    lo = Vector((min(a.x, b.x), min(a.y, b.y), min(a.z, b.z)))
    hi = Vector((max(a.x, b.x), max(a.y, b.y), max(a.z, b.z)))

    def inside(mw, fc):
        c = mw @ fc.calc_center_median()
        return all(lo[i] <= c[i] <= hi[i] for i in range(3))

    panels, pts = [], []
    for ob in list(bpy.data.objects):
        if ob.type != 'MESH' or mesh_filter not in ob.name or 'trapdoor' in ob.name or ob.name.startswith(name):
            continue
        mw = ob.matrix_world.copy()
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        if not any(inside(mw, fc) for fc in bm.faces):
            bm.free()
            continue
        # the copy keeps every layer (uv, 'tint' colour, materials): keep only the cut faces in it
        cut = bmesh.new()
        cut.from_mesh(ob.data)
        bmesh.ops.delete(cut, geom=[fc for fc in cut.faces if not inside(mw, fc)], context='FACES')
        bmesh.ops.transform(cut, matrix=mw, verts=cut.verts)
        pts += [v.co.copy() for v in cut.verts]
        me = ob.data.copy()
        me.name = name
        cut.to_mesh(me)
        cut.free()
        bmesh.ops.delete(bm, geom=[fc for fc in bm.faces if inside(mw, fc)], context='FACES')
        bm.to_mesh(ob.data)
        bm.free()
        pn = bpy.data.objects.new(name, me)
        for c in ob.users_collection:
            c.objects.link(pn)
        panels.append(pn)
    if not panels:
        return None
    bl = Vector((min(v.x for v in pts), min(v.y for v in pts), min(v.z for v in pts)))
    bh = Vector((max(v.x for v in pts), max(v.y for v in pts), max(v.z for v in pts)))
    ext = bh - bl
    along_x = ext.x >= ext.y                      # the slab's long horizontal axis
    if isinstance(hinge, str):
        if along_x:
            hp = Vector((bl.x if hinge == 'left' else bh.x, (bl.y + bh.y) / 2, bl.z))
        else:
            hp = Vector(((bl.x + bh.x) / 2, bl.y if hinge == 'left' else bh.y, bl.z))
    else:
        hp = Vector((hinge[0], hinge[1], bl.z))
    centre = Vector(((bl.x + bh.x) / 2, (bl.y + bh.y) / 2, bl.z))
    root = _root(name + '_root', centre)
    h = _root(name + '_hinge')
    h.parent = root
    h.location = hp - centre
    for pn in panels:
        pn.data.transform(Matrix.Translation(-hp))
        pn.parent = h
    d = Door(name, root, panels)
    d.hinge, d.panel = h, panels
    return d


# ------------------------------------------------------------------ thrown / dropped items
def item_pop(name, start, f0, land=None, flight=14, height=1.2, frames=90, spin=3.0, size=None, ground=None,
             f_off=None, rng=None):
    """An item entity: thrown from `start` at f0 on a ballistic arc to `land` (Blender points) over `flight` frames
    (peak `height` m above the higher end), then the vanilla bob (+-0.05 m, 1.5 s) and slow spin until f0+frames.
    land=None drops it at a random spot ~0.8 m away. f_off hides it (picked up / caught). Returns the object."""
    rng = rng or random.Random(hash(name) & 0xffff)
    ob = item(name, size=(size or SIZES.get(name, 0.5)) * 0.7)
    p0 = Vector(start)
    if land is None:
        a = rng.uniform(0, 6.28)
        land = p0 + Vector((math.cos(a) * 0.8, math.sin(a) * 0.8, 0))
        land.z = p0.z if ground is None else ground
    p1 = Vector(land) + Vector((0, 0, 0.18))
    top = max(p0.z, p1.z) + height
    for i in range(0, frames + 1):
        f = f0 + i
        if i <= flight:
            t = i / flight
            q = p0.lerp(p1, t)
            # parabola through p0.z -> top -> p1.z
            a, c = p0.z, p1.z
            q.z = (1 - t) ** 2 * a + 2 * (1 - t) * t * (2 * top - 0.5 * (a + c)) + t * t * c
            rot = t * spin * 2
        else:
            ts = (i - flight) / 30
            q = p1 + Vector((0, 0, 0.05 * math.sin(ts * 4.2)))
            rot = flight / 30 * spin * 2 + ts * 1.2
        if i % 2 == 0 or i == flight or i == frames:
            ob.location = q
            ob.rotation_euler = (0, 0, rot)
            ob.keyframe_insert('location', frame=f)
            ob.keyframe_insert('rotation_euler', frame=f)
    fx.show([ob], f0, f_off)
    return ob
