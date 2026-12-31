"""Gather graveyards, their zone links and spirit healer pins into gy.json.

usage: import_graveyards.py <ClassicDB .sql.gz> <SpiritSpawn GraveyardData.lua> <UiMapAssignment.csv> <out gy.json>

- positions and zone links: cMaNGOS classic-db (world_safe_locs, game_graveyard_zone)
- spirit healer pins, including the ones WoW Forever added: SpiritSpawn (mapYards)
"""
import csv, gzip, json, re, sys


def rows(sql, table):
    for line in sql.splitlines():
        if line.startswith(f"INSERT INTO `{table}` VALUES"):
            for m in re.finditer(r"\(((?:'(?:[^'\\]|\\.|'')*'|[^()'])*)\)", line.split("VALUES", 1)[1]):
                yield [v.strip("'") for v in re.findall(r"'(?:[^'\\]|\\.|'')*'|[^,]+", m[1])]


def main(sql_gz, lua_path, assignment_csv, out):
    with gzip.open(sql_gz, "rt", encoding="latin1") as f:
        sql = f.read()
    links = {}
    for yard, area, kind, faction in rows(sql, "game_graveyard_zone"):
        if kind == "0":  # linked by area rather than by whole map
            links.setdefault(int(area), []).append((int(yard), int(faction)))
    locs = {int(r[0]): (int(r[1]), float(r[2]), float(r[3]), r[6]) for r in rows(sql, "world_safe_locs")}

    rects = {}
    with open(assignment_csv, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rects.setdefault(int(r["UiMapID"]), r)
    with open(lua_path, encoding="utf-8") as f:
        lua = f.read()
    pins = []
    for ui, body in re.findall(r"^MY\[(\d+)\] = (.*)$", lua, re.M):
        r = rects[int(ui)]
        x0, y0, x1, y1 = (float(r[k]) for k in ("Region_0", "Region_1", "Region_3", "Region_4"))
        for px, py in re.findall(r"\{ x = ([\d.]+), y = ([\d.]+)", body):
            pins.append(dict(ui=int(ui), area=int(r["AreaID"]), map=int(r["MapID"]),
                             x=x1 - float(py) * (x1 - x0), y=y1 - float(px) * (y1 - y0)))
    with open(out, "w", encoding="utf-8") as f:
        json.dump(dict(clocs=locs, clinks={k: sorted(v) for k, v in links.items()}, pins=pins), f)
    print(len(locs), "graveyards,", len(links), "linked areas,", len(pins), "spirit healer pins")


if __name__ == "__main__":
    main(*sys.argv[1:5])
