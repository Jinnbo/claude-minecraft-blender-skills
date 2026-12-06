"""Compose vanilla villager skins (base + biome type + profession) into cache/skins/*.png (Mojang-derived, gitignored)."""
import os
from PIL import Image
V = os.environ.get('MC_ASSETS', os.path.expanduser('~/minecraft-assets')) + '/jar/assets/minecraft/textures/entity/villager/'
OUT = os.path.join(os.path.dirname(__file__), '..', 'cache', 'skins')
os.makedirs(OUT, exist_ok=True)
def comp(name, layers):
    im = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
    for l in layers:
        im = Image.alpha_composite(im, Image.open(V + l).convert('RGBA'))
    im.save(f'{OUT}/{name}.png')
for prof in ['farmer', 'cleric', 'librarian', 'armorer', 'butcher', 'fisherman', 'shepherd', 'mason', 'toolsmith', 'nitwit', 'cartographer', 'fletcher', 'leatherworker', 'weaponsmith']:
    comp(prof, ['villager.png', 'type/plains.png', f'profession/{prof}.png'])
comp('plain', ['villager.png', 'type/plains.png'])
for t in ['plains', 'desert', 'savanna', 'taiga', 'snow']:
    comp(f'baby_{t}', ['villager.png', f'type/{t}.png'])
print(sorted(os.listdir(OUT)))
