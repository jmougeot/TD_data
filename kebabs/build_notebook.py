"""Génère kebabs_paris.ipynb (exécuter ensuite avec nbconvert)."""
import nbformat as nbf

cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip()))

md("""
# La carte des kebabs de Paris

Reproduction, avec des données ouvertes, de l'analyse « ce que la carte des kebabs révèle de Paris ».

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

# Palette (orange = kebabs, bleu = rampe séquentielle)
KEBAB = "#eb6834"
INK, INK2, GRID = "#0b0b0b", "#52514e", "#bdbcb6"
BLUES = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
from matplotlib.colors import ListedColormap, LinearSegmentedColormap
CMAP = LinearSegmentedColormap.from_list("blues", BLUES)
OSM_HEADERS = {"User-Agent": "td-data-notebook/1.0"}

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 11,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False,
    "figure.facecolor": "white", "savefig.facecolor": "white", "savefig.dpi": 200,
})
""")

md("## 1. Les données\n\n### Arrondissements")
code("""
arr = gpd.read_file(DATA / "arrondissements.gpkg").to_crs(2154)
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
                                   for e in el if e["type"] == "way" and e.get("geometry")], crs=4326).to_crs(2154)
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
kebabs = gpd.GeoDataFrame(rows, geometry=gpd.points_from_xy([r["lon"] for r in rows], [r["lat"] for r in rows]), crs=4326).to_crs(2154)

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
gares = gpd.GeoDataFrame(gares, geometry=gpd.points_from_xy(gares.lon, gares.lat), crs=4326).to_crs(2154)
manquantes = set(GARES) - set(gares.gare)
assert not manquantes, f"gares absentes de gares_osm.json : {manquantes} (relancer fetch_osm.py)"
gares[["gare", "lat", "lon"]].round(4)
""")

md("""
### Données carroyées de l'INSEE (Filosofi 2019, carreaux de 200 m)

Chargées dès maintenant car la population sert aussi à l'analyse des gares.
""")
code("""
car = gpd.read_file(DATA / "filosofi_paris.gpkg").to_crs(2154)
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
            ctx.add_basemap(ax, crs=2154, source=ctx.providers.OpenStreetMap.Mapnik, alpha=0.55,
                            attribution_size=6, headers={"User-Agent": "TD-geopandas-Centrale/1.0 (student exercise)"})
        except Exception as err:
            print("fond de carte indisponible :", err)
    ax.set_axis_off()
    if title:
        ax.set_title(title, loc="left", fontsize=14, color=INK, fontweight="bold")
    return fig, ax

def save(fig, name):
    fig.savefig(FIG / f"{name}.png", bbox_inches="tight")
    plt.show()
""")

