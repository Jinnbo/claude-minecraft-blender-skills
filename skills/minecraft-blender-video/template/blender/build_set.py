"""Mesh a set into cache/<name>.blend + cache/<name>.json (named places).

blender -b --factory-startup --python blender/build_set.py -- [set name]     (default: "set" in project.json)
Sets live in blender/sets/. Lights, glowing windows, water, bells and chests are added automatically."""
import json, math, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy, bmesh
from mathutils import Vector
from mc import env, fx, project, props, sets
from mc.blocks import ASSETS

t = time.time()
argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
NAME = argv[0] if argv else project.SET
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
w, places = sets.load(NAME)
print('blocks', len(w.b), round(time.time() - t, 1))
w.build('set')


def coll(name):
    c = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    if c.name not in sc.collection.children:
        sc.collection.children.link(c)
    return c


def mc(x, y, z):
    return Vector((x, -z, y))


# ------------------------------------------------------------------ materials: sheen, wet ground, emissive tags
SHEEN = ('stone', 'cobble', 'planks', 'log', 'brick', 'andesite', 'stairs', 'terracotta', 'mud')
for m in bpy.data.materials:
    if not m.name.startswith('mc_') or not m.node_tree:
        continue
    b = m.node_tree.nodes.get('Principled BSDF')
    if b is None:
        continue
    tex = m.name[3:]
    if any(k in tex for k in SHEEN) and 'leaves' not in tex:
        b.inputs['Roughness'].default_value = 0.42
        b.inputs['Specular IOR Level'].default_value = 0.5
    m['r0'] = b.inputs['Roughness'].default_value
    m['wettable'] = any(tex.startswith(k) for k in env.WET_TEX)
    if b.inputs['Emission Strength'].default_value > 0 and b.inputs['Emission Color'].is_linked:
        m['e0'] = b.inputs['Emission Strength'].default_value
        m['ekind'] = 'warm'

# ------------------------------------------------------------------ practical lights
lc = coll('set_lights')
LIGHTS, WINDOWS = sets.lights(w), sets.windows(w)
for L in LIGHTS:
    d = bpy.data.lights.new(L['name'], 'POINT')
    d.energy, d.color, d.shadow_soft_size = L['e'], L['color'], 0.08
    d.use_shadow = False
    if hasattr(d, 'use_custom_distance'):
        d.use_custom_distance, d.cutoff_distance = True, L['cutoff']
    ob = bpy.data.objects.new(L['name'], d)
    ob.location = mc(*L['pos'])
    ob['kind'], ob['e0'] = L['kind'], L['e']
    lc.objects.link(ob)

dress = coll('set_dress')


def mesh_obj(name, quads, mat, col=dress):
    """quads: [[4 Blender points], ...] with uv 0..1."""
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.verify()
    for q in quads:
        f = bm.faces.new([bm.verts.new(p) for p in q])
        for loop, uv in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
            loop[uvl].uv = uv
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    return ob


# ------------------------------------------------------------------ glowing windows
wm = bpy.data.materials.new('window_glow')
wm.use_nodes = True
b = wm.node_tree.nodes['Principled BSDF']
b.inputs['Base Color'].default_value = (1.0, 0.6, 0.3, 1)
b.inputs['Emission Color'].default_value = (1.0, 0.58, 0.28, 1)
b.inputs['Emission Strength'].default_value = 3.0
b.inputs['Roughness'].default_value = 1.0
b.inputs['Alpha'].default_value = 0.4             # a glow over the pane, not an opaque card: frame and pane read through
wm.surface_render_method = 'BLENDED'
wm.use_backface_culling = False
wm['e0'], wm['ekind'] = 7.5, 'window'             # alpha scales emission too: 7.5 x 0.4 keeps the old 3.0 glow
quads = []
for win in WINDOWS:
    x, y, z = win['cell']
    a, c = 0.12, 0.88
    if win['axis'] == 'x':          # pane spans z: plane x = const
        quads.append([mc(x + 0.5, y + a, z + a), mc(x + 0.5, y + a, z + c), mc(x + 0.5, y + c, z + c), mc(x + 0.5, y + c, z + a)])
    else:
        quads.append([mc(x + a, y + a, z + 0.5), mc(x + c, y + a, z + 0.5), mc(x + c, y + c, z + 0.5), mc(x + a, y + c, z + 0.5)])
win_ob = mesh_obj('window_glow', quads, wm)
win_ob.visible_shadow = False


