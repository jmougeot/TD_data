"""Génère kebabs_paris.ipynb (exécuter ensuite avec nbconvert)."""
import nbformat as nbf

cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip()))

md("""
# La carte des kebabs de Paris

Ce que la répartition des kebabs dit de Paris : on croise les kebabs recensés dans OpenStreetMap avec les
arrondissements, les grandes gares et les données carroyées de l'INSEE (population, âge, logements sociaux,
pauvreté, niveau de vie).

**Données**
- Kebabs : OpenStreetMap (requête Overpass, `cuisine=kebab` ou nom contenant kebab/grec/döner/dürüm), voir `fetch_osm.py`
- Arrondissements : cartiflette (IGN Admin Express 2022)
- Population, âge, logements sociaux, pauvreté : INSEE Filosofi 2019, données carroyées 200 m
- Grandes gares parisiennes et tracé de la Seine : OpenStreetMap (voir `fetch_osm.py`)

Toutes les figures sont exportées dans `figures/` pour la présentation.
""")

code("""
import json, re, unicodedata
from pathlib import Path

import numpy as np
import pandas as pd
import geopandas as gpd
import matplotlib.pyplot as plt
import contextily as ctx
from shapely.geometry import Point, box

DATA, FIG = Path("data"), Path("figures")
FIG.mkdir(exist_ok=True)

# Palette (rouge = kebabs, bleu = rampe séquentielle)
KEBAB = "#d62828"
INK, INK2, GRID = "#0b0b0b", "#52514e", "#bdbcb6"
BLUES = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
from matplotlib.colors import ListedColormap, LinearSegmentedColormap
CMAP = LinearSegmentedColormap.from_list("blues", BLUES)
OSM_HEADERS = {"User-Agent": "td-data-notebook/1.0"}
# Projection : ETRS89-LAEA (EPSG:3035), celle de la grille INSEE, pour que les carreaux de 200 m restent droits
CRS = 3035

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 11,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False,
    "figure.facecolor": "white", "savefig.facecolor": "white", "savefig.dpi": 200,
})
""")

md("## 1. Les données\n\n### Arrondissements")
code("""
arr = gpd.read_file(DATA / "arrondissements.gpkg").to_crs(CRS)
arr["num"] = arr["INSEE_COG"].str[-2:].astype(int)
paris = arr.dissolve()[["geometry"]]
RIVE_GAUCHE = [5, 6, 7, 13, 14, 15]
arr["rive"] = np.where(arr["num"].isin(RIVE_GAUCHE), "gauche", "droite")
arr["surface_km2"] = arr.area / 1e6
print(len(arr), "arrondissements,", round(arr.surface_km2.sum(), 1), "km²")
""")

md("### La Seine (OpenStreetMap)")
code("""
from shapely.geometry import LineString
el = json.loads((DATA / "seine_osm.json").read_text(encoding="utf-8"))["elements"]
seine = gpd.GeoDataFrame(geometry=[LineString([(p["lon"], p["lat"]) for p in e["geometry"]])
                                   for e in el if e["type"] == "way" and e.get("geometry")], crs=4326).to_crs(CRS)
seine = seine.clip(paris.buffer(200))
print(len(seine), "tronçons, ", round(seine.length.sum() / 1000, 1), "km de Seine dans Paris")
""")

md("### Kebabs (OpenStreetMap)")
code("""
elements = json.loads((DATA / "kebabs_osm.json").read_text(encoding="utf-8"))["elements"]
rows = []
for e in elements:
    lat = e.get("lat", e.get("center", {}).get("lat"))
    lon = e.get("lon", e.get("center", {}).get("lon"))
    t = e["tags"]
    rows.append({"osm_id": f'{e["type"]}/{e["id"]}', "nom": t.get("name", "?"),
                 "cuisine": t.get("cuisine"), "lat": lat, "lon": lon})
kebabs = gpd.GeoDataFrame(rows, geometry=gpd.points_from_xy([r["lon"] for r in rows], [r["lat"] for r in rows]), crs=4326).to_crs(CRS)

# Faux positifs évidents (nom qui ne correspond pas à un kebab)
faux = ["2A Barber", "Crêperie de Turenne"]
kebabs = kebabs[~kebabs.nom.isin(faux)]
kebabs = gpd.sjoin(kebabs, arr[["num", "rive", "geometry"]], predicate="within").drop(columns="index_right")
print(len(kebabs), "kebabs dans Paris")
kebabs.head()
""")

md("""
### Grandes gares (OpenStreetMap)

Une gare peut apparaître plusieurs fois dans OSM (bâtiment, nœud, partie RER) : on regroupe par gare et on
garde le point moyen. On écarte les stations voisines au nom proche (« Montparnasse 3 - Vaugirard »,
« Haussmann - Saint-Lazare »).
""")
code("""
GARES = {"Gare du Nord": r"nord", "Gare de l'Est": r"l'est|paris est", "Gare Saint-Lazare": r"lazare",
         "Gare Montparnasse": r"montparnasse", "Gare de Lyon": r"lyon", "Gare d'Austerlitz": r"austerlitz",
         "Gare de Bercy": r"bercy"}
el = json.loads((DATA / "gares_osm.json").read_text(encoding="utf-8"))["elements"]
pts = []
for e in el:
    nom = e["tags"].get("name", "").lower()
    if re.search(r"vaugirard|haussmann|bienven", nom):
        continue
    gare = next((g for g, motif in GARES.items() if re.search(motif, nom)), None)
    if gare:
        pts.append({"gare": gare, "lat": e.get("lat", e.get("center", {}).get("lat")),
                    "lon": e.get("lon", e.get("center", {}).get("lon"))})
gares = pd.DataFrame(pts).groupby("gare", as_index=False)[["lat", "lon"]].mean()
gares = gpd.GeoDataFrame(gares, geometry=gpd.points_from_xy(gares.lon, gares.lat), crs=4326).to_crs(CRS)
manquantes = set(GARES) - set(gares.gare)
assert not manquantes, f"gares absentes de gares_osm.json : {manquantes} (relancer fetch_osm.py)"
gares[["gare", "lat", "lon"]].round(4)
""")

