"""A small open meadow with trees: the simplest set, and a good base for your own. Copy this file to start one."""
import random

from mc import sets, world


def build(w):
    rng = random.Random(7)
    world.terrain(w, -64, 64, -64, 64, flat_r=26)
    for _ in range(90):
        x, z = rng.randint(-60, 60), rng.randint(-60, 60)
        if max(abs(x), abs(z)) < 13:            # keep the middle clear for the action
            continue
        y = w.top(x, z)
        if w.get(x, y, z)[0] == 'grass_block':
            if rng.random() < 0.3:
                sets.birch(w, x, y + 1, z, rng)
            else:
                world.oak(w, x, y + 1, z, h=rng.choice([4, 5, 6]), rng=rng)
    world.scatter_plants(w, -64, 64, -64, 64, density=0.14, rng=rng, avoid=[(-9, 9, -6, 15)])
    return dict(centre=[0.5, 1, 0.5])
