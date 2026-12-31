# Spirit Healer Map

An interactive map for WoW Forever that shows where you end up when you die.

**https://rissole.github.io/spirit-healer-map/**

- **Spirit healer:** which spirit healer you appear at when you release, for Alliance or Horde.
- **Unstuck:** the closest graveyard for either faction.
- **Death skips:** every spot where releasing sends you to a healer that is not the closest one.

Click a spot to see its in-game coordinates, where you would land and how far away it is. **Copy /way** copies a TomTom waypoint for it. Click a healer to see everywhere that sends you there. The address bar always holds a link to the current view.

## How a release is decided

1. Take the graveyards linked to the subzone you died in, for your faction.
2. If there are none, take the ones linked to the zone.
3. You go to the nearest of those.

This is the rule in cMaNGOS, an open-source Classic server. Zone borders are read from the WoW Forever client, so they match the game to its own 33-yard grid.

## What is not certain

- Blizzard decides releases on its servers and does not publish the links. The zone links here are the Classic ones; Forever may have changed some.
- 35 of the 110 spirit healers are not in the Classic tables. Most were added by Forever. They are assumed to serve the zone they stand in, for both factions. The map says so when you land at one.
- The unstuck rule is what players report, not something Blizzard has confirmed. Some players report that Forever has no unstuck service.
- Caves, roofed cities (Undercity, Ironforge) and instances can have their own links, which the map does not show.
- Distances are straight lines and ignore height.

Found a spot that is wrong? Open an issue with the zone, the coordinates, your faction and where you landed.

## Sources

| What | From |
| --- | --- |
| Terrain and zone borders | WoW Forever client, build 1.60.1.71619 |
| Zone names and map coordinates | Client tables, through [wago.tools](https://wago.tools/) |
| Spirit healer locations | [SpiritSpawn](https://www.curseforge.com/wow/addons/spiritspawn) 3.18 by Helmannn |
| Graveyard positions and zone links | [cMaNGOS classic-db](https://github.com/cmangos/classic-db) (GPL-3.0) |
| Map library | [Leaflet](https://leafletjs.com/) 1.9.4 (BSD-2-Clause) |

## Rebuilding the data

The site is static: serve the folder with any web server. To rebuild `tiles/` and `data/` after a game patch you need WoW Forever installed, Python 3 with `pillow numpy shapely`, and these downloads:

- `AreaTable.csv`, `Map.csv` and `UiMapAssignment.csv` for your build, from wago.tools, in one folder (`db2`)
- the `ClassicDB_*.sql.gz` file from cMaNGOS classic-db
- `GraveyardData.lua` from SpiritSpawn

```sh
mkdir work
python tools/extract_areas.py "<WoW folder>" work db2/Map.csv
python tools/import_graveyards.py ClassicDB.sql.gz GraveyardData.lua db2/UiMapAssignment.csv work/gy.json
python tools/build_regions.py work db2 .
python tools/check_regions.py work db2 .
python tools/build_tiles.py "<WoW folder>" db2/Map.csv .
```

`check_regions.py` applies the release rule to thousands of random points and compares the answers with the map. The game files are only read, never changed.

## Licence

Code and region data: [GPL-3.0](LICENSE). `vendor/` keeps Leaflet's own licence.

The map images in `tiles/` are Blizzard Entertainment's artwork and are not covered by that licence. World of Warcraft is a trademark of Blizzard Entertainment. This is a fan project and is not affiliated with Blizzard.
