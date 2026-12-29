"""Which pieces a kit contains, and where they go to build the whole spiral."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .settings import RAMP, STEPS, Settings

WALL = "WALL"


@dataclass(frozen=True)
class Piece:
    """One reusable module: a slice of one ring."""

    kind: str  # RAMP, STEPS or WALL
    ring: int
    size: int  # 8 means one eighth of a turn

    @property
    def angle(self) -> float:
        return math.tau / self.size

    @property
    def name(self) -> str:
        return f"SM_Spiral_{self.kind.capitalize()}_R{self.ring + 1}_{self.size:02d}"


@dataclass(frozen=True)
class Placement:
    """Where one copy of a piece goes: turn it around the axis, then lift it."""

    piece: Piece
    angle: float
    height: float


def pieces(settings: Settings) -> list[Piece]:
    """Every module in the kit, each one exactly once."""
    found = []
    for size in sorted(settings.sizes):
        found += _pieces_of_size(settings, size)
    return found


def fit_sizes(settings: Settings) -> list[int]:
    """Cover the requested turns with as few pieces as possible, biggest first.

    Works like giving change. It is optimal because each size is half the previous one.
    Turns are rounded to the nearest smallest piece.
    """
    unit = settings.smallest_size
    remaining = max(1, round(settings.turns * unit))
    result = []
    for size in sorted(settings.sizes):
        count, remaining = divmod(remaining, unit // size)
        result += [size] * count
    return result


def actual_turns(settings: Settings) -> float:
    return sum(1 / size for size in fit_sizes(settings))


def assembly(settings: Settings) -> list[Placement]:
    """Copies of the pieces that together make the full spiral."""
    placements = []
    turned = 0.0
    for size in fit_sizes(settings):
        for piece in _pieces_of_size(settings, size):
            placements.append(
                Placement(piece, turned * math.tau, turned * settings.rise_per_turn)
            )
        turned += 1 / size
    return placements


def _pieces_of_size(settings: Settings, size: int) -> list[Piece]:
    found = [
        Piece(STEPS if settings.has_steps(ring) else RAMP, ring, size)
        for ring in range(settings.ring_count)
    ]
    if settings.wall_height > 0:
        found.append(Piece(WALL, settings.ring_count - 1, size))
    return found
