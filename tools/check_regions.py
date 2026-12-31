"""Check data/regions.json against the release rule applied directly to random points.

usage: check_regions.py <work dir> <db2 csv dir> <site dir> [seed]

The polygons are built by clipping; this asks the rule afresh for each point
(area under it -> linked graveyards -> nearest) and expects the same answer.
Points are tested with the even-odd rule, exactly as the page does.
"""
import json, math, os, sys
import numpy as np
import shapely
from build_regions import FACTIONS, SKIP_ZONES, build_sites, load
from layout import MAPS, TILE_YD, to_canvas

POINTS = 6000  # per map


def inside(ring, px, py):
    v = np.reshape(ring, (-1, 2))
    odd = np.zeros(len(px), bool)
    for (x1, y1), (x2, y2) in zip(v, np.roll(v, 1, 0)):
        if y1 != y2:
            cross = (y1 > py) != (y2 > py)
            odd ^= cross & (px < (x2 - x1) * (py - y1) / (y2 - y1) + x1)
    return odd


def main(work, db2, site_dir, seed=7):
    g, areas, grids = load(work, db2)
    sites, links, top = build_sites(g, areas, grids)
    data = json.load(open(os.path.join(site_dir, "data", "regions.json"), encoding="utf-8"))
    rng = np.random.default_rng(int(seed))
    pts, want = [], {k: [] for k in data["layers"]}
    for m, grid in grids.items():
        cells = np.argwhere(grid > 0)
        here = [i for i, s in enumerate(sites) if s["map"] == m]
        for r, c in cells[rng.integers(0, len(cells), POINTS)]:
            a = int(grid[r, c])
            if top(a) in SKIP_ZONES:
                continue
            fr, fc = r + rng.random(), c + rng.random()
            x, y = (32 - fr / 16) * TILE_YD, (32 - fc / 16) * TILE_YD
            dist = lambda i: math.dist((x, y), (sites[i]["x"], sites[i]["y"]))
            pts.append((*to_canvas(m, x, y), m, round(x), round(y), areas[a]["AreaName_lang"]))
            closest = min((i for i in here if sites[i]["healer"]), key=dist)
            want["unstuck"].append(closest)
            for f, team in FACTIONS.items():
                pick = None
                for area in (a, top(a)):
                    linked = [i for i, t in links.get(area, ()) if t in (0, team) and i in here]
                    if linked:
                        pick = min(linked, key=dist)
                        break
                want[f"release_{f}"].append(pick)
                want[f"skip_{f}"].append(pick if pick is not None and sites[pick]["healer"] and pick != closest else None)
    px, py = (np.array([p[i] for p in pts]) for i in (0, 1))
    bad = near = 0
    for layer, regions in data["layers"].items():
        got = [[] for _ in pts]
        edges = []
        for site, polys in regions:
            hit = np.zeros(len(pts), bool)
            for rings in polys:
                e = np.reshape(rings[0], (-1, 2))
                sel = np.flatnonzero((px >= e[:, 0].min()) & (px <= e[:, 0].max()) & (py >= e[:, 1].min()) & (py <= e[:, 1].max()))
                odd = np.zeros(len(sel), bool)
                for ring in rings:
                    edges.append(shapely.LinearRing(np.reshape(ring, (-1, 2))))
                    if len(sel):
                        odd ^= inside(ring, px[sel], py[sel])
                hit[sel] |= odd
            for i in np.flatnonzero(hit):
                got[i].append(site)
        tree = shapely.STRtree(edges)
        for i, (g_, w) in enumerate(zip(got, want[layer])):
            if g_ != ([] if w is None else [w]):
                p = shapely.Point(px[i], py[i])
                yd = edges[tree.nearest(p)].distance(p) * TILE_YD
                if yd < 1:
                    near += 1
                    continue
                bad += 1
                if bad <= 15:
                    print("WRONG", layer, pts[i][2:], "want", w, "got", g_, f"{yd:.1f} yd from a border")
    print(f"{len(pts) * len(want)} answers checked: {bad} wrong, {near} within 1 yd of a border")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:5]))
