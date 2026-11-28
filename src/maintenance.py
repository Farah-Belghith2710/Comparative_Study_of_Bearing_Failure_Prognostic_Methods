"""Maintenance d'un parc simulé : données synthétiques, 4 types de maintenance et indices FMDS.

PRONOSTIA ne contient ni temps de réparation ni historique de maintenance : on ne peut donc pas y calculer
la maintenabilité, la disponibilité, ni comparer les types de maintenance du cours. On fabrique alors un parc
de machines « virtuelles » qui vivent plusieurs années avec les lois estimées sur PRONOSTIA (Weibull pour la
durée de vie, Wiener pour la phase de dégradation) et des hypothèses de maintenance (temps de réparation,
délais, coûts). On applique chaque type de maintenance (norme NF EN 13306) aux MÊMES roulements, on écrit le
journal des interventions comme dans une GMAO, puis on calcule les indicateurs (MTBF, MTTR, disponibilité,
coût) et les indices FMDS avec les méthodes du cours.

Unité de temps dans tout le fichier : l'heure (sauf si le nom de la variable dit autre chose : _j, _min).
Ce fichier n'utilise que numpy et la bibliothèque standard de Python (json, math).
"""
import json
import math
from pathlib import Path

import numpy as np

from src import config, economie

RESULTATS = Path(__file__).resolve().parents[1] / "results"

PARAMETRES = {
    # --- le parc
    "n_machines": 30,                 # hypothèse : 30 machines identiques M01…M30, un roulement critique chacune
    "annees": 5,                      # hypothèse : historique de 5 ans (du 01/01/2021 au 31/12/2025)
    "date_debut": "2021-01-01",       # hypothèse : début de l'historique ; les machines tournent 24 h/24
    "heures_par_minute_essai": 24.0,  # hypothèse : 1 min d'essai accéléré = 1 jour (24 h) de service réel
    # --- durée de vie du roulement (loi de Weibull) : même β, η × 24 en heures (vie accélérée)
    "beta": None,                     # estimé sur PRONOSTIA (results/fiabilite.json)
    "eta_min": None,                  # estimé sur PRONOSTIA (results/fiabilite.json), en minutes d'essai
    # --- phase de dégradation (intervalle P-F : du premier défaut détectable à la panne), modèle de Wiener
    "mu0": None,                      # estimé sur PRONOSTIA (results/rul.json) : dérive moyenne du HI (par min)
    "s0": None,                       # estimé sur PRONOSTIA (results/rul.json) : écart-type de la dérive
    "sigma": None,                    # estimé sur PRONOSTIA (results/rul.json) : bruit du HI
    "seuil": None,                    # estimé sur PRONOSTIA (results/rul.json) : seuil de défaillance moyen D
    "seuil_ecart": None,              # estimé sur PRONOSTIA (results/rul.json) : écart-type du seuil D
    # --- réparations (PRONOSTIA n'en contient pas : tout est simulé)
    "attente_panne_h": 12.0,          # hypothèse : après une panne, attente de la pièce et du technicien
    "ttr_mediane_h": 8.0,             # hypothèse : réparation après panne, loi log-normale de médiane 8 h
    "ttr_sigma_log": 0.5,             # hypothèse : écart-type de ln(TTR)
    "remplacement_mediane_h": 2.0,    # hypothèse : remplacement planifié, loi log-normale de médiane 2 h
    "remplacement_sigma_log": 0.3,    # hypothèse : écart-type de ln(durée du remplacement)
    "delai_logistique_h": 48.0,       # hypothèse : entre l'alarme et le remplacement (la machine tourne)
    "intervalle_inspection_j": 7,     # hypothèse : une mesure vibratoire par semaine (choix : 1, 7, 14, 30 j)
    # --- coûts en unités relatives (1 u = un remplacement planifié), comme la page 5
    "cp": 1.0,                        # hypothèse : remplacement planifié
    "cc": 5.0,                        # hypothèse : panne (urgence, arrêt de production, dégâts)
    "ci": 0.01,                       # hypothèse : une inspection vibratoire
    # --- pronostic (maintenance prévisionnelle)
    "erreur_pronostic": 0.2,          # hypothèse : RUL estimée = vraie RUL × exp(σe·z), z ~ N(0, 1)
    "marge": 0.3,                     # hypothèse : on garde une marge de sécurité de 30 % sur la RUL estimée
    # --- hasard
    "graine": config.GRAINE,          # hypothèse : même graine que le reste du projet (résultats reproductibles)
}