md("## 2. Qu'est-ce qu'un kebab ? Les origines dans les noms")
md("""
Dans la vidéo, Gemini attribue un pays à chaque nom, puis on corrige à la main. Ici, on fait la même chose avec un
**dictionnaire de mots-clés** (villes, régions, gentilés), relu à la main. Un nom sans référence géographique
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
arr[arr.rive == "gauche"].plot(ax=ax, color="#9ec5f4", alpha=0.45, zorder=2)
seine.plot(ax=ax, color="#184f95", linewidth=3, zorder=4)
kebabs.plot(ax=ax, color=KEBAB, markersize=12, edgecolor="white", linewidth=0.4, zorder=5)
for rive, xy in {"droite": (0.30, 0.86), "gauche": (0.30, 0.10)}.items():
    ax.text(*xy, f"Rive {rive} : {par_rive.get(rive, 0)} kebabs", transform=ax.transAxes,
            fontsize=13, fontweight="bold", color=INK,
            bbox=dict(boxstyle="round,pad=0.4", fc="white", ec=GRID))
save(fig, "03_rives")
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
grille = gpd.GeoDataFrame(geometry=cells, crs=2154)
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
colors = dict(zip(labels, ["#f5a582", "#eb6834", "#c4481a", "#8a2c0b", "#4a1504"]))
for lab, sub in g.groupby("classe", observed=True):
    sub.plot(ax=ax, color=colors[lab], edgecolor="white", linewidth=0.3, zorder=4, label=lab)
from matplotlib.patches import Patch
ax.legend(handles=[Patch(fc="white", ec=GRID, label="0")] + [Patch(color=colors[l], label=l) for l in labels],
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
gpd.GeoSeries([z15], crs=2154).plot(ax=ax, color="#cde2fb", alpha=0.7, zorder=2)
gpd.GeoSeries([z5], crs=2154).plot(ax=ax, color="#6da7ec", alpha=0.8, zorder=2)
kebabs.plot(ax=ax, color=KEBAB, markersize=12, edgecolor="white", linewidth=0.4, zorder=5)
gares.plot(ax=ax, color=INK, marker="s", markersize=30, zorder=6)
ax.legend(handles=[Patch(color="#6da7ec", label=f"5 min : {n5} kebabs"),
                   Patch(color="#cde2fb", label=f"15 min : {n15} kebabs")], loc="lower left", frameon=False)
save(fig, "06_gares")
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
def choro(col, title, name, fmt="{:.0%}", k=6, label=None):
    fig, ax = base_map(title=title)
    nul = car[col] == 0  # valeurs nulles : carreaux blancs, hors classes
    car[nul].plot(ax=ax, color="white", edgecolor="#e5e4e0", linewidth=0.3, alpha=0.9, zorder=2)
    qs = np.unique(car.loc[~nul, col].quantile(np.linspace(0, 1, k + 1)).to_numpy())  # bornes distinctes
    k = len(qs) - 1
    pal = BLUES[-k:] if k < len(BLUES) else BLUES
    q = qs.copy(); q[0], q[-1] = -np.inf, np.inf
    car[~nul].assign(c=pd.cut(car.loc[~nul, col], q, labels=False)).plot(
        ax=ax, column="c", cmap=ListedColormap(pal), vmin=0, vmax=k - 1, linewidth=0, zorder=2, alpha=0.9)
    kebabs.plot(ax=ax, color=KEBAB, markersize=9, edgecolor="white", linewidth=0.35, zorder=5)
    hand = [Patch(fc="white", ec=GRID, label=f"0 ({nul.sum()} carreaux)")] if nul.any() else []
    hand += [Patch(color=pal[i], label=f"{fmt.format(qs[i])} – {fmt.format(qs[i+1])}") for i in range(k)]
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
choro("densite_men", "Ménages par hectare et kebabs", "07_menages", fmt="{:.0f}", label="ménages / ha")
QUINTILES["Densité (ménages / ha)"] = par_quintile("densite_men")
QUINTILES["Densité (ménages / ha)"].round(2)
""")
md("""
`par_km2` mesure le nombre de kebabs par km² : il dit si les quartiers denses ont plus de kebabs. `pour_10k_hab` dit
s'ils en ont **plus que leur population ne le justifie**.
""")

md("### Hypothèse 2 : les kebabs suivent les jeunes (la fracture de l'âge)")
code("""
choro("part_65p", "Part des 65 ans et plus et kebabs", "08_ages", label="part des 65 ans +")
age = car.groupby(car.kebabs > 0).apply(lambda d: d.ind_65p.sum() / d.ind.sum()).rename({False: "sans kebab", True: "avec kebab"})
print(age)
QUINTILES["Part des 65 ans +"] = par_quintile("part_65p")
QUINTILES["Part des 65 ans +"].round(2)
""")

