"""Génère bornes_france.ipynb (exécuter ensuite avec nbconvert)."""
import nbformat as nbf

cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip()))

md("""
# Les bornes de recharge électrique en France

Cartographie des infrastructures de recharge pour véhicules électriques (IRVE).

**Données**
- Points de charge : *Base nationale des IRVE* (data.gouv.fr, consolidation Etalab du schéma IRVE statique v2.3.1),
  téléchargée par `fetch_data.py`. Une ligne = un point de charge (une prise utilisable par un véhicule à la fois).
  Cette base reste en ligne jusqu'au 31/12/2026, puis sera remplacée par la base publiée sur transport.data.gouv.fr.
- Départements, communes, population : cartiflette (IGN Admin Express 2022)

Toutes les figures sont exportées dans `figures/`.
""")

code("""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import geopandas as gpd
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import contextily as ctx
from matplotlib.colors import ListedColormap, LinearSegmentedColormap, LogNorm

DATA, FIG = Path("data"), Path("figures")
FIG.mkdir(exist_ok=True)

INK, INK2, GRID = "#0b0b0b", "#52514e", "#bdbcb6"
BLUES = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
CMAP = LinearSegmentedColormap.from_list("blues", BLUES)
# 3 classes de puissance = 3 premières couleurs catégorielles (lisibles par les daltoniens sur un nuage de points)
CLASSES = ["normale (≤ 22 kW)", "rapide (23-149 kW)", "ultra-rapide (≥ 150 kW)"]
COUL = dict(zip(CLASSES, ["#2a78d6", "#eb6834", "#1baf7a"]))
BAR = "#2a78d6"
OSM_HEADERS = {"User-Agent": "TD-data-Centrale/1.0 (student exercise)"}

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 11,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False,
    "figure.facecolor": "white", "savefig.facecolor": "white", "savefig.dpi": 200,
})

def fnum(x):
    return f"{x:,.0f}".replace(",", " ")

def save(fig, name):
    fig.savefig(FIG / f"{name}.png", bbox_inches="tight")
    plt.show()

def titre(ax, t, sous=None):
    ax.set_title(t, loc="left", fontsize=14, color=INK, fontweight="bold", pad=18 if sous else 6)
    if sous:
        ax.text(0, 1.01, sous, transform=ax.transAxes, color=INK2, fontsize=10, va="bottom")
""")

md("## 1. Les données\n\n### Contours")
code("""
dep = gpd.read_file(DATA / "departements.gpkg").to_crs(2154)
dep["drom"] = dep.INSEE_DEP.str.startswith("97")
metro = dep[~dep.drom]
print(len(dep), "départements dont", dep.drom.sum(), "DROM ;", f"{dep.POPULATION.sum():,} habitants".replace(",", " "))
""")

