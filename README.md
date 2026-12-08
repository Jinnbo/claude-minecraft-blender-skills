# Claude Minecraft Blender Skill

Make Minecraft videos in Blender by asking Claude Code (or any agent that reads `SKILL.md` files). It uses real game
blocks, structures and skins, animates players and mobs, and renders finished shots. You don't need to open Blender.

![Minecraft shots made with this skill: a story, a night fight, a creeper explosion and a hut building itself](docs/demo.webp)

*Left and middle: a finished story short made with this engine. Right: the example shots included in the template.*

## What you can make

Story shorts, skits, fights, trailers, music videos, build showcases, time-lapses and thumbnails, vertical or landscape.

- *"Make a 20-second trailer for my castle build, at sunset, 16:9."* (save the build with a Structure Block)
- *"Animate my skin fighting three pillagers in a village at night."*
- *"Make a time-lapse of a house building itself."*

## Install

Any agent (Claude Code, Cursor, Codex and others):

```bash
npx skills add Jinnbo/claude-minecraft-blender-skills
```

Or as a Claude Code plugin:

```bash
claude plugin marketplace add Jinnbo/claude-minecraft-blender-skills
claude plugin install minecraft-blender-video@minecraft-blender-skills
```

Or copy `skills/minecraft-blender-video` into `~/.claude/skills/`.

You also need:
- Blender 4.2 LTS, Python 3 with Pillow, and ffmpeg
- your own copy of Minecraft Java Edition, for textures and structures
- the [MCprep](https://github.com/Moo-Ack-Productions/MCprep/releases) release zip, for the character rigs

The skill walks through extracting the game files. None are included here.

## What's inside

```
skills/minecraft-blender-video/
├── SKILL.md         # the workflow
├── references/      # camera and light guide, sets, cast, example frames, an optional story style
└── template/        # copied for each video: engine, two starter sets, example shots, render tools
```

## Licence

Code and docs are [MIT](LICENSE). The example frames show Minecraft content, which belongs to Mojang.

NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT. MCprep and its rigs have their
own licences. Videos you make must follow the [Minecraft Usage Guidelines](https://www.minecraft.net/usage-guidelines).