# ------------------------------------------------------------------ water glow (vivid vanilla water, not grey stone)
def water_mat(name='water_glow', emit=0.9):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes['Principled BSDF']
    t_ = nt.nodes.new('ShaderNodeTexImage')
    t_.image = bpy.data.images.load(f'{ASSETS}/textures/block/water_still.png', check_existing=True)
    t_.interpolation = 'Closest'
    tc = nt.nodes.new('ShaderNodeTexCoord')
    mp = nt.nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (1, 1 / 32, 1)
    nt.links.new(tc.outputs['UV'], mp.inputs['Vector'])
    nt.links.new(mp.outputs[0], t_.inputs['Vector'])
    mix = nt.nodes.new('ShaderNodeMix')
    mix.data_type = 'RGBA'
    mix.blend_type = 'MULTIPLY'
    mix.inputs['Factor'].default_value = 1.0
    mix.inputs['B'].default_value = (0.12, 0.42, 1.0, 1)
    nt.links.new(t_.outputs['Color'], mix.inputs['A'])
    nt.links.new(mix.outputs['Result'], b.inputs['Base Color'])
    nt.links.new(mix.outputs['Result'], b.inputs['Emission Color'])
    b.inputs['Roughness'].default_value = 0.2
    b.inputs['Alpha'].default_value = 0.9
    b.inputs['Emission Strength'].default_value = emit
    m['e0'], m['ekind'] = emit, 'water'
    m.surface_render_method = 'BLENDED'
    return m


wmat = water_mat()
quads = []
for (x, y, z), (bn, _) in w.b.items():
    if bn == 'water' and w.get(x, y + 1, z) is None:
        h = y + 14 / 16 + 0.006
        quads.append([mc(x, h, z + 1), mc(x + 1, h, z + 1), mc(x + 1, h, z), mc(x, h, z)])
wg = mesh_obj('water_glow', quads, wmat)
wg.visible_shadow = False

# ------------------------------------------------------------------ haze
hz = env.haze(density=0.006, color=(0.9, 0.8, 0.9), size=420, z=30)
hz.name = 'set_haze'
for n in hz.active_material.node_tree.nodes:
    if n.type == 'PRINCIPLED_VOLUME':
        n.name = 'haze'
for c in list(hz.users_collection):
    c.objects.unlink(hz)
dress.objects.link(hz)

# ------------------------------------------------------------------ bells: Empty 'bell_x_y_z' pivots on the bar (K.bell_swing)
for (bx, by, bz), bprops in [(k, v[1]) for k, v in w.b.items() if v[0] == 'bell']:
    BN = f'bell_{bx}_{by}_{bz}'
    img = bpy.data.images.load(f'{ASSETS}/textures/entity/bell/bell_body.png', check_existing=True)
    bmat = bpy.data.materials.new('bell_body')
    bmat.use_nodes = True
    nt = bmat.node_tree
    b = nt.nodes['Principled BSDF']
    t_ = nt.nodes.new('ShaderNodeTexImage'); t_.image = img; t_.interpolation = 'Closest'
    nt.links.new(t_.outputs['Color'], b.inputs['Base Color'])
    b.inputs['Metallic'].default_value = 0.85
    b.inputs['Roughness'].default_value = 0.3
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.verify()

    def box(lo, hi, u, v, wpx, hpx, dpx, T=32):
        """MC block-local pixel box lo..hi (x,y,z) with Java box-UV at texOffs (u, v)."""
        (x0, y0, z0), (x1, y1, z1) = [[c / 16 for c in p] for p in (lo, hi)]
        P = lambda x, y, z: Vector((x - 0.5, -(z - 0.5), y - 14 / 16))      # pivot at the bar (block-local)
        uvr = lambda a, b_, c, d: [(a / T, 1 - d / T), (c / T, 1 - d / T), (c / T, 1 - b_ / T), (a / T, 1 - b_ / T)]
        d_, w_, h_ = dpx, wpx, hpx
        faces = [  # (corners bottom-left, bottom-right, top-right, top-left as seen from outside), uv rect
            ([P(x0, y0, z0), P(x1, y0, z0), P(x1, y1, z0), P(x0, y1, z0)], (u + d_, v + d_, u + d_ + w_, v + d_ + h_)),      # north
            ([P(x1, y0, z1), P(x0, y0, z1), P(x0, y1, z1), P(x1, y1, z1)], (u + 2 * d_ + w_, v + d_, u + 2 * d_ + 2 * w_, v + d_ + h_)),
            ([P(x0, y0, z1), P(x0, y0, z0), P(x0, y1, z0), P(x0, y1, z1)], (u, v + d_, u + d_, v + d_ + h_)),
            ([P(x1, y0, z0), P(x1, y0, z1), P(x1, y1, z1), P(x1, y1, z0)], (u + d_ + w_, v + d_, u + 2 * d_ + w_, v + d_ + h_)),
            ([P(x0, y1, z0), P(x1, y1, z0), P(x1, y1, z1), P(x0, y1, z1)], (u + d_, v, u + d_ + w_, v + d_)),
            ([P(x0, y0, z1), P(x1, y0, z1), P(x1, y0, z0), P(x0, y0, z0)], (u + d_ + w_, v, u + d_ + 2 * w_, v + d_)),
        ]
        for cs, r in faces:
            f = bm.faces.new([bm.verts.new(c) for c in cs])
            for loop, uv in zip(f.loops, uvr(*r)):
                loop[uvl].uv = uv
    box((5, 6, 5), (11, 13, 11), 0, 0, 6, 7, 6)
    box((4, 4, 4), (12, 6, 12), 0, 13, 8, 2, 8)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(BN + '_mesh')
    bm.to_mesh(me); bm.free()
    me.materials.append(bmat)
    piv = bpy.data.objects.new(BN, None)
    dress.objects.link(piv)
    piv.location = mc(bx + 0.5, by + 14 / 16, bz + 0.5)
    f = bprops.get('facing', 'north')
    piv.rotation_euler = (0, 0, 0 if f in ('north', 'south') else math.radians(90))
    mo = bpy.data.objects.new(BN + '_mesh', me)
    dress.objects.link(mo)
    mo.parent = piv