md("""
### Données carroyées de l'INSEE (Filosofi 2019, carreaux de 200 m)

Chargées dès maintenant car la population sert aussi à l'analyse des gares.
""")
code("""
car = gpd.read_file(DATA / "filosofi_paris.gpkg").to_crs(CRS)
car["ind_65p"] = car["ind_65_79"] + car["ind_80p"]
car["part_65p"] = car["ind_65p"] / car["ind"]
car["log_tot"] = car[["log_av45", "log_45_70", "log_70_90", "log_ap90", "log_inc"]].sum(axis=1)
car["part_hlm"] = car["log_soc"] / car["log_tot"]
car["part_pauvres"] = car["men_pauv"] / car["men"]
car["niveau_vie"] = car["ind_snv"] / car["ind"]
car["densite_men"] = car["men"] / 4  # ménages par hectare (carreau = 4 ha)
car["kebabs"] = gpd.sjoin(kebabs[["geometry"]], car[["geometry"]], predicate="within").groupby("index_right").size()
car["kebabs"] = car["kebabs"].fillna(0).astype(int)
print(len(car), "carreaux habités ;", car.kebabs.sum(), "kebabs tombent dans un carreau habité ;",
      f"{car.ind.sum():,.0f} habitants".replace(",", " "))
""")

md("""
### Fonction de carte commune

Même fond que dans le TD Géopandas : tuiles OpenStreetMap (Mapnik) via contextily, avec un User-Agent explicite
(sinon OSM renvoie une erreur 403). Le fond est légèrement estompé pour que les kebabs ressortent.
""")
code("""
def base_map(figsize=(10, 7.4), title=None, basemap=True):
    fig, ax = plt.subplots(figsize=figsize)
    arr.boundary.plot(ax=ax, color="#8a8984", linewidth=0.5, zorder=3)
    xmin, ymin, xmax, ymax = paris.total_bounds
    ax.set_xlim(xmin - 300, xmax + 300); ax.set_ylim(ymin - 300, ymax + 300)
    if basemap:
        try:
            # OpenStreetMap refuse le User-Agent par défaut de contextily (erreur 403) : on en donne un explicite
            ctx.add_basemap(ax, crs=CRS, source=ctx.providers.OpenStreetMap.Mapnik, alpha=0.55,
                            attribution_size=6, headers={"User-Agent": "TD-geopandas-Centrale/1.0 (student exercise)"})
        except Exception as err:
            print("fond de carte indisponible :", err)
    ax.set_axis_off()
    return fig, ax

def save(fig, name):
    fig.savefig(FIG / f"{name}.png", bbox_inches="tight")
    plt.show()

import matplotlib.patheffects as pe
# Position des étiquettes (décalage en mètres, alignement) : les gares de Lyon, d'Austerlitz et de Bercy sont proches
ETIQ_GARES = {"Gare du Nord": (-150, 260, "right"), "Gare de l'Est": (260, -60, "left"),
              "Gare Saint-Lazare": (0, 260, "center"), "Gare Montparnasse": (-260, 0, "right"),
              "Gare de Lyon": (0, 280, "center"), "Gare d'Austerlitz": (-260, -180, "right"),
              "Gare de Bercy": (220, -220, "left")}

def nommer_gares(ax):
    for g in gares.itertuples():
        dx, dy, ha = ETIQ_GARES.get(g.gare, (0, 260, "center"))
        ax.text(g.geometry.x + dx, g.geometry.y + dy, re.sub(r"^Gare (du |de l'|de |d')?", "", g.gare),
                ha=ha, va="center", fontsize=9, fontweight="bold", color=INK, zorder=7,
                path_effects=[pe.withStroke(linewidth=3, foreground="white")])
""")

md("## 2. Qu'est-ce qu'un kebab ? Les origines dans les noms")
md("""
On attribue une origine à chaque nom de kebab grâce à un **dictionnaire de mots-clés** (villes, régions,
gentilés), relu à la main. Un nom sans référence géographique
(« Golden Food », « Chez l'Ami ») est classé « nom non géographique ».
""")
code("""
def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))

ORIGINES = {
    "Turquie": ["istanbul", "instanbul", "istambul", "paristanbul", "anatol", "ankara", "antalya", "adana",
                "bosphore", "cappadoce", "bodrum", "marmaris", "kusadasi", "didim", "taksim", "galatasaray",
                "ayasofya", "ephes", "urfa", "riha", "marmara", "beykoz", "alacati", "cigli", "turk", "turqu",
                "kemer", "anamour", "akdeniz", "turkuaz", "turquoise"],
    "Kurdistan / Mésopotamie": ["kurd", "mesopotamia", "kuisinistan", "hevi", "zelal", "diyar"],
    "Allemagne": ["berlin", "munich", "kebap haus", "gemuse", "meister", "das happy"],
    "Grèce": ["grec", "gyros", "apollon", "graiky", "fetapita"],
    "Liban / Levant": ["liban", "cedre", "tarboush", "bab"],
    "Maghreb": ["algerien", "djerba", "magrous"],
    "Égypte": ["cleopatre", "nilu"],
    "Asie du Sud": ["naan", "nawab", "bangla", "goa "],
    "Orient (générique)": ["orient", "pacha"],
    "Lieu parisien": ["paris", "alesia", "batignol", "bercy", "plaisance", "sorbonne", "jussieu", "elysee",
                      "opera", "beaubourg", "reuilly", "legendre", "berthier", "pasteur", "turbigo",
                      "charlety", "balard", "catacombes", "geode", "saint-marcel", "orleans", "bolivar",
                      "bonne nouvelle", "portes d'italie", "campus", "joubert", "voltaire", "halles"],
}

def origine(nom):
    n = norm(nom)
    for pays, mots in ORIGINES.items():
        if any(re.search(r"(^|[^a-z])" + re.escape(m.strip()), n) for m in mots):
            return pays
    return "Nom non géographique"

kebabs["origine"] = kebabs["nom"].map(origine)
# Les noms « Berliner » renvoient au döner berlinois, inventé par la diaspora turque en Allemagne
origines = kebabs["origine"].value_counts()
origines
""")
code("""
geo = origines.drop(["Nom non géographique", "Lieu parisien"], errors="ignore").sort_values()
part_geo = geo.sum() / len(kebabs)
print(f"{geo.sum()} kebabs sur {len(kebabs)} ont un nom renvoyant à un pays ou une région ({part_geo:.0%})")

fig, ax = plt.subplots(figsize=(9, 5))
bars = ax.barh(geo.index, geo.values, color=KEBAB, height=0.62)
for b, v in zip(bars, geo.values):
    ax.text(v + 1.5, b.get_y() + b.get_height() / 2, str(v), va="center", color=INK, fontsize=10)
ax.set_title("D'où viennent les noms des kebabs parisiens ?", loc="left", fontsize=14, fontweight="bold", color=INK)
ax.set_xlabel("Nombre de restaurants")
ax.xaxis.grid(True, color="#e5e4e0", linewidth=0.8); ax.set_axisbelow(True)
ax.spines["left"].set_visible(False); ax.tick_params(axis="y", length=0)
save(fig, "01_origines")
""")

