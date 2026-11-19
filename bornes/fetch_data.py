"""Télécharge la Base nationale des IRVE (data.gouv.fr, consolidation Etalab) puis
la réduit aux colonnes utiles en parquet. Usage : python fetch_data.py"""
from pathlib import Path

import pandas as pd
import requests

DATA = Path(__file__).parent / "data"
DATA.mkdir(exist_ok=True)
HEADERS = {"User-Agent": "td-data-notebook/1.0"}
DATASET = "https://www.data.gouv.fr/api/1/datasets/5448d3e0c751df01f85d0572/"

COLS = ["id_pdc_itinerance", "id_station_itinerance", "nom_station", "nom_operateur", "nom_enseigne",
        "nom_amenageur", "adresse_station", "code_insee_commune", "coordonneesXY", "consolidated_longitude",
        "consolidated_latitude", "consolidated_code_postal", "consolidated_commune", "puissance_nominale",
        "nbre_pdc", "prise_type_ef", "prise_type_2", "prise_type_combo_ccs", "prise_type_chademo",
        "gratuit", "condition_acces", "implantation_station", "date_mise_en_service", "date_maj",
        "consolidated_is_lon_lat_correct"]


def latest_csv_url() -> str:
    res = requests.get(DATASET, headers=HEADERS, timeout=30).json()["resources"]
    csvs = [r for r in res if r["format"] == "csv" and "consolidation" in r["title"].lower()
            and "documentation" not in r["title"].lower()]
    return max(csvs, key=lambda r: r["last_modified"])["url"]


if __name__ == "__main__":
    raw = DATA / "irve_brut.csv"
    if not raw.exists():
        url = latest_csv_url()
        print("téléchargement", url)
        with requests.get(url, headers=HEADERS, stream=True, timeout=300) as r:
            r.raise_for_status()
            with open(raw, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
    df = pd.read_csv(raw, low_memory=False)
    df = df[[c for c in COLS if c in df.columns]]
    df.to_parquet(DATA / "irve.parquet", index=False)
    print(len(df), "points de charge ->", DATA / "irve.parquet")

    # Contours : départements (position réelle, DROM compris) + communes de Paris et petite couronne
    from cartiflette import carti_download
    if not (DATA / "departements.gpkg").exists():
        carti_download(crs=4326, values=["France"], borders="DEPARTEMENT", vectorfile_format="geojson",
                       filter_by="FRANCE_ENTIERE", source="EXPRESS-COG-CARTO-TERRITOIRE",
                       year=2022).to_file(DATA / "departements.gpkg")
    if not (DATA / "communes_pc.gpkg").exists():
        carti_download(crs=4326, values=["75", "92", "93", "94"], borders="COMMUNE_ARRONDISSEMENT",
                       vectorfile_format="geojson", filter_by="DEPARTEMENT",
                       source="EXPRESS-COG-CARTO-TERRITOIRE", year=2022).to_file(DATA / "communes_pc.gpkg")
    print("contours ok")
