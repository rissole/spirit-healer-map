"""Where each game map sits on the site's single canvas.

Canvas units are ADT tiles (533.33 yd); (col, row) grows right and down.
The continents line up north to south as on the in-game Azeroth map, but sit closer together.
Zephras Isle is its own game map, so it is an inset in the sea between them.
"""
TILE_YD = 1600 / 3
MAX_ZOOM = 7  # one 512 px tile per ADT

# map id: (column offset, row offset, first/last ADT column, first/last ADT row)
MAPS = {
    1: (-18, -8, 19, 49, 9, 56),
    0: (20, -17, 23, 46, 20, 61),
    2991: (8, -16, 25, 33, 22, 29),
}


def to_canvas(map_id, x, y):
    """World coordinates (x north, y west) to canvas (col, row)."""
    dc, dr = MAPS[map_id][:2]
    return 32 - y / TILE_YD + dc, 32 - x / TILE_YD + dr