STRATEGIES = ["Corrective", "Préventive systématique", "Préventive conditionnelle", "Préventive prévisionnelle"]
SURVEILLEES = ["Préventive conditionnelle", "Préventive prévisionnelle"]   # celles qui paient les inspections
Z_90 = 1.2816                         # quantile à 90 % de la loi normale centrée réduite (pour le t90)


# ---------------------------------------------------------------- paramètres
def parametres_par_defaut(dossier=RESULTATS):
    """Copie de PARAMETRES complétée avec les lois estimées sur PRONOSTIA (fichiers results/*.json)."""
    p = dict(PARAMETRES)
    with open(Path(dossier) / "fiabilite.json", encoding="utf-8") as f:
        weibull = json.load(f)["weibull"]
    with open(Path(dossier) / "rul.json", encoding="utf-8") as f:
        wiener = json.load(f)["infos_modeles"]["Wiener"]["parametres"]
    p["beta"] = weibull["beta"]
    p["eta_min"] = weibull["eta_min"]
    for cle in ["mu0", "s0", "sigma", "seuil", "seuil_ecart"]:
        p[cle] = wiener[cle]
    return p


def horizon_heures(p):
    """Durée de l'historique en heures (5 ans à partir du 01/01/2021 = 1 826 jours, année bissextile comprise)."""
    annee = int(p["date_debut"][:4])
    debut = np.datetime64(p["date_debut"] + "T00:00")
    fin = np.datetime64(f"{annee + p['annees']}-01-01T00:00")
    return float((fin - debut) / np.timedelta64(1, "h"))


def date_texte(p, heures):
    """Heures depuis le début de l'historique -> date lisible, par exemple '2021-03-14 08:30'."""
    debut = np.datetime64(p["date_debut"] + "T00:00")
    instant = debut + np.timedelta64(int(round(heures * 60)), "m")
    return str(instant).replace("T", " ")


def age_optimal_h(p):
    """Âge T* du remplacement systématique : src/economie.age_optimal (en minutes d'essai), puis × 24 h."""
    t_etoile_min, _ = economie.age_optimal(p["beta"], p["eta_min"], p["cp"], p["cc"])
    return t_etoile_min * p["heures_par_minute_essai"]


# ---------------------------------------------------------------- tirages au hasard
def tirer_roulement(rng, p):
    """Tire au hasard UN roulement : sa vie, sa phase de dégradation, ses temps de réparation, l'erreur du pronostic."""
    h = p["heures_par_minute_essai"]
    vie = p["eta_min"] * h * rng.weibull(p["beta"])
    # phase de dégradation : temps mis par le HI (processus de Wiener) pour monter de 0 au seuil D.
    # C'est un temps de premier passage : loi inverse gaussienne (rng.wald), en minutes d'essai.
    derive = max(rng.normal(p["mu0"], p["s0"]), p["mu0"] / 20)
    seuil = max(rng.normal(p["seuil"], p["seuil_ecart"]), 0.5)
    duree_pf = rng.wald(seuil / derive, seuil ** 2 / p["sigma"] ** 2) * h
    # temps de réparation : loi log-normale = médiane × exp(σ_log × nombre tiré dans N(0, 1))
    ttr = p["ttr_mediane_h"] * math.exp(p["ttr_sigma_log"] * rng.normal())
    remplacement = p["remplacement_mediane_h"] * math.exp(p["remplacement_sigma_log"] * rng.normal())
    return {
        "vie_h": vie,
        "duree_pf_h": duree_pf,
        "debut_defaut_h": max(0.0, vie - duree_pf),   # âge où le défaut devient détectable
        "ttr_h": ttr,                                 # si le roulement finit en panne
        "remplacement_h": remplacement,               # s'il est remplacé avant la panne
        "z": rng.normal(),                            # erreur du pronostic (prévisionnelle)
    }


