# PASTEL PROTOCOL

A short Source-flavoured FPS for **Godot 4.8 (Forward+)**. Every model and animation is built
procedurally in **Blender** (`blender/build_assets.py` -> `.glb`). Made for Sven: bunny-hop
movement, tactile crate-and-plate puzzles, a semi-realistic PBR look (SDFGI, volumetric fog,
SSAO, SSR, glow) in a Catppuccin Mocha Pink palette.

## Run it
1. Open the folder in Godot 4.8 and let it import (first open only).
2. Press F5.

The `.glb` and `.wav` files are already generated and included.

## Controls
| Key | Action |
|---|---|
| WASD | move |
| SPACE | jump (hold = auto-bhop, **B** toggles) |
| mouse in the air + A/D | air-strafe to build speed |
| CTRL / C | crouch |
| SHIFT | walk |
| LMB / R | fire / reload |
| F | inspect the weapon |
| 1 / 2 / 3 / mouse wheel | pistol / shotgun / portal device |
| LMB / RMB (portal device) | blue / orange portal |
| Q | close both portals |
| E | use / pick up crate (LMB while carrying = throw) |
| - / = | sensitivity |
| ESC | pause |

## The level
1. **BOOT**: Sven's desk (ultrawide, stack of Thai tea cans), jump steps.
2. **PUZZLE**: two pressure plates, two crates. Stand on one, put a crate on the other. Daemons watch.
3. **ARENA**: five daemons around pillars. Clear them to unlock the door.
4. **THE HEAP**: gap course over a pink sea (3-4.2 m gaps, so you need hop speed). Press the terminal.

Checkpoints save automatically. The pink sea teleports you back (costs 10 HP, never kills).
Pickups: Thai tea can = health, wrapped candy = ammo.

## Blender pipeline
`blender/build_assets.py` builds, rigs, animates and exports:

| model | animations |
|---|---|
| `weapon.glb` (pistol + hand + cardigan sleeve + heart charm) | idle, idle_empty, draw, fire, fire_last (slide locks back), dry, reload, reload_empty (slide release), inspect. Full PBR: brushed-steel slide, anodised frame, stippled grips, knit sleeve (albedo + ORM + normal maps from `blender/textures.py`) |
| `shotgun.glb` (SYSCALL-12 pump shotgun, same cardigan sleeves) | idle, draw, fire, pump, dry, reload_start, reload_shell (one per shell), reload_end, inspect |
| `portal_gun.glb` (ASHPD-7 portal device) | idle, draw, fire, inspect |
| `player.glb` (Sven's full body: cardigan, thigh-highs, horns, tail) | idle, walk, run, crouch, crouch_walk, air |
| `drone.glb` (the Daemon: imp-drone with bat wings and heart-tipped tail) | idle, attack, hit, die. PBR: painted panelled shell, gunmetal hull, lacquered horns, veined wing membranes |
| `door.glb` | open, close |
| `plate.glb` | down, up |
| `button.glb` | press |
| `crate.glb`, `tea_can.glb`, `candy.glb` | static |

Rebuild with `tools/build_assets.sh` (real Blender 4.2+ or `pip install bpy`).
Audio is synthesised by `tools/gen_audio.py` (stdlib only).
Previews of the Blender output are in `docs/previews/`.

## Shaders (`assets/shaders/`)
`sea` (animated waves, veins, foam), `door_shield` (hex energy field that fades on open),
`dissolve` (enemy death), `muzzle_flash` (billboard starburst), `orb` (enemy projectile),
`wall_pulse` (rings of light rippling out from the player), `screen` (terminal text),
`post` (aberration, vignette, hurt, grade, speed blur, grain), `flash` (hit flash).

## Portals
Equip the portal device (**3**), fire a blue portal with LMB and an orange one with RMB onto any flat
wall, floor or ceiling. Each portal shows a live view through the other (a second camera per portal,
`scripts/portal_manager.gd`, `assets/shaders/portal.gdshader`). The player and crates fall/walk through
with their momentum and look direction rotated into the exit portal. The level is static CSG, so while a
body is inside a portal's capture zone its collision with the level is switched off (and gravity paused
for wall portals) until it has left it. You can see your own body through a portal (it is hidden from your own camera). Known limits: you can't see portals through portals, and
enemies / projectiles don't use them.

## Viewmodel lighting
The viewmodel renders in its own world, so `weapon.gd` samples the level's nearby `OmniLight3D`s each
frame and feeds their colour and direction into the viewmodel's ambient and key light.

## Code map
`game.gd` (autoload: input, audio, stats) / `player.gd` (Source-style movement) / `weapon.gd`
(viewmodel in its own SubViewport, hitscan, decals) / `enemy.gd` + `projectile.gd` /
`level.gd` (builds the whole level) / `door.gd`, `pressure_plate.gd`, `crate.gd`,
`terminal.gd`, `pickup.gd` / `hud.gd` + `assets/shaders/post.gdshader`.

## Tuning
Movement lives in `@export` vars on `player.gd` (`max_speed`, `air_accel`, `air_cap`,
`friction`, `jump_velocity`). If the gap course feels too hard or easy, edit the platform list
in `level.gd` (`_build_world`, "ROOM 4"). If the framerate is low, turn off SDFGI,
volumetric fog or SSR in `level.gd` (`_make_environment`).

## Status
Written without access to a Godot binary: the GDScript passes a syntax parse (gdtoolkit) but has
**not been run in the engine**, so expect a few first-run fixes. The Blender assets were built
and inspected for real.