md("### Les noms les plus fréquents pour la Turquie et l'Allemagne")
code("""
top_noms = {}
for pays in ["Turquie", "Allemagne"]:
    top = kebabs.loc[kebabs.origine == pays, "nom"].value_counts().head(3)
    top_noms[pays] = top
    print(f"{pays} : " + ", ".join(f"{nom} ({n})" for nom, n in top.items()))
""")

md("## 3. La carte des kebabs")
code("""
fig, ax = base_map(title=f"Les {len(kebabs)} kebabs de Paris")
kebabs.plot(ax=ax, color=KEBAB, markersize=14, edgecolor="white", linewidth=0.5, zorder=5)
save(fig, "02_carte_points")
""")

md("### Rive droite, rive gauche")
code("""
par_arr = kebabs.groupby("num").size().reindex(arr["num"].sort_values(), fill_value=0).rename("kebabs")
par_rive = kebabs["rive"].value_counts()
surf_rive = arr.groupby("rive")["surface_km2"].sum()
print(par_rive.to_dict())
print("Surface (km²) :", surf_rive.round(1).to_dict())
print("6e :", par_arr[6], "kebabs  |  7e :", par_arr[7], "kebabs")
par_arr.to_frame().T
""")
code("""
fig, ax = base_map(title="Rive droite / rive gauche")
seine.plot(ax=ax, color="#184f95", linewidth=3, zorder=4)
kebabs.plot(ax=ax, color=KEBAB, markersize=12, edgecolor="white", linewidth=0.4, zorder=5)
save(fig, "03_rives")
for rive in ["droite", "gauche"]:
    print(f"Rive {rive} : {par_rive.get(rive, 0)} kebabs")
""")
code("""
fig, ax = plt.subplots(figsize=(10, 4.2))
cols = [("#6da7ec" if n in RIVE_GAUCHE else KEBAB) for n in par_arr.index]
ax.bar([f"{n}e" if n > 1 else "1er" for n in par_arr.index], par_arr.values, color=cols, width=0.7)
ax.set_title("Kebabs par arrondissement (bleu = rive gauche)", loc="left", fontsize=14, fontweight="bold", color=INK)
ax.yaxis.grid(True, color="#e5e4e0"); ax.set_axisbelow(True)
for i, v in enumerate(par_arr.values):
    ax.text(i, v + 0.5, str(v), ha="center", fontsize=9, color=INK)
save(fig, "04_par_arrondissement")
""")

md("## 4. Lisser : une grille de 200 m")
code("""
xmin, ymin, xmax, ymax = paris.total_bounds
xmin, ymin = np.floor(xmin / 200) * 200, np.floor(ymin / 200) * 200
cells = [box(x, y, x + 200, y + 200) for x in np.arange(xmin, xmax, 200) for y in np.arange(ymin, ymax, 200)]
grille = gpd.GeoDataFrame(geometry=cells, crs=CRS)
grille = grille[grille.intersects(paris.geometry.iloc[0])].reset_index(drop=True)
grille["kebabs"] = gpd.sjoin(kebabs[["geometry"]], grille, predicate="within").groupby("index_right").size()
grille["kebabs"] = grille["kebabs"].fillna(0).astype(int)
print(len(grille), "carreaux ;", (grille.kebabs > 0).sum(), "contiennent au moins un kebab ; max =", grille.kebabs.max())

fig, ax = base_map(title="Nombre de kebabs par carreau de 200 m")
grille[grille.kebabs == 0].plot(ax=ax, color="white", edgecolor="#e5e4e0", linewidth=0.3, alpha=0.85, zorder=2)
g = grille[grille.kebabs > 0]
bins = [0, 1, 2, 3, 5, 100]
labels = ["1", "2", "3", "4-5", "6+"]
g = g.assign(classe=pd.cut(g.kebabs, bins=bins, labels=labels))
colors = dict(zip(labels, ["#f4a3a3", "#e35d5d", "#d62828", "#9b1c1c", "#5c0f0f"]))
for lab, sub in g.groupby("classe", observed=True):
    sub.plot(ax=ax, color=colors[lab], edgecolor="white", linewidth=0.3, zorder=4, label=lab)
from matplotlib.patches import Patch
ax.legend(handles=[Patch(color=colors[l], label=l) for l in labels],
          title="kebabs", loc="lower left", frameon=False)
save(fig, "05_grille_200m")
""")

md("## 5. L'effet gare")
md("""
Zones à 5 et 15 minutes à pied autour des 7 grandes gares. Approximation : cercles à vol d'oiseau à 4,8 km/h
(400 m et 1 200 m) — une vraie isochrone suivrait le réseau de rues.
""")
md("### 5.1 Rapporté à la surface")
code("""
z5 = gares.buffer(400).union_all()
z15 = gares.buffer(1200).union_all()
n5 = kebabs.within(z5).sum()
n15 = kebabs.within(z15).sum()
part_surface15 = z15.intersection(paris.geometry.iloc[0]).area / paris.area.iloc[0]
print(f"5 min : {n5} kebabs ; 15 min : {n15} kebabs ({n15/len(kebabs):.0%} des kebabs sur {part_surface15:.0%} de la surface)")

fig, ax = base_map(title="Kebabs et grandes gares (5 et 15 min à pied)")
gpd.GeoSeries([z15], crs=CRS).plot(ax=ax, color="#cde2fb", alpha=0.7, zorder=2)
gpd.GeoSeries([z5], crs=CRS).plot(ax=ax, color="#6da7ec", alpha=0.8, zorder=2)
kebabs.plot(ax=ax, color=KEBAB, markersize=12, edgecolor="white", linewidth=0.4, zorder=5)
gares.plot(ax=ax, color=INK, marker="s", markersize=30, zorder=6)
nommer_gares(ax)
ax.legend(handles=[Patch(color="#6da7ec", label=f"5 min : {n5} kebabs"),
                   Patch(color="#cde2fb", label=f"15 min : {n15} kebabs")], loc="lower left", frameon=False)
save(fig, "06_gares")
""")

