"""Geometry and layout, without Blender."""

import math
from collections import Counter
from dataclasses import replace

import pytest

from spiral_kit.core import geometry, layout
from spiral_kit.core.settings import MIXED, RAMP, STEPS, Settings

DEFAULT = Settings()
VARIANTS = {
    "default": DEFAULT,
    "all steps": replace(DEFAULT, surface=STEPS),
    "all ramps": replace(DEFAULT, surface=RAMP),
    "no chamfer": replace(DEFAULT, chamfer=0.0),
    "no mask": replace(DEFAULT, edge_band=0.0),
    "no chamfer or mask": replace(DEFAULT, chamfer=0.0, edge_band=0.0),
    "flat": replace(DEFAULT, rise_per_turn=0.0, turns=1.0, surface=RAMP),
    "tiny pieces": replace(DEFAULT, sizes=(32,)),
    "one step per segment": replace(DEFAULT, surface=STEPS, steps_per_turn=96, sizes=(4, 8, 16, 32)),
    "touching rings": replace(DEFAULT, ring_gap=0.0, ring_growth=0.8),
}


def _every_mesh():
    for label, settings in VARIANTS.items():
        for piece in layout.pieces(settings):
            for lod in range(settings.lod_count):
                yield pytest.param(settings, piece, lod, id=f"{label}-{piece.name}-{lod}")


EVERY_MESH = list(_every_mesh())


def volume(vertices, faces):
    """Positive when the faces point outwards."""
    total = 0.0
    for face in faces:
        ax, ay, az = vertices[face[0]]
        for b, c in zip(face[1:], face[2:], strict=False):
            bx, by, bz = vertices[b]
            cx, cy, cz = vertices[c]
            total += ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx)
    return total / 6


def place(point, angle, height):
    x, y, z = point
    return (
        x * math.cos(angle) - y * math.sin(angle),
        x * math.sin(angle) + y * math.cos(angle),
        z + height,
    )


@pytest.mark.parametrize("settings", VARIANTS.values(), ids=VARIANTS.keys())
def test_variants_are_valid(settings):
    assert settings.problems() == []


@pytest.mark.parametrize(("settings", "piece", "lod"), EVERY_MESH)
def test_mesh_is_closed_and_faces_out(settings, piece, lod):
    mesh = geometry.build(settings, piece, lod)
    edges = Counter()
    for face in mesh.faces:
        assert len(set(face)) == len(face) >= 3
        edges.update(zip(face, face[1:] + face[:1], strict=True))
    # In a closed mesh every edge is used once in each direction.
    assert set(edges.values()) == {1}
    assert all((b, a) in edges for a, b in edges)
    assert volume(mesh.vertices, mesh.faces) > 0
    assert {i for face in mesh.faces for i in face} == set(range(len(mesh.vertices)))


@pytest.mark.parametrize(("settings", "piece", "lod"), EVERY_MESH)
def test_every_corner_has_uv_and_mask(settings, piece, lod):
    mesh = geometry.build(settings, piece, lod)
    sizes = [len(face) for face in mesh.faces]
    assert [len(uvs) for uvs in mesh.uvs] == sizes
    assert [len(mask) for mask in mesh.mask] == sizes


def test_ramp_volume_matches_the_formula():
    settings = replace(DEFAULT, chamfer=0.0, surface=RAMP, segments_per_turn=4096, sizes=(4,))
    mesh = geometry.build(settings, layout.Piece(RAMP, 0, 4))
    inner, outer = settings.rings()[0]
    expected = math.pi * (outer**2 - inner**2) * settings.thickness / 4
    assert volume(mesh.vertices, mesh.faces) == pytest.approx(expected, rel=1e-3)


@pytest.mark.parametrize("lod", range(3))
@pytest.mark.parametrize("kind", [RAMP, layout.WALL])
def test_end_of_a_piece_meets_the_start_of_the_next(kind, lod):
    ring = DEFAULT.ring_count - 1
    pieces = [layout.Piece(kind, ring, size) for size in DEFAULT.sizes]
    for piece in pieces:
        for following in pieces:
            first, second = (geometry.build(DEFAULT, p, lod) for p in (piece, following))
            row = len(first.faces[-1])  # the end cap uses one full outline
            end = first.vertices[-row:]
            start = [
                place(v, piece.angle, DEFAULT.rise_per_turn / piece.size)
                for v in second.vertices[:row]
            ]
            for a, b in zip(end, start, strict=True):
                assert a == pytest.approx(b, abs=1e-9)


