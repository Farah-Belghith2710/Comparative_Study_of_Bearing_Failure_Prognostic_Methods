"""Maintenance d'un parc simulé : données synthétiques, 4 types de maintenance (NF EN 13306) et indices FMDS."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from commun import ACCENT, CRITIQUE, DISCRET, ENCRE, ENCRE_2, FOND, entete, styliser
from src import maintenance

entete("Maintenance d'un parc simulé",
       "PRONOSTIA ne contient ni temps de réparation ni historique de maintenance : on ne peut pas y calculer la "
       "maintenabilité, la disponibilité, ni comparer les types de maintenance du cours. On simule donc un parc de "
       "machines qui vit plusieurs années avec les lois estimées sur PRONOSTIA (Weibull pour la durée de vie, "
       "Wiener pour la phase de dégradation) et des hypothèses de maintenance, puis on lit son journal comme une GMAO.")

STRATEGIES = maintenance.STRATEGIES
DEFAUT = maintenance.PARAMETRES
COURT = {"Corrective": "Corrective", "Préventive systématique": "Systématique",
         "Préventive conditionnelle": "Conditionnelle", "Préventive prévisionnelle": "Prévisionnelle"}
COULEURS = {"Corrective": DISCRET, "Préventive systématique": "#eda100",
            "Préventive conditionnelle": "#1baf7a", "Préventive prévisionnelle": ACCENT}
INSPECTIONS = {1: "tous les jours", 7: "chaque semaine", 14: "toutes les 2 semaines", 30: "chaque mois"}
INTERVALLES_COURBE = [1, 2, 3, 5, 7, 10, 14, 21, 30]


def nom_inspection(jours):
    return INSPECTIONS[jours]


@st.cache_data
def simuler(n_machines, annees, inspection_j, cc, erreur, marge):
    """Simulation du parc avec les réglages choisis (gardée en cache : instantanée quand on revient)."""
    p = maintenance.parametres_par_defaut()
    p["n_machines"] = n_machines
    p["annees"] = annees
    p["intervalle_inspection_j"] = inspection_j
    p["cc"] = cc
    p["erreur_pronostic"] = erreur
    p["marge"] = marge
    resultats = maintenance.simuler(p)
    courbe = maintenance.cout_selon_inspection(p, INTERVALLES_COURBE)
    return p, resultats, courbe


# ---------------------------------------------------------------- réglages
c1, c2, c3, c4, c5, c6 = st.columns(6)
n_machines = c1.slider("Machines", 10, 100, DEFAUT["n_machines"], 5)
annees = c2.slider("Années d'historique", 1, 10, DEFAUT["annees"])
inspection_j = c3.selectbox("Inspection vibratoire", list(INSPECTIONS), format_func=nom_inspection,
                            index=list(INSPECTIONS).index(DEFAUT["intervalle_inspection_j"]))
cc = c4.slider("Coût d'une panne (u)", 1.5, 10.0, DEFAUT["cc"], 0.5,
               help="Cc. Un remplacement planifié coûte Cp = 1 u, une inspection 0,01 u.")
erreur = c5.slider("Erreur du pronostic", 0.0, 0.6, DEFAUT["erreur_pronostic"], 0.05,
                   help="σe : RUL estimée = vraie RUL × exp(σe·z), z tiré dans N(0, 1)")
marge = c6.slider("Marge de sécurité (%)", 0, 60, int(100 * DEFAUT["marge"]), 5,
                  help="Prévisionnelle : on remplace après (1 − marge) × RUL estimée, au plus tôt après 48 h")

p, resultats, courbe = simuler(n_machines, annees, inspection_j, cc, erreur, marge / 100)

with st.expander("Toutes les hypothèses", icon=":material/list_alt:"):
    st.dataframe(pd.DataFrame(maintenance.tableau_hypotheses(p)), hide_index=True)
    st.caption("Les lois de durée de vie et de dégradation viennent de PRONOSTIA ; les temps de réparation, délais "
               "et coûts sont des hypothèses (aucune donnée de maintenance dans PRONOSTIA). Tous les tirages au hasard "
               "d'une machine sont faits une seule fois au départ : les 4 stratégies voient exactement les mêmes "
               "roulements, et bouger un curseur ne change pas les roulements.")

bilans = {}
for strategie in STRATEGIES:
    bilans[strategie] = maintenance.indicateurs(resultats[strategie], p)

# ---------------------------------------------------------------- comparaison
st.subheader("Comparaison des 4 stratégies")
moins_chere = STRATEGIES[0]
for strategie in STRATEGIES:
    if bilans[strategie]["cout_u_par_machine_an"] < bilans[moins_chere]["cout_u_par_machine_an"]:
        moins_chere = strategie
corrective = bilans["Corrective"]
m1, m2, m3, m4 = st.columns([1.4, 1, 1, 1])
m1.metric("Stratégie la moins chère", COURT[moins_chere], help=moins_chere)
m2.metric("Gain vs corrective",
          f"{100 * (1 - bilans[moins_chere]['cout_u_par_machine_an'] / corrective['cout_u_par_machine_an']):.0f} %")
m3.metric("Pannes évitées", f"{100 * (1 - bilans[moins_chere]['pannes'] / max(corrective['pannes'], 1)):.0f} %",
          help="Par rapport à la corrective, sur tout l'historique")
m4.metric("Âge T* (systématique)", f"{maintenance.age_optimal_h(p) / 24:.0f} jours",
          help="src/economie.age_optimal avec la loi de Weibull et les coûts, converti à 1 min d'essai = 1 jour")

lignes = []
for strategie in STRATEGIES:
    b = bilans[strategie]
    lignes.append({"Stratégie": COURT[strategie], "Coût (u/an)": b["cout_u_par_machine_an"],
                   "Pannes": b["pannes"], "Préventifs": b["remplacements_preventifs"],
                   "Roulements": b["roulements_consommes"], "Inspections": b["inspections"],
                   "Dispo. (%)": 100 * b["disponibilite"], "Arrêt (h/an)": b["arret_h_par_machine_an"],
                   "MTBF (j)": None if b["mtbf_h"] is None else b["mtbf_h"] / 24, "MTTR (h)": b["mttr_h"],
                   "MDT (h)": b["mdt_h"], "Vie perdue (j)": b["vie_perdue_moyenne_j"]})
st.dataframe(pd.DataFrame(lignes), hide_index=True, column_config={
    "Coût (u/an)": st.column_config.NumberColumn(format="%.2f", help="Par machine et par an, inspections comprises"),
    "Dispo. (%)": st.column_config.NumberColumn(format="%.2f", help="Disponibilité = temps de marche / temps total"),
    "Arrêt (h/an)": st.column_config.NumberColumn(format="%.1f", help="Heures d'arrêt par machine et par an"),
    "MTBF (j)": st.column_config.NumberColumn(format="%.0f", help="Temps de marche / nombre de pannes"),
    "MTTR (h)": st.column_config.NumberColumn(format="%.1f", help="Durée moyenne d'une intervention"),
    "MDT (h)": st.column_config.NumberColumn(format="%.1f", help="Arrêt moyen après une panne (attente + réparation)"),
    "Vie perdue (j)": st.column_config.NumberColumn(format="%.1f",
                                                    help="Moyenne, par remplacement préventif, de la vie restante gaspillée")})


def barres(colonne, titre_x, format_texte):
    """Barres horizontales : une par stratégie, dans l'ordre du cours."""
    valeurs = [bilans[s][colonne] for s in STRATEGIES]
    fig = go.Figure(go.Bar(y=[COURT[s] for s in STRATEGIES], x=valeurs, orientation="h", marker_cornerradius=4,
                           marker_color=[COULEURS[s] for s in STRATEGIES],
                           text=[format_texte.format(v) for v in valeurs], textposition="outside", cliponaxis=False,
                           hovertemplate="%{y} : %{x:.2f}<extra></extra>"))
    styliser(fig, hauteur=250, titre_x=titre_x, legende=False)
    fig.update_layout(hovermode="closest", margin=dict(l=10, r=30, t=20, b=10))
    fig.update_xaxes(range=[0, max(valeurs) * 1.3])
    fig.update_yaxes(autorange="reversed")
    return fig


