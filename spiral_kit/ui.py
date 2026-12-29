"""The panel in the 3D view's sidebar and the buttons on it."""

from __future__ import annotations

from dataclasses import fields
from pathlib import Path

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty

from . import export, scene
from .core import layout
from .core.settings import MIXED, RAMP, SIZES, STEPS, Settings

DEFAULTS = Settings()
# Unreal's default character can't walk up anything steeper than this.
WALKABLE_DEGREES = 44.0


def _live_update(props, context) -> None:
    if props.live and scene.find_kit(context.scene) and not props.to_settings().problems():
        scene.build_kit(context, props.to_settings())


def _length(name: str, field: str, low: float, high: float, tip: str):
    return FloatProperty(
        name=name, description=tip, default=getattr(DEFAULTS, field),
        min=low, soft_max=high, subtype="DISTANCE", update=_live_update,
    )


def _count(name: str, field: str, low: int, high: int, tip: str):
    return IntProperty(
        name=name, description=tip, default=getattr(DEFAULTS, field),
        min=low, max=high, update=_live_update,
    )


class SpiralKitProperties(bpy.types.PropertyGroup):
    """Same names as the fields of core.settings.Settings, so they copy both ways."""

    live: BoolProperty(
        name="Live Update", default=True, description="Rebuild the kit when a value changes"
    )

    inner_radius: _length("Inner Radius", "inner_radius", 0.1, 20, "From the axis to the first ring")
    ring_count: _count("Rings", "ring_count", 1, 8, "Rings side by side")
    ring_width: _length("Ring Width", "ring_width", 0.1, 10, "Width of the first ring")
    ring_growth: FloatProperty(
        name="Ring Growth", default=DEFAULTS.ring_growth, min=0.25, max=4, update=_live_update,
        description="How much wider each ring is than the one inside it",
    )
    ring_gap: _length("Gap", "ring_gap", 0, 1, "Space between rings")
    thickness: _length("Thickness", "thickness", 0.01, 5, "Depth of the floor")

    turns: FloatProperty(
        name="Turns", default=DEFAULTS.turns, min=0.03, max=20, update=_live_update,
        description="Length of the spiral, rounded to the smallest piece",
    )
    rise_per_turn: _length("Rise per Turn", "rise_per_turn", 0, 20, "Height climbed in one turn")
    sizes: EnumProperty(
        name="Piece Sizes",
        description="Lengths to build for every ring, as fractions of a turn",
        items=[(str(size), f"1/{size}", "", 1 << i) for i, size in enumerate(SIZES)],
        options={"ENUM_FLAG"},
        default={str(size) for size in DEFAULTS.sizes},
        update=_live_update,
    )

    surface: EnumProperty(
        name="Surface",
        items=[
            (RAMP, "Ramp", "Smooth ramps on every ring"),
            (STEPS, "Steps", "Steps on every ring"),
            (MIXED, "Mixed", "Steps on the inside ring and ramps on the others"),
        ],
        default=DEFAULTS.surface,
        update=_live_update,
    )
    steps_per_turn: _count("Steps per Turn", "steps_per_turn", 4, 256, "Steps in one full turn")
    wall_height: _length("Wall Height", "wall_height", 0, 5, "Wall on the outside edge. 0 for none")
    wall_width: _length("Wall Width", "wall_width", 0.01, 2, "Width of the outside wall")

    segments_per_turn: _count("Segments", "segments_per_turn", 4, 512, "Segments per turn at LOD0")
    chamfer: _length("Chamfer", "chamfer", 0, 0.5, "Cut on the top edges of ramps and walls")
    edge_band: _length("Edge Mask", "edge_band", 0, 1, "Width of the wear mask on ramp edges")
    tiles_per_metre: FloatProperty(
        name="Tiles per Metre", default=DEFAULTS.tiles_per_metre, min=0.01, soft_max=10,
        update=_live_update, description="Texture repeats per metre",
    )
    lod_count: _count("LODs", "lod_count", 1, 5, "Detail levels, counting the full one")
    collision_error: _length(
        "Collision Error", "collision_error", 0.005, 0.5, "Lower is closer but adds hulls"
    )

    def to_settings(self) -> Settings:
        values = {field.name: getattr(self, field.name) for field in fields(Settings)}
        values["sizes"] = tuple(sorted(int(size) for size in self.sizes))
        return Settings(**values)

    def load(self, settings: Settings) -> None:
        live, self.live = self.live, False  # don't rebuild once per value
        for field in fields(Settings):
            value = getattr(settings, field.name)
            if field.name == "sizes":
                value = {str(size) for size in value}
            setattr(self, field.name, value)
        self.live = live


