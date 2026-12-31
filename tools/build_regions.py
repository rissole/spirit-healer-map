"""Work out which graveyard each spot on the map releases to, and write site data.

usage: build_regions.py <work dir> <db2 csv dir> <site dir>

work dir holds area_<map>.npy (extract_areas.py) and gy.json (import_graveyards.py).

Release rule (as in CMaNGOS GraveyardManager::GetClosestGraveYard): take the
graveyards linked to the subzone you died in for your faction; if there are none,
those linked to the zone; you go to the nearest of them on the same map.
Healers Forever added have no published link, so they are assumed to serve the
zone they stand in, for both factions.
"""
import csv, json, math, os, sys
import numpy as np
import shapely
from shapely.geometry import Polygon, box
from shapely.ops import unary_union
from layout import MAPS, TILE_YD, to_canvas

FACTIONS = {"A": 469, "H": 67}
# Not real release points in the open world: GM test entry, Alterac Valley exit,
# and the Crown Guard Tower graveyard, which exists only while that tower is held.
SKIP_YARDS = {629, 829, 927}
SKIP_ZONES = {876}  # GM Island
MATCH_YD = 150
CELL = 1 / 16
MIN_AREA = 2e-6  # canvas units squared, under 1 square yard: only rounding crumbs are dropped


def load(work, db2):
    g = json.load(open(os.path.join(work, "gy.json"), encoding="utf-8"))
    areas = {int(r["ID"]): r for r in csv.DictReader(open(os.path.join(db2, "AreaTable.csv"), encoding="utf-8"))}
    grids = {m: np.load(os.path.join(work, f"area_{m}.npy")) for m in MAPS}
    return g, areas, grids


def make_top(areas):
    def top(a):
        while a in areas and int(areas[a]["ParentAreaID"]):
            a = int(areas[a]["ParentAreaID"])
        return a
    return top


def area_at(grids, m, x, y):
    return int(grids[m][int((32 - x / TILE_YD) * 16), int((32 - y / TILE_YD) * 16)])


def build_sites(g, areas, grids):
    """Release points, and the links from area id to [(site, faction)]."""
    top = make_top(areas)
    on_map = {int(a) for grid in grids.values() for a in np.unique(grid)} - {0}
    links = {int(a): [(y, f) for y, f in s if y not in SKIP_YARDS and g["clocs"][str(y)][0] in MAPS]
             for a, s in g["clinks"].items() if int(a) in on_map}
    links = {a: s for a, s in links.items() if s}
    yards = {y for s in links.values() for y, _ in s}
    pins = g["pins"]
    pairs = sorted((math.dist(g["clocs"][str(y)][1:3], (p["x"], p["y"])), y, i)
                   for y in yards for i, p in enumerate(pins) if p["map"] == g["clocs"][str(y)][0])
    yard_pin, used = {}, set()
    for d, y, i in pairs:
        if d <= MATCH_YD and y not in yard_pin and i not in used:
            yard_pin[y] = i
            used.add(i)

    sites, by_yard = [], {}

    def add(m, x, y, place, healer, added):
        a = area_at(grids, m, x, y)
        zone = areas[top(a)]["AreaName_lang"] if a else ""
        sub = areas[a]["AreaName_lang"] if a else ""
        sites.append(dict(map=m, x=x, y=y, area=top(a), zone=zone, name=place or sub or zone, healer=healer, added=added))
        return len(sites) - 1

    for y in sorted(yards):
        m, wx, wy, label = g["clocs"][str(y)]
        label = label.replace("\\'", "'").strip()
        place = label.split(", ", 1)[1] if ", " in label else ""
        by_yard[y] = add(m, wx, wy, place.replace(" (AQ Only)", ""), y in yard_pin, False)
    links = {a: [(by_yard[y], f) for y, f in s] for a, s in links.items()}
    for i, p in enumerate(pins):
        if i not in used:
            s = add(p["map"], p["x"], p["y"], "", True, True)
            zone = sites[s]["area"] or p["area"]
            links.setdefault(zone, []).append((s, 0))
    seen = {}
    for s in sites:  # keep names unique within a zone
        k = (s["zone"], s["name"])
        seen[k] = seen.get(k, 0) + 1
        if seen[k] > 1:
            s["name"] += f" {seen[k]}"
    return sites, links, top


def candidates(links, top, sites, m, area, faction):
    for a in (area, top(area)):
        c = frozenset(s for s, f in links.get(a, ()) if f in (0, faction) and sites[s]["map"] == m)
        if c:
            return c
    return frozenset()


def mask_polygon(mask, m):
    dc, dr = MAPS[m][:2]
    boxes = []
    for r in np.flatnonzero(mask.any(1)):
        e = np.flatnonzero(np.diff(np.concatenate(([0], mask[r].astype(np.int8), [0]))))
        boxes += [box(a * CELL + dc, r * CELL + dr, b * CELL + dc, (r + 1) * CELL + dr) for a, b in zip(e[::2], e[1::2])]
    return unary_union(boxes)


def cell_of(i, others, pt):
    """Convex area closer to site i than to any of the others."""
    ax, ay = pt[i]
    ring = [(ax - 200, ay - 200), (ax + 200, ay - 200), (ax + 200, ay + 200), (ax - 200, ay + 200)]
    for j in others:
        if j == i:
            continue
        bx, by = pt[j]
        nx, ny, c = bx - ax, by - ay, (bx * bx + by * by - ax * ax - ay * ay) / 2
        out = []
        for k, p in enumerate(ring):
            q = ring[(k + 1) % len(ring)]
            dp, dq = p[0] * nx + p[1] * ny - c, q[0] * nx + q[1] * ny - c
            if dp <= 0:
                out.append(p)
            if (dp < 0 < dq) or (dq < 0 < dp):
                t = dp / (dp - dq)
                out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
        ring = out
    return Polygon(ring)


