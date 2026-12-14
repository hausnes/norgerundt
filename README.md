# Norge Rundt på kart

Uoffisielt, søkbart kart over alle innslag i NRK sitt Norge Rundt-arkiv (1976–i dag).
Live på https://www.hausnes.no/norgerundt/ (GitHub Pages frå `docs/`). Heilt statisk side – ingen database, ingen server-kode. Kartet brukar Kartverket sine topografiske fliser (CC BY 4.0).

## Mapper
- `docs/` – nettsida (index.html + episodes.json + places.json). Klar for GitHub Pages.
- `scripts/` – Python-skript som hentar og byggjer data (berre standardbiblioteket + curl).
- `data/` – rådata og geokodingscache.

## Publisere på GitHub Pages
1. Push repoet til GitHub.
2. Settings → Pages → «Deploy from a branch» → `main` / `/docs`.

Eller på eigen server: kopier innhaldet i `docs/` til ei mappe som blir servert av nginx/Apache e.l.

## Oppdatere data
```
python3 scripts/fetch_episodes.py 2026 2026   # hent nye episodar (år frå–til)
python3 scripts/geocode.py                    # plasser nye stadnamn (cachar gamle)
python3 scripts/fetch_subs.py 2026 2026       # hent undertekstar (berre tekst, krev yt-dlp)
python3 scripts/subs_places.py 2000 2026      # finn stad frå undertekstane der tittelen manglar
python3 scripts/build_web.py                  # byggjer docs/*.json
```

Undertekstane blir lagra i `data/subs/`, som ikkje er i git (NRK sitt materiale). Berre koordinatane
som blir utleidde frå dei, ligg i `data/subs_places.json`, og berre treff merkte som sikre blir viste
på kartet. `subs_places.py` skriv òg ein gjennomgang med sitat til `data/subs/_rapport.html`.

## Rettingar
Feil stad eller tilleggsinfo frå innmeldingar (Google-skjema / GitHub-saker) blir lagde inn i
`data/corrections.json` og brukte av `build_web.py`. Sjå forklaringa øvst i fila.

## Lokal test
```
cd docs && python3 -m http.server
```