class SPIRALKIT_OT_build(bpy.types.Operator):
    """Build the pieces, or rebuild them with the current settings"""

    bl_idname = "spiral_kit.build"
    bl_label = "Build Kit"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            scene.build_kit(context, context.scene.spiral_kit.to_settings())
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return {"FINISHED"}


class SPIRALKIT_OT_load(bpy.types.Operator):
    """Put back the settings that the kit in this scene was built with"""

    bl_idname = "spiral_kit.load"
    bl_label = "Load Settings from Kit"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return scene.find_kit(context.scene) is not None

    def execute(self, context):
        context.scene.spiral_kit.load(scene.saved_settings(context.scene))
        return {"FINISHED"}


class SPIRALKIT_OT_export(bpy.types.Operator):
    """Write every piece to its own file. Files with the same name are replaced"""

    bl_idname = "spiral_kit.export"
    bl_label = "Export Pieces"

    directory: bpy.props.StringProperty(subtype="DIR_PATH")
    file_format: EnumProperty(
        name="Format",
        items=[
            (export.FBX, "FBX (Unreal)", "Pieces with UCX_ collision, and one file per LOD"),
            (export.GLTF, "glTF (web)", "Visible meshes only, as .glb"),
        ],
    )

    @classmethod
    def poll(cls, context):
        return scene.find_kit(context.scene) is not None

    def invoke(self, context, _event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        folder = Path(bpy.path.abspath(self.directory))
        files = export.export_kit(context, folder, self.file_format)
        self.report({"INFO"}, f"Exported {len(files)} files to {folder}")
        return {"FINISHED"}


class SPIRALKIT_PT_main(bpy.types.Panel):
    bl_label = "Spiral Kit"
    bl_idname = "SPIRALKIT_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Spiral Kit"

    def draw(self, context):
        props = context.scene.spiral_kit
        settings = props.to_settings()
        problems = settings.problems()
        column = self.layout.column()
        column.use_property_split = True

        self._group(column, props, "Rings", "inner_radius", "ring_count", "ring_width",
                    "ring_growth", "ring_gap", "thickness")
        self._group(column, props, "Spiral", "turns", "rise_per_turn")
        column.row(align=True).prop(props, "sizes")
        self._group(column, props, "Surface", "surface", "steps_per_turn",
                    "wall_height", "wall_width")
        self._group(column, props, "Game", "segments_per_turn", "chamfer", "edge_band",
                    "tiles_per_metre", "lod_count", "collision_error")

        box = self.layout.box()
        if problems:
            for problem in problems:
                box.label(text=problem, icon="ERROR")
        else:
            slope = settings.slope_degrees(settings.inner_radius)
            steep = slope > WALKABLE_DEGREES
            box.label(text=f"Steepest slope: {slope:.1f}°", icon="ERROR" if steep else "CHECKMARK")
            box.label(text=f"Turns after rounding: {layout.actual_turns(settings):g}")
            box.label(text=f"Pieces in the kit: {len(layout.pieces(settings))}")

        self.layout.prop(props, "live")
        button = self.layout.column()
        button.enabled = not problems
        button.operator(SPIRALKIT_OT_build.bl_idname, icon="MOD_SCREW")
        self.layout.operator(SPIRALKIT_OT_load.bl_idname, icon="LOOP_BACK")
        self.layout.operator(SPIRALKIT_OT_export.bl_idname, icon="EXPORT")

    @staticmethod
    def _group(column, props, title, *names):
        column.separator()
        column.label(text=title)
        for name in names:
            column.prop(props, name)


CLASSES = (
    SpiralKitProperties,
    SPIRALKIT_OT_build,
    SPIRALKIT_OT_load,
    SPIRALKIT_OT_export,
    SPIRALKIT_PT_main,
)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.spiral_kit = PointerProperty(type=SpiralKitProperties)


def unregister() -> None:
    del bpy.types.Scene.spiral_kit
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
