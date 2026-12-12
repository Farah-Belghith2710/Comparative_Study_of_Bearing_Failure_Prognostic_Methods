"""Exporte le dashboard dans UN SEUL fichier HTML, à envoyer par e-mail (il marche sans internet).

    python dashboard/exporter_html.py      ->  dashboard_hors_ligne/index.html

Idée : on exécute app.py et les pages du dashboard avec un « faux » Streamlit qui, au lieu d'afficher,
écrit du HTML. Le style copie celui de la vraie interface : mêmes polices et mêmes icônes (prises dans le
paquet streamlit), mêmes marges, mêmes curseurs et menus, même thème pour les graphiques.
Les graphiques restent interactifs (zoom, survol, légende cliquable) et le bouton de téléchargement marche ;
les menus et curseurs gardent leur valeur par défaut (ils ne marchent que dans le vrai dashboard).
"""
import base64
import html
import importlib.util
import json
import re
import runpy
import sys
import types
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pandas as pd
import plotly
import plotly.graph_objects as go
import plotly.io as pio

DOSSIER = Path(__file__).resolve().parent
SORTIE = DOSSIER.parent / "dashboard_hors_ligne" / "index.html"

COULEURS_TEXTE = {"green": "#158237", "orange": "#e2660c", "red": "#bd4043", "blue": "#0054a3",
                  "gray": "#57606A", "grey": "#57606A", "violet": "#583f84"}

# Thème que Streamlit applique aux graphiques Plotly (relevé dans la vraie interface)
GRIS_AXES = dict(color="#808495", size=14)
MODELE_PLOTLY = go.layout.Template(
    layout=dict(
        margin=dict(pad=8, l=0, r=0),
        legend=dict(font=dict(size=12), bordercolor="rgba(0, 0, 0, 0)", borderwidth=0, valign="top"),
        coloraxis=dict(colorbar=dict(thickness=16)),
        xaxis=dict(showgrid=False, zeroline=False, tickcolor="#e6eaf1", automargin=True,
                   title=dict(font=GRIS_AXES, standoff=20), tickfont=dict(size=12)),
        yaxis=dict(automargin=True, tickcolor="#e6eaf1", title=dict(font=GRIS_AXES, standoff=24), tickfont=dict(size=12)),
    ),
    data=dict(scatter=[go.Scatter(marker=dict(line=dict(width=0)))]),
)


# ---------------------------------------------------------------- icônes, bulles d'aide, Markdown
def icone(nom):
    """':material/tune:' -> l'icône correspondante (police Material Symbols)."""
    if not nom:
        return ""
    nom = nom.replace(":material/", "").strip(":")
    return f'<span class="icone">{nom}</span>'


def aide(texte):
    """Le petit « ? » avec son explication au survol."""
    if not texte:
        return ""
    return f'<span class="aide" data-aide="{html.escape(texte)}">{icone("help")}</span>'


