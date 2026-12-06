"""Small labelled contact sheet: python3 tools/contact_sheet.py DIR OUT.jpg [shot ...]  (rows = shots, cols = frames)."""
import os, sys
from PIL import Image, ImageDraw
d, out, shots = sys.argv[1], sys.argv[2], sys.argv[3:]
shots = shots or sorted(x for x in os.listdir(d) if os.path.isdir(os.path.join(d, x)))
W = 150
rows = []
for s in shots:
    fs = sorted(f for f in os.listdir(os.path.join(d, s)) if f.endswith('.jpg'))
    ims = [Image.open(os.path.join(d, s, f)).convert('RGB') for f in fs]
    ims = [im.resize((W, int(im.height * W / im.width))) for im in ims]
    rows.append((s, ims))
H = max(im.height for _, ims in rows for im in ims)
cols = max(len(ims) for _, ims in rows)
sheet = Image.new('RGB', (cols * (W + 4), len(rows) * (H + 4)), (20, 20, 20))
dr = ImageDraw.Draw(sheet)
for r, (s, ims) in enumerate(rows):
    for c, im in enumerate(ims):
        sheet.paste(im, (c * (W + 4), r * (H + 4)))
    dr.text((3, r * (H + 4) + 3), s, fill=(255, 255, 0))
sheet.save(out, quality=80)
print(out, sheet.size)
