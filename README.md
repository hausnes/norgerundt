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
python3 scripts/build_web.py                  # byggjer docs/*.json
```

## Rettingar
Feil stad eller tilleggsinfo frå innmeldingar (Google-skjema / GitHub-saker) blir lagde inn i
`data/corrections.json` og brukte av `build_web.py`. Sjå forklaringa øvst i fila.

## Lokal test
```
cd docs && python3 -m http.server
```
