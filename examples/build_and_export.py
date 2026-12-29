"""Build a kit and export it without opening Blender's window.

    pip install bpy
    python examples/build_and_export.py output_folder
"""

import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import spiral_kit  # noqa: E402
from spiral_kit import export, scene  # noqa: E402
from spiral_kit.core.settings import STEPS, Settings  # noqa: E402

settings = Settings(turns=3, surface=STEPS, ring_count=2, sizes=(8, 16))

bpy.ops.wm.read_factory_settings(use_empty=True)
spiral_kit.register()
scene.build_kit(bpy.context, settings)
for path in export.export_kit(bpy.context, Path(sys.argv[1]), export.GLTF):
    print(path)
