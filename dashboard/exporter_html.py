"""Exporte le dashboard dans UN SEUL fichier HTML, à envoyer par e-mail (il marche sans internet).

    python dashboard/exporter_html.py      ->  dashboard_hors_ligne/index.html

Idée : on exécute les 7 pages du dashboard avec un « faux » Streamlit qui, au lieu d'afficher,
écrit du HTML. Les graphiques restent interactifs (zoom, survol, légende cliquable) ;
les menus et curseurs gardent leur valeur par défaut (ils ne marchent que dans le vrai dashboard).
"""
import html
import re
import runpy
import sys
import types
from pathlib import Path

import pandas as pd
import plotly
import plotly.io as pio

DOSSIER = Path(__file__).resolve().parent
SORTIE = DOSSIER.parent / "dashboard_hors_ligne" / "index.html"

PAGES = [  # (fichier, titre du menu) : même ordre que dans app.py
    ("accueil", "Vue d'ensemble"),
    ("donnees", "1 · Données et fiabilité"),
    ("sante", "2 · Santé et FPT"),
    ("pronostic", "3 · Pronostic de la RUL"),
    ("comparaison", "4 · Comparaison des modèles"),
    ("economie", "5 · Décision et économie"),
    ("tests", "6 · Tests et validation"),
]
COULEURS_TEXTE = {"green": "#3DD68C", "orange": "#FFA94D", "red": "#FF6B6B", "blue": "#6EA8FF",
                  "gray": "#9AA6B8", "grey": "#9AA6B8", "violet": "#B197FC"}


# ---------------------------------------------------------------- petit convertisseur Markdown
def en_ligne(texte):
    """Gras, code, couleurs :green[...] et icônes :material/...: d'une ligne de texte."""
    t = html.escape(texte, quote=False)
    t = re.sub(r":material/[a-z_]+:", "", t)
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
            blocs.append("<ul>" + "".join(liste) + "</ul>"); liste = []
        if s.startswith("### "):
            blocs.append(f"<h4>{en_ligne(s[4:])}</h4>")
        elif s:
            blocs.append(f"<p>{en_ligne(s)}</p>")
    if liste:
        blocs.append("<ul>" + "".join(liste) + "</ul>")
    return "".join(blocs)


# ---------------------------------------------------------------- tableaux
def tableau(df, column_config=None, hide_index=True, column_order=None, **_):
    """Un DataFrame en tableau HTML, avec les noms et formats donnés par column_config."""
    df = pd.DataFrame(df).copy()
    if column_order:
        df = df[[c for c in column_order if c in df.columns]]
    noms = {}
    for colonne, reglage in (column_config or {}).items():
        if colonne not in df.columns or reglage is None:
            continue
        if isinstance(reglage, str):
            noms[colonne] = reglage
            continue
        if reglage.get("label"):
            noms[colonne] = reglage["label"]
        if reglage["type"] == "case":
            df[colonne] = df[colonne].map(lambda v: "✓" if v else "✗")
        elif reglage.get("format"):
            df[colonne] = df[colonne].map(lambda v, f=reglage["format"]: f % v if pd.notna(v) else "")
    df = df.rename(columns=noms)
    return '<div class="tableau">' + df.to_html(index=not hide_index, border=0, escape=True, na_rep="") + "</div>"


def reglage_colonne(type_):
    def creer(label=None, format=None, **_):
        return {"type": type_, "label": label, "format": format}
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
        self.ajouter(f'<div class="legende">{markdown(texte)}</div>')

    def subheader(self, texte, **_):
        self.ajouter(f"<h3>{en_ligne(texte)}</h3>")

    def info(self, texte, **_):
        self.ajouter(f'<div class="encadre info">{markdown(texte)}</div>')

    def warning(self, texte, **_):
        self.ajouter(f'<div class="encadre attention">{markdown(texte)}</div>')

    def html(self, contenu, **_):
        accent = re.search(r":root \{--accent: (#[0-9A-Fa-f]{6});\}", contenu)
        if accent:                     # le style commun est déjà dans la page : on garde juste la couleur
            Page.courante.accent = accent.group(1)
            return
        self.ajouter(contenu)

    # --- chiffres, graphiques, tableaux
    def metric(self, label, value, delta=None, help=None, **_):
        bulle = f' title="{html.escape(help)}"' if help else ""
        self.ajouter(f'<div class="metrique"{bulle}><div class="etiquette-m">{en_ligne(label)}</div>'
                     f'<div class="valeur">{html.escape(str(value))}</div></div>')

    def plotly_chart(self, fig, config=None, **_):
        morceau = pio.to_html(fig, include_plotlyjs=False, full_html=False, default_width="100%",
                              config={"displaylogo": False, "responsive": True, **(config or {})})
        self.ajouter(f'<div class="graphique">{morceau}</div>')

    def dataframe(self, df, **options):
        self.ajouter(tableau(df, **options))

    def table(self, df, **_):
        self.ajouter(tableau(df, hide_index=True))

    # --- mise en page
    def columns(self, spec, **_):
        poids = [1] * spec if isinstance(spec, int) else list(spec)
        colonnes = [Colonne(p) for p in poids]
        self.ajouter(Rangee(colonnes))
        return colonnes

    def expander(self, titre, **_):
        encadre = Depliable(titre)
        self.ajouter(encadre)
        return encadre

    def page_link(self, fichier, label="", **_):
        cible = Path(str(fichier)).stem
        self.ajouter(f'<a class="lien-page" href="#{cible}" onclick="ouvrir(\'{cible}\'); return false;">'
                     f"{en_ligne(label)} →</a>")

    # --- widgets : on affiche la valeur par défaut
    def _valeur(self, label, valeur):
        self.ajouter(f'<div class="reglage"><span>{en_ligne(label)} :</span> <b>{html.escape(str(valeur))}</b>'
                     f' <em>(modifiable dans le dashboard en ligne)</em></div>')

    def selectbox(self, label, options, index=0, format_func=str, **_):
        valeur = list(options)[index]
        self._valeur(label, format_func(valeur))
        return valeur

    def radio(self, label, options, index=0, **_):
        valeur = list(options)[index]
        self._valeur(label, valeur)
        return valeur

    def multiselect(self, label, options, default=None, **_):
        valeur = list(default or [])
        self._valeur(label, ", ".join(map(str, valeur)) or "aucun")
        return valeur

    def toggle(self, label, value=False, **_):
        self._valeur(label, "oui" if value else "non")
        return value

    def slider(self, label, min_value=None, max_value=None, value=None, step=None, **_):
        self._valeur(label, value)
        return value


