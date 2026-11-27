"""Primitive-built 3D meshes for each 3Dc piece type.

Every piece is a handful of Ursina primitives (cylinders, cones, cubes and
spheres) parented to a root entity that carries the click collider.  The
silhouettes follow the classic 3Dc piece naming:

* Y board: king, queen, bishop, knight, rook, pawn (ordinary chess set).
* X/Z boards: prince, princess, abbey, cannon, galley (plus pawns).
"""

from __future__ import annotations

from ursina import Cone, Cylinder, Entity, color

from chess3d.engine import Color, PieceType

WHITE_BODY = color.rgb32(240, 234, 216)
WHITE_DARK = color.rgb32(196, 184, 156)
BLACK_BODY = color.rgb32(88, 92, 105)
BLACK_DARK = color.rgb32(50, 52, 62)


def _cyl(parent, diameter: float, base_y: float, height: float, col) -> Entity:
    """Cylinder standing on its base at ``base_y``."""
    return Entity(
        parent=parent,
        model=Cylinder(resolution=12, radius=diameter / 2, height=height),
        color=col,
        position=(0, base_y, 0),
    )


def _cone(parent, diameter: float, base_y: float, height: float, col) -> Entity:
    """Cone standing on its base at ``base_y`` (Cone meshes are centred)."""
    return Entity(
        parent=parent,
        model=Cone(resolution=12, radius=diameter / 2, height=height, add_bottom=True),
        color=col,
        position=(0, base_y + height / 2, 0),
    )


def _cube(parent, size, x: float, y: float, z: float, col, rotation=(0, 0, 0)) -> Entity:
    return Entity(
        parent=parent,
        model='cube',
        color=col,
        position=(x, y, z),
        scale=size,
        rotation=rotation,
    )


def _sphere(parent, diameter: float, x: float, y: float, z: float, col) -> Entity:
    return Entity(parent=parent, model='sphere', color=col, position=(x, y, z), scale=diameter)


def build_piece_mesh(root: Entity, piece_type: PieceType, col: Color) -> None:
    """Attach the primitive parts for ``piece_type`` to ``root``."""
    body = WHITE_BODY if col is Color.WHITE else BLACK_BODY
    dark = WHITE_DARK if col is Color.WHITE else BLACK_DARK

    if piece_type is PieceType.PAWN:
        _cyl(root, 0.48, 0, 0.07, dark)
        _cyl(root, 0.22, 0.07, 0.26, body)
        _sphere(root, 0.27, 0, 0.46, 0, body)

    elif piece_type is PieceType.GALLEY:
        _cyl(root, 0.48, 0, 0.07, dark)
        _cube(root, (0.46, 0.14, 0.32), 0, 0.14, 0, body)  # hull
        _cyl(root, 0.14, 0.21, 0.24, body)  # mast
        _cube(root, (0.05, 0.30, 0.40), 0, 0.44, 0, dark)  # sail

    elif piece_type is PieceType.ROOK:
        _cyl(root, 0.48, 0, 0.07, dark)
        _cyl(root, 0.30, 0.07, 0.34, body)
        _cyl(root, 0.36, 0.41, 0.14, dark)
        for sx in (-1, 1):
            for sz in (-1, 1):
                _cube(root, (0.1, 0.1, 0.1), sx * 0.11, 0.62, sz * 0.11, body)  # battlements

    elif piece_type is PieceType.KNIGHT:
        _cyl(root, 0.48, 0, 0.07, dark)
        _cube(root, (0.26, 0.28, 0.30), 0, 0.21, 0, body)  # body
        _cube(root, (0.18, 0.26, 0.22), 0, 0.44, 0.05, body, rotation=(32, 0, 0))  # head
        _cube(root, (0.05, 0.12, 0.13), 0, 0.60, 0.13, dark)  # muzzle

    elif piece_type is PieceType.ABBEY:
        _cyl(root, 0.48, 0, 0.07, dark)
        _cone(root, 0.40, 0.07, 0.44, body)  # robe
        _cone(root, 0.24, 0.51, 0.22, dark)  # mitre
        _cube(root, (0.045, 0.15, 0.045), 0, 0.79, 0, body)  # cross
        _cube(root, (0.12, 0.045, 0.045), 0, 0.81, 0, body)

    elif piece_type is PieceType.BISHOP:
        _cyl(root, 0.48, 0, 0.07, dark)
        _cone(root, 0.42, 0.07, 0.50, body)
        _sphere(root, 0.15, 0, 0.63, 0, dark)

    elif piece_type is PieceType.CANNON:
        _cyl(root, 0.48, 0, 0.07, dark)
        _cube(root, (0.34, 0.16, 0.42), 0, 0.15, 0, body)  # carriage
        Entity(  # barrel, muzzle up and forward
            parent=root,
            model=Cylinder(resolution=12, radius=0.075, height=0.46),
            color=dark,
            position=(0, 0.18, 0.02),
            rotation=(52, 0, 0),
        )

    elif piece_type is PieceType.PRINCE:
        _cyl(root, 0.48, 0, 0.07, dark)
        _cyl(root, 0.18, 0.07, 0.30, body)
        _cone(root, 0.30, 0.37, 0.16, dark)  # coronet
        _sphere(root, 0.11, 0, 0.56, 0, body)

    elif piece_type is PieceType.PRINCESS:
        _cyl(root, 0.48, 0, 0.07, dark)
        _cone(root, 0.40, 0.07, 0.46, body)
        _cyl(root, 0.20, 0.53, 0.06, dark)
        _sphere(root, 0.12, 0, 0.64, 0, body)

    elif piece_type is PieceType.QUEEN:
        _cyl(root, 0.50, 0, 0.08, dark)
        _cone(root, 0.44, 0.08, 0.55, body)
        _cyl(root, 0.22, 0.63, 0.07, dark)
        _sphere(root, 0.14, 0, 0.78, 0, body)

    elif piece_type is PieceType.KING:
        _cyl(root, 0.50, 0, 0.08, dark)
        _cone(root, 0.46, 0.08, 0.60, body)
        _cyl(root, 0.24, 0.68, 0.06, dark)
        _cube(root, (0.05, 0.22, 0.05), 0, 0.90, 0, body)  # cross
        _cube(root, (0.15, 0.05, 0.05), 0, 0.93, 0, body)

    else:  # pragma: no cover - engine guarantees one of the eleven types
        raise ValueError(f'no mesh recipe for {piece_type!r}')
