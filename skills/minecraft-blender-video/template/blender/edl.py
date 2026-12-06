"""Edit list: which shot plays when. Each shot runs until the next one starts. Times are in seconds.

Run `python3 blender/edl.py` after every change: it writes edl.json and plates.json (frames to render per shot) next
to project.json. Shots that reuse one framing can share a plate: name it as the 4th field.
"""
import json
import os

FPS = 30
HANDLE = 3                     # spare frames rendered after each shot, for trimming
END = 7.5                      # total length
# (shot id, start, what happens[, plate])
EDL = [
    ('s01', 0.0, 'Steve walks up the village street at sunset.'),
    ('s02', 2.5, 'A creeper walks up behind Steve in a meadow at noon and explodes.'),
    ('s03', 5.0, 'A small hut builds itself block by block in the meadow at sunset.'),
]


def shots():
    out = []
    for i, e in enumerate(EDL):
        a, b = round(e[1] * FPS), round((EDL[i + 1][1] if i + 1 < len(EDL) else END) * FPS)
        out.append(dict(id=e[0], start=a, end=b, frames=b - a + HANDLE, desc=e[2], plate=e[3] if len(e) > 3 else e[0]))
    return out


def plates():
    """plate id -> frames to render (its longest user)."""
    p = {}
    for s in shots():
        p[s['plate']] = max(p.get(s['plate'], 0), s['frames'])
    return p


if __name__ == '__main__':
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
    json.dump(shots(), open(f'{root}/edl.json', 'w'), indent=1)
    json.dump(plates(), open(f'{root}/plates.json', 'w'), indent=1)
    print(len(EDL), 'shots,', sum(plates().values()), 'frames to render,', END, 's')