class Colonne(Bloc):
    def __init__(self, poids):
        super().__init__()
        self.poids = poids

    def html_(self):
        return f'<div class="colonne" style="flex:{self.poids} 1 0">{super().html_()}</div>'


class Rangee:
    def __init__(self, colonnes):
        self.colonnes = colonnes

    def html_(self):
        return '<div class="rangee">' + "".join(c.html_() for c in self.colonnes) + "</div>"


class Depliable(Bloc):
    def __init__(self, titre):
        super().__init__()
        self.titre = titre

    def html_(self):
        return f'<details><summary>{en_ligne(self.titre)}</summary>{super().html_()}</details>'


class Page(Bloc):
    courante = None

    def __init__(self, nom):
        super().__init__()
        self.nom, self.accent = nom, "#6EA8FF"


def faux_streamlit():
    """Module « streamlit » dont les fonctions écrivent dans le conteneur en cours."""
    st = types.ModuleType("streamlit")
    for nom in ["markdown", "caption", "subheader", "info", "warning", "html", "metric", "plotly_chart",
                "dataframe", "table", "columns", "expander", "page_link", "selectbox", "radio", "multiselect",
                "toggle", "slider"]:
        st.__dict__[nom] = (lambda n: lambda *a, **k: getattr(Bloc.pile[-1], n)(*a, **k))(nom)
    st.cache_data = lambda f=None, **_: f if callable(f) else (lambda g: g)
    st.set_page_config = lambda *a, **k: None
    st.sidebar = Bloc()
    st.column_config = types.SimpleNamespace(NumberColumn=reglage_colonne("nombre"),
                                             TextColumn=reglage_colonne("texte"),
                                             ProgressColumn=reglage_colonne("nombre"),
                                             CheckboxColumn=reglage_colonne("case"))
    return st