md("""
### Points de charge

Nettoyage :
- **doublons** : un même `id_pdc_itinerance` peut être déclaré plusieurs fois (par l'opérateur et par l'aménageur) ;
  on garde la déclaration la plus récente. Les identifiants « Non concerné » sont conservés tels quels.
- **puissance** : quelques valeurs sont saisies en watts au lieu de kilowatts (> 1 000), on les divise par 1 000 ;
  les puissances nulles ou supérieures à 500 kW sont considérées comme inconnues.
- **localisation** : on ne garde que les points qui tombent dans un département français (jointure spatiale).
  La colonne `consolidated_is_lon_lat_correct` n'est pas utilisée : elle marque « faux » la moitié des points,
  dont la plupart sont pourtant bien placés.
- **texte** : certains libellés ont des accents mal encodés (« Accčs libre »), on les harmonise.
""")
code("""
raw = pd.read_parquet(DATA / "irve.parquet")
n_brut = len(raw)

df = raw.sort_values("date_maj", ascending=False)
dup = df.id_pdc_itinerance.duplicated() & (df.id_pdc_itinerance != "Non concerné")
df = df[~dup].copy()

p = df.puissance_nominale.astype(float)
p = np.where(p > 1000, p / 1000, p)
df["kw"] = np.where((p <= 0) | (p > 500), np.nan, p)
df["classe"] = pd.cut(df.kw, [0, 22.5, 149.5, np.inf], labels=CLASSES)

df["acces"] = np.where(df.condition_acces.str.startswith("Acc") & df.condition_acces.str.endswith("libre"),
                       "Accès libre", df.condition_acces)
df["implantation"] = df.implantation_station.str.replace("ŕ", "à").str.replace("ā", "à")
df["mise_en_service"] = pd.to_datetime(df.date_mise_en_service, errors="coerce")
df.loc[df.mise_en_service.dt.year < 2010, "mise_en_service"] = pd.NaT   # dates 1900 / 1947 = valeurs par défaut

pdc = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df.consolidated_longitude, df.consolidated_latitude),
                       crs=4326).to_crs(2154)
pdc = gpd.sjoin(pdc, dep[["INSEE_DEP", "LIBELLE_DEPARTEMENT", "drom", "geometry"]],
                predicate="within").drop(columns="index_right")

print(f"{n_brut} lignes brutes -> {dup.sum()} doublons retirés -> {len(pdc)} points de charge localisés en France")
print(f"puissance inconnue : {pdc.kw.isna().mean():.1%} ; date de mise en service connue : {pdc.mise_en_service.notna().mean():.0%}")
""")

md("""
### Stations

Une station regroupe plusieurs points de charge au même endroit. L'identifiant de station n'étant pas toujours
renseigné, on regroupe les points de charge par coordonnées (arrondies à environ 1 m).
""")
code("""
pdc["xy"] = pdc.geometry.x.round(0).astype(int).astype(str) + "_" + pdc.geometry.y.round(0).astype(int).astype(str)
stations = (pdc.groupby("xy")
            .agg(nb_pdc=("kw", "size"), kw_max=("kw", "max"), enseigne=("nom_enseigne", "first"),
                 dep=("INSEE_DEP", "first"), drom=("drom", "first"), geometry=("geometry", "first"))
            .reset_index())
stations = gpd.GeoDataFrame(stations, geometry="geometry", crs=2154)
stations["classe"] = pd.cut(stations.kw_max, [0, 22.5, 149.5, np.inf], labels=CLASSES)
print(len(stations), "stations,", round(len(pdc) / len(stations), 1), "points de charge par station en moyenne")

repart = pd.DataFrame({
    "points de charge": pdc.classe.value_counts().reindex(CLASSES),
    "part (puissance connue)": pdc.classe.value_counts(normalize=True).reindex(CLASSES).map("{:.0%}".format),
})
repart
""")

md("## 2. La carte de France des points de charge")
code("""
def carte_france(figsize=(9, 9.4)):
    fig, ax = plt.subplots(figsize=figsize)
    metro.plot(ax=ax, color="#f4f3ef", edgecolor="white", linewidth=0.6)
    ax.set_axis_off()
    return fig, ax

m = pdc[~pdc.drom]
fig, axes = plt.subplots(1, 3, figsize=(18, 6.6))
for ax, c in zip(axes, CLASSES):
    metro.plot(ax=ax, color="#f4f3ef", edgecolor="white", linewidth=0.5)
    s = m[m.classe == c]
    s.plot(ax=ax, color=COUL[c], markersize=0.5, linewidth=0, alpha=0.8)
    ax.set_axis_off()
    titre(ax, c[0].upper() + c[1:], f"{fnum(len(s))} points de charge ({len(s) / m.classe.notna().sum():.0%})")
fig.suptitle(f"{len(m):,} points de charge en France métropolitaine".replace(",", " "),
             x=0.01, ha="left", fontsize=16, fontweight="bold", color=INK)
fig.text(0.01, 0.005, f"Base nationale des IRVE, novembre 2026. Un point = un point de charge. "
         f"Puissance inconnue : {fnum(m.classe.isna().sum())} points non représentés.",
         color=INK2, fontsize=9)
fig.tight_layout(rect=(0, 0.02, 1, 0.96))
save(fig, "01_carte_points")
""")

