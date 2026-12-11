#!/usr/bin/env python3
"""Geokodar stadnamna i innslagstitlane ("Stad: Tema") med Kartverket sitt stadnamn-API.

Les data/episodes.json, skriv data/places.json (cache: namn -> treff).
"""
import json, re, subprocess, time, pathlib, urllib.parse
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
EP = ROOT / "data" / "episodes.json"
OUT = ROOT / "data" / "places.json"
API = "https://api.kartverket.no/stedsnavn/v1/sted"

# Lågare tal = betre kandidat
PRIORITY = [
    "By", "Kommune", "Annen administrativ inndeling", "Tettsted", "Tettsteddel", "Bygdelag (bygd)", "Fylke",
    "Øy", "Øy i sjø", "Landskapsområde", "Fjellområde", "Dal", "Fjord", "Halvøy",
    "Grend", "Bydel", "Øygruppe", "Øygruppe i sjø", "Fiskevær", "Tettbebyggelse",
    "Nasjonalpark", "Innsjø", "Elv", "Vik", "Fjell", "Havn", "Skog", "Bruk", "Gard",
]
RANK = {t: i for i, t in enumerate(PRIORITY)}

# Regionar som ikkje er offisielle stadnamn (eller gir dårlege treff)
MANUAL = {
    "hardanger": (60.35, 6.55, "Hardanger"), "sunnmøre": (62.3, 6.4, "Sunnmøre"),
    "nordmøre": (63.0, 8.3, "Nordmøre"), "romsdal": (62.55, 7.6, "Romsdal"),
    "sogn": (61.2, 6.6, "Sogn"), "østerdalen": (61.6, 11.2, "Østerdalen"),
    "gudbrandsdalen": (61.6, 9.7, "Gudbrandsdalen"), "hallingdal": (60.65, 9.0, "Hallingdal"),
    "valdres": (61.0, 9.2, "Valdres"), "telemark": (59.4, 8.4, "Telemark"),
    "finnmark": (70.0, 25.0, "Finnmark"), "lofoten": (68.2, 14.2, "Lofoten"),
    "vesterålen": (68.7, 15.0, "Vesterålen"), "jæren": (58.75, 5.65, "Jæren"),
    "svalbard": (78.22, 15.65, "Svalbard"), "helgeland": (66.0, 13.0, "Helgeland"),
    "trøndelag": (63.43, 10.4, "Trøndelag"), "nordland": (67.3, 14.4, "Nordland"),
    "troms": (69.65, 18.95, "Troms"), "vestlandet": (60.8, 6.0, "Vestlandet"),
    "sørlandet": (58.2, 8.0, "Sørlandet"), "nord-norge": (68.5, 16.0, "Nord-Noreg"),
    "hardangervidda": (60.1, 7.5, "Hardangervidda"), "jotunheimen": (61.55, 8.4, "Jotunheimen"),
    "dovrefjell": (62.25, 9.5, "Dovrefjell"), "setesdal": (59.1, 7.5, "Setesdal"),
    "namdalen": (64.6, 12.0, "Namdalen"), "ryfylke": (59.2, 6.2, "Ryfylke"),
    "nordfjord": (61.9, 6.2, "Nordfjord"), "sunnfjord": (61.45, 5.85, "Sunnfjord"),
    "akershus": (59.95, 11.1, "Akershus"), "østfold": (59.4, 11.3, "Østfold"),
    "hedmark": (61.4, 11.4, "Hedmark"), "oppland": (61.3, 9.4, "Oppland"),
    "buskerud": (60.2, 9.4, "Buskerud"), "vestfold": (59.2, 10.2, "Vestfold"),
    "aust-agder": (58.75, 8.4, "Aust-Agder"), "vest-agder": (58.3, 7.4, "Vest-Agder"),
    "rogaland": (59.0, 6.0, "Rogaland"), "hordaland": (60.3, 6.0, "Hordaland"),
    "sogn og fjordane": (61.5, 6.5, "Sogn og Fjordane"), "møre og romsdal": (62.6, 7.4, "Møre og Romsdal"),
    "sør-trøndelag": (63.2, 10.3, "Sør-Trøndelag"), "nord-trøndelag": (64.3, 11.8, "Nord-Trøndelag"),
    "andøya": (69.1, 15.85, "Andøya"), "bjørnøya": (74.43, 19.0, "Bjørnøya"),
    "jan mayen": (71.0, -8.5, "Jan Mayen"), "senja": (69.3, 17.4, "Senja"),
    "hitra": (63.55, 8.8, "Hitra"), "frøya": (63.72, 8.75, "Frøya"),
    "oslo": (59.913, 10.739, "Oslo"), "bergen": (60.392, 5.322, "Bergen"),
    "trondheim": (63.43, 10.395, "Trondheim"), "stavanger": (58.97, 5.733, "Stavanger"),
    "tromsø": (69.65, 18.956, "Tromsø"), "kristiansand": (58.146, 7.995, "Kristiansand"),
}