def polys(geom, min_area=0.0):
    parts = getattr(geom, "geoms", [geom])
    return [p for p in parts if p.geom_type == "Polygon" and p.area > min_area]


def encode(parts):
    """[[ring, hole, ...], ...] with flat, rounded coordinates."""
    out = []
    for p in parts:
        p = p.simplify(0)
        out.append([[round(v, 3) for xy in r.coords[:-1] for v in xy] for r in (p.exterior, *p.interiors)])
    return out


def main(work, db2, site_dir):
    g, areas, grids = load(work, db2)
    sites, links, top = build_sites(g, areas, grids)
    pt = [to_canvas(s["map"], s["x"], s["y"]) for s in sites]
    healers = {m: [i for i, s in enumerate(sites) if s["map"] == m and s["healer"]] for m in MAPS}
    nearest_cell = {i: cell_of(i, healers[m], pt) for m in MAPS for i in healers[m]}
    layers = {k: {} for k in ("release_A", "release_H", "skip_A", "skip_H", "unstuck")}
    zones = {}

    def put(layer, i, geom):
        layers[layer].setdefault(i, []).append(geom)

    for m, grid in grids.items():
        ids, inv = np.unique(grid, return_inverse=True)
        inv = inv.reshape(grid.shape)
        ids = [int(a) for a in ids]
        for z in {top(a) for a in ids if a} - SKIP_ZONES:
            zones[z] = mask_polygon(np.isin(grid, [a for a in ids if a and top(a) == z]), m)
        land = mask_polygon(np.isin(grid, [a for a in ids if a and top(a) not in SKIP_ZONES]), m)
        for i in healers[m]:
            put("unstuck", i, land.intersection(nearest_cell[i]))
        for f, team in FACTIONS.items():
            groups = {}
            for k, a in enumerate(ids):
                if a and top(a) not in SKIP_ZONES:
                    c = candidates(links, top, sites, m, a, team)
                    if c:
                        groups.setdefault(c, []).append(k)
            for c, ks in groups.items():
                ground = mask_polygon(np.isin(inv, ks), m)
                for i in c:
                    part = ground.intersection(cell_of(i, c, pt))
                    if part.is_empty:
                        continue
                    put(f"release_{f}", i, part)
                    if sites[i]["healer"]:
                        put(f"skip_{f}", i, part.difference(nearest_cell[i]))

    merged = {k: {i: unary_union(v) for i, v in d.items()} for k, d in layers.items()}

    # One colour per healer, different from every neighbour in every layer.
    near = {i: set() for i in range(len(sites))}
    for k in ("release_A", "release_H", "unstuck"):
        keys = list(merged[k])
        tree = shapely.STRtree([merged[k][i].buffer(0.05) for i in keys])
        a, b = tree.query([merged[k][i] for i in keys], predicate="intersects")
        for p, q in zip(a, b):
            if p != q:
                near[keys[p]].add(keys[q])
                near[keys[q]].add(keys[p])
    colour = {}
    for i in sorted(near, key=lambda i: -len(near[i])):
        taken = [colour[j] for j in near[i] if j in colour]
        free = [c for c in range(10) if c not in taken]
        use = list(colour.values())
        colour[i] = min(free, key=lambda c: use.count(c))

    uimaps = {}
    for r in csv.DictReader(open(os.path.join(db2, "UiMapAssignment.csv"), encoding="utf-8")):
        a, m = int(r["AreaID"]), int(r["MapID"])
        if a in zones and m in MAPS and int(r["OrderIndex"]) == 0 and a not in uimaps:
            c0, r0 = to_canvas(m, float(r["Region_3"]), float(r["Region_4"]))
            c1, r1 = to_canvas(m, float(r["Region_0"]), float(r["Region_1"]))
            uimaps[a] = (int(r["UiMapID"]), [round(v, 4) for v in (c0, r0, c1, r1)])
    data = dict(
        yardsPerUnit=TILE_YD,
        sites=[dict(n=s["name"], z=s["zone"], m=s["map"], p=[round(v, 4) for v in pt[i]], c=colour[i],
                    h=int(s["healer"]), a=int(s["added"]),
                    f=("" if any(f == 0 for v in links.values() for q, f in v if q == i)
                       else "".join(sorted({"A" if f == 469 else "H" for v in links.values() for q, f in v if q == i}))))
               for i, s in enumerate(sites)],
        zones=[dict(n=areas[z]["AreaName_lang"], ui=uimaps.get(z, (0,))[0], r=uimaps.get(z, (0, None))[1],
                    g=encode(polys(geom, MIN_AREA))) for z, geom in sorted(zones.items(), key=lambda kv: areas[kv[0]]["AreaName_lang"])],
        layers={k: [[i, encode(polys(geom, MIN_AREA))] for i, geom in sorted(d.items()) if polys(geom, MIN_AREA)]
                for k, d in merged.items()},
    )
    path = os.path.join(site_dir, "data", "regions.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"), ensure_ascii=False)
    print("sites", len(sites), "healers", sum(s["healer"] for s in sites), "added by Forever", sum(s["added"] for s in sites),
          "| colours", len(set(colour.values())), "|", {k: len(v) for k, v in data["layers"].items()},
          "| zones", len(zones), "|", os.path.getsize(path) // 1024, "KB")
    print("no release data:", sorted(areas[z]["AreaName_lang"] for z in zones if not links.get(z)))


if __name__ == "__main__":
    main(*sys.argv[1:4])