g1, g2, g3 = st.columns(3)
with g1:
    st.markdown("**Coût par machine et par an**")
    st.plotly_chart(barres("cout_u_par_machine_an", "u par machine et par an", "{:.2f} u"))
with g2:
    st.markdown("**Pannes sur tout l'historique**")
    st.plotly_chart(barres("pannes", "nombre de pannes", "{:.0f}"))
with g3:
    st.markdown("**Heures d'arrêt par machine et par an**")
    st.plotly_chart(barres("arret_h_par_machine_an", "heures par machine et par an", "{:.1f} h"))

gauche, droite = st.columns([1.3, 1])
with gauche:
    st.markdown("**Préventive conditionnelle : coût selon l'intervalle d'inspection**")
    t = pd.DataFrame(courbe)
    fig = go.Figure(go.Scatter(x=t["intervalle_j"], y=t["cout_u_par_machine_an"], mode="lines+markers",
                               line=dict(color=COULEURS["Préventive conditionnelle"], width=2.5),
                               marker=dict(size=8, line=dict(color=FOND, width=1.5)), name="coût",
                               customdata=t[["pannes", "inspections"]],
                               hovertemplate="inspection tous les %{x} j : %{y:.2f} u/machine/an<br>"
                                             "%{customdata[0]} pannes, %{customdata[1]} inspections<extra></extra>"))
    choisi = t[t["intervalle_j"] == inspection_j]
    fig.add_trace(go.Scatter(x=choisi["intervalle_j"], y=choisi["cout_u_par_machine_an"], mode="markers",
                             name="intervalle choisi", hoverinfo="skip",
                             marker=dict(size=15, color="rgba(0, 0, 0, 0)", line=dict(color=ENCRE, width=2))))
    styliser(fig, hauteur=300, titre_x="intervalle entre deux inspections (jours, échelle log)",
             titre_y="coût (u par machine et par an)", legende=False)
    fig.update_xaxes(type="log", tickvals=INTERVALLES_COURBE)
    fig.update_layout(hovermode="closest")
    st.plotly_chart(fig)