FOREIGN = {"amerika", "danmark", "sverige", "finland", "russland", "england", "skottland", "island",
           "tyskland", "frankrike", "spania", "italia", "afrika", "asia", "kina", "japan", "usa",
           "canada", "brasil", "india", "thailand", "hellas", "polen", "færøyene", "grønland",
           "irland", "nederland", "europa", "syden", "paris", "london", "berlin", "stockholm",
           "københavn", "nordpolen", "sørpolen", "antarktis", "kypros", "kenya", "nepal"}

SKIP = FOREIGN | {"norge", "noreg", "hele landet", "hele norge", "landet rundt", "utlandet"}


PREP = re.compile(r"\b(?:i|på|fra|frå|til)\s+((?:[A-ZÆØÅ][a-zæøåA-ZÆØÅ-]+)(?:\s[A-ZÆØÅ][a-zæøå-]+)?)")


def place_part(title):
    """'Osa: Nye arbeidsplasser' -> 'Osa'. 'Urmakeren i Sulitjelma' -> '~Sulitjelma' (gjetting).
    Returnerer None om titelen ikkje har stad."""
    if ":" in title:
        p = re.sub(r"\s+\d{4}$", "", title.split(":", 1)[0].strip())
        if p and not p.isdigit() and len(p) <= 45 and not re.match(r"^(NORGE RUNDT|Norge Rundt)", p):
            return p
    m = PREP.search(title)
    if m:
        return "~" + m.group(1)
    return None


def candidates(raw):
    """Lagar søkjeform og kvalifikatorar ('Ulvik, Hardanger', 'Botnen i Hardanger', 'Fjærholmen / Tønsberg').
    Kvalifikatorane er hjelp til å velje mellom like namn, ikkje krav."""
    s = re.sub(r"\s+", " ", raw).strip(" .")
    parts = re.split(r"\s*(?:,|/| - | – | og )\s*", s)
    first = parts[0]
    qual = [q for q in parts[1:] if q]
    m = re.match(r"^(.+?) i (.+)$", first)
    if m:
        first, q = m.group(1), m.group(2)
        qual.insert(0, q)
    return first.strip(), [q.strip().lower() for q in qual]


def lookup(name):
    q = urllib.parse.urlencode({"sok": name, "utkoordsys": 4258, "treffPerSide": 30, "side": 1})
    for n in range(4):
        r = subprocess.run(["curl", "-s", "-m", "30", f"{API}?{q}"], capture_output=True, text=True)
        try:
            return json.loads(r.stdout).get("navn", [])
        except ValueError:
            time.sleep(2 * (n + 1))
    return None


