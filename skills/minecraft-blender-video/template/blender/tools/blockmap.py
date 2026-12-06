"""ASCII top-down block map of a set, for placing actors and cameras (no Blender needed).
python3 blender/tools/blockmap.py SET x0 x1 z0 z1 y [y2 ...]      e.g. village -12 12 14 34 1
Legend: '#' solid block   '.' air   '~' water   '*' light block (torch/lantern/campfire/glowstone...)
        '|' fence/wall/bars/pane (thin blocker: check_cam counts it)   '=' carpet/rail/slab/path (walkable thin)
        'o' other non-full block (flowers, grass, beds, crops, props)"""
import os, sys, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    import bpy  # noqa: F401
except ImportError:                     # plain python: sets.py is pure, stub the Blender modules its package imports
    for name in ('bpy', 'bmesh'):
        sys.modules.setdefault(name, types.ModuleType(name))
    if 'mathutils' not in sys.modules:
        m = types.ModuleType('mathutils')
        m.Vector = tuple
        sys.modules['mathutils'] = m
from mc import sets

LIGHTS = ('torch', 'wall_torch', 'lantern', 'soul_lantern', 'campfire', 'glowstone', 'sea_lantern', 'jack_o_lantern',
          'redstone_lamp', 'shroomlight')
THIN = ('_carpet', 'rail', '_slab', 'dirt_path', 'farmland', 'ladder')
BLOCKERS = ('fence', '_wall', 'iron_bars', 'pane', '_door', 'lantern_post')


def ch(w, x, y, z):
    b = w.get(x, y, z)
    if not b:
        return '.'
    n = b[0]
    if n == 'water':
        return '~'
    if n in LIGHTS:
        return '*'
    if any(t in n for t in BLOCKERS) or n.endswith('fence_gate'):
        return '|'
    if any(n.endswith(t) or n == t.strip('_') for t in THIN):
        return '='
    return '#' if sets.solid(w, x, y, z) else 'o'


argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
name, a = argv[0], [int(v) for v in argv[1:]]
x0, x1, z0, z1, ys = a[0], a[1], a[2], a[3], a[4:] or [1]
w, places = sets.load(name)
for y in ys:
    print(f'y={y}  x {x0}..{x1} (cols, last digit), z {z0}..{z1} (rows); feet stand at y=1')
    print('      ' + ''.join(str(abs(x) % 10) for x in range(x0, x1 + 1)))
    for z in range(z0, z1 + 1):
        print(f'{z:5d} ' + ''.join(ch(w, x, y, z) for x in range(x0, x1 + 1)))
print('places', places)
