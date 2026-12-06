"""Three example shots that show different kinds of video: a character walk, an action beat, a build time-lapse.
Each shot is a function NAME(ctx); run.py finds it by name. `lineup` is a test shot of the available characters."""
from mc import cast as C, fx, rigs, shot as S
from shots import kit as K
from shots.kit import M, at, off


def s01(ctx):
    """Steve walks up the village street at sunset; the camera tracks back with him."""
    N = ctx['N']
    K.open(ctx, look='sunset', set='village')
    a, b = (0.5, 1, 4.0), (0.5, 1, 9.0)
    cam = K.cam([(0, (1.4, 2.4, 7.4), (0.5, 2.0, 4.0)), (N - 1, (1.4, 2.4, 12.4), (0.5, 2.0, 9.0))], lens=35,
                interp='LINEAR')
    st = C.steve(M(a), K.yaw_to(a, b), 0, item='sword')
    C.walk(st, [M(a), M(b)], 0, N)
    K.chickens([(-1.5, 2.0), (2.4, 0.5)], N)
    K.hero_light(st, cam, height=1.8)
    K.check_cam(cam, [0, N // 2, N - 1])


def s02(ctx):
    """A creeper walks up behind Steve at noon and explodes."""
    N = ctx['N']
    K.open(ctx, look='day', set='meadow')
    me, boom = (0.5, 1, 1.5), at(N, 0.6)
    cam = K.cam([(0, (1.5, 2.3, 5.6), (0.0, 2.0, 0.5)), (N - 1, (1.3, 2.3, 5.3), (0.0, 2.0, 0.5))], lens=35)
    st = C.steve(M(me), K.yaw_to(me, (1.5, 1, 5.6)), 0)
    cr = rigs.creeper()
    path = [(-3.2, 1, -3.5), (-0.9, 1, 0.2)]
    rigs.path_walk(cr, [M(p) for p in path], 0, boom - 6)
    C.look_at(st, M(off(path[1], 0, 1.4, 0)), boom - 2, frames=8)
    fx.show(cr.objs, None, boom)
    fx.explosion(cam, M(off(path[1], 0, 0.8, 0)), boom)
    C.hurt(st, boom)
    K.check_cam(cam, [0, N - 1])


def s03(ctx):
    """A hut builds itself block by block at sunset: floor, walls, roof, then a torch."""
    N = ctx['N']
    K.open(ctx, look='sunset', set='meadow')
    cells = [(x, 1 + y, z, 'oak_planks' if 0 < abs(x) < 2 or abs(z) < 2 and abs(x) == 2 else 'oak_log')
             for y in range(3) for x in range(-2, 3) for z in range(-2, 3)
             if max(abs(x), abs(z)) == 2 and not (x == 0 and z == 2 and y < 2)]
    cells += [(x, 4, z, 'cobblestone') for x in range(-2, 3) for z in range(-2, 3)]
    last = at(N, 0.75)
    for i, (x, y, z, b) in enumerate(cells):
        K.place_block((x, y, z), b, 1 + i * last // len(cells), dict(axis='y') if b == 'oak_log' else None, name=f'b{i}')
    K.place_torch((1, 2, 3), 'south', last + 4, energy=40)
    cam = K.cam([(0, (4.6, 3.2, 9.4), (0.5, 2.6, 0.5)), (N - 1, (3.4, 3.0, 9.8), (0.5, 2.6, 0.5))], lens=34)
    K.check_cam(cam, [0, N - 1], posts=False)


def lineup(ctx):
    """The cast in a row: check that the rigs and skins load (best in a landscape project)."""
    K.open(ctx, look='day', set='meadow')
    mk = [lambda p: C.steve(p, 0, 0, item='sword'), lambda p: C.steve(p, skin='alex'), lambda p: C.villager('farmer', p), lambda p: C.villager('kid', p),
          lambda p: C.iron_golem(p), lambda p: C.pillager(p), lambda p: C.vindicator(p), lambda p: C.evoker(p),
          lambda p: rigs.creeper().at(p, 0)]
    for i, f in enumerate(mk):
        f(M((-7.1 + 1.85 * i, 1, 0.5)))
    K.cam([(0, (0.2, 2.4, 13.5), (0.2, 2.2, 0.5))], lens=29, fstop=8)
