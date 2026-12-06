"""Flag single-frame render glitches (GPU blackouts/whiteouts): frames whose mean luma jumps vs both neighbours.
Usage: python3 tools/find_glitch_frames.py [thresh]  -> prints 'shot:frame' list."""
import os, sys
from PIL import Image, ImageStat
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'blender', 'frames')
th = float(sys.argv[1]) if len(sys.argv) > 1 else 25
for s in sorted(os.listdir(D)):
    if s.startswith('_'):
        continue
    fs = sorted(os.listdir(f'{D}/{s}'))
    if len(fs) < 3:
        continue
    m = [ImageStat.Stat(Image.open(f'{D}/{s}/{f}').convert('L').resize((54, 96))).mean[0] for f in fs]
    for i in range(len(m)):
        a = m[i - 1] if i else m[i + 1]
        b = m[i + 1] if i + 1 < len(m) else m[i - 1]
        if abs(m[i] - a) > th and abs(m[i] - b) > th and (m[i] - a) * (m[i] - b) > 0:
            print(f'{s}:{i} {m[i]:.0f} vs {a:.0f}/{b:.0f}')