def tirer_parc(p):
    """Tire à l'avance tous les roulements de chaque machine (une graine par machine).

    Les 4 stratégies utilisent ensuite exactement les mêmes roulements, et bouger un curseur du dashboard
    (intervalle d'inspection, coûts, années, nombre de machines) ne change pas les roulements déjà tirés."""
    n_roulements = int(horizon_heures(p) / (30 * 24)) + 10    # largement assez : un roulement par mois + 10
    parc = []
    for i in range(p["n_machines"]):
        rng = np.random.default_rng([p["graine"], i])
        roulements = []
        for _ in range(n_roulements):
            roulements.append(tirer_roulement(rng, p))
        parc.append(roulements)
    return parc


def duree_pf_mediane_j(p, n=5000):
    """Médiane de la durée de la phase de dégradation (intervalle P-F), en jours, sur n roulements tirés."""
    rng = np.random.default_rng(p["graine"])
    durees = []
    for _ in range(n):
        durees.append(tirer_roulement(rng, p)["duree_pf_h"] / 24)
    return float(np.median(durees))


# ---------------------------------------------------------------- les 4 stratégies
def premiere_alarme(roulement, debut_h, p):
    """Âge du roulement à la première inspection qui voit le défaut (règle des 3 σ du FPT).
    Les inspections ont lieu à dates fixes pour tout le parc : tous les n jours depuis le début de l'historique."""
    intervalle = p["intervalle_inspection_j"] * 24
    instant_defaut = debut_h + roulement["debut_defaut_h"]
    numero = math.floor(instant_defaut / intervalle) + 1      # première inspection après le début du défaut
    return numero * intervalle - debut_h


def decider(strategie, roulement, debut_h, p, t_etoile_h):
    """Âge du roulement à l'intervention, type et déclencheur. debut_h = date de pose du roulement.
    Si le remplacement prévu tombe après la vraie fin de vie, c'est la panne qui arrive d'abord."""
    vie = roulement["vie_h"]
    if strategie == "Corrective":
        return vie, "Corrective", "Panne"
    if strategie == "Préventive systématique":
        prevu = t_etoile_h
        declencheur = "Âge T* atteint"
    else:
        alarme = premiere_alarme(roulement, debut_h, p)
        if strategie == "Préventive conditionnelle":
            prevu = alarme + p["delai_logistique_h"]
            declencheur = "Alarme vibratoire"
        else:   # prévisionnelle : à l'alarme, le pronostic donne une RUL (avec une erreur)
            rul_vraie = vie - alarme
            rul_estimee = rul_vraie * math.exp(p["erreur_pronostic"] * roulement["z"])
            attente = max(p["delai_logistique_h"], (1 - p["marge"]) * rul_estimee)
            prevu = alarme + attente
            declencheur = "RUL prédite"
    if prevu < vie:
        return prevu, "Préventive", declencheur
    return vie, "Corrective", "Panne"


def compter_inspections(debut_h, fin_h, intervalle_h):
    """Nombre de dates d'inspection entre debut_h (exclu) et fin_h (inclus)."""
    return math.floor(fin_h / intervalle_h) - math.floor(debut_h / intervalle_h)


