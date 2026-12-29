"""Every number that defines a kit, plus the rules that make it valid."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, fields

RAMP = "RAMP"
STEPS = "STEPS"
MIXED = "MIXED"
SURFACES = (RAMP, STEPS, MIXED)

# A size of 8 means "one eighth of a turn". Each size is half the previous one,
# which is what lets big and small pieces always line up.
SIZES = (4, 8, 16, 32)


@dataclass(frozen=True)
class Settings:
    """Lengths are in metres. Frozen, so a kit can't drift from its settings."""

    inner_radius: float = 2.5
    ring_count: int = 3
    ring_width: float = 1.5
    ring_growth: float = 1.15  # each ring is this much wider than the one inside it
    ring_gap: float = 0.04
    thickness: float = 0.35

    turns: float = 2.0
    rise_per_turn: float = 4.0
    sizes: tuple[int, ...] = (4, 8, 16)

    surface: str = MIXED
    steps_per_turn: int = 32
    wall_height: float = 1.0  # 0 means no wall
    wall_width: float = 0.18

    segments_per_turn: int = 96
    chamfer: float = 0.04
    edge_band: float = 0.08  # width of the wear mask next to each top edge
    tiles_per_metre: float = 0.5
    lod_count: int = 3
    collision_error: float = 0.05  # how far a collision hull may leave the curve

    @property
    def smallest_size(self) -> int:
        """Largest denominator in use: 16 when the smallest piece is 1/16 turn."""
        return max(self.sizes)

    @property
    def step_height(self) -> float:
        return self.rise_per_turn / self.steps_per_turn

    def rings(self) -> list[tuple[float, float]]:
        """Inner and outer radius of each ring, from the axis outwards."""
        rings = []
        inner = self.inner_radius
        for index in range(self.ring_count):
            outer = inner + self.ring_width * self.ring_growth**index
            rings.append((inner, outer))
            inner = outer + self.ring_gap
        return rings

    def has_steps(self, ring: int) -> bool:
        return self.surface == STEPS or (self.surface == MIXED and ring == 0)

    def slope_degrees(self, radius: float) -> float:
        """A spiral climbs the same height everywhere, so it is steepest inside."""
        return math.degrees(math.atan2(self.rise_per_turn, math.tau * radius))

    def problems(self) -> list[str]:
        """Reasons this kit can't be built. An empty list means it can."""
        found = []
        positive = (
            "inner_radius", "ring_width", "ring_growth", "thickness", "turns",
            "steps_per_turn", "segments_per_turn", "tiles_per_metre", "collision_error",
        )
        not_negative = (
            "ring_gap", "rise_per_turn", "wall_height", "wall_width", "chamfer", "edge_band",
        )
        found += [f"{_label(n)} must be greater than 0" for n in positive if getattr(self, n) <= 0]
        found += [f"{_label(n)} can't be negative" for n in not_negative if getattr(self, n) < 0]
        if self.ring_count < 1:
            found.append("There must be at least one ring")
        if self.lod_count < 1:
            found.append("There must be at least one LOD")
        if self.surface not in SURFACES:
            found.append(f"Unknown surface {self.surface!r}")
        if not self.sizes or any(size not in SIZES for size in self.sizes):
            found.append(f"Pick at least one piece size from {SIZES}")
        if found:
            return found  # the checks below need sane numbers

        if self.segments_per_turn % self.smallest_size:
            found.append(f"Segments per turn must be a multiple of {self.smallest_size}")
        if any(self.has_steps(ring) for ring in range(self.ring_count)):
            if self.steps_per_turn % self.smallest_size:
                found.append(f"Steps per turn must be a multiple of {self.smallest_size}")
            if self.segments_per_turn % self.steps_per_turn:
                found.append("Segments per turn must be a multiple of steps per turn")

        edge = self.chamfer + self.edge_band
        narrowest = min(outer - inner for inner, outer in self.rings())
        if 2 * edge >= narrowest:
            found.append("Chamfer and edge band don't fit in the narrowest ring")
        if self.chamfer >= self.thickness:
            found.append("Chamfer must be smaller than the thickness")
        if self.wall_height > 0:
            last_inner, last_outer = self.rings()[-1]
            if not 2 * self.chamfer < self.wall_width < last_outer - last_inner:
                found.append("Wall width must fit the outer ring and leave room for its chamfer")
            if self.chamfer >= self.wall_height:
                found.append("Chamfer must be smaller than the wall height")
        if self.turns > 1 and self.rise_per_turn <= self.thickness + self.wall_height:
            found.append("Turns overlap: raise the rise per turn")
        return found

    def to_json(self) -> str:
        return json.dumps(asdict(self), sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> Settings:
        """Read saved settings. Unknown keys are ignored and missing ones get defaults."""
        known = {field.name for field in fields(cls)}
        data = {key: value for key, value in json.loads(text).items() if key in known}
        if "sizes" in data:
            data["sizes"] = tuple(data["sizes"])
        return cls(**data)


def _label(name: str) -> str:
    return name.replace("_", " ").capitalize()