def en_ligne(texte):
    """Gras, code, couleurs :green[...] et icônes :material/...: d'une ligne de texte."""
    t = html.escape(texte, quote=False)
    t = re.sub(r":material/[a-z_]+:", lambda m: icone(m.group(0)), t)
    t = re.sub(r":(\w+)\[(.+?)\]", lambda m: f'<span style="color:{COULEURS_TEXTE.get(m.group(1), "inherit")}">'
                                            f"{m.group(2)}</span>", t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", t)
    t = re.sub(r"`(.+?)`", r"<code>\1</code>", t)
    return t


def markdown(texte):
    """Paragraphes, listes à tirets et titres ###."""
    blocs, liste = [], []
    for ligne in str(texte).split("\n"):
        s = ligne.strip()
        if s.startswith("- "):
            liste.append(f"<li>{en_ligne(s[2:])}</li>")
            continue
        if liste:
            blocs.append("<ul>" + "".join(liste) + "</ul>")
            liste = []
        if s.startswith("### "):
            blocs.append(f"<h4>{en_ligne(s[4:])}</h4>")
        elif s:
            blocs.append(f"<p>{en_ligne(s)}</p>")
    if liste:
        blocs.append("<ul>" + "".join(liste) + "</ul>")
    return "".join(blocs)


# ---------------------------------------------------------------- tableaux
def formater(valeur, modele):
    """Applique un format comme « %.0f » avec le même arrondi que le navigateur : 54,5 -> 55 (Python donne 54)."""
    decimales = re.search(r"%\.(\d)f", modele)
    if decimales:
        pas = Decimal(1).scaleb(-int(decimales.group(1)))
        valeur = float(Decimal(float(valeur)).quantize(pas, ROUND_HALF_UP))
    return modele % valeur


def cellule(valeur, reglage):
    """Contenu HTML d'une case : format de la colonne, case à cocher, barre de progression ou texte."""
    if reglage.get("type") == "case" or isinstance(valeur, bool):
        return f'<span class="case {"oui" if valeur else ""}">{icone("check") if valeur else ""}</span>'
    if valeur is None or (not isinstance(valeur, (list, dict)) and pd.isna(valeur)):
        return ""
    if reglage.get("format"):
        texte = formater(valeur, reglage["format"])
    elif isinstance(valeur, float):
        texte = f"{valeur:.4f}".rstrip("0").rstrip(".")
    else:
        texte = str(valeur)
    if reglage.get("type") == "barre":
        part = 100 * (float(valeur) - reglage["mini"]) / (reglage["maxi"] - reglage["mini"])
        return f'<div class="progres"><i><u style="width:{part:.1f}%"></u></i>{html.escape(texte)}</div>'
    return html.escape(texte)


def tableau(df, column_config=None, hide_index=True, column_order=None, height=None, **_):
    """st.dataframe : nombres à droite, en-tête gris, noms et formats donnés par column_config."""
    df = pd.DataFrame(df)
    if column_order:
        df = df[[c for c in column_order if c in df.columns]]
    if not hide_index:
        df = df.reset_index()
    reglages, titres, classes = {}, [], {}
    for colonne in df.columns:
        reglage = (column_config or {}).get(colonne) or {}
        if isinstance(reglage, str):
            reglage = {"label": reglage}
        reglages[colonne] = reglage
        nombre = pd.api.types.is_numeric_dtype(df[colonne]) and not pd.api.types.is_bool_dtype(df[colonne])
        classes[colonne] = "n" if nombre and reglage.get("type") != "barre" else ""
        bulle = f' title="{html.escape(reglage["help"])}"' if reglage.get("help") else ""
        titres.append(f'<th{bulle}>{html.escape(str(reglage.get("label") or colonne))}</th>')
    lignes = []
    for valeurs in df.itertuples(index=False, name=None):
        cases = ""
        for colonne, valeur in zip(df.columns, valeurs):
            contenu = cellule(valeur, reglages[colonne])
            longue = " long" if isinstance(valeur, str) and len(valeur) > 60 else ""
            cases += f'<td class="{classes[colonne]}{longue}">{contenu}</td>'
        lignes.append(f"<tr>{cases}</tr>")
    return (f'<div class="tableau" style="max-height:{height or 400}px"><table><thead><tr>{"".join(titres)}</tr></thead>'
            f'<tbody>{"".join(lignes)}</tbody></table></div>')


def tableau_fixe(df):
    """st.table : tableau simple, avec l'index en gris dans la première colonne."""
    df = pd.DataFrame(df)
    titres = "".join(f"<th>{html.escape(str(c))}</th>" for c in [df.index.name or "", *df.columns])
    lignes = ""
    for nom, valeurs in zip(df.index, df.itertuples(index=False, name=None)):
        lignes += f"<tr><th>{en_ligne(str(nom))}</th>" + "".join(f"<td>{en_ligne(str(v))}</td>" for v in valeurs) + "</tr>"
    return f'<div class="tableau-fixe"><table><thead><tr>{titres}</tr></thead><tbody>{lignes}</tbody></table></div>'


def reglage_colonne(type_):
    def creer(label=None, format=None, help=None, min_value=0, max_value=1, **_):
        return {"type": type_, "label": label, "format": format, "help": help, "mini": min_value, "maxi": max_value}
    return creer


# ---------------------------------------------------------------- le faux Streamlit
class Bloc:
    """Un conteneur (page, colonne, encadré dépliable) qui accumule du HTML."""
    pile = []

    def __init__(self):
        self.morceaux = []

    def __enter__(self):
        Bloc.pile.append(self)
        return self

    def __exit__(self, *_):
        Bloc.pile.pop()

    def ajouter(self, morceau):
        self.morceaux.append(morceau)

    def html_(self):
        return "".join(m if isinstance(m, str) else m.html_() for m in self.morceaux)

    # --- texte
    def markdown(self, texte, **_):
        self.ajouter(f'<div class="texte">{markdown(texte)}</div>')

    def caption(self, texte, **_):
        self.ajouter(f'<div class="texte legende">{markdown(texte)}</div>')

    def subheader(self, texte, **_):
        self.ajouter(f"<h3>{en_ligne(texte)}</h3>")

    def info(self, texte, icon=None, **_):
        self.ajouter(f'<div class="encadre info">{icone(icon)}<div class="texte">{markdown(texte)}</div></div>')

    def warning(self, texte, icon=None, **_):
        self.ajouter(f'<div class="encadre attention">{icone(icon)}<div class="texte">{markdown(texte)}</div></div>')

    def html(self, contenu, **_):
        if contenu.strip().startswith("<style>"):   # le style commun est déjà dans la page HTML
            return
        self.ajouter(f'<div class="libre">{contenu}</div>')

    # --- chiffres, graphiques, tableaux
    def metric(self, label, value, delta=None, help=None, **_):
        self.ajouter(f'<div class="metrique"><div class="nom"><span>{en_ligne(label)}</span>{aide(help)}</div>'
                     f'<div class="valeur">{html.escape(str(value))}</div></div>')

    def plotly_chart(self, fig, config=None, **_):
        fig.update_layout(template=MODELE_PLOTLY)
        reglages = {"displaylogo": False, "responsive": True,
                    "modeBarButtonsToRemove": ["lasso2d", "select2d"], **(config or {})}
        donnees = json.dumps({"figure": json.loads(pio.to_json(fig)), "config": reglages}).replace("</", "<\\/")
        self.ajouter(f'<div class="graphique"><div class="dessin" style="height:{fig.layout.height or 450}px"></div>'
                     f'<script type="application/json">{donnees}</script></div>')

    def dataframe(self, df, **options):
        self.ajouter(tableau(df, **options))

    def table(self, df, **_):
        self.ajouter(tableau_fixe(df))

    # --- mise en page
    def columns(self, spec, **_):
        poids = [1] * spec if isinstance(spec, int) else list(spec)
        colonnes = [Colonne(100 * p / sum(poids)) for p in poids]
        self.ajouter(Rangee(colonnes))
        return colonnes

    def expander(self, titre, icon=None, **_):
        encadre = Depliable(titre, icon)
        self.ajouter(encadre)
        return encadre

    def page_link(self, fichier, label="", icon=None, **_):
        cible = Path(str(fichier)).stem
        self.ajouter(f'<a class="lien-page" href="#{cible}" onclick="ouvrir(\'{cible}\'); return false;">'
                     f"{icone(icon)}<span>{en_ligne(label)}</span></a>")

    # --- widgets : même dessin que les vrais, fixés à leur valeur par défaut (classe « fixe »)
    def _widget(self, label, contenu, aide_=None, cache=False):
        nom = "" if cache else f'<div class="nom">{en_ligne(label)}{aide(aide_)}</div>'
        self.ajouter(f'<div class="widget fixe">{nom}{contenu}</div>')

    def selectbox(self, label, options, index=0, format_func=str, help=None, **_):
        valeur = list(options)[index]
        self._widget(label, f'<div class="boite"><span>{html.escape(str(format_func(valeur)))}</span>'
                            f'{icone("keyboard_arrow_down")}</div>', help)
        return valeur

    def radio(self, label, options, index=0, help=None, label_visibility="visible", **_):
        choix = ""
        for i, option in enumerate(options):
            choix += f'<span class="{"coche" if i == index else ""}"><i></i>{html.escape(str(option))}</span>'
        self._widget(label, f'<div class="radios">{choix}</div>', help, cache=label_visibility == "collapsed")
        return list(options)[index]

    def multiselect(self, label, options, default=None, help=None, **_):
        etiquettes = "".join(f'<b>{html.escape(str(v))}{icone("close")}</b>' for v in (default or []))
        self._widget(label, f'<div class="boite etiquettes"><span>{etiquettes}</span>{icone("cancel")}'
                            f'{icone("keyboard_arrow_down")}</div>', help)
        return list(default or [])

    def toggle(self, label, value=False, **_):
        self.ajouter(f'<div class="widget fixe bascule {"oui" if value else ""}"><i></i>{en_ligne(label)}</div>')
        return value

    def slider(self, label, min_value=0, max_value=100, value=0, step=None, help=None, **_):
        part = 100 * (value - min_value) / (max_value - min_value)
        texte = f"{value:.2f}" if isinstance(value, float) else str(value)
        self._widget(label, f'<div class="curseur"><div class="rail" style="--part:{part:.2f}%">'
                            f"<i></i><b>{texte}</b></div></div>", help)
        return value

    def download_button(self, label, data=b"", file_name="", mime="text/plain", icon=None, **_):
        contenu = data.encode("utf-8") if isinstance(data, str) else data
        lien = f"data:{mime};base64,{base64.b64encode(contenu).decode()}"
        self.ajouter(f'<a class="bouton" download="{html.escape(file_name)}" href="{lien}">'
                     f"{icone(icon)}<span>{en_ligne(label)}</span></a>")
        return False


class Colonne(Bloc):
    def __init__(self, largeur):
        super().__init__()
        self.largeur = largeur                      # en % de la rangée

    def html_(self):
        return f'<div class="colonne" style="flex:1 1 calc({self.largeur:.3f}% - 16px)">{super().html_()}</div>'


class Rangee:
    def __init__(self, colonnes):
        self.colonnes = colonnes

    def html_(self):
        return '<div class="rangee">' + "".join(c.html_() for c in self.colonnes) + "</div>"


class Depliable(Bloc):
    def __init__(self, titre, icon):
        super().__init__()
        self.titre, self.icon = titre, icon

    def html_(self):
        symbole = icone(self.icon) if self.icon else '<span class="icone fleche">keyboard_arrow_right</span>'
        return (f"<details><summary>{symbole}<span>{en_ligne(self.titre)}</span></summary>"
                f'<div class="contenu">{super().html_()}</div></details>')


def faux_streamlit():
    """Module « streamlit » dont les fonctions écrivent dans le conteneur en cours."""
    st = types.ModuleType("streamlit")
    for nom in ["markdown", "caption", "subheader", "info", "warning", "html", "metric", "plotly_chart",
                "dataframe", "table", "columns", "expander", "page_link", "selectbox", "radio", "multiselect",
                "toggle", "slider", "download_button"]:
        st.__dict__[nom] = (lambda n: lambda *a, **k: getattr(Bloc.pile[-1], n)(*a, **k))(nom)
    st.cache_data = lambda f=None, **_: f if callable(f) else (lambda g: g)
    st.titre_onglet = "Dashboard"
    st.pages = []
    st.sidebar = Bloc()
    st.column_config = types.SimpleNamespace(NumberColumn=reglage_colonne("nombre"),
                                             TextColumn=reglage_colonne("texte"),
                                             ProgressColumn=reglage_colonne("barre"),
                                             CheckboxColumn=reglage_colonne("case"))

    def set_page_config(page_title="Dashboard", **_):
        st.titre_onglet = page_title

    def page(fichier, title="", icon=None, **_):
        return types.SimpleNamespace(nom=Path(fichier).stem, titre=title, icone=icon)

    def navigation(pages):
        st.pages = pages
        return types.SimpleNamespace(run=lambda: None)

    st.set_page_config, st.Page, st.navigation = set_page_config, page, navigation
    return st


# ---------------------------------------------------------------- style : copie de la vraie interface
def polices(dossier_streamlit):
    """Les polices de Streamlit (texte, code, icônes), mises dans le fichier pour marcher sans internet."""
    css = ""
    for famille, motif, graisses in [("Source Sans", "SourceSansVF-Upright*.woff2", "200 900"),
                                     ("Source Code", "SourceCodeVF-Upright*.woff2", "200 900"),
                                     ("Icones", "MaterialSymbols-Rounded*.woff2", "400")]:
        fichiers = sorted(dossier_streamlit.glob(f"static/**/{motif}"))
        if not fichiers:
            print("police absente du paquet streamlit :", famille)
            continue
        donnees = base64.b64encode(fichiers[0].read_bytes()).decode()
        css += (f'@font-face {{font-family: "{famille}"; font-weight: {graisses}; '
                f"src: url(data:font/woff2;base64,{donnees}) format('woff2');}}\n")
    return css


CSS = """
* {box-sizing: border-box;}
body {margin: 0; background: #FFFFFF; color: #1F2328; font: 400 16px/1.6 "Source Sans", "Segoe UI", sans-serif;
      -webkit-font-smoothing: auto;}
b {font-weight: 600;}
.icone {font: 400 16px/1 "Icones"; font-feature-settings: "liga"; width: 1em; height: 1em; overflow: hidden;
        display: inline-block; flex-shrink: 0; white-space: nowrap; vertical-align: -2px; user-select: none;}
/* menu de gauche */
nav {position: fixed; top: 0; left: 0; bottom: 0; width: 300px; background: #F6F7F9; padding: 78px 20px 40px;
     overflow-y: auto;}
nav > a {display: flex; align-items: center; gap: 8px; height: 28px; margin: 0 0 6px; padding: 0 8px; border-radius: 6px;
         color: rgba(31, 35, 40, .8); font-size: 14px; text-decoration: none; white-space: nowrap;}
nav > a .icone {color: rgba(31, 35, 40, .6);}
nav > a:hover {background: rgba(165, 165, 187, .15);}
nav > a.actif {background: rgba(165, 165, 187, .25); color: #1F2328; font-weight: 600;}
nav > a.actif .icone {color: #1F2328;}
nav hr {border: 0; border-top: 1px solid #E3E5E8; margin: 22px 0 24px;}
nav .bas {display: flex; flex-direction: column; gap: 16px;}
/* page et espacements */
main {margin-left: 300px; padding: 96px 80px 60px;}
section {display: none;}
section.visible, .colonne, .contenu {display: flex; flex-direction: column; gap: 16px;}
section > *, .colonne > *, .contenu > * {min-width: 0;}
.rangee {display: flex; gap: 16px; align-items: flex-start;} .colonne {min-width: 0;}
h3 {font-size: 1.15rem; line-height: 1.2; letter-spacing: -.005em; font-weight: 600; margin: 0 0 -16px;
    padding: 12px 0 16px;}
.texte p, .texte ul {margin: 0 0 16px;} .texte > :last-child {margin-bottom: 0;}
.texte ul {padding: 0;} .texte li {margin: 3.2px 0 3.2px 18.4px; padding-left: 4.8px;}
.legende {color: rgba(31, 35, 40, .6); font-size: 14px;}
code {font: 12px "Source Code", monospace; color: #158237; background: #F6F7F9; padding: .2em .4em; border-radius: 4px;}
/* indicateurs, graphiques, encadrés */
.metrique {border: 1px solid #E3E5E8; border-radius: 10px; padding: 12px 16px;}
.metrique .nom {display: flex; align-items: center; gap: 6px; height: 24px; color: #57606A; font-size: 14px;}
.metrique .nom > span:first-child {overflow: hidden; text-overflow: ellipsis; white-space: nowrap;}
.metrique .valeur {font-size: 1.75rem; line-height: 37px; padding-bottom: 4px; white-space: nowrap; overflow: hidden;
                   text-overflow: ellipsis;}
.graphique {border: 1px solid #E3E5E8; border-radius: 10px; overflow: hidden;}
.encadre {display: flex; gap: 8px; padding: 16px; border-radius: 8px; line-height: 1.5;}
.encadre .icone {font-size: 20px; margin-top: 2px;}
.encadre.info {background: rgba(28, 131, 255, .1); color: #0054A3;}
.encadre.attention {background: rgba(255, 227, 18, .1); color: #926C05;}
details {border: 1px solid #E3E5E8; border-radius: 8px;}
summary {display: flex; align-items: center; gap: 8px; min-height: 38px; padding: 4px 12px; font-size: 14px;
         cursor: pointer; list-style: none;}
summary::-webkit-details-marker {display: none;}
summary:hover {color: #2a78d6;} details[open] .fleche {transform: rotate(90deg);}
.contenu {padding: 16px;}
/* tableaux */
.tableau {overflow: auto; border: 1px solid #E9EBEE; border-radius: 8px; max-width: 100%; margin-bottom: 7px;}
.tableau table {border-collapse: separate; border-spacing: 0; width: 100%; font-size: 14px; line-height: 20px;}
.tableau th, .tableau td {height: 35px; padding: 0 8px; text-align: left; white-space: nowrap;
                          border-right: 1px solid #F0F1F3; border-bottom: 1px solid #F0F1F3;}
.tableau th {position: sticky; top: 0; z-index: 1; background: #F6F7F9; color: rgba(31, 35, 40, .6); font-weight: 400;}
.tableau tr > :last-child {border-right: 0;} .tableau tbody tr:last-child td {border-bottom: 0;}
.tableau .n {text-align: right;} .tableau .long {white-space: normal; min-width: 22rem; padding: 6px 8px;}
.tableau tbody tr:hover td {background: #FAFBFC;}
.case {display: flex; align-items: center; justify-content: center; width: 15px; height: 15px; margin: auto;
       border: 1px solid #C9CCD1; border-radius: 4px; color: #FFFFFF;}
.case.oui {background: #C9CCD1;} .case .icone {font-size: 13px;}
.progres {display: flex; align-items: center; gap: 10px; min-width: 140px;}
.progres i {flex: 1; height: 6px; border-radius: 3px; background: #E8EAED; overflow: hidden;}
.progres u {display: block; height: 100%; background: #2a78d6;}
.tableau-fixe {border: 1px solid rgba(227, 229, 232, .45); border-radius: 8px; overflow: auto; font-size: 14px;
               line-height: 1.5;}
.tableau-fixe table {border-collapse: collapse; width: 100%;}
.tableau-fixe th, .tableau-fixe td {padding: 4px 6px 4px 8px; text-align: left; font-weight: 400;
                                    border: 1px solid rgba(227, 229, 232, .6);}
.tableau-fixe th {color: rgba(31, 35, 40, .6);}
.tableau-fixe tr:first-child > * {border-top: 0;} .tableau-fixe tbody tr:last-child > * {border-bottom: 0;}
.tableau-fixe tr > :first-child {border-left: 0;} .tableau-fixe tr > :last-child {border-right: 0;}
/* curseurs, menus, boutons */
.widget {font-size: 14px;} .fixe {cursor: pointer;}
.widget > .nom {display: flex; justify-content: space-between; align-items: center; height: 24px; margin-bottom: 4px;
                line-height: 22px; white-space: nowrap;}
.curseur {height: 40px; padding: 18px 6px 0;}
.rail {position: relative; height: 4px;
       background: linear-gradient(to right, #2a78d6 var(--part), rgba(165, 165, 187, .25) var(--part));}
.rail i {position: absolute; left: var(--part); top: -4px; width: 12px; height: 12px; margin-left: -6px;
         border-radius: 50%; background: #2a78d6;}
.rail b {position: absolute; left: var(--part); bottom: 9px; transform: translateX(-50%); line-height: 22px;
         font-weight: 400; color: #2a78d6;}
.boite {display: flex; align-items: center; gap: 4px; min-height: 40px; padding: 0 8px; background: #F6F7F9;
        border: 1px solid #E3E5E8; border-radius: 8px;}
.boite > span:first-child {flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;}
.boite > .icone {font-size: 20px;}
.etiquettes {padding: 5px 8px 0 5px;}
.etiquettes > .icone {margin-bottom: 5px;} .etiquettes > .icone:nth-child(2) {font-size: 16px; opacity: .6;}
.etiquettes b {display: inline-flex; align-items: center; gap: 6px; height: 28px; padding: 0 7px; margin: 0 4px 5px 0;
               border-radius: 6px; background: #2a78d6; color: #FFFFFF; font-weight: 400;}
.etiquettes b .icone {font-size: 10px;}
.radios {display: flex; flex-wrap: wrap; align-items: center; gap: 0 16px; min-height: 40px;}
.radios span {display: flex; align-items: center; gap: 8px; line-height: 22px;}
.radios i {width: 16px; height: 16px; border-radius: 50%; border: 1px solid #D5D8DC; background: #FFFFFF;}
.radios .coche i {border: 5px solid #2a78d6;}
.bascule {display: flex; align-items: center; gap: 8px; height: 24px;}
.bascule i {width: 32px; height: 16px; border-radius: 8px; background: rgba(31, 35, 40, .2); position: relative;}
.bascule i::after {content: ""; position: absolute; top: 2px; left: 2px; width: 12px; height: 12px; border-radius: 50%;
                   background: #FFFFFF;}
.bascule.oui i {background: #2a78d6;} .bascule.oui i::after {left: 18px;}
.lien-page, .bouton {display: flex; align-items: center; gap: 8px; width: fit-content; color: #1F2328; font-size: 14px;
                     text-decoration: none; border-radius: 8px;}
.lien-page {height: 28px; margin: -4px 0; padding: 0 8px;} .lien-page:hover {background: rgba(165, 165, 187, .15);}
.bouton {height: 40px; padding: 4px 12px; border: 1px solid #E3E5E8;}
.bouton:hover {border-color: #2a78d6; color: #2a78d6;}
/* bulles d'aide et message « réglage fixé » */
.aide {position: relative; display: inline-flex; color: rgba(31, 35, 40, .75); cursor: help;}
.aide .icone {font-size: 18px;}
.aide:hover::after {content: attr(data-aide); position: absolute; right: -8px; bottom: 24px; z-index: 20;
                    width: max-content; max-width: 260px; padding: 8px 12px; background: #FFFFFF; color: #1F2328;
                    border: 1px solid #E3E5E8; border-radius: 8px; box-shadow: 0 4px 16px rgba(0, 0, 0, .12);
                    font: 400 14px/1.45 "Source Sans", "Segoe UI", sans-serif; white-space: normal;}
#message {position: fixed; right: 24px; bottom: 24px; z-index: 30; max-width: 340px; padding: 12px 16px; font-size: 14px;
          line-height: 1.5; background: #FFFFFF; border: 1px solid #E3E5E8; border-radius: 8px;
          box-shadow: 0 4px 16px rgba(0, 0, 0, .12); opacity: 0; pointer-events: none; transition: opacity .2s;}
#message.visible {opacity: 1;}
.note {color: #898781; font-size: 13px; margin-top: 48px; border-top: 1px solid #E3E5E8; padding-top: 10px;}
@media (max-width: 900px) {nav {position: static; width: auto; padding: 20px;} main {margin-left: 0; padding: 24px 16px;}
                           .rangee {flex-direction: column;} .colonne {width: 100%; flex: none !important;}}
"""

SCRIPT = """
function ouvrir(nom) {
  if (!document.getElementById('page-' + nom)) nom = 'accueil';
  document.querySelectorAll('section').forEach(s => s.classList.toggle('visible', s.id === 'page-' + nom));
  document.querySelectorAll('nav a').forEach(a => a.classList.toggle('actif', a.dataset.page === nom));
  if (location.hash.slice(1) !== nom) history.replaceState(null, '', '#' + nom);
  window.scrollTo(0, 0);
  document.querySelectorAll('#page-' + nom + ' .dessin').forEach(dessiner);
}
function dessiner(zone) {                       // un graphique est dessiné la première fois que sa page est ouverte
  if (zone.data) { Plotly.Plots.resize(zone); return; }
  const contenu = JSON.parse(zone.nextElementSibling.textContent);
  Plotly.newPlot(zone, contenu.figure.data, contenu.figure.layout, contenu.config);
}
let minuterie;
function prevenir() {
  const m = document.getElementById('message');
  m.classList.add('visible');
  clearTimeout(minuterie);
  minuterie = setTimeout(() => m.classList.remove('visible'), 4000);
}
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.fixe').forEach(w => w.addEventListener('click', prevenir));
  ouvrir(location.hash.slice(1) || 'accueil');
});
window.addEventListener('hashchange', () => ouvrir(location.hash.slice(1)));
"""


def main():
    css_polices = polices(Path(importlib.util.find_spec("streamlit").origin).parent)
    sys.path.insert(0, str(DOSSIER))
    st = faux_streamlit()
    sys.modules["streamlit"] = st
    import commun                                   # importé après le faux Streamlit

    runpy.run_path(str(DOSSIER / "app.py"), run_name="__main__")   # le menu et le texte de gauche, comme en vrai
    sections, menu = [], []
    for p in st.pages:
        page = Bloc()
        with page:
            runpy.run_path(str(DOSSIER / "pages" / f"{p.nom}.py"), run_name="__main__")
        sections.append(f'<section id="page-{p.nom}">{page.html_()}</section>')
        menu.append(f'<a href="#{p.nom}" data-page="{p.nom}" onclick="ouvrir(\'{p.nom}\'); return false;">'
                    f"{icone(p.icone)}<span>{html.escape(p.titre, quote=False)}</span></a>")
        print("page exportée :", p.titre)

    plotly_js = (Path(plotly.__file__).parent / "package_data" / "plotly.min.js").read_text(encoding="utf-8")
    style_commun = commun.STYLE.replace("<style>", "").replace("</style>", "")
    page_html = f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(st.titre_onglet)}</title>
<style>{css_polices}{CSS}{style_commun}</style>
<script>{plotly_js}</script>
</head><body>
<nav>{''.join(menu)}<hr><div class="bas">{st.sidebar.html_()}</div></nav>
<main>{''.join(sections)}
<div class="note">Version hors ligne : les graphiques sont interactifs (zoom, survol, légende) ; les menus et curseurs
gardent leur valeur par défaut.</div></main>
<div id="message">Version hors ligne : ce réglage garde sa valeur par défaut. Pour le changer, lancer le vrai dashboard
(<code>streamlit run dashboard/app.py</code>).</div>
<script>{SCRIPT}</script>
</body></html>"""
    SORTIE.parent.mkdir(exist_ok=True)
    SORTIE.write_text(page_html, encoding="utf-8")
    print(f"-> {SORTIE}  ({SORTIE.stat().st_size / 1e6:.1f} Mo)")


if __name__ == "__main__":
    main()
