"""Outils communs au dashboard : chargement des résultats, couleurs, style des pages et des graphiques."""
import json
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))          # pour « from src import economie » dans les pages
RESULTATS = RACINE / "results"
TRAITE = RACINE / "data" / "processed"

# ---------------------------------------------------------------- couleurs
# Thème clair : fond blanc, un seul bleu d'accent. Les modèles gardent les mêmes teintes que dans les
# figures du rapport, avec des nuances choisies pour rester lisibles sur fond blanc.
ACCENT = "#2a78d6"                                          # le bleu du dashboard
ENCRE, ENCRE_2, DISCRET = "#1F2328", "#57606A", "#898781"   # texte principal, secondaire, discret
GRILLE, AXE, FOND = "#ECEDEF", "#D0D7DE", "#FFFFFF"         # grille, axes, fond des graphiques
NEUTRE = "#B4BAC2"                                         # éléments « en retrait » (gris clair)
COULEURS_MODELES = {
    "Fiabilité (B10)": DISCRET, "Wiener": "#2a78d6", "SVR": "#eb6834", "GPR": "#1baf7a",
    "Random Forest": "#eda100", "LSTM": "#e87ba4", "CNN 1D": "#008300",
}
CATEGORIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300"]
COULEURS_CONDITIONS = {1: "#184f95", 2: "#2a78d6", 3: "#86b6ef"}   # charge plus forte = bleu plus clair
SAIN, DEGRADE, CRITIQUE = "#0ca30c", "#ec835a", "#d03b3b"
BLEU_TRANSPARENT = "rgba(42, 120, 214, 0.15)"                 # zones d'incertitude (intervalles)

STYLE = """
<style>
/* indicateurs (st.metric) : cartes blanches à bord fin */
[data-testid="stMetric"] {background: #FFFFFF; border: 1px solid #E3E5E8; border-radius: 10px; padding: 12px 16px;}
[data-testid="stMetricLabel"] p {color: #57606A;}
[data-testid="stMetricValue"] {color: #1F2328; font-size: 1.75rem !important;}
/* graphiques posés sur des cartes blanches */
[data-testid="stPlotlyChart"] {background: #FFFFFF; border: 1px solid #E3E5E8; border-radius: 10px; padding: 6px 8px;}
/* titres de section : texte foncé, sans soulignement */
[data-testid="stHeading"] h3 {font-size: 1.15rem !important; font-weight: 600; color: #1F2328;}
/* titre et sous-titre de la page */
.titre-page {font-size: 1.9rem; font-weight: 700; color: #1F2328; line-height: 1.25; margin: 0;}
.sous-titre-page {color: #57606A; font-size: 1rem; margin: 6px 0 0 0; max-width: 64rem;}
/* cartes de la page d'accueil */
.carte {background: #FFFFFF; border: 1px solid #E3E5E8; border-radius: 10px; padding: 14px 16px 12px; min-height: 175px;}
.carte .numero {color: #2a78d6; font-size: 0.8rem; font-weight: 600;}
.carte h4 {margin: 4px 0; padding: 0; color: #1F2328; font-size: 1.05rem;}
.carte p {margin: 0; color: #57606A; font-size: 0.92rem; line-height: 1.45;}
.signature {font-size: 0.8rem; color: #898781; border-top: 1px solid #E3E5E8; padding-top: 10px; margin-top: 6px;}
</style>
"""


def entete(titre, sous_titre):
    """Haut de page : le titre (foncé, gras) et une ligne de sous-titre grise. Charge aussi le style commun."""
    st.html(STYLE)
    st.html(f'<div class="titre-page">{titre}</div><p class="sous-titre-page">{sous_titre}</p>')


def carte(numero, titre, texte):
    """Petite carte blanche à bord fin, avec « Sprint n » en bleu (page d'accueil)."""
    return f"""<div class="carte">
      <span class="numero">{numero}</span><h4>{titre}</h4><p>{texte}</p></div>"""


# ---------------------------------------------------------------- chargement (mis en cache par Streamlit)
# Le cache dépend aussi de la date de modification du fichier : si on relance le pipeline
# pendant que le dashboard est ouvert, il relit tout seul les nouveaux résultats.
@st.cache_data
def lire_fichier(chemin, date_modification):
    if chemin.suffix == ".csv":
        return pd.read_csv(chemin)
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def lire(chemin):
    return lire_fichier(chemin, chemin.stat().st_mtime)


def charger(nom):
    """Lit un fichier JSON du dossier results/."""
    return lire(RESULTATS / nom)


def charger_series():
    return lire(RESULTATS / "series.csv")


def charger_signaux():
    return lire(TRAITE / "signaux.json")


def roulements():
    return pd.DataFrame(charger("donnees.json")["roulements"])


# ---------------------------------------------------------------- style des graphiques
def styliser(fig, hauteur=380, titre_x=None, titre_y=None, legende=True):
    """Même style pour tous les graphiques : fond blanc, grille discrète, légende en haut."""
    fig.update_layout(
        height=hauteur, margin=dict(l=10, r=10, t=40, b=10),
        paper_bgcolor=FOND, plot_bgcolor=FOND,
        font=dict(family="system-ui, -apple-system, Segoe UI, sans-serif", size=13, color=ENCRE),
        showlegend=legende, hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.01, x=0, title_text="",
                    traceorder="normal"),   # sinon Plotly inverse la légende dès qu'une zone est remplie
        hoverlabel=dict(bgcolor="#FFFFFF", bordercolor=AXE, font=dict(size=12, color=ENCRE)),
    )
    fig.update_xaxes(title_text=titre_x, gridcolor=GRILLE, linecolor=AXE, zeroline=False,
                     tickfont=dict(color=ENCRE_2))
    fig.update_yaxes(title_text=titre_y, gridcolor=GRILLE, linecolor=AXE, zeroline=False,
                     tickfont=dict(color=ENCRE_2))
    return fig


def ligne(x, y, nom, couleur, epaisseur=2, pointilles=False, **options):
    """Une courbe Plotly avec les réglages habituels."""
    return go.Scatter(x=x, y=y, name=nom, mode="lines",
                      line=dict(color=couleur, width=epaisseur, dash="dash" if pointilles else "solid"),
                      **options)


def pastille(etat):
    """Petit badge texte + icône pour l'état d'un roulement (jamais la couleur seule)."""
    if etat == "sain":
        return ":green[● sain]"
    return ":orange[▲ dégradé]"


def transparent(couleur, opacite):
    """'#3987e5' -> 'rgba(57, 135, 229, 0.35)' (même couleur, plus ou moins transparente)."""
    r, v, b = (int(couleur[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r}, {v}, {b}, {opacite})"
