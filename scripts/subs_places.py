#!/usr/bin/env python3
"""Finn stad for innslag ut frå undertekstane (data/subs/*.vtt, sjå fetch_subs.py).

For kvart innslag blir teksten mellom innslaget sitt starttidspunkt og neste innslag lesen.
Ord med stor forbokstav (som ikkje er vanlege ord) blir slått opp i Kartverket sitt stadnamn-API.
Kvar kandidat får poeng etter kor tidleg og kor ofte han er nemnd, om han står etter
«i/på/ved/fra …» og kva slags stad det er. Andre stader som er nemnde i same innslag
(kommune, fylke, region) blir brukte til å velje rett når fleire stader har same namn.

Skriv:
  data/subs_geo.json     cache: namn -> treff i Kartverket (kan ligge i git)
  data/subs_places.json  "EPISODE-ID|innslagstittel" -> stad (berre koordinatar, ingen tekst)
  data/subs/_rapport.html  gjennomgang med sitat frå teksten (ikkje i git)

    python3 scripts/subs_places.py [år_frå år_til]
"""
import collections, html, json, math, pathlib, re, sys
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from geocode import lookup, RANK, MANUAL, SKIP, place_part  # noqa: E402
from build_web import secs, FILLER  # noqa: E402

SUBS = ROOT / "data" / "subs"
CACHE = ROOT / "data" / "subs_geo.json"
OUT = ROOT / "data" / "subs_places.json"

PREP = r"(?:i|på|ved|fra|frå|til|utenfor|utanfor|nær|over|mot|rundt|innerst i|ytterst på|hjemkommunen|kommunen|bygda|byen|øya|nord for|sør for|vest for|øst for)"
# Fylke slik dei står i Kartverket (2024-inndelinga), og eldre namn/regionar som peikar dit
FYLKE = {
    "trøndelag": "trøndelag", "sør-trøndelag": "trøndelag", "nord-trøndelag": "trøndelag",
    "namdalen": "trøndelag", "nordland": "nordland", "helgeland": "nordland", "lofoten": "nordland",
    "vesterålen": "nordland", "salten": "nordland", "troms": "troms", "nord-troms": "troms",
    "senja": "troms", "finnmark": "finnmark", "øst-finnmark": "finnmark", "vest-finnmark": "finnmark",
    "vestland": "vestland", "hordaland": "vestland", "sogn og fjordane": "vestland", "sogn": "vestland",
    "hardanger": "vestland", "sunnfjord": "vestland", "nordfjord": "vestland", "møre og romsdal": "møre og romsdal",
    "sunnmøre": "møre og romsdal", "nordmøre": "møre og romsdal", "romsdal": "møre og romsdal",
    "rogaland": "rogaland", "jæren": "rogaland", "ryfylke": "rogaland", "agder": "agder",
    "aust-agder": "agder", "vest-agder": "agder", "sørlandet": "agder", "setesdal": "agder",
    "telemark": "telemark", "vestfold": "vestfold", "buskerud": "buskerud", "hallingdal": "buskerud",
    "akershus": "akershus", "romerike": "akershus", "follo": "akershus", "østfold": "østfold",
    "oslo": "oslo", "innlandet": "innlandet", "hedmark": "innlandet", "oppland": "innlandet",
    "valdres": "innlandet", "gudbrandsdalen": "innlandet", "østerdalen": "innlandet", "toten": "innlandet",
    "solør": "innlandet", "hadeland": "innlandet",
}
# Ord som ofte står med stor forbokstav, men aldri er rett stad for eit innslag
# Fylke og landsdelar er berre reserve når ingen meir presis stad er nemnd
AREAS = set(FYLKE) | {"vestlandet", "sørlandet", "nord-norge", "østlandet", "midt-norge", "nord-noreg", "innlandet"}
NOT_PLACE = {"norge rundt", "nrk", "velkommen", "gud", "jesus", "jul", "påske", "røde kors", "posten",
             "frelsesarmeen", "kongen", "dronningen", "sametinget", "stortinget", "storting"}