def ligne_journal(strategie, machine, pose_h, roulement, age, type_, declencheur, p):
    """Une ligne du journal de maintenance (un ordre de travail), comme dans une GMAO."""
    if type_ == "Corrective":
        ttr = roulement["ttr_h"]
        arret = p["attente_panne_h"] + ttr
        cout = p["cc"]
        vie_perdue = 0.0
    else:
        ttr = roulement["remplacement_h"]
        arret = ttr
        cout = p["cp"]
        vie_perdue = roulement["vie_h"] - age        # le roulement aurait encore tenu ce temps-là
    debut = pose_h + age
    return {
        "ot": "",                                    # numéro donné à la fin, dans l'ordre des dates
        "strategie": strategie,
        "machine": machine,
        "date_debut": date_texte(p, debut),
        "date_fin": date_texte(p, debut + arret),
        "type": type_,
        "declencheur": declencheur,
        "age_roulement_j": round(age / 24, 1),
        "ttr_h": round(ttr, 2),
        "arret_h": round(arret, 2),
        "cout_u": cout,
        "vie_perdue_j": round(vie_perdue / 24, 1),
    }


def numeroter(journal):
    """Trie le journal par date puis par machine et numérote les ordres de travail (OT-0001, OT-0002…)."""
    journal.sort(key=lambda ligne: (ligne["date_debut"], ligne["machine"]))
    for numero, ligne in enumerate(journal, start=1):
        ligne["ot"] = f"OT-{numero:04d}"


def simuler_strategie(strategie, parc, p, t_etoile_h):
    """Fait vivre toutes les machines pendant l'historique avec une stratégie.

    Boucle simple par machine : t = 0 ; tant que t < horizon : on prend le roulement suivant, la stratégie donne
    l'âge et le type de l'intervention ; si elle tombe après l'horizon, le roulement tourne encore à la fin
    (censuré) et on s'arrête ; sinon on écrit une ligne du journal et t = t + âge + durée d'arrêt."""
    horizon = horizon_heures(p)
    intervalle = p["intervalle_inspection_j"] * 24
    journal, ages, evenements = [], [], []
    temps_marche, inspections = 0.0, 0
    for i, roulements in enumerate(parc):
        machine = f"M{i + 1:02d}"
        t, k = 0.0, 0                                 # horloge de la machine, numéro du roulement en place
        while t < horizon:
            if k >= len(roulements):
                raise RuntimeError("Pas assez de roulements tirés à l'avance pour cette machine.")
            roulement = roulements[k]
            age, type_, declencheur = decider(strategie, roulement, t, p, t_etoile_h)
            fin_marche = min(t + age, horizon)
            temps_marche += fin_marche - t
            if strategie in SURVEILLEES:
                inspections += compter_inspections(t, fin_marche, intervalle)
            if t + age > horizon:                    # encore en marche à la fin : durée de vie censurée
                ages.append(horizon - t)
                evenements.append(0)
                break
            ligne = ligne_journal(strategie, machine, t, roulement, age, type_, declencheur, p)
            journal.append(ligne)
            ages.append(age)
            if type_ == "Corrective":
                evenements.append(1)                 # panne : durée de vie observée
            else:
                evenements.append(0)                 # remplacé avant la panne : durée de vie censurée
            t = t + age + ligne["arret_h"]
            k = k + 1
    numeroter(journal)
    return {"strategie": strategie, "journal": journal, "ages_h": ages, "evenements": evenements,
            "temps_marche_h": temps_marche, "inspections": inspections, "horizon_h": horizon}


def simuler(p):
    """Les 4 stratégies sur le même parc. Renvoie {nom de la stratégie: résultat de simuler_strategie}."""
    parc = tirer_parc(p)
    t_etoile_h = age_optimal_h(p)
    resultats = {}
    for strategie in STRATEGIES:
        resultats[strategie] = simuler_strategie(strategie, parc, p, t_etoile_h)
    return resultats


# ---------------------------------------------------------------- indicateurs
def moyenne(valeurs):
    """Moyenne d'une liste, ou None si la liste est vide."""
    if len(valeurs) == 0:
        return None
    return float(np.mean(valeurs))


