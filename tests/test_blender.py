"""The add-on running inside Blender (the `bpy` module)."""

import math

import pytest

bpy = pytest.importorskip("bpy")

import spiral_kit  # noqa: E402
from spiral_kit import scene as kit_scene  # noqa: E402
from spiral_kit.core import geometry, layout  # noqa: E402
from spiral_kit.core.settings import Settings  # noqa: E402


@pytest.fixture(autouse=True)
def addon():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    spiral_kit.register()
    yield bpy.context.scene.spiral_kit
    spiral_kit.unregister()


def made(name):
    return list(kit_scene.part(kit_scene.find_kit(bpy.context.scene), name).objects)


def test_panel_defaults_match_the_core(addon):
    # Blender stores 32-bit floats, hence approx.
    got, want = addon.to_settings(), Settings()
    for name in Settings.__dataclass_fields__:
        assert getattr(got, name) == pytest.approx(getattr(want, name))


def test_build_creates_everything(addon):
    assert bpy.ops.spiral_kit.build() == {"FINISHED"}
    settings = addon.to_settings()
    pieces = layout.pieces(settings)
    assert {o.name for o in made(kit_scene.PIECES)} == {p.name for p in pieces}
    assert len(made(kit_scene.LODS)) == len(pieces) * (settings.lod_count - 1)
    assert len(made(kit_scene.ASSEMBLY)) == len(layout.assembly(settings))
    assert {o.name.rpartition("_")[0] for o in made(kit_scene.COLLISION)} == {
        f"UCX_{p.name}" for p in pieces
    }


def test_meshes_are_valid_and_keep_their_data():
    bpy.ops.spiral_kit.build()
    for obj in made(kit_scene.PIECES) + made(kit_scene.LODS):
        mesh = obj.data
        assert not mesh.validate(verbose=True)  # True would mean Blender had to fix it
        assert mesh.uv_layers.active and mesh.color_attributes[kit_scene.MASK]
        assert any(value.vector.length > 0 for value in mesh.uv_layers.active.uv)
        masks = {round(c.color[0], 2) for c in mesh.color_attributes[kit_scene.MASK].data}
        assert masks <= {0.0, 1.0} and 0.0 in masks


def test_assembly_shares_meshes():
    bpy.ops.spiral_kit.build()
    pieces = {o.data for o in made(kit_scene.PIECES)}
    assert {o.data for o in made(kit_scene.ASSEMBLY)} <= pieces


def test_assembly_reaches_the_requested_height(addon):
    addon.wall_height = 0
    addon.surface = "RAMP"
    bpy.ops.spiral_kit.build()
    bpy.context.view_layer.update()
    top = max((o.matrix_world @ v.co).z for o in made(kit_scene.ASSEMBLY) for v in o.data.vertices)
    assert top == pytest.approx(addon.turns * addon.rise_per_turn, abs=1e-4)


def test_hulls_are_convex():
    bpy.ops.spiral_kit.build()
    for obj in made(kit_scene.COLLISION):
        points = [v.co for v in obj.data.vertices]
        for face in obj.data.polygons:
            assert all((p - face.center).dot(face.normal) < 1e-4 for p in points)


def test_rebuilding_replaces_the_kit_but_keeps_user_objects():
    bpy.ops.spiral_kit.build()
    before = (len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.collections))
    mine = bpy.data.objects.new("My Light", None)
    kit_scene.part(kit_scene.find_kit(bpy.context.scene), kit_scene.ASSEMBLY).objects.link(mine)
    bpy.ops.spiral_kit.build()
    assert "My Light" in bpy.data.objects
    after = (len(bpy.data.objects) - 1, len(bpy.data.meshes), len(bpy.data.collections))
    assert after == before


def test_live_update(addon):
    addon.ring_count = 2
    assert kit_scene.find_kit(bpy.context.scene) is None  # nothing is built until asked
    bpy.ops.spiral_kit.build()
    addon.ring_count = 4
    assert any("_R4_" in o.name for o in made(kit_scene.PIECES))
    addon.live = False
    addon.ring_count = 1
    assert any("_R4_" in o.name for o in made(kit_scene.PIECES))


def test_bad_values_keep_the_last_good_kit(addon):
    bpy.ops.spiral_kit.build()
    count = len(made(kit_scene.PIECES))
    addon.segments_per_turn = 97
    assert len(made(kit_scene.PIECES)) == count
    with pytest.raises(RuntimeError, match="multiple of 16"):
        bpy.ops.spiral_kit.build()


def test_settings_come_back_from_the_kit(addon):
    addon.turns, addon.sizes, addon.surface = 3.25, {"8", "32"}, "STEPS"
    bpy.ops.spiral_kit.build()
    built_with = addon.to_settings()
    addon.live = False
    addon.turns, addon.sizes, addon.surface = 1, {"4"}, "RAMP"
    bpy.ops.spiral_kit.load()
    assert addon.to_settings() == built_with
    assert addon.live is False


@pytest.mark.parametrize(("file_format", "suffix"), [("FBX", ".fbx"), ("GLTF", ".glb")])
def test_export_and_import_again(addon, tmp_path, file_format, suffix):
    addon.sizes, addon.ring_count = {"8"}, 1
    bpy.ops.spiral_kit.build()
    settings = addon.to_settings()
    before = {c.name for c in bpy.data.collections}
    assert bpy.ops.spiral_kit.export(directory=str(tmp_path), file_format=file_format) == {"FINISHED"}
    assert {c.name for c in bpy.data.collections} == before

    pieces = layout.pieces(settings)
    expected = {f"{p.name}{lod}{suffix}" for p in pieces for lod in ("", "_LOD1", "_LOD2")}
    assert {f.name for f in tmp_path.iterdir()} == expected

    piece = pieces[0]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    path = str(tmp_path / f"{piece.name}{suffix}")
    if file_format == "FBX":
        bpy.ops.import_scene.fbx(filepath=path)
        hulls = {o.name for o in bpy.data.objects if o.name.startswith("UCX_")}
        count = len(geometry.collision_hulls(settings, piece))
        assert hulls == {f"UCX_{piece.name}_{i:02d}" for i in range(count)}
    else:
        bpy.ops.import_scene.gltf(filepath=path)
        assert not [o for o in bpy.data.objects if o.name.startswith("UCX_")]

    obj = bpy.data.objects[piece.name]
    bpy.context.view_layer.update()
    assert obj.matrix_world.translation.length == pytest.approx(0, abs=1e-5)
    points = [obj.matrix_world @ v.co for v in obj.data.vertices]
    radii = [math.hypot(p.x, p.y) for p in points]
    inner, outer = settings.rings()[0]
    assert (min(radii), max(radii)) == pytest.approx((inner, outer), abs=1e-4)
    top = settings.rise_per_turn / 8
    assert max(p.z for p in points) == pytest.approx(top, abs=1e-4)
    assert obj.data.uv_layers and obj.data.color_attributes


def test_panel_only_shows_properties_that_exist(addon):
    from unittest.mock import MagicMock

    panel = MagicMock(_group=spiral_kit.ui.SPIRALKIT_PT_main._group)
    spiral_kit.ui.SPIRALKIT_PT_main.draw(panel, bpy.context)
    column = panel.layout.column.return_value
    shown = {call.args[1] for call in column.prop.call_args_list}
    shown |= {call.args[1] for call in column.row.return_value.prop.call_args_list}
    assert shown == set(Settings.__dataclass_fields__)