md("""
### Densité

Le nuage de points sature autour des villes. Une grille hexagonale (cellules d'environ 10 km) avec une échelle
logarithmique montre mieux le contraste entre métropoles et campagne.
""")
code("""
fig, ax = carte_france()
hb = ax.hexbin(m.geometry.x, m.geometry.y, gridsize=95, cmap=CMAP, norm=LogNorm(), mincnt=1,
               linewidths=0.15, edgecolors="white", zorder=3)
cb = fig.colorbar(hb, ax=ax, shrink=0.45, pad=0.01)
cb.set_label("points de charge par cellule (échelle log)")
cb.outline.set_visible(False)
titre(ax, "Densité des points de charge", "Cellules hexagonales d'environ 10 km de large")
save(fig, "02_densite_hexagones")
""")

md("## 3. Par département")
code("""
par_dep = (pdc.groupby("INSEE_DEP").size().rename("pdc").to_frame()
           .join(pdc[pdc.classe == CLASSES[2]].groupby("INSEE_DEP").size().rename("pdc_ultra")))
d = dep.merge(par_dep, on="INSEE_DEP", how="left").fillna({"pdc": 0, "pdc_ultra": 0})
d["surface_km2"] = d.area / 1e6
d["pdc_10k_hab"] = d.pdc / d.POPULATION * 1e4
d["pdc_100km2"] = d.pdc / d.surface_km2 * 100
d["habitants_par_pdc"] = d.POPULATION / d.pdc

def choro(ax, data, col, k=7, fmt="{:.0f}"):
    data = data.copy()
    data["q"], bins = pd.qcut(data[col], k, retbins=True, labels=False, duplicates="drop")
    cmap = ListedColormap(BLUES[:len(bins) - 1])
    data.plot(ax=ax, column="q", cmap=cmap, edgecolor="white", linewidth=0.5)
    handles = [mpatches.Patch(color=BLUES[i], label=f"{fmt.format(bins[i])} – {fmt.format(bins[i + 1])}")
               for i in range(len(bins) - 1)]
    ax.legend(handles=handles[::-1], loc="lower left", frameon=False, fontsize=9)
    ax.set_axis_off()

dm = d[~d.drom]
fig, axes = plt.subplots(1, 2, figsize=(15, 7.6))
choro(axes[0], dm, "pdc_10k_hab", fmt="{:.0f}")
titre(axes[0], "Points de charge pour 10 000 habitants", "Classes de même effectif (septiles)")
choro(axes[1], dm, "pdc_100km2", fmt="{:.0f}")
titre(axes[1], "Points de charge pour 100 km²", "Classes de même effectif (septiles)")
save(fig, "03_departements")
""")

code("""
tab = (d.sort_values("pdc_10k_hab", ascending=False)
       [["INSEE_DEP", "LIBELLE_DEPARTEMENT", "POPULATION", "pdc", "pdc_10k_hab", "pdc_ultra"]]
       .round({"pdc_10k_hab": 1}).astype({"pdc": int, "pdc_ultra": int}))
print("Les mieux équipés (par habitant)"); display(tab.head(10))
print("Les moins équipés (par habitant)"); display(tab.tail(10))
""")

code("""
t = d.sort_values("pdc_10k_hab")
fig, ax = plt.subplots(figsize=(8, 17))
ax.barh(t.LIBELLE_DEPARTEMENT, t.pdc_10k_hab, color=BAR, height=0.72)
moy = len(pdc) / dep.POPULATION.sum() * 1e4
ax.axvline(moy, color=INK2, linewidth=1, linestyle="--")
ax.text(moy, len(t) - 0.4, f" France : {moy:.0f}", color=INK2, fontsize=9, va="bottom")
ax.margins(y=0.005)
ax.tick_params(axis="y", labelsize=8, length=0)
ax.grid(axis="x", color=GRID, linewidth=0.5); ax.set_axisbelow(True)
ax.spines["left"].set_visible(False)
titre(ax, "Points de charge pour 10 000 habitants")
save(fig, "04_classement_departements")
""")