# ------------------------------------------------------------------ chests (vanilla chests are entity models: no block quads)
CH_YAW = {'south': 0, 'west': -90, 'north': 180, 'east': 90}


def chest_entity(x, y, z, facing):
    """Vanilla chest (entity/chest/normal.png): base 14x10x14, lid 14x5x14 on a hinge at the back top edge (Empty
    'chest_x_y_z_lid', rotate local X negative to open), latch 2x4x1. Root Empty 'chest_x_y_z' at the block bottom centre."""
    nm = f'chest_{x}_{y}_{z}'
    root = bpy.data.objects.new(nm, None)
    dress.objects.link(root)
    root.location = mc(x + 0.5, y, z + 0.5)
    root.rotation_euler = (0, 0, math.radians(CH_YAW.get(facing, 0)))
    mat = fx._tex_mat('ent_entity/chest/normal', 'entity/chest/normal')
    base = props.mc_box(nm + '_base', (14, 10, 14), 'entity/chest/normal', (0, 19), (64, 64), mat=mat)
    hinge = bpy.data.objects.new(nm + '_lid', None)
    dress.objects.link(hinge)
    hinge.parent = root
    hinge.location = (0, 7 / 16, 9 / 16)               # back top edge (front faces local -y)
    lid = props.mc_box(nm + '_lidmesh', (14, 5, 14), 'entity/chest/normal', (0, 0), (64, 64), mat=mat,
                       origin_px=(0, -7, 0))
    latch = props.mc_box(nm + '_latch', (2, 4, 1), 'entity/chest/normal', (0, 0), (64, 64), mat=mat,
                         origin_px=(0, -14.5, -2))
    for ob in (base, lid, latch):
        for c in list(ob.users_collection):
            c.objects.unlink(ob)
        dress.objects.link(ob)
    base.parent = root
    lid.parent = hinge
    latch.parent = hinge
    return root, hinge


for (x, y, z), (bn, pr) in list(w.b.items()):
    if bn == 'chest':
        chest_entity(x, y, z, pr.get('facing', 'south'))

env.clouds(height=90, cell=8, radius=300)
os.makedirs(f'{project.HERE}/cache', exist_ok=True)
json.dump(places, open(project.set_places(NAME), 'w'), indent=1)
bpy.ops.wm.save_as_mainfile(filepath=project.set_blend(NAME), compress=True, relative_remap=False)   # absolute texture paths: the project can be copied
print('SET', NAME, 'saved', round(time.time() - t, 1), 's; lights', len(LIGHTS), 'windows', len(WINDOWS), 'places', sorted(places))