def best(name, quals):
    key = name.lower()
    if key in MANUAL:  # regionar og kjende stader er eintydige
        la, lo, nm = MANUAL[key]
        return {"lat": la, "lon": lo, "name": nm, "kind": "region", "kommune": "", "fylke": ""}
    hits = lookup(name)
    if hits is None:
        return "ERR"
    good = []
    for i, h in enumerate(hits):
        names = [s["skrivemåte"].lower() for s in (h.get("stedsnavn") or [])]
        if key not in names:
            continue
        kom = [k["kommunenavn"].lower() for k in (h.get("kommuner") or [])]
        fyl = [f["fylkesnavn"].lower() for f in (h.get("fylker") or [])]
        qmatch = any(q in kom or any(q in f for f in fyl) or (q in MANUAL) for q in quals)
        # Ligg treffet i ein kommune med same namn (Selbu kirke i Selbu), er det nesten alltid rett stad.
        # Prefiks (Andøya i Andøy) tel òg, men berre for tydelege stadtypar.
        rank = RANK.get(h["navneobjekttype"], 99)
        kscore = 0 if key in kom else (1 if any(k[:4] and key.startswith(k[:4]) for k in kom) and rank < 13 else 2)
        # Ved likt: stader som strekkjer seg over fleire kommunar (store øyar, fjordar) er oftast dei kjende
        score = (0 if qmatch else 1, kscore, rank, -len(kom), i)
        good.append((score, h, kom, fyl))
    if not good:
        if key in MANUAL:
            la, lo, nm = MANUAL[key]
            return {"lat": la, "lon": lo, "name": nm, "kind": "region", "kommune": "", "fylke": ""}
        return None
    good.sort(key=lambda g: g[0])
    score, h, kom, fyl = good[0]
    if score[2] >= 13 and score[1] != 0:
        # Usikkert treff (gard, bruk, vik …): sjå om det finst ein kommune med namnet
        kh = [x for x in (lookup(name + " kommune") or []) if x["navneobjekttype"] == "Kommune"]
        if kh:
            h = kh[0]
            kom = [k["kommunenavn"].lower() for k in (h.get("kommuner") or [])]
            score = (score[0], 0, RANK["Kommune"], 0, 0)
            good = [(score, h, kom, [])] + good
    if score[2] == 99 and score[1] == 2 and not quals:
        return None  # berre obskure treff (adresser o.l.) – for usikkert
    # Med kvalifikator til ein region (t.d. "i Hardanger"): vel treff nærast regionen
    if quals and score[0] == 1:
        q = next((q for q in quals if q in MANUAL), None)
        if q:
            la, lo, _ = MANUAL[q]
            good.sort(key=lambda g: (RANK.get(g[1]["navneobjekttype"], 99) > 40,
                                     (g[1]["representasjonspunkt"]["nord"] - la) ** 2 +
                                     ((g[1]["representasjonspunkt"]["øst"] - lo) * 0.5) ** 2))
            _, h, kom, fyl = good[0]
    p = h["representasjonspunkt"]
    return {
        "lat": round(p["nord"], 4), "lon": round(p["øst"], 4),
        "name": h["stedsnavn"][0]["skrivemåte"], "kind": h["navneobjekttype"],
        "kommune": ", ".join(k["kommunenavn"] for k in (h.get("kommuner") or [])),
        "fylke": ", ".join(f["fylkesnavn"].split(" - ")[0] for f in (h.get("fylker") or [])),
        "ambiguous": len({(g[1]['representasjonspunkt']['nord']//0.3, g[1]['representasjonspunkt']['øst']//0.6) for g in good if RANK.get(g[1]['navneobjekttype'],99) < 20}) > 1,
    }


def main():
    eps = json.loads(EP.read_text())
    cache = json.loads(OUT.read_text()) if OUT.exists() else {}
    raws = set()
    for e in eps.values():
        for s in e["segs"]:
            p = place_part(s["t"])
            if p and p.lstrip("~").lower() not in SKIP:
                raws.add(p)
    todo = [r for r in sorted(raws) if r not in cache or cache[r] == "ERR"]
    print(len(raws), "stadnamn,", len(todo), "å slå opp")

    def one(raw):
        guess = raw.startswith("~")
        name, quals = candidates(raw.lstrip("~"))
        res = best(name, quals)
        if guess and isinstance(res, dict):
            if res["kind"] != "region" and RANK.get(res["kind"], 99) >= 13:
                res = None  # gjetting: berre tydelege stader (by, bygd, øy ...)
            else:
                res["guess"] = True
        return raw, res

    with ThreadPoolExecutor(8) as ex:
        for n, (raw, res) in enumerate(ex.map(one, todo), 1):
            cache[raw] = res
            if n % 200 == 0:
                OUT.write_text(json.dumps(cache, ensure_ascii=False))
                print(n, "/", len(todo))
    OUT.write_text(json.dumps(cache, ensure_ascii=False))
    ok = sum(1 for v in cache.values() if isinstance(v, dict))
    print(f"{ok}/{len(cache)} stadnamn plassert")


if __name__ == "__main__":
    main()