LEAD = 8      # sekund før innslaget som høyrer til det (introduksjon)
WINDOW = 150  # sekund av innslaget som blir lesne

TOKEN = re.compile(r"[A-ZÆØÅ][a-zæøåA-ZÆØÅéü]+(?:-[A-ZÆØÅa-zæøå][a-zæøå]+)*")


def cues(path):
    out = []
    for blk in path.read_text(errors="replace").replace("\r", "").split("\n\n"):
        m = re.search(r"(?:(\d+):)?(\d+):([\d.]+) -->", blk)
        if not m:
            continue
        t = int(m[1] or 0) * 3600 + int(m[2]) * 60 + float(m[3])
        txt = " ".join(l for l in blk.split("\n") if "-->" not in l and not l.strip().isdigit())
        txt = re.sub(r"<[^>]+>|\{[^}]*\}", "", txt)
        txt = re.sub(r"\s+-\s+-\s+", " ", txt)  # «... - - ...» = setninga held fram i neste tekst
        txt = re.sub(r"(\w)- (\w)", r"\1\2", txt)  # «skrift- språk» -> «skriftspråk»
        out.append((t, re.sub(r"\s+", " ", txt).strip()))
    return out


def segments(e, cl):
    """[(tittel, start, [(t, tekst), ...])] for innslaga i episoden."""
    S = e["segs"]
    res = []
    for i, s in enumerate(S):
        t = re.sub(r"\s+", " ", s["t"]).strip()
        a = secs(s.get("at"))
        b = secs(S[i + 1].get("at")) if i + 1 < len(S) else 10 ** 6
        # Programleiaren presenterer neste innslag rett før det startar («Nå skal vi til Burfjord»),
        # og mellomstikk blir fortalde bit for bit på slutten av innslaga. Difor: frå litt før start,
        # til litt før neste innslag, og berre dei første minutta.
        mellom = "mellomstikk" in t.lower()
        end = b - LEAD if mellom else min(b - LEAD, a + WINDOW)
        txt = []
        for tt, x in cl:
            if a - LEAD <= tt < end:
                # Mellomstikk/opning: det etter «Velkommen til Norge Rundt» presenterer neste innslag
                cut = re.split(r"Velkommen til Norge Rundt", x, flags=re.I)
                if len(cut) > 1:
                    txt.append((tt - a, cut[0]))
                    break
                txt.append((tt - a, x))
        res.append((t, a, txt))
    return res


def mentions(txt):
    """Kandidatar i teksten: [(namn, sekund, etter_preposisjon, sitat)]."""
    out = []
    for t, line in txt:
        for m in TOKEN.finditer(line):
            pre = line[:m.start()]
            word = m.group(0)
            after_prep = bool(re.search(r"(?:^|\s)" + PREP + r"\s+$", pre, re.I))
            sent_start = not pre.strip() or pre.rstrip()[-1] in ".!?:-«\""
            # «Sindre Torp», «Håkon Grimstad Dahle»: etternamn som liknar stadnamn
            person = not after_prep and bool(re.search(r"[A-ZÆØÅ][a-zæøå]+ $", pre)) \
                and not re.search(r"(?:^|\s)og [A-ZÆØÅ][a-zæøå]+ $", pre)
            cands = [word]
            # To- og treordsnamn: «Lille Presteskjær», «Møre og Romsdal», «Sogn og Fjordane»
            rest = line[m.end():]
            m2 = re.match(r" (og )?([A-ZÆØÅ][a-zæøå]+(?:-[A-ZÆØÅ][a-zæøå]+)?)", rest)
            if m2:
                cands.insert(0, word + m2.group(0))
            for c in cands:
                out.append((c, t, after_prep, person, line))
    return out


def common_words(all_text):
    """Ord som oftare står med liten forbokstav enn stor midt i ei setning = vanlege ord."""
    low, cap = collections.Counter(), collections.Counter()
    for line in all_text:
        for i, w in enumerate(re.findall(r"[\wæøåÆØÅ-]+|[.!?]", line)):
            if w[0].islower():
                low[w] += 1
            elif w[0].isupper() and i > 0:
                cap[w.lower()] += 1
    return {w for w in low if low[w] >= 3 and low[w] > cap[w]}


