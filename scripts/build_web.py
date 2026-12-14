#!/usr/bin/env python3
"""Lagar docs/episodes.json og docs/places.json frå data/episodes.json + data/places.json.

episodes.json: [[id, dato, sesongår, programleiar, [[tittel, sekund, stadindeks|-1, notat?], ...]], ...]

Manuelle rettingar i data/corrections.json går føre den automatiske plasseringa.
places.json:   [[namn, lat, lon, kommune, fylke, kjelde], ...]
               kjelde: 0 = tittel, 1 = gjetta frå tittel, 2 = undertekstar (data/subs_places.json, berre sikre treff)
"""
import json, re, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from geocode import place_part, candidates, SKIP  # noqa: E402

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
    corr_file = ROOT / "data/corrections.json"
    corr = json.loads(corr_file.read_text()) if corr_file.exists() else {}
    seg_fix, name_fix = corr.get("innslag", {}), corr.get("stadnamn", {})
    subs_file = ROOT / "data/subs_places.json"
    subs = json.loads(subs_file.read_text()) if subs_file.exists() else {}
    used = set()
    places, pidx, out = [], {}, []

    def as_geo(fix):
        """Stad frå korreksjonsfila: {"namn", "lat", "lon", "kommune"?, "fylke"?} eller null (= ingen stad)."""
        if fix is None:
            return None
        return {"name": fix["namn"], "lat": fix["lat"], "lon": fix["lon"],
                "kommune": fix.get("kommune", ""), "fylke": fix.get("fylke", "")}
    for e in sorted(eps.values(), key=lambda e: (e["date"], e["id"])):
        segs = []
        for s in e["segs"]:
            t = re.sub(r"\s+", " ", s["t"]).strip()
            if not t or FILLER.match(t):
                continue
            raw = place_part(t)
            g = geo.get(raw) if raw and raw.lstrip("~").lower() not in SKIP else None
            if isinstance(g, dict) and g.get("kind") != "region":
                # Vis namnet slik det står i tittelen («Selbu»), ikkje treffet i Kartverket («Selbu kirke»)
                g = dict(g, name=candidates(raw.lstrip("~"))[0])
            if raw and raw.lstrip("~") in name_fix:
                g = as_geo(name_fix[raw.lstrip("~")]); used.add("stadnamn:" + raw.lstrip("~"))
            if not isinstance(g, dict):
                sp = subs.get(f'{e["id"]}|{t}')
                if sp and sp.get("sikker"):
                    g = {"name": sp["namn"], "lat": sp["lat"], "lon": sp["lon"], "kommune": sp["kommune"],
                         "fylke": sp["fylke"], "src": 2}
            fix = seg_fix.get(f'{e["id"]}|{t}', {})
            if fix:
                used.add(f'{e["id"]}|{t}')
            if "stad" in fix:
                g = as_geo(fix["stad"])
            pi = -1
            if isinstance(g, dict):
                src = g.get("src") or (1 if g.get("guess") else 0)
                key = (g["name"], g["lat"], g["lon"], src)
                if key not in pidx:
                    pidx[key] = len(places)
                    places.append([g["name"], g["lat"], g["lon"], g.get("kommune", ""), g.get("fylke", ""), src])
                pi = pidx[key]
            row = [t, secs(s.get("at")), pi]
            if fix.get("notat"):
                row.append(fix["notat"])
            segs.append(row)
        out.append([e["id"], e["date"], e["year"], ", ".join(e["people"]), segs])
    w = ROOT / "docs"
    (w / "episodes.json").write_text("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in out) + "\n]\n")
    (w / "places.json").write_text("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in places) + "\n]\n")
    for k in list(seg_fix) + ["stadnamn:" + k for k in name_fix]:
        if k not in used:
            print("ÅTVARING: korreksjon treffer ikkje noko innslag:", k)
    n = sum(len(r[4]) for r in out)
    placed = sum(1 for r in out for s in r[4] if s[2] >= 0)
    from_subs = sum(1 for r in out for s in r[4] if s[2] >= 0 and places[s[2]][5] == 2)
    print(f"{len(out)} episodar, {n} innslag, {placed} plassert ({placed*100//n} %, av dei {from_subs} frå undertekstar), {len(places)} stader")


if __name__ == "__main__":
    main()
