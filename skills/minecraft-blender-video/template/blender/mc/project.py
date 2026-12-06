"""Project settings from template/project.json: output size and the default set. Frame rate is fixed at 30 fps,
because the acting, physics and FX helpers are timed for it (retime in your editor if you need another rate)."""
import json
import os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))          # blender/
CFG = json.load(open(os.path.join(HERE, '..', 'project.json')))
WIDTH, HEIGHT = int(CFG.get('width', 1920)), int(CFG.get('height', 1080))
SET = CFG.get('set', 'village')
FPS = 30


def set_blend(name):
    return f'{HERE}/cache/{name}.blend'


def set_places(name):
    return f'{HERE}/cache/{name}.json'