def indicateurs(resultat, p):
    """Indicateurs d'une stratégie, calculés à partir de son journal (comme on le ferait avec une GMAO)."""
    journal = resultat["journal"]
    n, annees = p["n_machines"], p["annees"]
    temps_total = n * resultat["horizon_h"]
    temps_marche = resultat["temps_marche_h"]
    pannes = [ligne for ligne in journal if ligne["type"] == "Corrective"]
    preventifs = [ligne for ligne in journal if ligne["type"] == "Préventive"]
    cout = p["cc"] * len(pannes) + p["cp"] * len(preventifs) + p["ci"] * resultat["inspections"]
    mtbf = None
    if len(pannes) > 0:
        mtbf = temps_marche / len(pannes)
    vie_perdue = moyenne([ligne["vie_perdue_j"] for ligne in preventifs])
    return {
        "pannes": len(pannes),
        "remplacements_preventifs": len(preventifs),
        "roulements_consommes": len(journal),
        "inspections": resultat["inspections"],
        "temps_marche_h": temps_marche,
        "mtbf_h": mtbf,                                                   # temps de marche / nombre de pannes
        "mttr_h": moyenne([ligne["ttr_h"] for ligne in journal]),          # durée moyenne d'une intervention
        "mdt_h": moyenne([ligne["arret_h"] for ligne in pannes]),          # arrêt moyen après une panne
        "disponibilite": temps_marche / temps_total,
        "arret_h_par_machine_an": (temps_total - temps_marche) / n / annees,
        "cout_total_u": cout,
        "cout_u_par_machine_an": cout / n / annees,
        "vie_perdue_moyenne_j": vie_perdue if vie_perdue is not None else 0.0,
    }


def cout_selon_inspection(p, intervalles_j):
    """Préventive conditionnelle pour plusieurs intervalles d'inspection, sur le même parc :
    trop rare = défauts vus trop tard (pannes), trop souvent = beaucoup d'inspections payées."""
    parc = tirer_parc(p)
    t_etoile_h = age_optimal_h(p)
    lignes = []
    for jours in intervalles_j:
        q = dict(p)
        q["intervalle_inspection_j"] = jours
        bilan = indicateurs(simuler_strategie("Préventive conditionnelle", parc, q, t_etoile_h), q)
        lignes.append({"intervalle_j": jours, "cout_u_par_machine_an": bilan["cout_u_par_machine_an"],
                       "pannes": bilan["pannes"], "inspections": bilan["inspections"]})
    return lignes


# ---------------------------------------------------------------- fiabilité : Weibull avec censure
def equation_beta(beta, t, e):
    """Équation du maximum de vraisemblance de la loi de Weibull avec censure ; elle vaut 0 au bon β.
    t : durées, e : 1 = panne, 0 = censuré. Elle augmente avec β : on peut la résoudre par dichotomie."""
    poids = t ** beta
    return np.sum(poids * np.log(t)) / np.sum(poids) - 1 / beta - np.mean(np.log(t[e == 1]))


def ajuster_weibull(durees, evenements):
    """Loi de Weibull par maximum de vraisemblance avec censure (méthode du cours) -> (β, η).
    On cherche β par dichotomie entre 0,05 et 20, puis η = (somme des t^β / nombre de pannes)^(1/β)."""
    t = np.asarray(durees, float)
    e = np.asarray(evenements, int)
    bas, haut = 0.05, 20.0
    for _ in range(100):
        milieu = (bas + haut) / 2
        if equation_beta(milieu, t, e) > 0:
            haut = milieu
        else:
            bas = milieu
    beta = (bas + haut) / 2
    eta = (np.sum(t ** beta) / np.sum(e)) ** (1 / beta)
    return float(beta), float(eta)


def papier_weibull(durees, evenements, beta, eta):
    """Points du « papier de Weibull » : x = ln t, y = ln(-ln R), avec R(t) de Kaplan-Meier, et la droite ajustée
    y = β (ln t - ln η). Si les points suivent la droite, la loi de Weibull convient."""
    ordre = np.argsort(durees)
    t = np.asarray(durees, float)[ordre]
    e = np.asarray(evenements, int)[ordre]
    n = len(t)
    fiabilite = 1.0
    x, y = [], []
    for i in range(n):
        if e[i] == 1:
            fiabilite = fiabilite * (1 - 1 / (n - i))   # n - i roulements encore « à risque » à cet âge
            if 0 < fiabilite < 1:
                x.append(math.log(t[i]))
                y.append(math.log(-math.log(fiabilite)))
    droite_x = np.linspace(min(x), max(x), 50)
    droite_y = beta * (droite_x - math.log(eta))
    return {"x": x, "y": y, "droite_x": droite_x.tolist(), "droite_y": droite_y.tolist()}