md("""
#### Kebabs par gare

Chaque kebab est rattaché à la gare **la plus proche** (pour ne pas compter deux fois un kebab situé entre la gare du
Nord et la gare de l'Est, par exemple), puis compté s'il est à moins de 5 min (400 m) ou de 15 min (1 200 m).
""")
code("""
dist = pd.DataFrame({g: kebabs.distance(geom) for g, geom in zip(gares.gare, gares.geometry)})
kebabs["gare_proche"], kebabs["dist_gare_m"] = dist.idxmin(axis=1), dist.min(axis=1)
par_gare = pd.DataFrame({
    "5 min": kebabs[kebabs.within(z5)].groupby("gare_proche").size(),     # mêmes zones que la carte
    "15 min": kebabs[kebabs.within(z15)].groupby("gare_proche").size(),
}).reindex(gares.gare).fillna(0).astype(int)
print("Totaux :", par_gare.sum().to_dict())
par_gare.sort_values("15 min", ascending=False)
""")
code("""
def barres_gares(col, couleur, nom_fig):
    t = par_gare[col].sort_values()
    fig, ax = plt.subplots(figsize=(8, 4))
    bars = ax.barh(t.index, t.values, color=couleur, height=0.62)
    for b, v in zip(bars, t.values):
        ax.text(v + t.max() * 0.015, b.get_y() + b.get_height() / 2, str(v), va="center", color=INK, fontsize=10)
    ax.set_title(f"Kebabs à moins de {col} à pied de chaque grande gare", loc="left", fontsize=13, fontweight="bold", color=INK)
    ax.set_xlabel("Nombre de kebabs")
    ax.xaxis.grid(True, color="#e5e4e0", linewidth=0.8); ax.set_axisbelow(True)
    ax.spines["left"].set_visible(False); ax.tick_params(axis="y", length=0)
    save(fig, nom_fig)

barres_gares("5 min", "#6da7ec", "17_kebabs_par_gare_5min")
""")
code("""
barres_gares("15 min", KEBAB, "18_kebabs_par_gare_15min")
""")

md("""
### 5.2 Rapporté à la population

Les quartiers de gare sont aussi des quartiers denses : la comparaison avec la surface surestime peut-être l'effet
gare. On compare donc la part des kebabs à la **part des habitants** de la zone (carreaux INSEE dont le centre est
dans la zone). Si les kebabs suivaient simplement la population, les deux parts seraient égales.
""")
code("""
centres = car.geometry.centroid
lignes = []
for nom, z, n in [("5 min", z5, n5), ("15 min", z15, n15)]:
    dans = centres.within(z)
    pop_in, pop_out = car.loc[dans, "ind"].sum(), car.loc[~dans, "ind"].sum()
    lignes.append({"zone": nom,
                   "part kebabs": n / len(kebabs),
                   "part surface": z.intersection(paris.geometry.iloc[0]).area / paris.area.iloc[0],
                   "part habitants": pop_in / car.ind.sum(),
                   "kebabs / 10 000 hab. dans la zone": n / pop_in * 1e4,
                   "kebabs / 10 000 hab. hors zone": (len(kebabs) - n) / pop_out * 1e4})
eff_gare = pd.DataFrame(lignes).set_index("zone")
eff_gare["surreprésentation vs habitants"] = eff_gare["part kebabs"] / eff_gare["part habitants"]
pop15 = eff_gare.loc["15 min", "part habitants"]
ratio15 = eff_gare.loc["15 min", "kebabs / 10 000 hab. dans la zone"] / eff_gare.loc["15 min", "kebabs / 10 000 hab. hors zone"]
eff_gare.style.format({c: "{:.0%}" for c in ["part kebabs", "part surface", "part habitants"]}
                      | {c: "{:.1f}" for c in eff_gare.columns if "10 000" in c or "surrep" in c})
""")
code("""
r = eff_gare.loc["15 min", ["part kebabs", "part surface", "part habitants"]]
fig, ax = plt.subplots(figsize=(8, 3.6))
bars = ax.barh(["Habitants", "Surface", "Kebabs"], [r["part habitants"], r["part surface"], r["part kebabs"]],
               color=["#6da7ec", "#cde2fb", KEBAB], height=0.6)
for b in bars:
    ax.text(b.get_width() + 0.01, b.get_y() + b.get_height() / 2, f"{b.get_width():.0%}", va="center", color=INK)
ax.set_xlim(0, 0.6); ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
ax.set_title("Zone à 15 min à pied d'une grande gare : part de Paris", loc="left", fontsize=13, fontweight="bold", color=INK)
ax.spines["left"].set_visible(False); ax.tick_params(axis="y", length=0)
save(fig, "13_gares_population")
""")
md("""
**Lecture.** La zone à 15 minutes d'une grande gare abrite environ un quart des Parisiens, mais près de la moitié des
kebabs : on y compte environ 3 kebabs pour 10 000 habitants, plus de deux fois plus qu'ailleurs (1,3). À 5 minutes,
la surreprésentation est encore plus forte (×3). L'effet gare ne s'explique donc pas seulement par la densité de
population : les kebabs suivent aussi les **flux de voyageurs**, qui n'habitent pas sur place.
""")

md("## 6. Les données carroyées de l'INSEE")
md("""
Pour chaque variable, une carte, puis un **test chiffré** : on découpe les carreaux en 5 groupes de même population
(quintiles) selon la variable, et on calcule le nombre de kebabs pour 10 000 habitants dans chaque groupe.
Si l'hypothèse est vraie, le taux doit monter régulièrement de Q1 à Q5.
""")
code("""
def choro(col, title, name, bornes, pct=True, label=None):
    # Carte en classes de même largeur : bornes = [0, 10, 20, 30] donne 0-10, 10-20, 20-30, 30+ (en % si pct).
    fig, ax = base_map(title=title)
    v = car[col] * (100 if pct else 1)
    nul = car[col] == 0  # valeurs nulles : carreaux blancs, hors classes
    grille.plot(ax=ax, color="white", edgecolor="#e5e4e0", linewidth=0.3, alpha=0.9, zorder=2)  # carreaux sans habitant (absents des données INSEE)
    car[nul].plot(ax=ax, color="white", edgecolor="#e5e4e0", linewidth=0.3, alpha=0.9, zorder=2)
    k = len(bornes)
    pal = [BLUES[i] for i in np.linspace(0, len(BLUES) - 1, k).round().astype(int)]
    classe = np.clip(np.searchsorted(bornes, v[~nul], side="right") - 1, 0, k - 1)
    car[~nul].assign(c=classe).plot(ax=ax, column="c", cmap=ListedColormap(pal), vmin=0, vmax=k - 1,
                                    linewidth=0, zorder=2, alpha=0.9)
    kebabs.plot(ax=ax, color=KEBAB, markersize=9, edgecolor="white", linewidth=0.35, zorder=5)
    u = " %" if pct else ""
    noms = [f"{bornes[i]} – {bornes[i+1]}{u}" for i in range(k - 1)] + [f"{bornes[-1]}{u}+"]
    hand = []  # les carreaux nuls (blancs) ne figurent pas dans la légende
    hand += [Patch(color=pal[i], label=noms[i]) for i in range(k)]
    hand.append(plt.Line2D([], [], marker="o", ls="", color=KEBAB, label="kebab"))
    ax.legend(handles=hand, title=label or col, loc="lower left", frameon=False, fontsize=8, title_fontsize=9)
    save(fig, name)

def par_quintile(col):
    \"\"\"Kebabs pour 10 000 habitants par quintile (groupes de même population) de la variable col.\"\"\"
    c = car.dropna(subset=[col]).sort_values(col).copy()
    c["cum"] = c["ind"].cumsum() / c["ind"].sum()
    c["quintile"] = pd.cut(c["cum"], [0, .2, .4, .6, .8, 1.0001], labels=["Q1", "Q2", "Q3", "Q4", "Q5"])
    t = c.groupby("quintile", observed=True).agg(mediane=(col, "median"), kebabs=("kebabs", "sum"),
                                                 ind=("ind", "sum"), carreaux=("kebabs", "size"))
    t["pour_10k_hab"] = t.kebabs / t.ind * 1e4
    t["par_km2"] = t.kebabs / (t.carreaux * 0.04)
    return t

QUINTILES = {}
""")

