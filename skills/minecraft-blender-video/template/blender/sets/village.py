"""A plains village built from the game's own structures: one street, a square with a well and bell, farms, trees."""
import random

from mc import sets, world

H = 'village/plains/houses/plains_'
EAST = [('medium_house_1', -38), ('small_house_3', -24), ('small_house_4', -3), ('temple_3', 9), ('weaponsmith_1', 38)]
WEST = [('library_1', -36), ('medium_house_2', -21), ('armorer_house_1', -7), ('small_house_5', 4),
        ('small_house_7', 36), ('fletcher_house_1', 44)]


def build(w):
    rng = random.Random(4)
    world.terrain(w, -80, 80, -80, 80, flat_r=48)
    w.fill(-1, 1, 0, 0, -46, 46, 'dirt_path')
    doors = {}
    for rows, x, face in ((EAST, 2, 'west'), (WEST, -2, 'east')):
        for name, z in rows:
            w.place_entrance(H + name, (x, 0, z), face)      # doorstep at (x, 0, z), facing the street
            doors[name] = [x + 0.5, 1, z + 0.5]
    w.place('village/plains/town_centers/plains_meeting_point_1', (-4, 0, 20), air=False)
    sets.farm_rows(w, -20, 19, rng=rng)
    sets.farm_rows(w, 12, 19, crop='carrots', rng=rng)
    sets.hay(w, 8, 31)
    for z in range(-44, 46, 8):
        for x in (-3, 3):
            sets.lantern_post(w, x, z)
    for x, z in ((-7, 18), (8, 18), (-7, 30), (7, 33)):
        sets.lantern_post(w, x, z)
    for _ in range(150):
        x, z = rng.randint(-76, 76), rng.randint(-76, 76)
        if abs(x) < 26 and abs(z) < 52:
            continue
        y = w.top(x, z)
        if w.get(x, y, z)[0] == 'grass_block':
            world.oak(w, x, y + 1, z, h=rng.choice([4, 5, 6]), rng=rng)
    world.scatter_plants(w, -80, 80, -80, 80, density=0.14, rng=rng, avoid=[(-2, 2, -46, 46), (-4, 5, 20, 29)])
    bell = next(k for k, v in w.b.items() if v[0] == 'bell')
    return dict(square=[0.5, 1, 24.5], street=[0.5, 1, 0.5], bell=list(bell), doors=doors)