# ---------------------------------------------------------------- maintenabilité : loi log-normale
def ajuster_lognormale(ttr):
    """Loi log-normale des temps de réparation : μ = moyenne de ln TTR, σ = écart-type de ln TTR."""
    logs = np.log(np.asarray(ttr, float))
    mu = float(np.mean(logs))
    sigma = float(np.std(logs))
    return {"mu": mu, "sigma": sigma, "mttr_h": math.exp(mu + sigma ** 2 / 2), "t90_h": math.exp(mu + Z_90 * sigma)}


def maintenabilite(t, mu, sigma):
    """M(t) = probabilité que la réparation soit terminée avant t (fonction de répartition log-normale)."""
    valeurs = []
    for x in np.atleast_1d(np.asarray(t, float)):
        valeurs.append(0.5 * (1 + math.erf((math.log(x) - mu) / (sigma * math.sqrt(2)))))
    return np.array(valeurs)


def verifier_ks(ttr, mu, sigma):
    """Test de Kolmogorov-Smirnov : plus grand écart entre la courbe empirique et M(t), comparé à 1,36/√n
    (risque 5 %). Écart plus petit que le seuil : la loi log-normale est acceptée."""
    x = np.sort(np.asarray(ttr, float))
    n = len(x)
    m = maintenabilite(x, mu, sigma)
    rang = np.arange(1, n + 1)
    ecart = max(np.max(rang / n - m), np.max(m - (rang - 1) / n))
    seuil = 1.36 / math.sqrt(n)
    return {"n": n, "ecart": float(ecart), "seuil": float(seuil), "acceptee": bool(ecart < seuil)}


# ---------------------------------------------------------------- disponibilité et bilan FMDS
def mttf_h(p):
    """Durée moyenne de bon fonctionnement de la loi de Weibull, en heures : η Γ(1 + 1/β)."""
    return p["eta_min"] * p["heures_par_minute_essai"] * math.gamma(1 + 1 / p["beta"])


def disponibilite_theorique(p, mdt_h):
    """Disponibilité du cours A = MUT / (MUT + MDT), avec MUT = MTTF de la loi de Weibull."""
    mut = mttf_h(p)
    return {"mut_h": mut, "mdt_h": mdt_h, "disponibilite": mut / (mut + mdt_h)}


def indices_fmds(resultat, p):
    """Fiabilité (Weibull réestimée) et maintenabilité (log-normale des TTR après panne) d'une stratégie.
    Renvoie None pour un indice s'il n'y a pas assez de pannes pour l'estimer."""
    ages_j = np.asarray(resultat["ages_h"], float) / 24
    evenements = np.asarray(resultat["evenements"], int)
    fiabilite = None
    if evenements.sum() >= 2:
        beta, eta = ajuster_weibull(ages_j, evenements)
        fiabilite = {"beta": beta, "eta_j": eta, "beta_vrai": p["beta"],
                     "eta_vrai_j": p["eta_min"] * p["heures_par_minute_essai"] / 24,
                     "pannes": int(evenements.sum()), "censures": int(len(evenements) - evenements.sum())}
    ttr = [ligne["ttr_h"] for ligne in resultat["journal"] if ligne["type"] == "Corrective"]
    maint = None
    if len(ttr) >= 3:
        maint = ajuster_lognormale(ttr)
        maint["ks"] = verifier_ks(ttr, maint["mu"], maint["sigma"])
        vraie_mediane = math.log(p["ttr_mediane_h"])
        maint["mttr_vrai_h"] = math.exp(vraie_mediane + p["ttr_sigma_log"] ** 2 / 2)
    return {"fiabilite": fiabilite, "maintenabilite": maint}