def geo_lookup(name):
    hits = lookup(name)
    if hits is None:
        return name, None
    res = parse_hits(name, hits)
    if not any(RANK.get(h["k"], 99) <= RANK["Tettsted"] for h in res):
        # Kommunar heiter «X kommune» i Kartverket og kjem ikkje alltid med i søket på «X»
        res += parse_hits(name, [h for h in (lookup(name + " kommune") or [])
                                 if h["navneobjekttype"] in ("Kommune", "Annen administrativ inndeling")], loose=True)
    return name, res


def parse_hits(name, hits, loose=False):
    res = []
    for h in hits:
        names = [s["skrivemåte"].lower() for s in (h.get("stedsnavn") or [])]
        if name.lower() not in names and not (loose and name.lower() + " kommune" in names):
            continue
        rank = RANK.get(h["navneobjekttype"], 99)
        if rank >= 30:
            continue
        p = h["representasjonspunkt"]
        res.append({"n": re.sub(r" kommune$", "", h["stedsnavn"][0]["skrivemåte"]), "k": h["navneobjekttype"],
                    "lat": round(p["nord"], 4), "lon": round(p["øst"], 4),
                    "kom": [k["kommunenavn"] for k in (h.get("kommuner") or [])],
                    "fyl": [f["fylkesnavn"].split(" - ")[0] for f in (h.get("fylker") or [])]})
    return res


def dist(a, b):
    return math.hypot(a[0] - b[0], (a[1] - b[1]) * math.cos(math.radians(a[0])))


def pick_hit(name, hits, ctx_fylke, ctx_kom, ctx_region):
    """Vel rett treff blant like namn. Returnerer (treff, sikker)."""
    hits = [h for h in hits if h["kom"]]  # utan kommune = utlandet (Skagen i Danmark)
    if not hits:
        return None, False
    def score(h):
        r = RANK.get(h["k"], 99)
        in_kom = any(k.lower() in ctx_kom for k in h["kom"])
        in_fyl = any(f.lower() in ctx_fylke for f in h["fyl"])
        near = any(dist((h["lat"], h["lon"]), MANUAL[x][:2]) < 1.2 for x in ctx_region)
        own_kom = name.lower() in [k.lower() for k in h["kom"]]  # Sigdal i Sigdal kommune
        return (0 if in_kom else 1, 0 if (in_fyl or near) else 1, 0 if own_kom else 1, r)
    hits = sorted(hits, key=score)
    best = hits[0]
    s = score(best)
    spread = {(round(h["lat"] / 0.5), round(h["lon"] / 1.0)) for h in hits}
    sure = len(spread) <= 1 or s[0] == 0 or s[1] == 0 or (s[2] == 0 and RANK.get(best["k"], 99) <= 3)
    if (ctx_fylke or ctx_region) and s[1] == 1:
        sure = False  # teksten nemner eit anna fylke/region enn der treffet ligg
    return best, sure