md("### Hypothèse 1 : les kebabs vont là où il y a du monde (la fracture démographique)")
code("""
choro("densite_men", "Ménages par hectare et kebabs", "07_menages", [0, 50, 100, 150, 200], pct=False, label="ménages / ha")
QUINTILES["Densité (ménages / ha)"] = par_quintile("densite_men")
QUINTILES["Densité (ménages / ha)"].round(2)
""")
md("""
`par_km2` mesure le nombre de kebabs par km² : il dit si les quartiers denses ont plus de kebabs. `pour_10k_hab` dit
s'ils en ont **plus que leur population ne le justifie**.
""")

md("### Hypothèse 2 : les kebabs suivent les jeunes (la fracture de l'âge)")
code("""
choro("part_65p", "Part des 65 ans et plus et kebabs", "08_ages", [0, 10, 20, 30], label="part des 65 ans +")
age = car.groupby(car.kebabs > 0).apply(lambda d: d.ind_65p.sum() / d.ind.sum()).rename({False: "sans kebab", True: "avec kebab"})
print(age)
QUINTILES["Part des 65 ans +"] = par_quintile("part_65p")
QUINTILES["Part des 65 ans +"].round(2)
""")

md("### Hypothèse 3 : le kebab est un plat populaire (la fracture est-ouest)")
code("""
choro("part_hlm", "Part de logements sociaux et kebabs", "09_hlm", [0, 25, 50, 75], label="logements sociaux")
QUINTILES["Part de logements sociaux"] = par_quintile("part_hlm")
QUINTILES["Part de logements sociaux"].round(2)
""")
code("""
choro("part_pauvres", "Part de ménages pauvres et kebabs", "10_pauvrete", [0, 10, 20, 30], label="ménages pauvres")
QUINTILES["Part de ménages pauvres"] = par_quintile("part_pauvres")
QUINTILES["Part de ménages pauvres"].round(2)
""")
md("""
#### Synthèse : kebabs pour 10 000 habitants selon le niveau de vie du carreau

Même découpage en 5 groupes de même population, cette fois selon le niveau de vie moyen du carreau.
""")
code("""
QUINTILES["Niveau de vie"] = synth = par_quintile("niveau_vie")
print(synth.round(2))

etiquettes = ["Q1\\n(plus modestes)", "Q2", "Q3", "Q4", "Q5\\n(plus aisés)"]
fig, ax = plt.subplots(figsize=(8, 4.6))
ax.bar(etiquettes, synth.pour_10k_hab, color=KEBAB, width=0.6)
for i, v in enumerate(synth.pour_10k_hab):
    ax.text(i, v + 0.03, f"{v:.1f}", ha="center", color=INK, fontsize=11)
ax.set_title("Kebabs pour 10 000 habitants, par niveau de vie du quartier", loc="left", fontsize=13, fontweight="bold", color=INK)
ax.yaxis.grid(True, color="#e5e4e0"); ax.set_axisbelow(True)
save(fig, "11_quintiles")
""")
code("""
# Toutes les hypothèses côte à côte, même échelle
fig, axes = plt.subplots(1, len(QUINTILES), figsize=(17, 3.9), sharey=True)
for ax, (nom, t) in zip(axes, QUINTILES.items()):
    ax.bar(t.index.astype(str), t.pour_10k_hab, color=KEBAB, width=0.65)
    for i, v in enumerate(t.pour_10k_hab):
        ax.text(i, v + 0.04, f"{v:.1f}", ha="center", fontsize=9, color=INK)
    ax.set_title(nom, fontsize=11, color=INK, loc="left")
    ax.set_xlabel("faible  →  élevé", color=INK2, fontsize=9)
    ax.yaxis.grid(True, color="#e5e4e0"); ax.set_axisbelow(True)
axes[0].set_ylabel("kebabs / 10 000 hab.")
fig.suptitle("Kebabs pour 10 000 habitants selon chaque variable (quintiles de population)",
             x=0.01, ha="left", fontsize=14, fontweight="bold", color=INK)
fig.tight_layout()
save(fig, "14_hypotheses_quintiles")
""")
md("""
#### Ce que disent les chiffres

- **Densité (hypothèse 1)** : les quartiers denses ont bien plus de kebabs au km² (de 2 à 8 par km² entre le
  quintile le moins dense et le plus dense), mais **pas plus par habitant** (autour de 1,5 à 2 dans tous les
  groupes). Les kebabs suivent la population, sans plus : la densité n'explique pas à elle seule leur répartition.
- **Âge (hypothèse 2)** : c'est le lien le plus net et le plus régulier. On passe de 3,0 kebabs pour 10 000 habitants
  dans les quartiers les plus jeunes à 1,0 dans les plus âgés.
- **Quartiers populaires (hypothèse 3)** : l'hypothèse ne tient pas telle quelle. Les quartiers à **très forte part de
  logements sociaux** (Q5, souvent en bordure de Paris) ont le moins de kebabs de tous (0,9). Pour la pauvreté et le
  niveau de vie, le maximum se trouve dans les **quartiers intermédiaires** (Q3), pas dans les plus modestes.
  Le niveau de vie dessine une courbe en cloche : 1,3 dans les quartiers les plus modestes, 2,6 au milieu, 1,0 dans
  les plus aisés.

**Conclusion** : le kebab n'est pas « le plat des quartiers pauvres ». Ce qui est net, c'est qu'il **fuit les
quartiers riches et âgés** (l'ouest), et qu'il prospère dans les quartiers **jeunes, mixtes et de passage**
(gares, grands boulevards de l'est parisien). Comme ces variables sont liées entre elles, la section suivante les
démêle avec un modèle.
""")

