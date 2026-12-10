#!/usr/bin/env python3
"""Lagar web/norway.json: forenkla fylkespolygon (Kartverket via robhop/fylker-og-kommuner, CC BY 4.0)
og Svalbard frå Natural Earth (world-atlas). Bruk: build_map.py fylker.geojson countries-50m.json"""
import json, sys, math, pathlib

OUT = pathlib.Path(__file__).resolve().parent.parent / "artifact" / "norway.json"


def dp(pts, eps):
    """Douglas–Peucker-forenkling."""
    if len(pts) < 3:
        return pts
    a, b = pts[0], pts[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1e-12
    imax, dmax = 0, 0
    for i in range(1, len(pts) - 1):
        p = pts[i]
        d = abs(dy * (p[0] - a[0]) - dx * (p[1] - a[1])) / L if (dx or dy) else math.hypot(p[0]-a[0], p[1]-a[1])
        if d > dmax:
            imax, dmax = i, d
    if dmax > eps:
        return dp(pts[: imax + 1], eps)[:-1] + dp(pts[imax:], eps)
    return [a, b]


def ring(r, eps, minarea):
    r = [(round(x, 3), round(y, 3)) for x, y in r]
    area = abs(sum(r[i][0] * r[i - 1][1] - r[i - 1][0] * r[i][1] for i in range(len(r)))) / 2
    if area < minarea:
        return None
    s = dp(r, eps)
    return s if len(s) >= 4 else None


def main():
    fy = json.load(open(sys.argv[1]))
    out = {"fylker": [], "svalbard": []}
    for f in fy["features"]:
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        rings = [rr for p in polys for rr in [ring(p[0], 0.012, 0.0015)] if rr]
        out["fylker"].append({"n": f["properties"]["fylkesnavn"].split(" - ")[0], "r": rings})
    # Svalbard frå topojson
    topo = json.load(open(sys.argv[2]))
    sc, tr = topo["transform"]["scale"], topo["transform"]["translate"]
    arcs = []
    for a in topo["arcs"]:
        x = y = 0
        pts = []
        for dxx, dyy in a:
            x += dxx; y += dyy
            pts.append((x * sc[0] + tr[0], y * sc[1] + tr[1]))
        arcs.append(pts)
    def arc(i):
        return arcs[i] if i >= 0 else arcs[~i][::-1]
    nor = next(g for g in topo["objects"]["countries"]["geometries"] if g.get("id") == "578")
    polys = nor["arcs"] if nor["type"] == "MultiPolygon" else [nor["arcs"]]
    for p in polys:
        pts = [pt for i in p[0] for pt in arc(i)]
        if all(y > 74 for _, y in pts):
            rr = ring(pts, 0.02, 0.01)
            if rr:
                out["svalbard"].append(rr)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(out, separators=(",", ":")))
    print(OUT, OUT.stat().st_size, "bytes,", sum(len(f["r"]) for f in out["fylker"]), "ringar,", len(out["svalbard"]), "svalbard")


if __name__ == "__main__":
    main()
