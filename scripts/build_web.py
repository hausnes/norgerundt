#!/usr/bin/env python3
"""Lagar docs/episodes.json og docs/places.json frå data/episodes.json + data/places.json.

episodes.json: [[id, dato, sesongår, programleiar, [[tittel, sekund, stadindeks|-1], ...]], ...]
places.json:   [[namn, lat, lon, kommune, fylke, gjetta(0/1)], ...]
"""
import json, re, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from geocode import place_part, SKIP  # noqa: E402

FILLER = re.compile(r"^(vignett|mellomstikk|avslutning|åpning|konkurranse|god helg|rulletekst|norge rundt\s*\d|intro\b|programslutt|slutt$)", re.I)


def secs(iso):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?", iso or "")
    if not m:
        return 0
    h, mi, s = m.groups()
    return round(int(h or 0) * 3600 + int(mi or 0) * 60 + float(s or 0))


def main():
    eps = json.loads((ROOT / "data/episodes.json").read_text())
    geo = json.loads((ROOT / "data/places.json").read_text())
    places, pidx, out = [], {}, []
    for e in sorted(eps.values(), key=lambda e: (e["date"], e["id"])):
        segs = []
        for s in e["segs"]:
            t = re.sub(r"\s+", " ", s["t"]).strip()
            if not t or FILLER.match(t):
                continue
            raw = place_part(t)
            g = geo.get(raw) if raw and raw.lstrip("~").lower() not in SKIP else None
            pi = -1
            if isinstance(g, dict):
                key = (g["name"], g["lat"], g["lon"])
                if key not in pidx:
                    pidx[key] = len(places)
                    places.append([g["name"], g["lat"], g["lon"], g.get("kommune", ""), g.get("fylke", ""), 1 if g.get("guess") else 0])
                pi = pidx[key]
            segs.append([t, secs(s.get("at")), pi])
        out.append([e["id"], e["date"], e["year"], ", ".join(e["people"]), segs])
    w = ROOT / "docs"
    (w / "episodes.json").write_text("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in out) + "\n]\n")
    (w / "places.json").write_text("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in places) + "\n]\n")
    n = sum(len(r[4]) for r in out)
    placed = sum(1 for r in out for s in r[4] if s[2] >= 0)
    print(f"{len(out)} episodar, {n} innslag, {placed} plassert ({placed*100//n} %), {len(places)} stader")


if __name__ == "__main__":
    main()