md("""
### Le croissant de richesse de l'ouest

7e, 8e et 16e arrondissements (du Champ-de-Mars aux Champs-Élysées), bois de Boulogne compris.
""")
code("""
OUEST = [7, 8, 16]
w = arr[arr.num.isin(OUEST)]
n_ouest = kebabs.num.isin(OUEST).sum()
s_ouest = w.surface_km2.sum() / arr.surface_km2.sum()
pop_ouest = car[car.within(w.union_all().buffer(100))].ind.sum() / car.ind.sum()
print(f"Ouest (7e, 8e, 16e) : {n_ouest} kebabs = {n_ouest/len(kebabs):.0%} des kebabs, "
      f"sur {s_ouest:.0%} de la surface et {pop_ouest:.0%} de la population")
""")

md(r"""
### Démêler les facteurs : une régression linéaire multiple avec plancher à zéro

Population, gares, logements sociaux et âge sont liés entre eux : les quartiers de gare sont denses, l'ouest est âgé…
Une **régression linéaire multiple** explique la densité de kebabs (en kebabs par km²) de **chaque carreau de 200 m
de Paris** par quatre variables à la fois, et isole l'effet de chacune *à autres variables égales* :

- **habitants** du carreau ;
- **distance** à la grande gare la plus proche ;
- **part de logements sociaux** ;
- **âge moyen**, estimé à partir des tranches d'âge INSEE (milieu de chaque tranche, 85 ans pour les 80 ans et plus).

Tous les carreaux comptent : ceux **sans kebab** (la grande majorité) et ceux **sans ménage** (bois, Seine, voies
ferrées, grands équipements), qui n'existent pas dans les données INSEE. Pour ces derniers : 0 habitant, 0 % de
logements sociaux, et l'âge moyen parisien (valeur neutre, puisque l'âge n'y est pas défini).

Une régression linéaire classique peut prédire un nombre **négatif** de kebabs (carreaux peu peuplés, loin des
gares). On corrige donc la sortie du modèle avec un plancher à zéro, comme une fonction d'activation ReLU :

$$\widehat{kebabs} = \max(0,\ \beta_0 + \beta_1\,habitants + \beta_2\,distance + \beta_3\,HLM + \beta_4\,\hat{a}ge)$$

Les coefficients sont estimés directement avec ce plancher (moindres carrés non linéaires, en partant de la
régression classique). Là où la prédiction est positive, chaque coefficient se lit comme « nombre de kebabs par km² en
plus (ou en moins) quand la variable augmente d'une unité ». Les intervalles de confiance utilisent des erreurs-types
robustes (sandwich).
""")
code("""
import statsmodels.api as sm
from statsmodels.stats.outliers_influence import variance_inflation_factor

MILIEUX = {"ind_0_3": 2, "ind_4_5": 5, "ind_6_10": 8.5, "ind_11_17": 14.5, "ind_18_24": 21.5,
           "ind_25_39": 32.5, "ind_40_54": 47.5, "ind_55_64": 60, "ind_65_79": 72.5, "ind_80p": 85}
car["age_moyen"] = sum(car[c] * m for c, m in MILIEUX.items()) / car[list(MILIEUX)].sum(axis=1)

# Base de la régression : TOUTE la grille de 200 m de Paris, y compris les carreaux sans ménage
# (bois, Seine, faisceaux ferroviaires…), absents des données INSEE, et les carreaux sans kebab.
cle = gpd.sjoin(gpd.GeoDataFrame(geometry=car.geometry.centroid, crs=CRS), grille[["geometry"]], predicate="within")["index_right"]
mod = grille[["geometry", "kebabs"]].copy()
for col in ["ind", "part_hlm", "age_moyen"]:
    mod[col] = pd.Series(car.loc[cle.index, col].to_numpy(), index=cle.to_numpy()).reindex(mod.index)
mod["habite"] = mod["ind"].notna()
AGE_PARIS = np.average(car["age_moyen"], weights=car["ind"])
mod["ind"] = mod["ind"].fillna(0)                 # pas de ménage : 0 habitant
mod["part_hlm"] = mod["part_hlm"].fillna(0)       # pas de logement : 0 % de logements sociaux
mod["age_moyen"] = mod["age_moyen"].fillna(AGE_PARIS)  # âge non défini : âge moyen parisien (valeur neutre)
centres_mod = mod.geometry.centroid
mod["dist_gare_km"] = centres_mod.apply(lambda p: gares.distance(p).min()) / 1000
mod["kebabs_km2"] = mod["kebabs"] * 25  # un carreau = 0,04 km²
print(f"{len(mod)} carreaux : {mod.habite.sum()} habités, {(~mod.habite).sum()} sans ménage "
      f"({mod.loc[~mod.habite, 'kebabs'].sum()} kebab(s)) ; {(mod.kebabs == 0).sum()} sans kebab ; "
      f"{mod.kebabs.sum()} kebabs au total ; âge moyen parisien imputé = {AGE_PARIS:.1f} ans")

X = pd.DataFrame({
    "habitants (+1 000)": mod["ind"] / 1000,
    "distance à une gare (+1 km)": mod["dist_gare_km"],
    "logements sociaux (+10 pts)": mod["part_hlm"] * 10,
    "âge moyen (+5 ans)": mod["age_moyen"] / 5,
})
from scipy.optimize import least_squares
from scipy import stats

Xc = sm.add_constant(X)
A, y = Xc.to_numpy(), mod["kebabs_km2"].to_numpy()
mco = sm.OLS(y, A).fit()  # régression classique : point de départ et comparaison

# Modèle avec plancher à zéro (ReLU) : y ≈ max(0, Xβ), estimé par moindres carrés
relu = lambda b: np.maximum(A @ b, 0)
fit = least_squares(lambda b: relu(b) - y, x0=mco.params,
                    jac=lambda b: A * (A @ b > 0)[:, None], method="trf")
beta = pd.Series(fit.x, index=Xc.columns)
assert fit.success, fit.message
pred = relu(fit.x)

# Erreurs-types robustes (sandwich) à partir du jacobien au point estimé
J = A * (A @ fit.x > 0)[:, None]
e = y - pred
pain = np.linalg.pinv(J.T @ J)
cov = pain @ (J.T * e ** 2) @ J @ pain * len(y) / (len(y) - A.shape[1])
se = pd.Series(np.sqrt(np.diag(cov)), index=Xc.columns)
r2 = 1 - (e ** 2).sum() / ((y - y.mean()) ** 2).sum()

res = pd.DataFrame({"coef (kebabs / km²)": beta, "IC 95 % bas": beta - 1.96 * se, "IC 95 % haut": beta + 1.96 * se,
                    "p-valeur": 2 * stats.norm.sf(np.abs(beta / se))}).drop("const")
res["coef standardisé"] = res["coef (kebabs / km²)"] * X.std() / mod["kebabs_km2"].std()
res["VIF"] = [variance_inflation_factor(Xc.values, i) for i in range(1, Xc.shape[1])]
print(f"R² = {r2:.3f} (régression classique sans plancher : {mco.rsquared:.3f})   |   n = {len(y)} carreaux")
print(f"Carreaux où le modèle prédit 0 kebab : {(A @ fit.x <= 0).sum()} (la régression classique en prédisait {(mco.fittedvalues < 0).sum()} négatifs)")
print(f"Âge moyen : de {car.age_moyen.min():.0f} à {car.age_moyen.max():.0f} ans (médiane {car.age_moyen.median():.0f})")
res.round(3)
""")
code("""
# Coefficients standardisés : effet d'un écart-type de chaque variable, en écarts-types de densité de kebabs.
# Ils rendent les variables comparables entre elles malgré leurs unités différentes.
r = res.iloc[::-1]
se = (r["IC 95 % haut"] - r["IC 95 % bas"]) / 2 * X.std()[r.index] / mod["kebabs_km2"].std()
fig, ax = plt.subplots(figsize=(8.5, 3.8))
sig = r["p-valeur"] < 0.05
ax.hlines(range(len(r)), r["coef standardisé"] - se, r["coef standardisé"] + se, color=np.where(sig, INK2, GRID), linewidth=2)
ax.scatter(r["coef standardisé"], range(len(r)), color=np.where(sig, KEBAB, GRID), s=70, zorder=3)
ax.axvline(0, color=INK2, linewidth=0.8, linestyle="--")
ax.set_yticks(range(len(r)), [i.split(" (")[0] for i in r.index])
ax.set_xlabel("coefficient standardisé (IC 95 %) — gris = non significatif")
ax.set_title(f"Régression linéaire avec plancher à zéro (R² = {r2:.2f})".replace(".", ","), loc="left", fontsize=13, fontweight="bold", color=INK)
ax.spines["left"].set_visible(False); ax.tick_params(axis="y", length=0)
save(fig, "15_modele")
""")

