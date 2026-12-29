"""Builds each piece as plain lists of vertices and faces.

Every piece starts at angle 0 and height 0, with its origin on the spiral's axis.
Angles grow counter-clockwise seen from above. Faces are wound so that they point out.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .layout import WALL, Piece
from .settings import STEPS, Settings

Vec2 = tuple[float, float]
Vec3 = tuple[float, float, float]

# Below this a full turn stops reading as round, so LODs never go lower.
MIN_SEGMENTS_PER_TURN = 8


@dataclass
class MeshData:
    """UVs and mask have one entry per face corner, in the same order as `faces`."""

    vertices: list[Vec3] = field(default_factory=list)
    faces: list[tuple[int, ...]] = field(default_factory=list)
    uvs: list[list[Vec2]] = field(default_factory=list)
    mask: list[list[float]] = field(default_factory=list)  # 0 on worn edges, 1 elsewhere

    def add_vertex(self, radius: float, angle: float, height: float) -> int:
        self.vertices.append(_on_circle(radius, angle, height))
        return len(self.vertices) - 1

    def add_face(self, corners: list[int], uvs: list[Vec2], mask: list[float]) -> None:
        self.faces.append(tuple(corners))
        self.uvs.append(uvs)
        self.mask.append(mask)


def build(settings: Settings, piece: Piece, lod: int = 0) -> MeshData:
    if piece.kind == STEPS:
        return _build_steps(settings, piece, lod)
    if piece.kind == WALL:
        return _sweep(settings, piece, lod, _wall_profile(settings))
    return _sweep(settings, piece, lod, _ramp_profile(settings, piece.ring))


def segments(settings: Settings, piece: Piece, lod: int) -> int:
    """Subdivisions along the arc. Each LOD halves them.

    Rings share this number, so the edges of neighbouring rings always match.
    """
    full = settings.segments_per_turn // piece.size
    fewest = max(1, math.ceil(MIN_SEGMENTS_PER_TURN / piece.size))
    return min(full, max(fewest, full >> lod))


def tiles_along(settings: Settings, ring: int) -> float:
    """Texture repeats in one full turn of a ring.

    Rounded so that the biggest piece holds a whole number of repeats. The texture
    then continues across the joint when those pieces are placed in a row.
    """
    inner, outer = settings.rings()[ring]
    biggest = min(settings.sizes)
    length = math.tau * (inner + outer) / 2 / biggest
    return max(1, round(length * settings.tiles_per_metre)) * biggest


# --- Ramps and walls: one outline swept along the spiral ---------------------------------

# An outline point is (radius, height, mask). Outlines run counter-clockwise when radius
# points right and height points up.
OutlinePoint = tuple[float, float, float]


def _ramp_profile(settings: Settings, ring: int) -> list[OutlinePoint]:
    inner, outer = settings.rings()[ring]
    return _outline(inner, outer, -settings.thickness, 0.0, settings.chamfer, settings.edge_band)


def _wall_profile(settings: Settings) -> list[OutlinePoint]:
    _, outer = settings.rings()[-1]
    top = _wall_top(settings)
    return _outline(outer - settings.wall_width, outer, 0.0, top, settings.chamfer, 0.0)


def _wall_top(settings: Settings) -> float:
    on_steps = settings.has_steps(settings.ring_count - 1)
    return settings.wall_height + (settings.step_height if on_steps else 0.0)


def _outline(
    left: float, right: float, bottom: float, top: float, chamfer: float, band: float
) -> list[OutlinePoint]:
    points = [
        (left, bottom, 1.0),
        (right, bottom, 1.0),
        (right, top - chamfer, 0.0),
        (right - chamfer, top, 0.0),
        (left + chamfer, top, 0.0),
        (left, top - chamfer, 0.0),
    ]
    if band > 0:
        points[4:4] = [
            (right - chamfer - band, top, 1.0),
            (left + chamfer + band, top, 1.0),
        ]
    # With no chamfer, two of the points above land on the same spot.
    return [p for i, p in enumerate(points) if p[:2] != points[i - 1][:2]]


def _sweep(
    settings: Settings, piece: Piece, lod: int, outline: list[OutlinePoint]
) -> MeshData:
    mesh = MeshData()
    count = segments(settings, piece, lod)
    rise = settings.rise_per_turn / piece.size
    tiles = tiles_along(settings, piece.ring) / piece.size

    rows = []
    for step in range(count + 1):
        t = step / count
        rows.append(
            [mesh.add_vertex(r, t * piece.angle, z + t * rise) for r, z, _ in outline]
        )

    # Walking around the outline gives V, walking along the arc gives U.
    around = [0.0]
    for i, (r, z, _) in enumerate(outline):
        next_r, next_z, _ = outline[(i + 1) % len(outline)]
        around.append(around[-1] + math.hypot(next_r - r, next_z - z) * settings.tiles_per_metre)

    for step in range(count):
        u0 = tiles * step / count
        u1 = tiles * (step + 1) / count
        here, ahead = rows[step], rows[step + 1]
        for i in range(len(outline)):
            j = (i + 1) % len(outline)
            v0, v1 = around[i], around[i + 1]
            m0, m1 = outline[i][2], outline[j][2]
            mesh.add_face(
                [here[j], here[i], ahead[i], ahead[j]],
                [(u0, v1), (u0, v0), (u1, v0), (u1, v1)],
                [m1, m0, m0, m1],
            )

    cap_uvs = [(r * settings.tiles_per_metre, z * settings.tiles_per_metre) for r, z, _ in outline]
    cap_mask = [m for _, _, m in outline]
    mesh.add_face(rows[0], cap_uvs, cap_mask)
    mesh.add_face(rows[-1][::-1], cap_uvs[::-1], cap_mask[::-1])
    return mesh


# --- Steps: flat treads on top, smooth spiral underneath ---------------------------------


def _build_steps(settings: Settings, piece: Piece, lod: int) -> MeshData:
    mesh = MeshData()
    inner, outer = settings.rings()[piece.ring]
    steps = settings.steps_per_turn // piece.size
    per_step = max(1, segments(settings, piece, lod) // steps)
    count = steps * per_step
    height = settings.step_height
    rise = settings.rise_per_turn / piece.size
    density = settings.tiles_per_metre
    tiles = tiles_along(settings, piece.ring) / piece.size

    def pair(index: int, z: float) -> tuple[int, int]:
        """An inner and an outer vertex at the same angle and height."""
        angle = piece.angle * index / count
        return mesh.add_vertex(inner, angle, z), mesh.add_vertex(outer, angle, z)

    def u(index: int) -> float:
        return tiles * index / count

    def face(corners: list[tuple[int, float, float, float]]) -> None:
        """Corners are (vertex, u, v in metres, mask)."""
        mesh.add_face(
            [c[0] for c in corners],
            [(c[1], c[2] * density) for c in corners],
            [c[3] for c in corners],
        )

    bottom_z = [rise * i / count - settings.thickness for i in range(count + 1)]
    bottom = [pair(i, z) for i, z in enumerate(bottom_z)]
    top = [
        [pair(step * per_step + sub, (step + 1) * height) for sub in range(per_step + 1)]
        for step in range(steps)
    ]

    for step in range(steps):
        z = (step + 1) * height
        for sub in range(per_step):
            i = step * per_step + sub
            (bi, bo), (next_bi, next_bo) = bottom[i], bottom[i + 1]
            (ti, to), (next_ti, next_to) = top[step][sub], top[step][sub + 1]
            u0, u1, z0, z1 = u(i), u(i + 1), bottom_z[i], bottom_z[i + 1]
            nose = 0.0 if sub == 0 else 1.0  # wear only on the front edge of the tread

            face([(ti, u0, inner, nose), (to, u0, outer, nose),
                  (next_to, u1, outer, 1), (next_ti, u1, inner, 1)])
            face([(bo, u0, outer, 1), (bi, u0, inner, 1),
                  (next_bi, u1, inner, 1), (next_bo, u1, outer, 1)])

            outside = [(to, u0, z, 1), (bo, u0, z0, 1), (next_bo, u1, z1, 1), (next_to, u1, z, 1)]
            inside = [(bi, u0, z0, 1), (ti, u0, z, 1), (next_ti, u1, z, 1), (next_bi, u1, z1, 1)]
            if sub == 0 and step > 0:
                # The previous tread ends halfway up this edge. Including its vertex
                # keeps the mesh closed instead of leaving a T-junction.
                low_i, low_o = top[step - 1][-1]
                outside.insert(1, (low_o, u0, z - height, 1))
                inside.insert(1, (low_i, u0, z - height, 1))
                face([(low_i, inner * density, z - height, 1), (low_o, outer * density, z - height, 1),
                      (to, outer * density, z, 0), (ti, inner * density, z, 0)])
            face(outside)
            face(inside)

    (bi, bo), (ti, to) = bottom[0], top[0][0]
    face([(bi, inner * density, -settings.thickness, 1), (bo, outer * density, -settings.thickness, 1),
          (to, outer * density, height, 0), (ti, inner * density, height, 0)])
    (bi, bo), (ti, to) = bottom[-1], top[-1][-1]
    face([(ti, inner * density, rise, 1), (to, outer * density, rise, 1),
          (bo, outer * density, bottom_z[-1], 1), (bi, inner * density, bottom_z[-1], 1)])
    return mesh


# --- Collision ---------------------------------------------------------------------------


def collision_hulls(settings: Settings, piece: Piece) -> list[list[Vec3]]:
    """Corner points of the convex blocks that approximate a piece.

    Engines want convex collision and a curved piece isn't convex, so it is cut into
    slices. Steps get a smooth ramp that touches the front edge of every tread, so
    characters don't bounce on the way up.
    """
    inner, outer = settings.rings()[piece.ring]
    low, high = -settings.thickness, 0.0
    if piece.kind == STEPS:
        high = settings.step_height
    elif piece.kind == WALL:
        inner = outer - settings.wall_width
        low, high = 0.0, _wall_top(settings)

    # The gap between a chord and its arc is r * (1 - cos(angle / 2)); solve for the angle.
    ratio = min(1.0, settings.collision_error / outer)
    widest = 2 * math.acos(1 - ratio)
    count = math.ceil(piece.angle / widest)
    rise = settings.rise_per_turn / piece.size

    hulls = []
    for i in range(count):
        hulls.append([
            _on_circle(radius, piece.angle * t, z + rise * t)
            for t in (i / count, (i + 1) / count)
            for radius in (inner, outer)
            for z in (low, high)
        ])
    return hulls


def _on_circle(radius: float, angle: float, height: float) -> Vec3:
    return radius * math.cos(angle), radius * math.sin(angle), height