md("""
## 4. La recharge ultra-rapide suit les autoroutes

En ne gardant que les stations dont au moins une prise délivre 150 kW ou plus, le réseau autoroutier apparaît.
""")
code("""
u = stations[(stations.classe == CLASSES[2]) & ~stations.drom]
fig, ax = carte_france()
u.plot(ax=ax, color=COUL[CLASSES[2]], markersize=np.clip(u.nb_pdc, 1, 40) * 2.2, alpha=0.75,
       edgecolor="white", linewidth=0.3, zorder=3)
for n in [4, 12, 30]:
    ax.scatter([], [], s=n * 2.2, color=COUL[CLASSES[2]], edgecolor="white", label=f"{n} points de charge")
ax.legend(loc="lower left", frameon=False, labelspacing=1.2)
titre(ax, f"{len(u):,} stations de recharge ultra-rapide (≥ 150 kW)".replace(",", " "),
      "Taille du cercle = nombre de points de charge de la station")
save(fig, "05_ultra_rapides")
""")

md("## 5. Un déploiement récent")
md("""
Seuls les points de charge dont la date de mise en service est renseignée sont comptés
(environ la moitié) : les volumes sont donc sous-estimés. La baisse apparente depuis 2024 est à prendre
avec prudence : les bornes récentes sont souvent déclarées avec retard dans la base.
""")
code("""
an = pdc.mise_en_service.dt.year.value_counts().sort_index()
an = an[(an.index >= 2014) & (an.index <= 2026)]
fig, axes = plt.subplots(1, 2, figsize=(14, 4.6))
axes[0].bar(an.index, an.values, color=BAR, width=0.72)
titre(axes[0], "Mises en service par an", "2026 : année en cours, jusqu'à novembre")
axes[1].plot(an.index, an.cumsum().values, color=BAR, linewidth=2, marker="o", markersize=5)
titre(axes[1], "Cumul depuis 2014")
for a in axes:
    a.grid(axis="y", color=GRID, linewidth=0.5); a.set_axisbelow(True)
    a.set_xticks(an.index[::2])
    a.yaxis.set_major_formatter(lambda v, _: f"{v:,.0f}".replace(",", " "))
fig.tight_layout()
save(fig, "06_evolution")
""")

md("## 6. Qui installe les bornes ?")
code("""
ens = pdc.nom_enseigne.str.lower().str.strip()
ens = (ens.str.replace(r"^réseau ", "", regex=True)
          .replace({"de recharge du groupe indigo": "indigo",
                    "tesla supercharger": "tesla", "izivia fast": "izivia", "engie vianeo": "vianeo"}))
top = ens.value_counts().head(15)[::-1]
fig, ax = plt.subplots(figsize=(8, 6.5))
ax.barh(top.index.str.title(), top.values, color=BAR, height=0.7)
for i, v in enumerate(top.values):
    ax.text(v, i, f" {v:,}".replace(",", " "), va="center", fontsize=9, color=INK2)
ax.spines["left"].set_visible(False); ax.tick_params(axis="y", length=0)
ax.xaxis.set_visible(False); ax.spines["bottom"].set_visible(False)
titre(ax, "Les 15 premières enseignes", f"Part des 15 premières : {top.sum() / len(pdc):.0%} des points de charge")
save(fig, "07_enseignes")
""")

code("""
imp = pd.crosstab(pdc.implantation, pdc.classe, normalize="columns").reindex(columns=CLASSES)
(imp * 100).round(0).astype(int).astype(str) + " %"
""")

