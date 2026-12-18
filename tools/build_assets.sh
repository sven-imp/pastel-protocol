#!/usr/bin/env bash
# Rebuild every .glb + .wav. Uses real Blender if installed, otherwise the `bpy` pip module.
set -euo pipefail
cd "$(dirname "$0")/.."
if command -v blender >/dev/null 2>&1; then
  blender -b -P blender/build_assets.py -- --out assets/models
else
  python3 blender/build_assets.py --out assets/models   # needs: pip install bpy
fi
python3 tools/gen_audio.py
