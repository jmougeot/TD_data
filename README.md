# TD data : cartographie avec geopandas

Notebooks d'analyse spatiale en Python (geopandas, cartiflette, contextily), à partir de données ouvertes.
`TD_geopandas.ipynb` contient le TD de base ; les deux dossiers ci-dessous sont des projets d'application.

## `kebabs/` : la carte des kebabs de Paris

Ce que la répartition des kebabs dit de Paris. On récupère les 373 kebabs recensés dans OpenStreetMap,
puis on les croise avec les arrondissements, les grandes gares et les données carroyées de l'INSEE
(population, âge, logements sociaux, pauvreté).

- 268 kebabs rive droite contre 105 rive gauche, un seul dans le 7e
- 163 kebabs (44 %) à moins de 1,2 km, soit environ 15 minutes à pied, d’une grande gare parisienne, alors que cette zone ne compte que 25 % des habitants
- le croissant ouest (7e, 8e, 16e) couvre 23 % de la surface de Paris mais n'a que 3 % des kebabs

![Kebabs de Paris](kebabs/figures/02_carte_points.png)

## `bornes/` : les bornes de recharge électrique en France

Carte des 155 000 points de charge pour véhicules électriques recensés dans la Base nationale des IRVE
(data.gouv.fr, novembre 2026), après nettoyage (doublons, puissances mal saisies, coordonnées hors de France).

- 70 % des points sont en recharge normale (≤ 22 kW), 16 % en ultra-rapide (≥ 150 kW)
- les 4 500 stations ultra-rapides dessinent le réseau autoroutier
- 23 points de charge pour 10 000 habitants en moyenne, de 61 dans la Vienne à presque rien dans les DROM
- un déploiement massif depuis 2021

![Stations ultra-rapides](bornes/figures/05_ultra_rapides.png)

## Lancer les notebooks

```bash
python3.13 -m venv .venv && source .venv/bin/activate
pip install geopandas contextily matplotlib pyarrow requests nbformat nbconvert ipykernel \
            statsmodels scipy py7zr cartiflette "attrs<24" "duckdb>=1.5,<2"   # cartiflette 0.4 plante avec duckdb 2.x

cd bornes
python fetch_data.py       # télécharge la base IRVE (~120 Mo) et les contours
python build_notebook.py   # génère bornes_france.ipynb
jupyter nbconvert --to notebook --execute --inplace bornes_france.ipynb
```

Même principe pour `kebabs/` (`fetch_osm.py` puis `build_notebook.py`). Les figures sont exportées dans
`figures/` de chaque dossier.

`kebabs/rendu/` contient la version rendue du notebook kebabs : `kebabs_paris.ipynb` fonctionne seul (il télécharge
les données manquantes dans `data/`, sources et liens en tête du notebook) et ne garde que les résultats de la
présentation.

```bash
cd kebabs/rendu
jupyter nbconvert --to notebook --execute --inplace kebabs_paris.ipynb
```
