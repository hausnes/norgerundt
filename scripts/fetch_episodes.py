#!/usr/bin/env python3
"""Hentar alle Norge Rundt-episodar og innslag (indexPoints) frå NRK sitt opne PSAPI.

Bruk: python3 scripts/fetch_episodes.py [frå_år] [til_år]
Lagrar data/episodes.json (slår saman med eksisterande data).
"""
import json, sys, time, subprocess, pathlib
from concurrent.futures import ThreadPoolExecutor

API = "https://psapi.nrk.no"
SERIES = "norge-rundt"
OUT = pathlib.Path(__file__).resolve().parent.parent / "data" / "episodes.json"
UA = {"User-Agent": "norgerundt-index/1.0"}


def get(path, tries=4):
    """Hentar JSON via curl (unngår sertifikatproblem i macOS-Python)."""
    for n in range(tries):
        r = subprocess.run(
            ["curl", "-s", "-m", "30", "-A", UA["User-Agent"], "-w", "\n%{http_code}", API + path],
            capture_output=True, text=True,
        )
        body, _, code = r.stdout.rpartition("\n")
        if code == "404":
            return None
        if code == "200":
            try:
                return json.loads(body)
            except ValueError:
                pass
        time.sleep(1.5 * (n + 1))
    return None


def season(year):
    d = get(f"/tv/catalog/series/{SERIES}/seasons/{year}")
    if not d:
        return []
    emb = d.get("_embedded", {})
    inst = emb.get("instalments") or emb.get("episodes") or []
    return inst


def segments(prf):
    m = get(f"/playback/metadata/program/{prf}")
    if not m:
        return None, []
    pre = m.get("preplay", {})
    pts = [
        {"t": p.get("title", "").strip(), "at": p.get("startPoint")}
        for p in pre.get("indexPoints") or []
        if p.get("title")
    ]
    return pre.get("description"), pts


def main():
    y0 = int(sys.argv[1]) if len(sys.argv) > 1 else 1970
    y1 = int(sys.argv[2]) if len(sys.argv) > 2 else 2026
    data = json.loads(OUT.read_text()) if OUT.exists() else {}
    for year in range(y0, y1 + 1):
        inst = season(year)
        if not inst:
            continue
        def one(e):
            prf = e["prfId"]
            desc, segs = segments(prf)
            return prf, {
                "id": prf,
                "title": e["titles"]["title"],
                "sub": e["titles"].get("subtitle") or "",
                "desc": desc or "",
                "date": (e.get("releaseDateOnDemand") or "")[:10],
                "first": e.get("firstTransmissionDateDisplayValue"),
                "year": year,
                "dur": e.get("durationInSeconds"),
                "people": [c["name"] for c in e.get("contributors") or []],
                "segs": segs,
            }
        with ThreadPoolExecutor(6) as ex:
            for prf, rec in ex.map(one, inst):
                data[prf] = rec
        print(year, len(inst), "episodar", file=sys.stderr)
        OUT.write_text(json.dumps(data, ensure_ascii=False, indent=0))
    print(len(data), "totalt", file=sys.stderr)


if __name__ == "__main__":
    main()
