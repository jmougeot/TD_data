"""Télécharge les données OSM (kebabs, ministères, gares, Seine) de Paris via Overpass,
avec retries + backoff sur plusieurs serveurs. Usage : python fetch_osm.py"""
import json
import sys
import time
from pathlib import Path

import requests

DATA = Path(__file__).parent / "data"
DATA.mkdir(exist_ok=True)

ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
HEADERS = {"User-Agent": "td-data-notebook/1.0"}
AREA = 'area["ref:INSEE"="75056"]["admin_level"="8"]->.p;'

QUERIES = {
    "kebabs_osm.json": AREA + """(
      nwr(area.p)["cuisine"~"kebab",i];
      nwr(area.p)["amenity"~"fast_food|restaurant"]["name"~"kebab|kebap|grec|d[öo]ner|d[üu]r[üu]m",i];
    );""",
    "ministeres_osm.json": AREA + """(
      nwr(area.p)["government"="ministry"];
      nwr(area.p)["office"="government"]["name"~"^Minist",i];
    );""",
    # Gares SNCF (train=yes exclut le métro). Les noms OSM varient : « Gare de Lyon », « Paris Austerlitz »…
    "gares_osm.json": AREA + """(
      nwr(area.p)["railway"="station"]["train"="yes"]["name"~"Gare du Nord|Gare de l'Est|Saint-Lazare|Montparnasse|Gare de Lyon|Austerlitz|Bercy",i];
    );""",
    # Tracé de la Seine (lignes) : il faut la géométrie complète, pas seulement le centre
    "seine_osm.json": (AREA + """(
      way(area.p)["waterway"="river"]["name"="La Seine"];
    );""", "out geom tags;"),
}


def fetch(query: str, out: str = "out center tags;") -> dict:
    q = f"[out:json][timeout:120];{query}{out}"
    wait = 5
    for attempt in range(8):
        for ep in ENDPOINTS:
            try:
                r = requests.post(ep, data={"data": q}, headers=HEADERS, timeout=150)
                if r.ok and r.text.lstrip().startswith("{"):
                    return r.json()
                print(f"  {ep}: HTTP {r.status_code}", file=sys.stderr)
            except requests.RequestException as e:
                print(f"  {ep}: {type(e).__name__}", file=sys.stderr)
        print(f"  attente {wait}s", file=sys.stderr)
        time.sleep(wait)
        wait = min(wait * 2, 120)
    raise RuntimeError("Overpass indisponible")


if __name__ == "__main__":
    for fname, query in QUERIES.items():
        out = DATA / fname
        if out.exists() and out.read_text(encoding="utf-8").lstrip().startswith("{") and json.loads(out.read_text(encoding="utf-8"))["elements"]:
            print(fname, "déjà présent")
            continue
        out.unlink(missing_ok=True)
        d = fetch(*query) if isinstance(query, tuple) else fetch(query)
        out.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        print(fname, len(d["elements"]), "éléments")
