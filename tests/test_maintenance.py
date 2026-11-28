"""Tests de la maintenance d'un parc simulé (src/maintenance.py).

On vérifie la simulation sur des cas dont on connaît la réponse : mêmes tirages avec la même graine, règles de
chaque stratégie, et, sur un grand parc, les lois de départ retrouvées (Weibull, log-normale), la disponibilité
du cours et le coût par heure de la page 5 (processus de renouvellement).
"""
import pytest

from src import economie, maintenance


@pytest.fixture(scope="module")
def defaut():
    """Le cas par défaut : 30 machines pendant 5 ans."""
    p = maintenance.parametres_par_defaut()
    return p, maintenance.simuler(p)


@pytest.fixture(scope="module")
def grand_parc():
    """Un grand parc (500 machines pendant 20 ans) : les estimations doivent retrouver les vraies lois."""
    p = maintenance.parametres_par_defaut()
    p["n_machines"] = 500
    p["annees"] = 20
    return p, maintenance.simuler(p)


def test_meme_graine_meme_journal(defaut):
    p, resultats = defaut
    deuxieme = maintenance.simuler(p)
    for strategie in maintenance.STRATEGIES:
        assert deuxieme[strategie]["journal"] == resultats[strategie]["journal"]


def test_corrective_sans_remplacement_preventif(defaut):
    _, resultats = defaut
    journal = resultats["Corrective"]["journal"]
    assert len(journal) > 0
    for ligne in journal:
        assert ligne["type"] == "Corrective"
        assert ligne["declencheur"] == "Panne"


def test_systematique_jamais_apres_t_etoile(defaut):
    p, resultats = defaut
    t_etoile_j = maintenance.age_optimal_h(p) / 24
    for ligne in resultats["Préventive systématique"]["journal"]:
        assert ligne["age_roulement_j"] <= round(t_etoile_j, 1)


def test_grand_parc_retrouve_la_loi_de_weibull(grand_parc):
    # pannes observées + durées censurées (remplacements préventifs, roulements encore en marche à la fin)
    p, resultats = grand_parc
    eta_vrai_j = p["eta_min"] * p["heures_par_minute_essai"] / 24
    for strategie in ["Corrective", "Préventive systématique"]:
        fiabilite = maintenance.indices_fmds(resultats[strategie], p)["fiabilite"]
        assert fiabilite["beta"] == pytest.approx(p["beta"], rel=0.10)
        assert fiabilite["eta_j"] == pytest.approx(eta_vrai_j, rel=0.10)


def test_grand_parc_retrouve_le_mttr(grand_parc):
    p, resultats = grand_parc
    maint = maintenance.indices_fmds(resultats["Corrective"], p)["maintenabilite"]
    assert maint["mttr_h"] == pytest.approx(maint["mttr_vrai_h"], rel=0.10)


def test_disponibilite_corrective_egale_formule_du_cours(grand_parc):
    # A = MTTF / (MTTF + MDT) : à 0,05 point de pourcentage près
    p, resultats = grand_parc
    bilan = maintenance.indicateurs(resultats["Corrective"], p)
    formule = maintenance.disponibilite_theorique(p, bilan["mdt_h"])["disponibilite"]
    assert bilan["disponibilite"] == pytest.approx(formule, abs=0.0005)


def test_cout_systematique_egal_cout_de_la_page_5():
    # sans arrêt de production, coût par heure de marche = C(T*) de src/economie (1 min d'essai = 24 h)
    p = maintenance.parametres_par_defaut()
    p["n_machines"] = 500
    p["annees"] = 20
    p["attente_panne_h"] = 0.0
    p["ttr_mediane_h"] = 0.0
    p["remplacement_mediane_h"] = 0.0
    bilan = maintenance.indicateurs(maintenance.simuler(p)["Préventive systématique"], p)
    _, cout_etoile = economie.age_optimal(p["beta"], p["eta_min"], p["cp"], p["cc"])   # u par heure d'essai
    cout_par_heure_reelle = cout_etoile / 60 / p["heures_par_minute_essai"]
    assert bilan["cout_total_u"] / bilan["temps_marche_h"] == pytest.approx(cout_par_heure_reelle, rel=0.05)
