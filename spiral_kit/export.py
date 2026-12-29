"""Writes each piece to its own file, with its origin on the spiral's axis."""

from __future__ import annotations

from pathlib import Path

import bpy

from . import scene as kit_scene

FBX = "FBX"
GLTF = "GLTF"


def export_kit(context: bpy.types.Context, folder: Path, file_format: str) -> list[Path]:
    """Export the kit in the scene and return the files written.

    FBX is meant for Unreal: the piece plus its UCX_ collision, and one file per LOD.
    glTF is meant for the web and other viewers: the visible meshes only.
    """
    kit = kit_scene.find_kit(context.scene)
    if kit is None:
        raise ValueError("Build a kit first")
    folder.mkdir(parents=True, exist_ok=True)

    hulls: dict[str, list[bpy.types.Object]] = {}
    for obj in _made_by_kit(kit, kit_scene.COLLISION):
        piece_name = obj.name.removeprefix("UCX_").rpartition("_")[0]
        hulls.setdefault(piece_name, []).append(obj)

    files = []
    for obj in _made_by_kit(kit, kit_scene.PIECES) + _made_by_kit(kit, kit_scene.LODS):
        objects = [obj]
        if file_format == FBX:
            objects += hulls.get(obj.name, [])
        files.append(_export(context, objects, folder / obj.name, file_format))
    return files


def _made_by_kit(kit, part_name) -> list[bpy.types.Object]:
    objects = kit_scene.part(kit, part_name).objects
    return [obj for obj in objects if kit_scene.MADE_KEY in obj]


def _export(context, objects, path: Path, file_format: str) -> Path:
    # The kit's own collections are hidden and hidden objects don't export, so the
    # objects are linked for a moment to a visible collection that holds only them.
    batch = bpy.data.collections.new("Spiral Kit Export")
    context.scene.collection.children.link(batch)
    try:
        for obj in objects:
            batch.objects.link(obj)
        context.view_layer.update()
        if file_format == FBX:
            path = path.with_suffix(".fbx")
            bpy.ops.export_scene.fbx(
                filepath=str(path),
                collection=batch.name,
                object_types={"MESH"},
                mesh_smooth_type="FACE",
                colors_type="LINEAR",  # it is a mask, not a colour
                add_leaf_bones=False,
                bake_anim=False,
            )
        else:
            path = path.with_suffix(".glb")
            bpy.ops.export_scene.gltf(
                filepath=str(path),
                collection=batch.name,
                export_format="GLB",
                export_animations=False,
                export_vertex_color="ACTIVE",
            )
    finally:
        bpy.data.collections.remove(batch)
    return path