# ---------------------------------------------------------------- assemblage de la page HTML
CSS = """
* {box-sizing: border-box;}
body {margin: 0; background: radial-gradient(1100px 520px at 88% -8%, rgba(37,99,235,.13), transparent 62%), #0A0D13;
      color: #E6EBF3; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; font-size: 15px; line-height: 1.5;}
nav {position: fixed; top: 0; left: 0; bottom: 0; width: 250px; background: #070A0F; border-right: 1px solid #1A2333;
     padding: 22px 14px; overflow-y: auto;}
nav h2 {font-size: 1.05rem; margin: 0 0 6px 0;}
nav .sous-titre {color: #8A95A8; font-size: .8rem; margin-bottom: 18px;}
nav a {display: block; color: #C9D1DE; text-decoration: none; padding: 8px 12px; border-radius: 10px; margin: 2px 0;
       font-size: .92rem;}
nav a:hover {background: #111826;}
nav a.actif {background: #131A26; color: #fff; font-weight: 600; box-shadow: inset 3px 0 0 #3D8BFD;}
main {margin-left: 250px; padding: 24px 32px 60px; max-width: 1400px;}
section {display: none;} section.visible {display: block;}
h3 {font-family: Georgia, "Source Serif 4", serif; font-size: 1.35rem; margin: 26px 0 10px;
    border-bottom: 3px solid var(--accent); display: inline-block; padding-bottom: 2px;}
.texte p, .legende p {margin: 6px 0;} .texte ul {margin: 6px 0 6px 20px; padding: 0;}
.legende {color: #9AA6B8; font-size: .86rem;}
code {background: #1A2232; padding: 1px 5px; border-radius: 4px;}
.rangee {display: flex; gap: 16px; align-items: flex-start;} .colonne {min-width: 0;}
.metrique {background: #111826; border: 1px solid #1F2A3B; border-left: 6px solid var(--accent); border-radius: 14px;
           padding: 12px 16px; margin: 6px 0;}
.metrique .etiquette-m {color: #9AA6B8; font-weight: 600; font-size: .88rem;}
.metrique .valeur {color: var(--accent); font-size: 1.7rem; font-weight: 600; line-height: 1.25;
                   white-space: nowrap; overflow: hidden; text-overflow: ellipsis;}
.graphique {background: #10151F; border: 1px solid #1F2A3B; border-radius: 14px; padding: 6px 8px; margin: 8px 0;}
.tableau {overflow-x: auto; margin: 8px 0; border: 1px solid #1F2A3B; border-radius: 12px;}
.tableau table {border-collapse: collapse; width: 100%; font-size: .86rem;}
.tableau th {background: #131A26; color: #C9D1DE; text-align: left; padding: 7px 10px; font-weight: 600;}
.tableau td {padding: 6px 10px; border-top: 1px solid #1A2333;}
.tableau tr:hover td {background: #0F1520;}
.encadre {border-radius: 12px; padding: 10px 14px; margin: 10px 0;}
.encadre.info {background: rgba(61,139,253,.12); border: 1px solid rgba(61,139,253,.35);}
.encadre.attention {background: rgba(255,169,77,.12); border: 1px solid rgba(255,169,77,.35);}
.reglage {color: #AEB8C8; font-size: .88rem; margin: 6px 0;} .reglage em {color: #7D8796; font-size: .8rem;}
details {background: #111826; border: 1px solid #1F2A3B; border-radius: 12px; padding: 8px 14px; margin: 10px 0;}
summary {cursor: pointer; font-weight: 600;}
.lien-page {display: inline-block; margin: 8px 0 4px; color: var(--accent); text-decoration: none; font-weight: 600;}
.note {color: #7D8796; font-size: .8rem; margin-top: 40px; border-top: 1px dashed #263043; padding-top: 10px;}
@media (max-width: 900px) {nav {position: static; width: auto;} main {margin-left: 0; padding: 16px;}
                           .rangee {flex-direction: column;} .colonne {width: 100%;}}
"""

SCRIPT = """
function ouvrir(nom) {
  document.querySelectorAll('section').forEach(s => s.classList.toggle('visible', s.id === nom));
  document.querySelectorAll('nav a').forEach(a => a.classList.toggle('actif', a.dataset.page === nom));
  window.scrollTo(0, 0);
  document.querySelectorAll('#' + nom + ' .plotly-graph-div').forEach(g => Plotly.Plots.resize(g));
}
document.addEventListener('DOMContentLoaded', () => ouvrir(location.hash.slice(1) || 'accueil'));
"""


def main():
    sys.path.insert(0, str(DOSSIER))
    sys.modules["streamlit"] = faux_streamlit()
    import commun                                   # importé après le faux Streamlit

    sections, menu = [], []
    for nom, titre in PAGES:
        page = Page(nom)
        Page.courante = page
        with page:
            runpy.run_path(str(DOSSIER / "pages" / f"{nom}.py"), run_name="__main__")
        sections.append(f'<section id="{nom}" style="--accent:{page.accent}">{page.html_()}</section>')
        menu.append(f'<a href="#{nom}" data-page="{nom}" onclick="ouvrir(\'{nom}\'); return false;">{titre}</a>')
        print("page exportée :", titre)

    plotly_js = (Path(plotly.__file__).parent / "package_data" / "plotly.min.js").read_text(encoding="utf-8")
    style_commun = commun.STYLE.replace("<style>", "").replace("</style>", "")
    page_html = f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pronostic de roulements — dashboard</title>
<style>{style_commun}{CSS}</style>
<script>{plotly_js}</script>
</head><body>
<nav><h2>⚙️ Pronostic de roulements</h2>
<div class="sous-titre">Étude comparative de pronostic de défaillance — données FEMTO-ST / PRONOSTIA (IEEE PHM 2012)</div>
{''.join(menu)}
<div class="signature">Projet de Fiabilité et Maintenance<br>ENSIT · GMAM 3 · 2026–2027</div></nav>
<main>{''.join(sections)}
<div class="note">Version hors ligne du dashboard Streamlit : les graphiques sont interactifs (zoom, survol, légende),
les menus et curseurs sont fixés à leur valeur par défaut.</div></main>
<script>{SCRIPT}</script>
</body></html>"""
    SORTIE.parent.mkdir(exist_ok=True)
    SORTIE.write_text(page_html, encoding="utf-8")
    print(f"-> {SORTIE}  ({SORTIE.stat().st_size / 1e6:.1f} Mo)")


if __name__ == "__main__":
    main()