md("""
### Carte des écarts : où y a-t-il plus (ou moins) de kebabs que prévu ?

Pour chaque carreau de 200 m, la régression donne un nombre de kebabs **attendu** compte tenu de sa population, de sa
distance aux gares, de sa part de logements sociaux et de son âge moyen. On calcule l'écart *observé − attendu*,
puis on le **lisse par blocs** : chaque carreau prend la moyenne de son écart et de celui de ses **8 carreaux
voisins** (un carré de 3 × 3 carreaux, soit 600 m de côté, tous avec le même poids). Un kebab isolé compte donc pour
1/9 du bloc ; il faut plusieurs kebabs proches pour faire ressortir une zone. Résultat en kebabs par km².
En rouge : plus de kebabs que prévu ; en bleu : moins ; en gris : à peu près ce que prévoit le modèle ; en blanc :
aucun kebab observé et aucun attendu dans tout le bloc.
""")
code("""
mod["attendu"] = pred / 25  # kebabs attendus dans le carreau (jamais négatif grâce au plancher)
mod["ecart"] = mod["kebabs"] - mod["attendu"]  # écart brut, sans lissage (kebabs par carreau)
# Lissage par blocs : chaque carreau prend la moyenne de son écart et de celui de ses 8 voisins (fenêtre 3 × 3,
# poids égaux, soit un carré de 600 m de côté). En bordure de Paris, on moyenne les voisins qui existent.
ix = ((centres_mod.x - centres_mod.x.min()) / 200).round().astype(int).to_numpy()
iy = ((centres_mod.y - centres_mod.y.min()) / 200).round().astype(int).to_numpy()
pos = {(a, b): k for k, (a, b) in enumerate(zip(ix, iy))}
ec = mod["ecart"].to_numpy()
lisse = np.array([ec[[pos[(a + da, b + db)] for da in (-1, 0, 1) for db in (-1, 0, 1) if (a + da, b + db) in pos]].mean()
                  for a, b in zip(ix, iy)])
mod["ecart_km2"] = lisse * 25  # écart lissé en kebabs par km² (un carreau = 0,04 km²)
print(np.round(np.percentile(mod["ecart_km2"], [0, 1, 5, 10, 25, 50, 75, 90, 95, 99, 100]), 1))

# 5 classes de même largeur (4 kebabs / km²) ; la classe centrale = conforme au modèle
BORNES_ECART = [-6, -2, 2, 6]
NOMS_ECART = ["moins de −6", "−6 à −2", "−2 à 2 (comme prévu)", "2 à 6", "6+"]
COUL_ECART = ["#184f95", "#9ec5f4", "#e4e3df", "#f4a3a3", "#b51f1f"]
nul = mod["ecart_km2"] == 0  # ni kebab observé ni attendu dans tout le bloc 3 × 3 : carreau blanc
mod["classe_ecart"] = np.searchsorted(BORNES_ECART, mod["ecart_km2"], side="right")
print(mod.loc[~nul, "classe_ecart"].map(dict(enumerate(NOMS_ECART))).value_counts().reindex(NOMS_ECART), "| carreaux nuls :", nul.sum())
fig, ax = base_map()
mod[nul].plot(ax=ax, color="white", edgecolor="#e5e4e0", linewidth=0.3, alpha=0.9, zorder=2)
mod[~nul].plot(ax=ax, column="classe_ecart", cmap=ListedColormap(COUL_ECART), vmin=0, vmax=4, linewidth=0, zorder=2, alpha=0.9)
seine.plot(ax=ax, color="#184f95", linewidth=1.5, zorder=3)
gares.plot(ax=ax, color=INK, marker="s", markersize=25, zorder=6)
nommer_gares(ax)
ax.legend(handles=[Patch(fc=c, ec=GRID if i == 2 else c, label=n) for i, (c, n) in enumerate(zip(COUL_ECART, NOMS_ECART))][::-1],
          title="écart lissé sur 3 × 3 carreaux (kebabs / km²)", loc="lower left", frameon=False, fontsize=8, title_fontsize=9)
save(fig, "16_heatmap_ecarts")

ecart_arr = (gpd.sjoin(gpd.GeoDataFrame(mod[["kebabs", "attendu"]], geometry=centres_mod, crs=CRS),
                       arr[["num", "geometry"]], predicate="within")
             .groupby("num")[["kebabs", "attendu"]].sum())
ecart_arr["écart"] = ecart_arr.kebabs - ecart_arr.attendu
ecart_arr.sort_values("écart").round(1).T
""")
md("""
**Lecture de la régression** (2 799 carreaux). Les quatre variables ont un effet net et significatif (p < 0,001).
Elles sont peu corrélées entre elles (VIF entre 1,1 et 1,3), donc leurs effets se distinguent bien. Là où le modèle
prédit des kebabs, à autres variables égales :
- **gares** : chaque kilomètre de plus depuis une grande gare, c'est environ **−2,7 kebabs par km²** ;
- **habitants** : 1 000 habitants de plus dans un carreau, c'est environ **+4,2 kebabs par km²** ;
- **âge** : 5 ans d'âge moyen en plus, c'est environ **−1,9 kebab par km²** ;
- **logements sociaux** : 10 points de logements sociaux en plus, c'est environ **−0,4 kebab par km²**. Le kebab
  n'est donc pas lié au logement social, l'effet est même légèrement négatif.

Les coefficients standardisés permettent de comparer les variables entre elles : la **proximité d'une gare** pèse le
plus (−0,37), devant la **population** (+0,27) ; l'âge et les logements sociaux pèsent trois fois moins (−0,11 et −0,10).

**Effet des carreaux sans ménage.** Les 624 carreaux sans ménage ne contiennent qu'un seul kebab : les ajouter
renforce surtout l'effet des habitants (+4,2 au lieu de +3,8) et fait passer le R² de 0,07 à 0,09. Le sens et l'ordre
des effets ne changent pas.

**Effet du plancher à zéro.** Le modèle prédit 0 kebab pour 1 024 carreaux (bois, carreaux peu peuplés, âgés ou loin
des gares), là où la régression classique prédisait des valeurs négatives pour 496 d'entre eux. Le R² passe de 0,08
(régression classique) à 0,09.

Le R² reste faible : ces quatre variables expliquent peu les écarts d'un carreau de 200 m à l'autre, parce que la
plupart des carreaux n'ont aucun kebab et que l'emplacement exact d'un restaurant dépend de facteurs absents ici
(rues commerçantes, loyers, passage). Le modèle décrit des tendances, pas des emplacements précis.

**Lecture de la carte des écarts.** Les plus forts excédents sont autour des gares du
Nord et de l'Est, le long de l'axe Strasbourg-Saint-Denis → Châtelet, et dans l'est (Belleville, 11e, 20e). Les
grandes plages bleues sont autour de Montparnasse et dans le 15e, autour de Saint-Lazare, et vers Bercy : le modèle y
attend des kebabs (gare proche, quartier peuplé) qui n'y sont pas.

Par arrondissement, l'écart total observé − attendu est le plus positif dans le **2e** (+15), le **10e** (+9), le
**19e** et le **20e** (+8), et le plus négatif dans le **15e** (−14), le **12e** (−6) et le **18e** (−6).
Châtelet-Les Halles, première gare d'Île-de-France par la fréquentation, n'est pas dans la liste des grandes gares :
une partie de l'excédent du centre est sans doute un effet gare que le modèle ne voit pas.
""")

