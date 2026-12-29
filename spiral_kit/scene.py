"""Turns the kit's plain data into Blender meshes, objects and collections."""

from __future__ import annotations

import bmesh
import bpy
from mathutils import Matrix

from .core import geometry, layout
from .core.settings import Settings

KIT = "Spiral Kit"
PIECES = "Spiral Kit Pieces"
LODS = "Spiral Kit LODs"
COLLISION = "Spiral Kit Collision"
ASSEMBLY = "Spiral Kit Assembly"
PARTS = (PIECES, LODS, COLLISION, ASSEMBLY)

SETTINGS_KEY = "spiral_kit_settings"  # on the kit's collection
MADE_KEY = "spiral_kit_made"  # on every object this add-on creates
MASK = "EdgeMask"

RING_COLORS = ((0.45, 0.07, 0.03), (0.60, 0.29, 0.04), (0.03, 0.17, 0.20), (0.12, 0.08, 0.25))
WALL_COLOR = (0.38, 0.36, 0.32)


def build_kit(context: bpy.types.Context, settings: Settings) -> bpy.types.Collection:
    """Build the kit, replacing the previous one. Raises ValueError on bad settings."""
    problems = settings.problems()
    if problems:
        raise ValueError("; ".join(problems))

    kit, parts = _collections(context.scene)
    _clear(parts.values())
    kit[SETTINGS_KEY] = settings.to_json()

    meshes = {}
    for piece in layout.pieces(settings):
        for lod in range(settings.lod_count):
            name = piece.name if lod == 0 else f"{piece.name}_LOD{lod}"
            mesh = _to_mesh(name, geometry.build(settings, piece, lod))
            mesh.materials.append(_material(piece))
            _add_object(name, mesh, parts[PIECES if lod == 0 else LODS])
            if lod == 0:
                meshes[piece] = mesh
        for index, points in enumerate(geometry.collision_hulls(settings, piece)):
            # Unreal pairs a mesh with its collision by this name.
            name = f"UCX_{piece.name}_{index:02d}"
            hull = _add_object(name, _to_hull(name, points), parts[COLLISION])
            hull.display_type = "WIRE"

    for index, placement in enumerate(layout.assembly(settings)):
        copy = _add_object(
            f"{placement.piece.name}_at_{index:03d}", meshes[placement.piece], parts[ASSEMBLY]
        )
        copy.matrix_world = Matrix.Translation((0, 0, placement.height)) @ Matrix.Rotation(
            placement.angle, 4, "Z"
        )

    # Every piece sits on the axis, so showing them all at once would be a pile.
    for name, collection in parts.items():
        collection.hide_viewport = collection.hide_render = name != ASSEMBLY
    return kit


def find_kit(scene: bpy.types.Scene) -> bpy.types.Collection | None:
    for collection in scene.collection.children_recursive:
        if SETTINGS_KEY in collection:
            return collection
    return None


def saved_settings(scene: bpy.types.Scene) -> Settings | None:
    kit = find_kit(scene)
    return Settings.from_json(kit[SETTINGS_KEY]) if kit else None


def part(kit: bpy.types.Collection, name: str) -> bpy.types.Collection:
    """One of the kit's sub-collections. Blender may have added a suffix like .001."""
    return next(child for child in kit.children if child.name.split(".")[0] == name)


def _collections(scene):
    kit = find_kit(scene)
    if kit is None:
        kit = bpy.data.collections.new(KIT)
        scene.collection.children.link(kit)
    parts = {}
    for name in PARTS:
        try:
            parts[name] = part(kit, name)
        except StopIteration:
            parts[name] = bpy.data.collections.new(name)
            kit.children.link(parts[name])
    return kit, parts


def _clear(collections) -> None:
    """Delete what a previous build made and leave anything the user added."""
    objects = {obj for coll in collections for obj in coll.objects if MADE_KEY in obj}
    meshes = {obj.data for obj in objects}
    bpy.data.batch_remove(objects)
    bpy.data.batch_remove([mesh for mesh in meshes if mesh.users == 0])


def _add_object(name, mesh, collection) -> bpy.types.Object:
    obj = bpy.data.objects.new(name, mesh)
    obj[MADE_KEY] = True
    collection.objects.link(obj)
    return obj


def _to_mesh(name: str, data: geometry.MeshData) -> bpy.types.Mesh:
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(data.vertices, [], data.faces)

    uvs = [value for face in data.uvs for corner in face for value in corner]
    mesh.uv_layers.new(name="UVMap").uv.foreach_set("vector", uvs)

    colors = [value for face in data.mask for m in face for value in (m, m, m, 1.0)]
    mesh.color_attributes.new(MASK, "BYTE_COLOR", "CORNER").data.foreach_set("color", colors)

    mesh.shade_smooth()
    mesh.set_sharp_from_angle(angle=0.6)  # about 34 degrees: arcs smooth, corners hard
    return mesh


def _to_hull(name: str, points) -> bpy.types.Mesh:
    bm = bmesh.new()
    for point in points:
        bm.verts.new(point)
    bmesh.ops.convex_hull(bm, input=bm.verts)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def _material(piece: layout.Piece) -> bpy.types.Material:
    """A plain colour per ring that shows the wear mask on the edges."""
    wall = piece.kind == layout.WALL
    name = "M_Spiral_Wall" if wall else f"M_Spiral_Ring{piece.ring + 1}"
    material = bpy.data.materials.get(name)
    if material:
        return material

    color = WALL_COLOR if wall else RING_COLORS[piece.ring % len(RING_COLORS)]
    worn = tuple(0.25 + channel * 0.75 for channel in color)
    material = bpy.data.materials.new(name)
    material.diffuse_color = (*color, 1)
    nodes, links = material.node_tree.nodes, material.node_tree.links
    mask = nodes.new("ShaderNodeVertexColor")
    mask.layer_name = MASK
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (*worn, 1)
    ramp.color_ramp.elements[1].color = (*color, 1)
    shader = next(node for node in nodes if node.type == "BSDF_PRINCIPLED")
    shader.inputs["Roughness"].default_value = 0.7
    links.new(mask.outputs["Color"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], shader.inputs["Base Color"])
    return material