# ---------------------------------------------------------------- tableau des hypothèses (dashboard, README)
def tableau_hypotheses(p):
    """Toutes les hypothèses de la simulation avec leur valeur et leur origine (PRONOSTIA ou hypothèse)."""
    h = p["heures_par_minute_essai"]
    annee = int(p["date_debut"][:4])
    return [
        {"Paramètre": "Parc", "Valeur": f"{p['n_machines']} machines identiques (1 roulement critique chacune), "
                                        "en marche 24 h/24", "Origine": "hypothèse"},
        {"Paramètre": "Historique", "Valeur": f"{p['annees']} ans, du 01/01/{annee} au 31/12/{annee + p['annees'] - 1}",
         "Origine": "hypothèse"},
        {"Paramètre": "Échelle de temps", "Valeur": f"1 min d'essai accéléré = {h:.0f} h de service (même β, η × {h:.0f})",
         "Origine": "hypothèse"},
        {"Paramètre": "Durée de vie (Weibull)",
         "Valeur": f"β = {p['beta']:.2f}, η = {p['eta_min']:.0f} min d'essai, soit {p['eta_min'] * h / 24:.0f} jours",
         "Origine": "PRONOSTIA (fiabilite.json)"},
        {"Paramètre": "Phase de dégradation P-F (Wiener)",
         "Valeur": f"dérive μ ~ N({p['mu0']:.3f} ; {p['s0']:.3f}) par min, seuil D ~ N({p['seuil']:.2f} ; "
                   f"{p['seuil_ecart']:.2f}), bruit σ = {p['sigma']:.3f} ; durée = loi inverse gaussienne "
                   f"(médiane ≈ {duree_pf_mediane_j(p):.0f} jours)", "Origine": "PRONOSTIA (rul.json)"},
        {"Paramètre": "Attente après une panne", "Valeur": f"{p['attente_panne_h']:.0f} h (pièce + technicien)",
         "Origine": "hypothèse"},
        {"Paramètre": "Réparation après panne (TTR)",
         "Valeur": f"log-normale, médiane {p['ttr_mediane_h']:.0f} h, σ(ln) = {p['ttr_sigma_log']}",
         "Origine": "hypothèse"},
        {"Paramètre": "Remplacement planifié",
         "Valeur": f"log-normale, médiane {p['remplacement_mediane_h']:.0f} h, σ(ln) = {p['remplacement_sigma_log']}",
         "Origine": "hypothèse"},
        {"Paramètre": "Délai logistique après une alarme",
         "Valeur": f"{p['delai_logistique_h']:.0f} h (la machine continue de tourner)", "Origine": "hypothèse"},
        {"Paramètre": "Inspection vibratoire", "Valeur": f"tous les {p['intervalle_inspection_j']} jours, à dates fixes",
         "Origine": "hypothèse"},
        {"Paramètre": "Coûts (1 u = un remplacement planifié)",
         "Valeur": f"Cp = {p['cp']:g} u, Cc = {p['cc']:g} u, une inspection = {p['ci']:g} u", "Origine": "hypothèse"},
        {"Paramètre": "Âge du remplacement systématique T*",
         "Valeur": f"{age_optimal_h(p) / 24:.0f} jours (src/economie.age_optimal avec β, η, Cp, Cc)",
         "Origine": "calculé (PRONOSTIA + coûts)"},
        {"Paramètre": "Erreur du pronostic", "Valeur": f"RUL estimée = vraie RUL × exp({p['erreur_pronostic']:g}·z), "
                                                     "z ~ N(0, 1)", "Origine": "hypothèse"},
        {"Paramètre": "Marge de sécurité (prévisionnelle)", "Valeur": f"{100 * p['marge']:.0f} % de la RUL estimée",
         "Origine": "hypothèse"},
        {"Paramètre": "Hasard", "Valeur": f"graine {p['graine']}, tous les tirages d'une machine faits une fois au départ",
         "Origine": "hypothèse"},
    ]