with droite:
    meilleur = t.sort_values("cout_u_par_machine_an").iloc[0]
    st.markdown(f"- **Trop rare** : la phase de dégradation (intervalle P-F) ne dure que quelques jours, le défaut "
                f"est vu trop tard et le roulement casse avant le remplacement ({t['pannes'].iloc[-1]} pannes avec "
                f"une inspection par mois).\n"
                f"- **Trop souvent** : chaque inspection coûte peu, mais elles s'additionnent "
                f"({t['inspections'].iloc[0]} inspections avec une mesure par jour).\n"
                f"- Ici, le minimum est autour d'**une inspection tous les {int(meilleur['intervalle_j'])} jours** "
                f"({meilleur['cout_u_par_machine_an']:.2f} u par machine et par an).")
    prev, cond = bilans["Préventive prévisionnelle"], bilans["Préventive conditionnelle"]
    st.info(f"**À retenir.** La moins chère est la **{moins_chere.lower()}**. La prévisionnelle attend toujours au "
            "moins autant que la conditionnelle avant de remplacer : elle a donc au moins autant de pannes "
            f"({prev['pannes']} contre {cond['pannes']}), mais gaspille moins de vie ({prev['vie_perdue_moyenne_j']:.0f} j "
            f"contre {cond['vie_perdue_moyenne_j']:.0f} j par remplacement). Elle gagne quand la marge est assez grande "
            "ou le pronostic assez précis.", icon=":material/lightbulb:")

# ---------------------------------------------------------------- zoom
st.subheader("Zoom sur une stratégie")
choix = st.radio("Stratégie", STRATEGIES, horizontal=True, label_visibility="collapsed")
b = bilans[choix]
k1, k2, k3, k4, k5, k6 = st.columns(6)
k1.metric("Pannes", f"{b['pannes']}")
k2.metric("MTBF", "—" if b["mtbf_h"] is None else f"{b['mtbf_h'] / 24:.0f} j", help="Temps de marche / nombre de pannes")
k3.metric("MTTR", f"{b['mttr_h']:.1f} h", help="Durée moyenne d'une intervention (réparation ou remplacement)")
k4.metric("Disponibilité", f"{100 * b['disponibilite']:.2f} %", help="Temps de marche / temps total")
k5.metric("Coût par an", f"{b['cout_u_par_machine_an']:.2f} u", help="Par machine, inspections comprises")
k6.metric("Roulements", f"{b['roulements_consommes']}", help="Roulements neufs posés sur tout l'historique")

journal = pd.DataFrame(resultats[choix]["journal"])
machines = [f"M{i + 1:02d}" for i in range(p["n_machines"])]
st.markdown("**Interventions dans le temps** (survoler un point pour lire l'ordre de travail)")
fig = go.Figure()
for type_, symbole, couleur, nom in [("Corrective", "x", CRITIQUE, "panne (corrective)"),
                                     ("Préventive", "circle", ACCENT, "remplacement planifié")]:
    t = journal[journal["type"] == type_]
    if len(t) == 0:
        continue
    fig.add_trace(go.Scatter(
        x=pd.to_datetime(t["date_debut"]), y=t["machine"], mode="markers", name=nom,
        marker=dict(symbol=symbole, size=9, color=couleur, line=dict(width=0)),
        customdata=t[["ot", "declencheur", "age_roulement_j", "arret_h", "cout_u", "date_fin"]],
        hovertemplate="<b>%{customdata[0]}</b> · %{y}<br>du %{x|%d/%m/%Y %H:%M} au %{customdata[5]}<br>"
                      "déclencheur : %{customdata[1]}<br>âge du roulement : %{customdata[2]} j<br>"
                      "arrêt : %{customdata[3]} h · coût : %{customdata[4]} u<extra></extra>"))
