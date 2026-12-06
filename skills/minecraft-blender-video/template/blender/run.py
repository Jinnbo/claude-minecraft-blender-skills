"""Render one shot: blender -b --factory-startup --python blender/run.py -- SHOT [options]
  --frames 0,40,80 | --range a-b   which frames (default: first, middle, last)
  --pct 30 --samples 8             resolution percentage and samples (low for drafts)
  --len 90                         shot length in frames (default: from edl.py, else 60)
  --out DIR                        default blender/frames/SHOT
  --save FILE.blend                save the built shot to open in Blender"""
import importlib, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bpy
import edl
from mc import shot as S

argv = sys.argv[sys.argv.index('--') + 1:]
sid = argv[0]


def opt(k, d=None):
    return argv[argv.index(k) + 1] if k in argv else d


N = int(opt('--len', edl.plates().get(sid, 60)))
fn = None
for m in sorted(os.listdir(f'{HERE}/shots')):
    if m.endswith('.py') and m not in ('kit.py', '__init__.py'):
        fn = fn or getattr(importlib.import_module('shots.' + m[:-3]), sid, None)
if fn is None:
    sys.exit(f'no function {sid}(ctx) in blender/shots/*.py')
fn(dict(N=N, pct=int(opt('--pct', '50')), samples=int(opt('--samples', '24'))))
sc = bpy.context.scene
sc.frame_start, sc.frame_end = 0, N - 1
if opt('--save'):
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(opt('--save')))
out = os.path.abspath(opt('--out', f'{HERE}/frames/{sid}'))
if opt('--range'):
    a, b = map(int, opt('--range').split('-'))
    S.render(out, a, min(b, N - 1))
else:
    frames = [int(x) for x in opt('--frames').split(',')] if opt('--frames') else [0, N // 2, N - 1]
    if max(frames) >= N:
        sys.exit(f'frame {max(frames)} is past the end of {sid} ({N} frames)')
    for f in frames:
        S.render(out, f, f)