md("### Hypothèse 3 : le kebab est un plat populaire (la fracture est-ouest)")
code("""
choro("part_hlm", "Part de logements sociaux et kebabs", "09_hlm", label="logements sociaux")
QUINTILES["Part de logements sociaux"] = par_quintile("part_hlm")
QUINTILES["Part de logements sociaux"].round(2)
""")
code("""
choro("part_pauvres", "Part de ménages pauvres et kebabs", "10_pauvrete", label="ménages pauvres")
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

md("""
### Démêler les facteurs : un modèle de Poisson

Densité, gares, revenus et âge sont liés entre eux : les quartiers de gare sont denses, l'ouest est riche et âgé…
Un **modèle de Poisson** explique le nombre de kebabs de chaque carreau INSEE par toutes les variables à la fois,
et isole l'effet de chacune *à autres variables égales*.

On lit les résultats en **rapports de taux** (`exp(coef)`) : 0,80 veut dire « 20 % de kebabs en moins » quand la
variable augmente d'une unité (ou, pour le niveau de vie, par rapport aux quartiers du quintile moyen Q3).
""")
code("""
import statsmodels.api as sm

car["dist_gare_km"] = centres.apply(lambda p: gares.distance(p).min()) / 1000
car["rive_gauche"] = gpd.sjoin(gpd.GeoDataFrame(geometry=centres, crs=2154), arr[["rive", "geometry"]],
                               predicate="within", how="left")["rive"].eq("gauche").groupby(level=0).first().astype(int)
q_nv = pd.Series(pd.NA, index=car.index)
c = car.sort_values("niveau_vie")
q_nv[c.index] = pd.cut(c["ind"].cumsum() / c["ind"].sum(), [0, .2, .4, .6, .8, 1.0001], labels=["Q1", "Q2", "Q3", "Q4", "Q5"])

X = pd.DataFrame({
    "habitants (x2)": np.log2(car["ind"]),               # rapport de taux quand la population double
    "distance à une gare (km)": car["dist_gare_km"],
    "logements sociaux (+10 pts)": car["part_hlm"].fillna(0) * 10,
    "65 ans et plus (+10 pts)": car["part_65p"] * 10,
    "rive gauche": car["rive_gauche"],
})
nv = pd.get_dummies(q_nv.astype(str), dtype=float).drop(columns="Q3")
X = X.join(nv.rename(columns=lambda q: f"niveau de vie {q} (vs Q3)"))
X = sm.add_constant(X)
modele = sm.GLM(car["kebabs"], X, family=sm.families.Poisson()).fit(cov_type="HC1")

res = pd.DataFrame({"rapport de taux": np.exp(modele.params),
                    "IC 95 % bas": np.exp(modele.conf_int()[0]), "IC 95 % haut": np.exp(modele.conf_int()[1]),
                    "p-valeur": modele.pvalues}).drop("const")
print(f"pseudo-R² (McFadden) : {1 - modele.llf / modele.llnull:.2f}")
res.round(3)
""")
code("""
# Les mêmes résultats en image : à gauche de 1 = moins de kebabs, à droite = plus
r = res.iloc[::-1]
fig, ax = plt.subplots(figsize=(8.5, 4.8))
sig = r["p-valeur"] < 0.05
ax.hlines(range(len(r)), r["IC 95 % bas"], r["IC 95 % haut"], color=np.where(sig, INK2, GRID), linewidth=2)
ax.scatter(r["rapport de taux"], range(len(r)), color=np.where(sig, KEBAB, GRID), s=60, zorder=3)
ax.axvline(1, color=INK2, linewidth=0.8, linestyle="--")
ax.set_yticks(range(len(r)), r.index); ax.set_xscale("log")
ax.set_xticks([0.25, 0.5, 1, 2], ["0,25", "0,5", "1", "2"]); ax.xaxis.set_minor_locator(plt.NullLocator())
ax.set_xlabel("rapport de taux (échelle log) — gris = non significatif")
ax.set_title("Effet de chaque variable, à autres variables égales", loc="left", fontsize=13, fontweight="bold", color=INK)
ax.spines["left"].set_visible(False); ax.tick_params(axis="y", length=0)
save(fig, "15_modele")
""")

md("""
### Heatmap : où y a-t-il plus (ou moins) de kebabs que prévu ?

Pour chaque carreau INSEE, le modèle donne un nombre de kebabs **attendu** compte tenu de sa population, de la
distance aux gares, des revenus, etc. On cartographie l'écart *observé − attendu*, lissé sur un rayon d'environ
600 m (noyau gaussien) pour faire ressortir les quartiers plutôt que les carreaux isolés.
En orange : plus de kebabs que prévu ; en bleu : moins.
""")
code("""
from scipy.spatial import cKDTree
from matplotlib.colors import TwoSlopeNorm

car["attendu"] = modele.predict(X)
car["ecart"] = car["kebabs"] - car["attendu"]
xy = np.c_[centres.x, centres.y]
arbre = cKDTree(xy)
SIGMA = 300  # m
voisins = arbre.query_ball_point(xy, r=3 * SIGMA)
ecart = car["ecart"].to_numpy()
lisse = np.empty(len(car))
for i, js in enumerate(voisins):
    w = np.exp(-((xy[js] - xy[i]) ** 2).sum(axis=1) / (2 * SIGMA ** 2))
    lisse[i] = (w * ecart[js]).sum() / w.sum()
car["ecart_lisse_km2"] = lisse * 25  # kebabs par km² (un carreau = 0,04 km²)

lim = np.nanpercentile(np.abs(car["ecart_lisse_km2"]), 98)
DIVERG = LinearSegmentedColormap.from_list("div", ["#0d366b", "#3987e5", "#cde2fb", "#f7f6f2", "#fbd3c2", "#eb6834", "#8a2c0b"])
fig, ax = base_map(title="Kebabs en plus ou en moins par rapport au modèle")
car.plot(ax=ax, column="ecart_lisse_km2", cmap=DIVERG, norm=TwoSlopeNorm(0, -lim, lim), linewidth=0, zorder=2, alpha=0.9)
seine.plot(ax=ax, color="#184f95", linewidth=1.5, zorder=3)
gares.plot(ax=ax, color=INK, marker="s", markersize=25, zorder=6)
sm_ = plt.cm.ScalarMappable(cmap=DIVERG, norm=TwoSlopeNorm(0, -lim, lim))
cb = fig.colorbar(sm_, ax=ax, shrink=0.55, pad=0.01)
cb.set_label("écart lissé (kebabs / km²)", color=INK2)
save(fig, "16_heatmap_ecarts")

ecart_arr = (gpd.sjoin(gpd.GeoDataFrame(car[["kebabs", "attendu"]], geometry=centres, crs=2154),
                       arr[["num", "geometry"]], predicate="within")
             .groupby("num")[["kebabs", "attendu"]].sum())
ecart_arr["écart"] = ecart_arr.kebabs - ecart_arr.attendu
ecart_arr.sort_values("écart").round(1).T
""")
md("""
**Lecture du modèle.** Pseudo-R² de 0,15, ce qui est classique pour des données de comptage aussi fines (la
plupart des carreaux n'ont aucun kebab). À autres variables égales :
- **les gares comptent vraiment** : chaque kilomètre d'éloignement d'une grande gare réduit d'environ 40 % le nombre de
  kebabs attendu ;
- **la population compte** : un carreau deux fois plus peuplé a environ 50 % de kebabs en plus ;
- **l'âge compte** : 10 points de 65 ans et plus en plus, c'est environ 40 % de kebabs en moins ;
- **le niveau de vie compte seulement en haut** : les quartiers modestes (Q1, Q2) ne se distinguent pas des quartiers
  moyens, alors que les quartiers aisés (Q4) et très aisés (Q5) ont 40 % et 60 % de kebabs en moins ;
- **les logements sociaux ont un effet négatif** (−15 % par tranche de 10 points), ce qui confirme que le kebab
  n'est pas lié au logement social ;
- **la rive ne compte plus** : une fois ces facteurs pris en compte, la rive gauche n'a pas moins de kebabs. Le
  déséquilibre entre les deux rives s'explique par leur population, leurs revenus et leurs gares.

**Lecture de la heatmap.** Il y a plus de kebabs que prévu sur l'**axe Strasbourg-Saint-Denis → Châtelet →
Saint-Michel** (2e, 1er, 5e : le Quartier latin et ses étudiants) et dans le nord-est (19e, 20e). Il y en a moins que
prévu dans le **18e** et le **15e**, et juste autour des gares du Nord et de l'Est, où le modèle en attend beaucoup.
Une limite : Châtelet-Les Halles, première gare d'Île-de-France par la fréquentation, n'est pas dans la liste des
grandes gares ; une partie de l'excédent du centre est sans doute un effet gare que le modèle ne voit pas.
""")

md("## 7. Là où il n'y a pas de kebabs : les ministères")
code("""
f = DATA / "ministeres_osm.json"
if f.exists():
    el = json.loads(f.read_text(encoding="utf-8"))["elements"]
    mins = pd.DataFrame([{"nom": e["tags"].get("name", "?"),
                          "lat": e.get("lat", e.get("center", {}).get("lat")),
                          "lon": e.get("lon", e.get("center", {}).get("lon"))} for e in el])
    mins = gpd.GeoDataFrame(mins, geometry=gpd.points_from_xy(mins.lon, mins.lat), crs=4326).to_crs(2154)
    mins = gpd.sjoin(mins, arr[["num", "geometry"]], predicate="within").drop(columns="index_right")
    mins = mins.drop_duplicates("nom")
    print(len(mins), "ministères ;", (mins.num == 7).sum(), "dans le 7e, contre", par_arr[7], "kebabs")

    fig, ax = base_map(title="Ministères et kebabs")
    kebabs.plot(ax=ax, color=KEBAB, markersize=10, edgecolor="white", linewidth=0.35, zorder=5, label="kebab")
    mins.plot(ax=ax, color="#0d366b", marker="*", markersize=110, edgecolor="white", linewidth=0.5, zorder=6, label="ministère")
    ax.legend(loc="lower left", frameon=False)
    save(fig, "12_ministeres")
else:
    print("ministeres_osm.json absent : lancer python fetch_osm.py")
""")

md("## 8. Chiffres clés pour la présentation")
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
    "modèle : kebabs en moins par km de gare": f"{1 - res.loc['distance à une gare (km)', 'rapport de taux']:.0%}",
    "ministères": int(len(mins)) if "mins" in globals() else None,
    "ministères dans le 7e": int((mins.num == 7).sum()) if "mins" in globals() else None,
}
(FIG / "chiffres_cles.json").write_text(json.dumps(cles, ensure_ascii=False, indent=2), encoding="utf-8")
cles
""")

nb = nbf.v4.new_notebook(cells=cells)
nb.metadata["kernelspec"] = {"name": "td_data", "display_name": "Python (TD data)", "language": "python"}
nbf.write(nb, "kebabs_paris.ipynb")
print("ok", len(cells), "cellules")