md("## 7. Zoom sur Paris et la petite couronne")
code("""
com = gpd.read_file(DATA / "communes_pc.gpkg").to_crs(2154)
pc = gpd.sjoin(pdc.drop(columns=["INSEE_DEP", "LIBELLE_DEPARTEMENT", "drom"]),
               com[["INSEE_COG", "NOM", "geometry"]], predicate="within").drop(columns="index_right")
print(len(pc), "points de charge à Paris et en petite couronne,", (pc.INSEE_COG.str[:2] == "75").sum(), "dans Paris")

fig, ax = plt.subplots(figsize=(11, 10))
com.boundary.plot(ax=ax, color="#8a8984", linewidth=0.4, zorder=3)
st_pc = gpd.sjoin(stations[["nb_pdc", "classe", "geometry"]], com[["geometry"]], predicate="within")
for c in CLASSES:
    s = st_pc[st_pc.classe == c]
    s.plot(ax=ax, color=COUL[c], markersize=np.clip(s.nb_pdc, 1, 60) * 3, alpha=0.8,
           edgecolor="white", linewidth=0.4, zorder=5)
try:
    ctx.add_basemap(ax, crs=2154, source=ctx.providers.OpenStreetMap.Mapnik, alpha=0.5,
                    attribution_size=6, headers=OSM_HEADERS)
except Exception as err:
    print("fond de carte indisponible :", err)
ax.set_axis_off()
ax.legend(handles=[mpatches.Patch(color=COUL[c], label=c) for c in CLASSES], loc="lower left", frameon=True,
          framealpha=0.9, edgecolor="none", title="Puissance maximale de la station", alignment="left")
titre(ax, "Paris et petite couronne",
      f"{fnum(len(st_pc))} stations, {fnum(len(pc))} points de charge. Taille = nombre de points de charge")
save(fig, "08_paris_points")
""")

code("""
pc_com = com.merge(pc.groupby("INSEE_COG").size().rename("pdc"), on="INSEE_COG", how="left").fillna({"pdc": 0})
pc_com["pdc_1k_hab"] = pc_com.pdc / pc_com.POPULATION * 1e3
fig, ax = plt.subplots(figsize=(11, 10))
choro(ax, pc_com, "pdc_1k_hab", fmt="{:.1f}")
com[com.INSEE_DEP == "75"].dissolve().boundary.plot(ax=ax, color=INK, linewidth=1)
titre(ax, "Points de charge pour 1 000 habitants", "Communes et arrondissements, septiles")
save(fig, "09_paris_par_commune")
pc_com.sort_values("pdc_1k_hab", ascending=False)[["NOM", "POPULATION", "pdc", "pdc_1k_hab"]].round(1).head(10)
""")

md("## 8. Chiffres clés")
code("""
top_dep = tab.iloc[0]; bas_dep = tab.iloc[-1]
cles = {
    "points de charge (France)": len(pdc),
    "stations": len(stations),
    "points de charge métropole": int((~pdc.drom).sum()),
    "points de charge DROM": int(pdc.drom.sum()),
    "pour 10 000 habitants (France)": round(float(moy), 1),
    "part normale (≤ 22 kW)": f"{pdc.classe.value_counts(normalize=True)[CLASSES[0]]:.0%}",
    "part rapide": f"{pdc.classe.value_counts(normalize=True)[CLASSES[1]]:.0%}",
    "part ultra-rapide": f"{pdc.classe.value_counts(normalize=True)[CLASSES[2]]:.0%}",
    "stations ultra-rapides (métropole)": len(u),
    "département le mieux équipé": f"{top_dep.LIBELLE_DEPARTEMENT} ({top_dep.pdc_10k_hab} / 10 000 hab.)",
    "département le moins équipé": f"{bas_dep.LIBELLE_DEPARTEMENT} ({bas_dep.pdc_10k_hab} / 10 000 hab.)",
    "Paris + petite couronne": len(pc),
}
(FIG / "chiffres_cles.json").write_text(json.dumps(cles, ensure_ascii=False, indent=2))
cles
""")

nb = nbf.v4.new_notebook(cells=cells)
nb.metadata["kernelspec"] = {"name": "td_data", "display_name": "Python (TD data)", "language": "python"}
nbf.write(nb, "bornes_france.ipynb")
print("ok", len(cells), "cellules")
