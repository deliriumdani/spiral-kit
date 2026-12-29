"""Spiral Kit: modular spiral ramps and stairs for games.

Blender is only imported when the add-on is switched on, so `spiral_kit.core` also
works, and can be tested, without it.
"""


def register() -> None:
    from . import ui

    ui.register()


def unregister() -> None:
    from . import ui

    ui.unregister()
