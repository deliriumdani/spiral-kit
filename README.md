# Spiral Kit

![A character standing on a floating curved block in Assassin's Creed Valhalla](docs/cover.jpg)

*Assassin's Creed Valhalla, the game I made the original tool for. This image wasn't made with the
add-on.*

A Blender add-on that generates modular spiral ramps and stairs for games.

I programmed the original tool in MAXScript, for 3ds Max. This is the Blender version, in Python.

You set the rings, the climb and the piece sizes. It builds a small set of reusable
pieces, assembles the full spiral from them as a preview, and exports each piece with its
LODs, UVs, edge mask and collision.

## Where it comes from

**The original:** I programmed it in MAXScript and used it to generate levels for
Assassin's Creed Valhalla.

- [Video of the original tool](https://vimeo.com/1249960345)
- [Animus Anomalies on ArtStation](https://www.artstation.com/artwork/18BZbo), the work it was
  made for
- [Shader Mesh Prep](https://github.com/deliriumdani/shader-mesh-prep), the Blender version of
  another MAXScript tool I programmed for the same work. It prepares pieces for shader effects.

**This version:** the same idea for Blender, rewritten from scratch in Python with AI help. The
original needed a prepared scene; this one builds everything from its settings. The add-on
contains no Ubisoft code or assets, and it isn't affiliated with Ubisoft.

## Why modular

The default two-turn spiral has 32 parts but only 4 different meshes. A spiral looks the same
after you turn it and lift it, so one piece per ring can be repeated all the way up. An
engine can instance them, and a level designer can rebuild or shorten the spiral by hand.

Every piece has its origin on the spiral's axis. To place one, rotate it around Z and raise it.

## Install

Needs Blender 5.1 or newer.

1. Zip the contents of the `spiral_kit` folder, with `blender_manifest.toml` at the top level.
2. In Blender, open Edit > Preferences > Get Extensions, and choose Install from Disk in the
   menu at the top right.
3. In the 3D view press `N`, open the Spiral Kit tab and press Build Kit.

## What you get

| Collection | Contents |
| --- | --- |
| Assembly | The full spiral, made of linked copies |
| Pieces | One object per ring and size, such as `SM_Spiral_Ramp_R2_08` (ring 2, 1/8 turn) |
| LODs | The same pieces with half and a quarter of the segments |
| Collision | Convex `UCX_` hulls, following Unreal's naming |

- **UVs** run along the arc in U. The texture density is rounded so that it continues
  between the biggest pieces.
- **EdgeMask** is a colour attribute, black on worn edges and white elsewhere, for a material
  to use.
- **Settings** are saved in the kit, so Load Settings from Kit brings them back later.
- **Export** writes FBX with collision for Unreal, or glTF for the web.

## How the code is organised

| File | Job |
| --- | --- |
| `core/settings.py` | The settings and the rules that make them valid |
| `core/layout.py` | Which pieces exist, and where each copy goes |
| `core/geometry.py` | Vertices, faces, UVs, mask and collision points |
| `scene.py` | Turns that data into Blender objects |
| `export.py` | Writes the files |
| `ui.py` | Panel and buttons |

`core` doesn't import Blender, so the maths can be tested on its own.

Three decisions worth knowing:

- **Sizes halve each time** (1/4, 1/8, 1/16, 1/32). Filling any length with the fewest pieces
  is then as simple as giving change, biggest first.
- **Steps get ramp collision.** It touches the front edge of each tread, so a character
  doesn't bounce on the way up.
- **LODs reduce every ring equally**, so neighbouring rings still line up.

## Tests

```
pip install bpy==5.1.2 pytest
pytest
```

They check that every mesh is closed and faces outwards, that the ends of ramps and walls
match at each LOD, that the hulls are convex, and that exported files keep their size, UVs
and collision names when imported back into Blender.

## Limits

- Tested in Blender 5.1 and 5.3, but not yet inside Unreal. The collision names follow its documentation.
- LODs are exported as separate files, to be added to the mesh in the engine.
- UVs are made for tiling textures, so they overlap. Lightmaps need a second channel.
- The original's beams, columns, poles and climbing pieces aren't here yet.

## License

The code is GPL-3.0-or-later, see [LICENSE](LICENSE). That doesn't include the image at the top,
which is © Ubisoft Entertainment.