def test_steps_rise_evenly_across_a_joint():
    piece = layout.Piece(STEPS, 0, 8)
    mesh = geometry.build(DEFAULT, piece)
    rise = DEFAULT.rise_per_turn / piece.size
    # Treads are the faces whose corners share one height.
    treads = sorted({
        round(mesh.vertices[f[0]][2], 6)
        for f in mesh.faces
        if len({round(mesh.vertices[i][2], 6) for i in f}) == 1
    })
    heights = treads + [z + rise for z in treads]
    gaps = [b - a for a, b in zip(heights, heights[1:], strict=False)]
    assert len(treads) == DEFAULT.steps_per_turn // piece.size
    assert gaps == pytest.approx([DEFAULT.step_height] * len(gaps), abs=1e-5)


def test_texture_continues_between_the_biggest_pieces():
    for ring in range(DEFAULT.ring_count):
        repeats = geometry.tiles_along(DEFAULT, ring) / min(DEFAULT.sizes)
        assert repeats == int(repeats) >= 1


def test_lods_get_lighter():
    for piece in layout.pieces(DEFAULT):
        counts = [len(geometry.build(DEFAULT, piece, lod).faces) for lod in range(3)]
        assert counts == sorted(counts, reverse=True)
        assert counts[-1] < counts[0]


@pytest.mark.parametrize(
    ("turns", "expected"),
    [(1.0, [4] * 4), (0.375, [4, 8]), (0.4375, [4, 8, 16]), (0.44, [4, 8, 16]), (0.001, [16])],
)
def test_fit_uses_the_biggest_pieces_first(turns, expected):
    assert layout.fit_sizes(replace(DEFAULT, turns=turns)) == expected


def test_assembly_has_no_holes():
    settings = replace(DEFAULT, turns=1.4375)
    ring = [p for p in layout.assembly(settings) if p.piece.ring == 0]
    angle = 0.0
    for placement in ring:
        assert placement.angle == pytest.approx(angle)
        assert placement.height == pytest.approx(angle / math.tau * settings.rise_per_turn)
        angle += placement.piece.angle
    assert angle == pytest.approx(1.4375 * math.tau)


def test_pieces_are_unique():
    names = [piece.name for piece in layout.pieces(DEFAULT)]
    assert len(names) == len(set(names)) == len(DEFAULT.sizes) * (DEFAULT.ring_count + 1)


def test_collision_stays_within_the_allowed_error():
    for piece in layout.pieces(DEFAULT):
        _, outer = DEFAULT.rings()[piece.ring]
        slices = len(geometry.collision_hulls(DEFAULT, piece))
        gap = outer * (1 - math.cos(piece.angle / slices / 2))
        assert gap <= DEFAULT.collision_error + 1e-9


def test_step_collision_touches_the_front_of_every_tread():
    piece = layout.Piece(STEPS, 0, 4)
    hulls = geometry.collision_hulls(DEFAULT, piece)
    first_top = max(point[2] for point in hulls[0][:2])
    last_top = max(point[2] for point in hulls[-1])
    assert first_top == pytest.approx(DEFAULT.step_height)
    assert last_top == pytest.approx(DEFAULT.rise_per_turn / 4 + DEFAULT.step_height)


def test_inside_is_steeper():
    assert DEFAULT.slope_degrees(2) > DEFAULT.slope_degrees(6)
    assert replace(DEFAULT, rise_per_turn=math.tau).slope_degrees(1) == pytest.approx(45)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"ring_width": 0}, "Ring width"),
        ({"ring_gap": -1}, "Ring gap"),
        ({"ring_count": 0}, "ring"),
        ({"sizes": ()}, "piece size"),
        ({"sizes": (3,)}, "piece size"),
        ({"segments_per_turn": 90}, "Segments per turn"),
        ({"steps_per_turn": 20}, "Steps per turn"),
        ({"steps_per_turn": 64}, "multiple of steps"),
        ({"ring_width": 0.2}, "narrowest ring"),
        ({"chamfer": 0.4, "ring_width": 3.0}, "thickness"),
        ({"wall_width": 5}, "Wall width"),
        ({"rise_per_turn": 1.0}, "overlap"),
    ],
)
def test_bad_settings_are_explained(change, message):
    assert any(message in problem for problem in replace(DEFAULT, **change).problems())


def test_settings_survive_a_round_trip():
    settings = replace(DEFAULT, turns=3.25, sizes=(8, 16), surface=MIXED)
    assert Settings.from_json(settings.to_json()) == settings


def test_loading_ignores_unknown_and_fills_missing_settings():
    assert Settings.from_json('{"turns": 3, "from_the_future": 1}') == replace(DEFAULT, turns=3)
