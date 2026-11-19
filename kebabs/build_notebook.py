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
- Grandes gares parisiennes : coordonnées saisies à la main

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

md("### Kebabs (OpenStreetMap)")
code("""
elements = json.loads((DATA / "kebabs_osm.json").read_text())["elements"]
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
g = grille[grille.kebabs > 0]
bins = [0, 1, 2, 3, 5, 100]
labels = ["1", "2", "3", "4-5", "6+"]
g = g.assign(classe=pd.cut(g.kebabs, bins=bins, labels=labels))
colors = dict(zip(labels, ["#fbd3c2", "#f5a582", "#eb6834", "#c4481a", "#8a2c0b"]))
for lab, sub in g.groupby("classe", observed=True):
    sub.plot(ax=ax, color=colors[lab], edgecolor="white", linewidth=0.3, zorder=4, label=lab)
from matplotlib.patches import Patch
ax.legend(handles=[Patch(color=colors[l], label=l) for l in labels], title="kebabs", loc="lower left", frameon=False)
save(fig, "05_grille_200m")
""")

md("## 5. L'effet gare")
md("""
Zones à 5 et 15 minutes à pied autour des 7 grandes gares. Approximation : cercles à vol d'oiseau à 4,8 km/h
(400 m et 1 200 m) — une vraie isochrone suivrait le réseau de rues.
""")
code("""
gares = gpd.GeoDataFrame(
    {"gare": ["Gare du Nord", "Gare de l'Est", "Gare Saint-Lazare", "Gare Montparnasse",
              "Gare de Lyon", "Gare d'Austerlitz", "Gare de Bercy"]},
    geometry=gpd.points_from_xy(
        [2.3553, 2.3592, 2.3253, 2.3200, 2.3744, 2.3655, 2.3826],
        [48.8809, 48.8768, 48.8763, 48.8412, 48.8443, 48.8420, 48.8392]), crs=4326).to_crs(2154)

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

md("## 6. Les données carroyées de l'INSEE")
code("""
car = gpd.read_file(DATA / "filosofi_paris.gpkg").to_crs(2154)
car["ind_65p"] = car["ind_65_79"] + car["ind_80p"]
car["part_65p"] = car["ind_65p"] / car["ind"]
car["log_tot"] = car[["log_av45", "log_45_70", "log_70_90", "log_ap90", "log_inc"]].sum(axis=1)
car["part_hlm"] = car["log_soc"] / car["log_tot"]
car["part_pauvres"] = car["men_pauv"] / car["men"]
car["niveau_vie"] = car["ind_snv"] / car["ind"]
car["kebabs"] = gpd.sjoin(kebabs[["geometry"]], car[["geometry"]], predicate="within").groupby("index_right").size()
car["kebabs"] = car["kebabs"].fillna(0).astype(int)
print(len(car), "carreaux habités ;", car.kebabs.sum(), "kebabs tombent dans un carreau habité")

def choro(col, title, name, fmt="{:.0%}", k=6, label=None):
    fig, ax = base_map(title=title)
    qs = np.unique(car[col].quantile(np.linspace(0, 1, k + 1)).to_numpy())  # bornes distinctes
    k = len(qs) - 1
    pal = BLUES[-k:] if k < len(BLUES) else BLUES
    q = qs.copy(); q[0], q[-1] = -np.inf, np.inf
    car.assign(c=pd.cut(car[col], q, labels=False)).plot(
        ax=ax, column="c", cmap=ListedColormap(pal), vmin=0, vmax=k - 1, linewidth=0, zorder=2, alpha=0.9)
    kebabs.plot(ax=ax, color=KEBAB, markersize=9, edgecolor="white", linewidth=0.35, zorder=5)
    hand = [Patch(color=pal[i], label=f"{fmt.format(qs[i])} – {fmt.format(qs[i+1])}") for i in range(k)]
    hand.append(plt.Line2D([], [], marker="o", ls="", color=KEBAB, label="kebab"))
    ax.legend(handles=hand, title=label or col, loc="lower left", frameon=False, fontsize=8, title_fontsize=9)
    save(fig, name)
""")

md("### Hypothèse 1 : les kebabs vont là où il y a du monde (la fracture démographique)")
code("""
car["densite_men"] = car["men"] / 4  # ménages par hectare (carreau = 4 ha)
choro("densite_men", "Ménages par hectare et kebabs", "07_menages", fmt="{:.0f}", label="ménages / ha")
""")

md("### Hypothèse 2 : les kebabs suivent les jeunes (la fracture de l'âge)")
code("""
choro("part_65p", "Part des 65 ans et plus et kebabs", "08_ages", label="part des 65 ans +")
print(car.groupby(car.kebabs > 0).apply(lambda d: d.ind_65p.sum() / d.ind.sum()).rename({False: "sans kebab", True: "avec kebab"}))
""")

md("### Hypothèse 3 : le kebab est un plat populaire (la fracture est-ouest)")
code("""
choro("part_hlm", "Part de logements sociaux et kebabs", "09_hlm", label="logements sociaux")
""")
code("""
choro("part_pauvres", "Part de ménages pauvres et kebabs", "10_pauvrete", label="ménages pauvres")
""")
md("""
#### Synthèse : kebabs pour 10 000 habitants selon le niveau de vie du carreau

On découpe les carreaux en 5 groupes de même population (quintiles de niveau de vie moyen) et on rapporte le
nombre de kebabs à la population de chaque groupe.
""")
code("""
c = car.sort_values("niveau_vie").copy()
c["cum"] = c["ind"].cumsum() / c["ind"].sum()
c["quintile"] = pd.cut(c["cum"], [0, .2, .4, .6, .8, 1.0001], labels=["Q1\\n(plus modestes)", "Q2", "Q3", "Q4", "Q5\\n(plus aisés)"])
synth = c.groupby("quintile", observed=True).agg(kebabs=("kebabs", "sum"), ind=("ind", "sum"),
                                                 niveau_vie=("niveau_vie", "median"))
synth["pour_10k"] = synth.kebabs / synth.ind * 1e4
print(synth.round(2))

fig, ax = plt.subplots(figsize=(8, 4.6))
ax.bar(synth.index.astype(str), synth.pour_10k, color=KEBAB, width=0.6)
for i, v in enumerate(synth.pour_10k):
    ax.text(i, v + 0.03, f"{v:.1f}", ha="center", color=INK, fontsize=11)
ax.set_title("Kebabs pour 10 000 habitants, par niveau de vie du quartier", loc="left", fontsize=13, fontweight="bold", color=INK)
ax.yaxis.grid(True, color="#e5e4e0"); ax.set_axisbelow(True)
save(fig, "11_quintiles")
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

md("## 7. Là où il n'y a pas de kebabs : les ministères")
code("""
f = DATA / "ministeres_osm.json"
if f.exists():
    el = json.loads(f.read_text())["elements"]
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
}
(FIG / "chiffres_cles.json").write_text(json.dumps(cles, ensure_ascii=False, indent=2))
cles
""")

nb = nbf.v4.new_notebook(cells=cells)
nb.metadata["kernelspec"] = {"name": "td_data", "display_name": "Python (TD data)", "language": "python"}
nbf.write(nb, "kebabs_paris.ipynb")
print("ok", len(cells), "cellules")