def place_for(txt, geo, common, fixed):
    """fixed: namn (små bokstavar) -> faste koordinatar (MANUAL og stadnamn-rettingar)."""
    ms = mentions(txt)
    found = collections.defaultdict(lambda: {"score": 0.0, "first": 1e9, "prep": False, "quote": "", "rank": 99})
    for name, t, prep, person, line in ms:
        key = name.lower()
        if key in SKIP or key in NOT_PLACE or key in common or len(name) < 3:
            continue
        if key not in fixed and not any(h["kom"] for h in geo.get(name) or []):
            continue
        if person and key not in fixed:
            continue
        hits = geo.get(name) or []
        best_rank = 0 if key in fixed else min(RANK.get(h["k"], 99) for h in hits if h["kom"])
        if not prep and best_rank > RANK["Fylke"]:
            continue  # små stader (øy, dal, gard …) berre når dei står etter «i/på/ved …»
        w = (2.0 if prep else 1.0) * (1.5 if t < 45 else 1.0)
        if best_rank <= 6:
            w *= 1.3
        f = found[name]
        f["score"] += w
        if t < f["first"]:
            f["first"], f["quote"] = t, line
        f["prep"] |= prep
        f["rank"] = best_rank
    if not found:
        return None, []
    # Kontekst for å velje mellom like namn
    # Svake kandidatar (nemnde éin gong, seint, utan «i/på …») blir ikkje brukte
    found = {n: f for n, f in found.items() if f["prep"] or f["score"] >= 1.5 or f["rank"] <= RANK["Kommune"]}
    if not found:
        return None, []
    names = {n.lower() for n in found}
    ctx_fylke = {FYLKE[n] for n in names if n in FYLKE}
    ctx_region = {n for n in names if n in MANUAL and n in AREAS}
    ctx_kom = {n for n in names if any("Kommune" == h["k"] or "By" == h["k"] for h in (geo.get(n.title()) or geo.get(n) or []))}
    ranked = []
    for name, f in found.items():
        key = name.lower()
        region = key in AREAS or (key not in fixed and all(RANK.get(h["k"], 99) == RANK["Fylke"] for h in geo.get(name) or [{"k": ""}]))
        if key in fixed:
            hit, sure = fixed[key], True
        else:
            hit, sure = pick_hit(name, geo.get(name) or [], ctx_fylke, ctx_kom - {key}, ctx_region - {key})
        if not hit:
            continue
        # Regionar og fylke er berre reserve når ingen meir presis stad er nemnd
        ranked.append(((1 if region else 0, -f["score"], f["first"]), name, hit, sure, f))
    if not ranked:
        return None, []
    ranked.sort(key=lambda r: r[0])
    _, name, hit, sure, f = ranked[0]
    # Ein meir presis stad inne i den kommunen/byen som vann («Hillevåg» + «Stavanger»)
    if hit["k"] in ("fast", "By", "Kommune", "Annen administrativ inndeling"):
        top = re.sub(r" kommune$", "", hit["n"]).lower()
        for r in ranked[1:]:
            if r[0][0] == 0 and r[2]["k"] not in ("fast", "region", "By", "Kommune") \
                    and top in [k.lower() for k in r[2]["kom"]] and -r[0][1] >= 1.5:
                _, name, hit, sure, f = r
                sure = True
                break
    # Sikker berre med tydeleg prov: nemnd tidleg etter «i/på …», eller fleire gonger,
    # og klart sterkare enn andre stader som ligg eit anna sted
    rivals = [-r[0][1] for r in ranked if r[1] != name and r[0][0] == 0
              and dist((r[2]["lat"], r[2]["lon"]), (hit["lat"], hit["lon"])) > 0.3]
    strong = f["score"] >= 2.5 or (f["prep"] and f["first"] < 45)
    if not strong or (rivals and max(rivals) >= f["score"] * 0.6) or hit["k"] == "region" or ranked[0][0][0] == 1:
        sure = False
    res = {"namn": hit["n"], "lat": hit["lat"], "lon": hit["lon"], "kommune": ", ".join(hit["kom"]),
           "fylke": ", ".join(hit["fyl"]), "type": hit["k"], "sikker": sure}
    return (res, f["quote"]), [(r[1], round(-r[0][1], 1)) for r in ranked[:4]]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    y0, y1 = (int(args[0]), int(args[1])) if len(args) == 2 else (0, 9999)
    eps = [e for e in sorted(json.loads((ROOT / "data/episodes.json").read_text()).values(), key=lambda e: e["date"])
           if y0 <= e["year"] <= y1 and (SUBS / f'{e["id"]}.vtt').exists()]
    allcues = {e["id"]: cues(SUBS / f'{e["id"]}.vtt') for e in eps}
    # Vanlege ord blir rekna ut frå alle nedlasta undertekstar, ikkje berre utvalet
    corpus = [x for p in SUBS.glob("*.vtt") for _, x in (allcues.get(p.stem) or cues(p))]
    common = common_words(corpus)

    geo = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    want = set()
    segs = []
    for e in eps:
        for title, a, txt in segments(e, allcues[e["id"]]):
            if not title or FILLER.match(title):
                continue
            segs.append((e, title, a, txt))
            for name, *_ in mentions(txt):
                if name.lower() not in common and name.lower() not in SKIP and len(name) >= 3:
                    want.add(name)
    todo = sorted(n for n in want if n not in geo or geo[n] is None)
    print(len(segs), "innslag,", len(want), "kandidatnamn,", len(todo), "å slå opp")
    with ThreadPoolExecutor(8) as ex:
        for i, (n, res) in enumerate(ex.map(geo_lookup, todo), 1):
            geo[n] = res
            if i % 500 == 0:
                print(i, "/", len(todo))
                CACHE.write_text(json.dumps(geo, ensure_ascii=False, sort_keys=True))
    CACHE.write_text(json.dumps(geo, ensure_ascii=False, sort_keys=True))

    fixed = {k: {"n": nm, "k": "region" if k in AREAS else "fast", "lat": la, "lon": lo, "kom": [], "fyl": []}
             for k, (la, lo, nm) in MANUAL.items()}
    corr = ROOT / "data" / "corrections.json"
    for k, v in (json.loads(corr.read_text()).get("stadnamn", {}) if corr.exists() else {}).items():
        if v:
            fixed[k.lower()] = {"n": v["namn"], "k": "retta", "lat": v["lat"], "lon": v["lon"],
                                "kom": [v.get("kommune")] if v.get("kommune") else [], "fyl": [v.get("fylke")] if v.get("fylke") else []}
    out = json.loads(OUT.read_text()) if OUT.exists() else {}
    rows = []
    for e, title, a, txt in segs:
        key = f'{e["id"]}|{title}'
        r, ranked = place_for(txt, geo, common, fixed)
        if r:
            out[key] = r[0]
        else:
            out.pop(key, None)
        rows.append((e, title, a, r, ranked, place_part(title)))
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=0, sort_keys=True))
    report(rows)
    n = len(rows)
    found = sum(1 for r in rows if r[3])
    sure = sum(1 for r in rows if r[3] and r[3][0]["sikker"])
    print(f"{n} innslag: {found} fekk stad ({found*100//max(n,1)} %), {sure} av dei sikre")


