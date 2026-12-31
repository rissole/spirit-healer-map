"""Minimal read-only reader for a local World of Warcraft CASC archive.

Only what this project needs: look a file up by FileDataID and return its bytes.
Encrypted chunks are returned as zeroes.
"""
import mmap, os, struct, zlib
from bisect import bisect_right


class Casc:
    def __init__(self, wow_dir, product):
        self.data = os.path.join(wow_dir, "Data", "data")
        self.config = os.path.join(wow_dir, "Data", "config")
        build_key = self._build_key(wow_dir, product)
        self.build = self._read_config(build_key)
        self._load_indices()
        self._maps = {}
        self._load_encoding()
        self._load_root()

    @staticmethod
    def _build_key(wow_dir, product):
        with open(os.path.join(wow_dir, ".build.info"), encoding="utf-8") as f:
            rows = [l.rstrip("\n").split("|") for l in f if l.strip()]
        head = [h.split("!")[0] for h in rows[0]]
        for r in rows[1:]:
            d = dict(zip(head, r))
            if d["Product"] == product:
                return d["Build Key"]
        raise SystemExit(f"product {product!r} is not installed in {wow_dir}")

    def _read_config(self, key):
        out = {}
        with open(os.path.join(self.config, key[:2], key[2:4], key), encoding="utf-8") as f:
            for line in f:
                if " = " in line:
                    k, v = line.rstrip("\n").split(" = ", 1)
                    out[k] = v.split(" ")
        return out

    def _load_indices(self):
        newest = {}
        for name in os.listdir(self.data):
            if name.endswith(".idx"):
                bucket, ver = name[:2], int(name[2:10], 16)
                if ver >= newest.get(bucket, (-1, ""))[0]:
                    newest[bucket] = (ver, name)
        self.index = {}
        for _, name in newest.values():
            with open(os.path.join(self.data, name), "rb") as f:
                b = f.read()
            (hlen,) = struct.unpack_from("<I", b, 0)
            pos = (8 + hlen + 15) & ~15
            (size,) = struct.unpack_from("<I", b, pos)
            pos += 8
            for p in range(pos, pos + size - 17, 18):
                k = b[p:p + 9]
                if k not in self.index:
                    v = int.from_bytes(b[p + 9:p + 14], "big")
                    self.index[k] = (v >> 30, v & 0x3FFFFFFF, int.from_bytes(b[p + 14:p + 18], "little"))

    def _archive(self, n):
        if n not in self._maps:
            f = open(os.path.join(self.data, f"data.{n:03d}"), "rb")
            self._maps[n] = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        return self._maps[n]

    def by_ekey(self, ekey):
        loc = self.index.get(ekey[:9])
        if not loc:
            return None
        arc, off, size = loc
        return blte(self._archive(arc)[off + 30:off + size])

    def _load_encoding(self):
        e = self.by_ekey(bytes.fromhex(self.build["encoding"][1]))
        assert e[:2] == b"EN"
        page_kb, = struct.unpack_from(">H", e, 5)
        pages, = struct.unpack_from(">I", e, 9)
        espec, = struct.unpack_from(">I", e, 18)
        self._enc, self._enc_page = e, page_kb * 1024
        idx = 22 + espec
        self._enc_first = [e[idx + i * 32: idx + i * 32 + 16] for i in range(pages)]
        self._enc_base = idx + pages * 32

    def ekey(self, ckey):
        i = bisect_right(self._enc_first, ckey) - 1
        if i < 0:
            return None
        p = self._enc_base + i * self._enc_page
        end = p + self._enc_page
        while p < end and self._enc[p]:
            n = self._enc[p]
            if self._enc[p + 6:p + 22] == ckey:
                return self._enc[p + 22:p + 38]
            p += 22 + 16 * n
        return None

    def _load_root(self):
        r = self.by_ekey(self.ekey(bytes.fromhex(self.build["root"][0])))
        assert r[:4] == b"TSFM", r[:4]
        hsize, version = struct.unpack_from("<II", r, 4)
        p = hsize
        self.root = {}
        while p < len(r):
            if version >= 2:
                n, locale, c1, c2, c3 = struct.unpack_from("<IIIIB", r, p)
                p += 17
                content = c1 | c2 | (c3 << 17)
            else:
                n, content, locale = struct.unpack_from("<III", r, p)
                p += 12
            deltas = struct.unpack_from(f"<{n}i", r, p)
            p += 4 * n
            keys = p
            p += 16 * n
            if not content & 0x10000000:
                p += 8 * n
            if not locale & 0x2:  # enUS
                continue
            fid = -1
            for i, d in enumerate(deltas):
                fid += d + 1
                self.root.setdefault(fid, r[keys + 16 * i: keys + 16 * i + 16])

    def file(self, fdid):
        ckey = self.root.get(fdid)
        ek = ckey and self.ekey(ckey)
        return self.by_ekey(ek) if ek else None


def blte(b):
    if b[:4] != b"BLTE":
        return None
    hsize, = struct.unpack_from(">I", b, 4)
    if not hsize:
        return _chunk(b[8:], None)
    n = int.from_bytes(b[9:12], "big")
    out, p = [], hsize
    for i in range(n):
        csize, dsize = struct.unpack_from(">II", b, 12 + i * 24)
        out.append(_chunk(b[p:p + csize], dsize))
        p += csize
    return b"".join(out)


def _chunk(c, dsize):
    mode = c[:1]
    if mode == b"N":
        return c[1:]
    if mode == b"Z":
        return zlib.decompress(c[1:])
    if mode == b"F":
        return blte(c[1:])
    return b"\0" * (dsize or 0)


def chunks(b):
    """Yield (magic, payload) for the reversed-magic chunks in WDT/ADT files."""
    p = 0
    while p + 8 <= len(b):
        magic = b[p:p + 4][::-1]
        size, = struct.unpack_from("<I", b, p + 4)
        yield magic, b[p + 8:p + 8 + size]
        p += 8 + size