styliser(fig, hauteur=max(320, 14 * len(machines) + 110))
fig.update_layout(hovermode="closest")
fig.update_yaxes(categoryorder="array", categoryarray=machines, autorange="reversed", tickfont=dict(size=10))
st.plotly_chart(fig)

# ---------------------------------------------------------------- FMDS
st.subheader("Indices FMDS")
st.caption(f"Calculés avec les méthodes du cours sur le journal de la stratégie « {choix} ».")
fmds = maintenance.indices_fmds(resultats[choix], p)
f_col, m_col, d_col = st.columns(3)
with f_col:
    st.markdown("**Fiabilité : papier de Weibull**")
    f = fmds["fiabilite"]
    if f is None:
        st.info("Moins de 2 pannes : pas assez de données pour estimer la loi de Weibull.")
    else:
        ages_j = np.array(resultats[choix]["ages_h"]) / 24
        points = maintenance.papier_weibull(ages_j, resultats[choix]["evenements"], f["beta"], f["eta_j"])
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=points["x"], y=points["y"], mode="markers", name="Kaplan-Meier",
                                 marker=dict(size=6, color=ACCENT), hovertemplate="ln t = %{x:.2f} : %{y:.2f}<extra></extra>"))
        fig.add_trace(go.Scatter(x=points["droite_x"], y=points["droite_y"], mode="lines", name="Weibull ajustée",
                                 line=dict(color=ENCRE, width=1.5), hoverinfo="skip"))
        styliser(fig, hauteur=300, titre_x="ln t   (t = âge en jours)", titre_y="ln(−ln R(t))")
        fig.update_layout(hovermode="closest")
        st.plotly_chart(fig)
        st.markdown(f"β estimé = **{f['beta']:.2f}** (vrai : {f['beta_vrai']:.2f}) · η estimé = **{f['eta_j']:.0f} j** "
                    f"(vrai : {f['eta_vrai_j']:.0f} j)")
        st.caption(f"Maximum de vraisemblance avec censure : {f['pannes']} pannes et {f['censures']} durées censurées "
                   "(remplacements préventifs et roulements encore en marche à la fin). Si les points suivent la "
                   "droite, la loi de Weibull convient.")
        if choix in maintenance.SURVEILLEES:
            st.caption("Attention : ici les roulements sont retirés juste avant la panne. La méthode suppose une "
                       "censure indépendante de l'état du roulement : elle n'est plus vraie, et η est surestimé.")
with m_col:
    st.markdown("**Maintenabilité : loi log-normale des TTR**")
    mt = fmds["maintenabilite"]
    if mt is None:
        st.info("Moins de 3 pannes : pas assez de réparations pour ajuster une loi.")
    else:
        ttr = np.sort(journal.loc[journal["type"] == "Corrective", "ttr_h"].to_numpy())
        grille = np.linspace(0.1, ttr.max() * 1.15, 200)
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=ttr, y=np.arange(1, len(ttr) + 1) / len(ttr), mode="lines", name="observé",
                                 line=dict(color=ACCENT, width=2, shape="hv")))
        fig.add_trace(go.Scatter(x=grille, y=maintenance.maintenabilite(grille, mt["mu"], mt["sigma"]), mode="lines",
                                 name="log-normale M(t)", line=dict(color=ENCRE, width=1.5)))
        styliser(fig, hauteur=300, titre_x="durée de réparation t (h)", titre_y="M(t)")
        fig.update_layout(legend=dict(orientation="v", x=0.98, xanchor="right", y=0.05, yanchor="bottom"))
        st.plotly_chart(fig)
        ks = mt["ks"]
        st.markdown(f"MTTR = **{mt['mttr_h']:.1f} h** (vrai : {mt['mttr_vrai_h']:.1f} h) · t90 = **{mt['t90_h']:.1f} h**")
        verdict = "acceptée" if ks["acceptee"] else "rejetée"
        st.caption(f"μ = moyenne de ln TTR = {mt['mu']:.2f}, σ = {mt['sigma']:.2f} ; MTTR = exp(μ + σ²/2), "
                   f"t90 = 90 % des réparations finies. Kolmogorov-Smirnov sur {ks['n']} réparations : écart maximal "
                   f"{ks['ecart']:.3f}, seuil 1,36/√n = {ks['seuil']:.3f} : loi {verdict} au risque 5 %. "
                   "TTR = la réparation seule, sans les 12 h d'attente.")