def report(rows):
    h = ["<!doctype html><meta charset=utf-8><title>Stader frå undertekstar</title><style>"
         "body{font:14px system-ui;margin:2em}td{padding:4px 8px;border-bottom:1px solid #ddd;vertical-align:top}"
         ".u{color:#a60}.n{color:#999}q{color:#555;font-style:italic}</style><table>"
         "<tr><th>Dato<th>Innslag<th>Stad frå tittel<th>Stad frå undertekst<th>Sitat<th>Kandidatar"]
    for e, title, a, r, ranked, tp in rows:
        url = f'https://tv.nrk.no/program/{e["id"]}?t={int(a)}'
        if r:
            p, quote = r
            cls = "" if p["sikker"] else "u"
            where = (f'<span class={cls}><a href="https://norgeskart.no/#!?zoom=11&lat={p["lat"]}&lon={p["lon"]}&project=norgeskart&layers=1002&markerLat={p["lat"]}&markerLon={p["lon"]}">'
                     f'{html.escape(p["namn"])}</a> ({html.escape(p["type"])}; {html.escape(p["kommune"])}, {html.escape(p["fylke"])})'
                     f'{"" if p["sikker"] else " – usikker"}</span>')
            q = f"<q>{html.escape(quote)}</q>"
        else:
            where, q = "<span class=n>–</span>", ""
        h.append(f'<tr><td>{e["date"]}<td><a href="{url}">{html.escape(title)}</a><td>{html.escape(tp or "")}'
                 f'<td>{where}<td>{q}<td class=n>{html.escape(", ".join(f"{n} {s}" for n, s in ranked))}')
    (SUBS / "_rapport.html").write_text("\n".join(h))


if __name__ == "__main__":
    main()
