"""Build the terrain tile pyramid from the minimap textures in a local client.

usage: build_tiles.py <wow dir> <Map.csv> <site dir>
"""
import csv, json, os, struct, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from PIL import Image
from casc import Casc, chunks
from layout import MAPS, MAX_ZOOM

SEA = np.array([10, 28, 44], np.float32)  # added to the client's near-black water
BACKGROUND = (13, 30, 45)
QUALITY = 76


def decode_blp(b):
    """First mip of a DXT-compressed BLP2."""
    assert b[:4] == b"BLP2" and b[8] == 2, b[:12]
    w, h = struct.unpack_from("<II", b, 12)
    off, = struct.unpack_from("<I", b, 20)
    size, = struct.unpack_from("<I", b, 84)
    return Image.frombytes("RGBA", (w, h), b[off:off + size], "bcn", ({0: 1, 1: 2, 7: 3}[b[10]],)).convert("RGB")


def main(wow, map_csv, site):
    casc = Casc(wow, "wowf")
    with open(map_csv, encoding="utf-8") as f:
        wdts = {int(r["ID"]): int(r["WdtFileDataID"]) for r in csv.DictReader(f) if int(r["ID"]) in MAPS}
    jobs = []
    for m, (dc, dr, c0, c1, r0, r1) in MAPS.items():
        maid = next(p for k, p in chunks(casc.file(wdts[m])) if k == b"MAID")
        for ty in range(r0, r1 + 1):
            for tx in range(c0, c1 + 1):
                fid = struct.unpack_from("<8I", maid, (ty * 64 + tx) * 32)[7]
                if fid:
                    jobs.append((tx + dc, ty + dr, fid))
    assert len({j[:2] for j in jobs}) == len(jobs), "maps overlap on the canvas"

    out = os.path.join(site, "tiles")

    def save(z, x, y, im):
        d = os.path.join(out, str(z), str(x))
        os.makedirs(d, exist_ok=True)
        im.save(os.path.join(d, f"{y}.webp"), "WEBP", quality=QUALITY, method=4)

    def native(job):
        x, y, fid = job
        im = decode_blp(casc.file(fid))
        a = np.asarray(im, np.float32)
        if a.max() < 24:  # open sea
            return None
        dark = np.clip(1 - a.mean(2, keepdims=True) / 40, 0, 1)
        im = Image.fromarray((a + SEA * dark).clip(0, 255).astype(np.uint8))
        save(MAX_ZOOM, x, y, im)
        return (x, y), im.resize((256, 256), Image.BOX)

    index = {}
    with ThreadPoolExecutor(8) as pool:
        level = dict(r for r in pool.map(native, jobs) if r)
        index[MAX_ZOOM] = sorted(level)
        for z in range(MAX_ZOOM - 1, -1, -1):
            prev = level

            def parent(key):
                im = Image.new("RGB", (512, 512), BACKGROUND)
                for dx in (0, 1):
                    for dy in (0, 1):
                        child = prev.get((key[0] * 2 + dx, key[1] * 2 + dy))
                        if child:
                            im.paste(child, (dx * 256, dy * 256))
                save(z, *key, im)
                return key, im.resize((256, 256), Image.BOX)

            level = dict(pool.map(parent, sorted({(x // 2, y // 2) for x, y in prev})))
            index[z] = sorted(level)
    # Tiles that exist, so the page never asks for a missing one: zoom -> column -> rows.
    listing = {}
    for z, keys in index.items():
        cols = listing.setdefault(str(z), {})
        for x, y in keys:
            cols.setdefault(str(x), []).append(y)
    os.makedirs(os.path.join(site, "data"), exist_ok=True)
    with open(os.path.join(site, "data", "tiles.json"), "w") as f:
        json.dump(listing, f, separators=(",", ":"))
    print({z: len(k) for z, k in index.items()}, "sea skipped", len(jobs) - len(index[MAX_ZOOM]))


if __name__ == "__main__":
    main(*sys.argv[1:4])
