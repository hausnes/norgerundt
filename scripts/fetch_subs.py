#!/usr/bin/env python3
"""Hentar undertekstane (nb-ttv, teksting for hørselshemma) til episodane med yt-dlp.

Berre tekstfilene blir lasta ned, ikkje video. Filene hamnar i data/subs/ID.vtt, som ikkje
er i git (NRK sitt materiale). Episodar utan undertekst blir notert i data/subs/_mangler.json
slik at dei ikkje blir prøvde igjen (bruk --igjen for å prøve dei likevel).

    python3 scripts/fetch_subs.py 2018 2018
"""
import json, pathlib, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
SUBS = ROOT / "data" / "subs"
MISSING = SUBS / "_mangler.json"


def fetch(eid):
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run(
            ["yt-dlp", "-q", "--no-warnings", "--skip-download", "--write-subs", "--sub-langs", "nb-ttv",
             "-o", f"{tmp}/%(id)s.%(ext)s", f"https://tv.nrk.no/program/{eid}"],
            capture_output=True, text=True, timeout=180)
        vtt = list(pathlib.Path(tmp).glob("*.vtt"))
        if vtt:
            (SUBS / f"{eid}.vtt").write_bytes(vtt[0].read_bytes())
            return eid, "ok"
        return eid, "mangler" if r.returncode == 0 else "feil: " + (r.stderr.strip().splitlines() or ["?"])[-1]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    y0, y1 = (int(args[0]), int(args[1])) if len(args) == 2 else (0, 9999)
    SUBS.mkdir(parents=True, exist_ok=True)
    missing = set(json.loads(MISSING.read_text())) if MISSING.exists() else set()
    eps = json.loads((ROOT / "data" / "episodes.json").read_text())
    todo = [e["id"] for e in sorted(eps.values(), key=lambda e: e["date"])
            if y0 <= e["year"] <= y1 and not (SUBS / f'{e["id"]}.vtt').exists()
            and ("--igjen" in sys.argv or e["id"] not in missing)]
    print(len(todo), "episodar å hente")
    n = {"ok": 0, "mangler": 0, "feil": 0}
    with ThreadPoolExecutor(4) as ex:
        for i, (eid, res) in enumerate(ex.map(fetch, todo), 1):
            if res == "mangler":
                missing.add(eid)
            elif res == "ok":
                missing.discard(eid)
            else:
                print(eid, res)
            n[res.split(":")[0]] += 1
            if i % 25 == 0:
                print(i, "/", len(todo), n)
                MISSING.write_text(json.dumps(sorted(missing)))
    MISSING.write_text(json.dumps(sorted(missing)))
    print(n)


if __name__ == "__main__":
    main()