with d_col:
    st.markdown("**Disponibilité : formule du cours et simulation**")
    if corrective["mdt_h"] is None:
        st.info("Aucune panne en corrective : agrandir le parc ou l'historique.")
    else:
        theorie = maintenance.disponibilite_theorique(p, corrective["mdt_h"])
        st.metric("A = MUT / (MUT + MDT)", f"{100 * theorie['disponibilite']:.2f} %",
                  help="MUT = MTTF de la loi de Weibull, MDT = arrêt moyen après une panne")
        st.metric("A simulée, corrective", f"{100 * corrective['disponibilite']:.2f} %")
        if choix != "Corrective":
            st.metric(f"A simulée, {COURT[choix].lower()}", f"{100 * b['disponibilite']:.2f} %")
        st.caption(f"MUT = MTTF de Weibull = {theorie['mut_h'] / 24:.0f} jours ; MDT = {corrective['mdt_h']:.1f} h "
                   f"(12 h d'attente + réparation). En corrective, chaque machine est un processus de renouvellement : "
                   "la formule et la simulation doivent être proches (petit écart : chaque machine démarre avec un "
                   "roulement neuf et l'historique est fini).")

st.info("**Sécurité** : non quantifiée. Il faudrait connaître la gravité des pannes (dégâts, risques pour les "
        "personnes), et ni PRONOSTIA ni la simulation ne la donnent.", icon=":material/health_and_safety:")

# ---------------------------------------------------------------- journal
st.subheader("Journal de maintenance (GMAO)")
st.dataframe(journal, hide_index=True, height=360,
             column_order=["ot", "machine", "date_debut", "date_fin", "type", "declencheur", "age_roulement_j", "ttr_h",
                           "arret_h", "cout_u", "vie_perdue_j"],
             column_config={"ot": "N° OT", "machine": "Machine", "date_debut": "Début", "date_fin": "Fin",
                            "type": "Type", "declencheur": "Déclencheur",
                            "age_roulement_j": st.column_config.NumberColumn("Âge du roulement (j)", format="%.1f"),
                            "ttr_h": st.column_config.NumberColumn("TTR (h)", format="%.2f"),
                            "arret_h": st.column_config.NumberColumn("Arrêt (h)", format="%.1f"),
                            "cout_u": st.column_config.NumberColumn("Coût (u)", format="%.1f"),
                            "vie_perdue_j": st.column_config.NumberColumn("Vie perdue (j)", format="%.1f")})
st.download_button("Télécharger le journal (CSV)", data=journal.to_csv(index=False).encode("utf-8-sig"),
                   file_name=f"journal_maintenance_{COURT[choix].lower()}.csv", mime="text/csv",
                   icon=":material/download:")
st.caption(f"{len(journal)} ordres de travail pour {p['n_machines']} machines sur {p['annees']} ans. La simulation "
           "connaît la vraie durée de vie de chaque roulement : d'où la colonne « vie perdue », impossible à "
           "remplir dans une vraie GMAO.")

# ---------------------------------------------------------------- définitions
with st.expander("Les types de maintenance (norme NF EN 13306)", icon=":material/menu_book:"):
    st.markdown("- **Corrective (curative)** : maintenance exécutée après la panne, pour remettre le bien en état. "
                "*Dans la simulation* : on attend la panne, puis 12 h d'attente et la réparation (TTR).\n"
                "- **Préventive systématique** : maintenance préventive exécutée à intervalles fixés (temps, âge, "
                "nombre d'unités d'usage), sans contrôle préalable de l'état du bien. *Dans la simulation* : chaque "
                "roulement est remplacé à l'âge T* qui minimise le coût (page 5), sauf s'il casse avant.\n"
                "- **Préventive conditionnelle** : maintenance préventive fondée sur la surveillance du fonctionnement "
                "du bien et des paramètres significatifs. *Dans la simulation* : une mesure vibratoire à dates "
                "fixes ; le défaut est vu à la première mesure après son apparition (règle des 3 σ du FPT), puis le "
                "roulement est remplacé après le délai logistique de 48 h.\n"
                "- **Préventive prévisionnelle** : maintenance conditionnelle exécutée en suivant une prévision "
                "extrapolée de l'évolution de la dégradation (le pronostic de la RUL). *Dans la simulation* : à "
                "l'alarme, le pronostic donne une RUL (avec une erreur), et on remplace après (1 − marge) × RUL "
                "estimée, au plus tôt après le délai de 48 h.")
