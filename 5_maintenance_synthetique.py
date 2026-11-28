"""ÉTAPE 5 — Maintenance d'un parc simulé (données synthétiques)
            -> results/maintenance_journal.csv et results/maintenance_kpi.json

    python 5_maintenance_synthetique.py        (quelques secondes)

PRONOSTIA ne contient ni temps de réparation ni historique de maintenance. On simule donc un parc de 30 machines
pendant 5 ans avec les lois estimées sur PRONOSTIA (Weibull pour la durée de vie, Wiener pour la phase de
dégradation) et des hypothèses de maintenance, puis on compare les 4 types de maintenance du cours
(norme NF EN 13306) et on calcule les indices FMDS (fiabilité, maintenabilité, disponibilité).
Toutes les hypothèses sont dans src/maintenance.py (dictionnaire PARAMETRES).
Le dashboard (page 6) refait la même simulation en direct, avec des curseurs.
"""
import json
import time

import pandas as pd

from src import config, maintenance

INTERVALLES_INSPECTION_J = [1, 2, 3, 5, 7, 10, 14, 21, 30]   # pour la courbe « coût selon l'inspection »


def arrondir(valeur, chiffres=4):
    """Arrondit tous les nombres décimaux d'un dictionnaire ou d'une liste (fichier JSON plus lisible)."""
    if isinstance(valeur, dict):
        resultat = {}
        for cle, v in valeur.items():
            resultat[cle] = arrondir(v, chiffres)
        return resultat
    if isinstance(valeur, list):
        return [arrondir(v, chiffres) for v in valeur]
    if isinstance(valeur, float):
        return round(valeur, chiffres)
    return valeur


def tableau_resume(strategies):
    """Tableau des 4 stratégies à afficher dans le terminal."""
    lignes = []
    for nom, b in strategies.items():
        mtbf_j = "—" if b["mtbf_h"] is None else f"{b['mtbf_h'] / 24:.0f}"
        lignes.append({"Stratégie": nom, "Pannes": b["pannes"], "Préventifs": b["remplacements_preventifs"],
                       "Roulements": b["roulements_consommes"], "Inspections": b["inspections"],
                       "MTBF (j)": mtbf_j, "MTTR (h)": f"{b['mttr_h']:.1f}",
                       "Dispo. (%)": f"{100 * b['disponibilite']:.2f}",
                       "Arrêt (h/mach./an)": f"{b['arret_h_par_machine_an']:.1f}",
                       "Coût (u/mach./an)": f"{b['cout_u_par_machine_an']:.2f}",
                       "Vie perdue (j)": f"{b['vie_perdue_moyenne_j']:.1f}"})
    return pd.DataFrame(lignes).set_index("Stratégie")


def main():
    debut = time.time()
    p = maintenance.parametres_par_defaut()
    print(f"Parc simulé : {p['n_machines']} machines pendant {p['annees']} ans, "
          f"inspection tous les {p['intervalle_inspection_j']} jours")
    resultats = maintenance.simuler(p)

    # 1. journal de maintenance (GMAO) : toutes les stratégies, avec une colonne « strategie »
    lignes = []
    for strategie in maintenance.STRATEGIES:
        lignes = lignes + resultats[strategie]["journal"]
    journal = pd.DataFrame(lignes)
    journal.to_csv(config.DOSSIER_RESULTATS / "maintenance_journal.csv", index=False, encoding="utf-8-sig")

    # 2. indicateurs de chaque stratégie et indices FMDS
    strategies, fmds = {}, {}
    for strategie in maintenance.STRATEGIES:
        strategies[strategie] = maintenance.indicateurs(resultats[strategie], p)
        fmds[strategie] = maintenance.indices_fmds(resultats[strategie], p)
    corrective = strategies["Corrective"]
    disponibilite = maintenance.disponibilite_theorique(p, corrective["mdt_h"])
    disponibilite["simulation_corrective"] = corrective["disponibilite"]

    kpi = {
        "description": "Parc simulé avec les lois de PRONOSTIA (Weibull, Wiener) et des hypothèses de maintenance : "
                       "4 types de maintenance (NF EN 13306) et indices FMDS. Régénérer : python "
                       "5_maintenance_synthetique.py",
        "hypotheses": maintenance.tableau_hypotheses(p),
        "parametres": p,
        "t_etoile_j": maintenance.age_optimal_h(p) / 24,
        "strategies": strategies,
        "fmds": fmds,
        "disponibilite": disponibilite,
        "securite": "non quantifiée : aucune donnée sur la gravité des pannes",
        "inspection_conditionnelle": maintenance.cout_selon_inspection(p, INTERVALLES_INSPECTION_J),
        "duree_s": round(time.time() - debut, 2),
    }
    with open(config.DOSSIER_RESULTATS / "maintenance_kpi.json", "w", encoding="utf-8") as f:
        json.dump(arrondir(kpi), f, ensure_ascii=False, indent=1)

    # 3. résumé dans le terminal
    pd.set_option("display.width", 200)
    print(tableau_resume(strategies).to_string())
    print(f"Disponibilité (corrective) : formule A = MUT / (MUT + MDT) = {100 * disponibilite['disponibilite']:.2f} %, "
          f"simulation = {100 * disponibilite['simulation_corrective']:.2f} %")
    print(f"{len(journal)} interventions -> results/maintenance_journal.csv et results/maintenance_kpi.json "
          f"({kpi['duree_s']} s)")


if __name__ == "__main__":
    main()
