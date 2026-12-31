"""Read the per-chunk area id (33.3 yd cells) of each world map from the client.

usage: extract_areas.py <wow dir> <out dir>
Writes area_<map>.npy, 1024 x 1024, indexed [row (south), col (east)].
"""
import os, struct, sys
import numpy as np
from casc import Casc, chunks


def main(wow, out, wdts):
    casc = Casc(wow, "wowf")
    for map_id, wdt_id in wdts.items():
        maid = next(p for k, p in chunks(casc.file(wdt_id)) if k == b"MAID")
        grid = np.zeros((1024, 1024), np.int32)
        for i in range(4096):
            root = struct.unpack_from("<I", maid, i * 32)[0]
            if not root:
                continue
            ty, tx = divmod(i, 64)
            for k, p in chunks(casc.file(root)):
                if k == b"MCNK":
                    ix, iy = struct.unpack_from("<II", p, 4)
                    grid[ty * 16 + iy, tx * 16 + ix] = struct.unpack_from("<I", p, 0x34)[0]
        np.save(os.path.join(out, f"area_{map_id}.npy"), grid)
        print(map_id, "cells", int((grid > 0).sum()), "areas", len(np.unique(grid)))


if __name__ == "__main__":
    import csv
    wow, out, map_csv = sys.argv[1:4]
    want = {0, 1, 2991}
    with open(map_csv, encoding="utf-8") as f:
        wdts = {int(r["ID"]): int(r["WdtFileDataID"]) for r in csv.DictReader(f) if int(r["ID"]) in want}
    main(wow, out, wdts)