md("## 7. Chiffres clés pour la présentation")
code("""
cles = {
    "kebabs (OSM)": len(kebabs),
    "rive droite": int(par_rive.get("droite", 0)),
    "rive gauche": int(par_rive.get("gauche", 0)),
    "kebabs 6e": int(par_arr[6]), "kebabs 7e": int(par_arr[7]),
    "noms géographiques": f"{part_geo:.0%}",
    "noms turcs": int(origines.get("Turquie", 0)),
    "gares 5 min": int(n5), "gares 15 min": int(n15),
    "ouest 7-8-16 kebabs": int(n_ouest), "ouest part kebabs": f"{n_ouest/len(kebabs):.0%}",
    "ouest part surface": f"{s_ouest:.0%}",
    "ouest part population": f"{pop_ouest:.0%}",
    "gares 15 min part habitants": f"{pop15:.0%}",
    "gares 15 min kebabs/10k hab dans vs hors zone": f"x{ratio15:.1f}",
    "65 ans+ carreaux avec / sans kebab": f"{age['avec kebab']:.0%} / {age['sans kebab']:.0%}",
    "kebabs/10k hab par quintile de niveau de vie (Q1→Q5)": [round(v, 1) for v in synth.pour_10k_hab],
    "kebabs/10k hab par quintile de logements sociaux (Q1→Q5)": [round(v, 1) for v in QUINTILES["Part de logements sociaux"].pour_10k_hab],
    "kebabs/10k hab par quintile de densité (Q1→Q5)": [round(v, 1) for v in QUINTILES["Densité (ménages / ha)"].pour_10k_hab],
    "kebabs/10k hab par quintile de pauvreté (Q1→Q5)": [round(v, 1) for v in QUINTILES["Part de ménages pauvres"].pour_10k_hab],
    "régression : R²": round(r2, 3),
    "régression : kebabs/km² par km de gare en plus": round(res.loc["distance à une gare (+1 km)", "coef (kebabs / km²)"], 2),
    "régression : kebabs/km² par 5 ans d'âge moyen en plus": round(res.loc["âge moyen (+5 ans)", "coef (kebabs / km²)"], 2),
}
(FIG / "chiffres_cles.json").write_text(json.dumps(cles, ensure_ascii=False, indent=2), encoding="utf-8")
cles
""")

nb = nbf.v4.new_notebook(cells=cells)
nb.metadata["kernelspec"] = {"name": "td_data", "display_name": "Python (TD data)", "language": "python"}
nbf.write(nb, "kebabs_paris.ipynb")
print("ok", len(cells), "cellules")
