# -*- coding: utf-8 -*-
"""
valeur.py : valeur client, prochain achat, « Les clients achètent aussi », test A/B
==========================================================================================

Calculs simples, sans nouveau modèle :

- valeur_clients : valeur attendue sur 12 mois = commandes par an x panier moyen x (1 - probabilité de churn).
  La probabilité de churn vient du modèle existant (08_Scoring_Actuel). Simplification assumée : le churn
  prédit l'absence de commande à 90 jours ; on l'utilise comme probabilité de ne plus revenir dans l'année.
- prochain_achat : date de la dernière commande + délai médian entre ses commandes (au moins 3 commandes),
  sinon le délai médian de son segment RFM, sinon le délai médian de tous les clients.
- recos_categorie : pour chaque produit, les n produits les plus vendus de la même catégorie sur les
  `jours` derniers jours, en stock, sans le produit lui-même.
- test A/B : taille d'échantillon, test z de deux proportions, simulation d'un effet DÉCLARÉ. L'effet
  n'est pas mesuré dans la boutique : il est simulé et doit toujours être présenté comme tel.

Chaque fonction ne voit que le passé de sa date de calcul : on peut la rejouer à une date passée et
comparer au réel (contrôles du notebook 10).
"""
from __future__ import annotations

import math
from statistics import NormalDist

import numpy as np
import pandas as pd

_N = NormalDist()                # loi normale centrée réduite (bibliothèque standard)
MIN_COMMANDES_DELAI = 3          # en dessous, pas de délai propre : on prend celui du segment
SOURCE_CLIENT, SOURCE_SEGMENT, SOURCE_GLOBAL = "client", "segment", "tous les clients"


# =====================================================================================
# Valeur client
# =====================================================================================
def valeur_clients(commandes: pd.DataFrame, scores: pd.DataFrame, date_calcul: pd.Timestamp,
                   jours: int = 365) -> pd.DataFrame:
    """Valeur attendue des 12 prochains mois, par client scoré.

    commandes : commandes d'achat (features.commandes_achats) : client_sk, date, est_aboutie, montant_total_ttc
    scores    : client_sk, proba_churn (et colonnes à garder : segment_rfm...)
    """
    date_calcul = pd.Timestamp(date_calcul)
    c = commandes[(commandes["date"] <= date_calcul) & commandes["est_aboutie"]]
    fenetre = c[c["date"] > date_calcul - pd.Timedelta(days=jours)]
    g12, gtout = fenetre.groupby("client_sk"), c.groupby("client_sk")
    v = scores.set_index("client_sk").copy()
    v["commandes_12m"] = g12.size().reindex(v.index, fill_value=0)
    v["ca_12m_ttc"] = g12["montant_total_ttc"].sum().reindex(v.index, fill_value=0.0)
    # Panier moyen : 12 derniers mois, sinon tout l'historique (client sans commande aboutie récente)
    panier = (v["ca_12m_ttc"] / v["commandes_12m"].replace(0, np.nan))
    v["panier_moyen_ttc"] = panier.fillna(gtout["montant_total_ttc"].mean().reindex(v.index)).fillna(0.0)
    v["commandes_par_an"] = v["commandes_12m"].clip(lower=1)      # un client scoré est actif : au moins 1 par an
    v["valeur_12m_ttc"] = v["commandes_par_an"] * v["panier_moyen_ttc"] * (1 - v["proba_churn"])
    v["rang_valeur"] = v["valeur_12m_ttc"].rank(ascending=False, method="first").astype(int)
    v["decile_valeur"] = pd.qcut(v["rang_valeur"], 10, labels=range(1, 11)).astype(int) if len(v) >= 10 else 1
    v["date_calcul"] = date_calcul
    return v.reset_index()


# =====================================================================================
# Prochain achat
# =====================================================================================
def delais_clients(commandes: pd.DataFrame, date_calcul: pd.Timestamp) -> pd.DataFrame:
    """Par client : nombre de commandes, dernière commande, délai médian entre deux commandes (jours).
    Toutes les commandes d'achat comptent (une commande annulée reste une visite qui a acheté)."""
    c = commandes[commandes["date"] <= pd.Timestamp(date_calcul)].sort_values(["client_sk", "date"])
    jours = c.groupby("client_sk")["date"].diff().dt.days
    c = c.assign(delai_j=jours)
    g = c.groupby("client_sk")
    return pd.DataFrame({"nb_commandes": g.size(), "derniere_commande": g["date"].max(),
                         "delai_median_j": g["delai_j"].median()})


def prochain_achat(commandes: pd.DataFrame, clients: pd.DataFrame, date_calcul: pd.Timestamp,
                   min_commandes: int = MIN_COMMANDES_DELAI) -> pd.DataFrame:
    """Date prévue du prochain achat des clients donnés (client_sk, segment_rfm).

    Délai propre si le client a au moins `min_commandes` commandes ; sinon délai médian (des délais
    propres) de son segment ; sinon de tous les clients qui ont un délai propre.
    """
    date_calcul = pd.Timestamp(date_calcul)
    d = delais_clients(commandes, date_calcul)
    propre = d["delai_median_j"].where(d["nb_commandes"] >= min_commandes)
    t = clients[["client_sk", "segment_rfm"]].drop_duplicates("client_sk").set_index("client_sk")
    t = t.join(d, how="left")
    t["delai_propre_j"] = propre.reindex(t.index)
    par_segment = t.dropna(subset=["delai_propre_j"]).groupby("segment_rfm")["delai_propre_j"].median()
    global_ = float(t["delai_propre_j"].median()) if t["delai_propre_j"].notna().any() else float("nan")
    t["delai_retenu_j"] = t["delai_propre_j"]
    t["source_delai"] = np.where(t["delai_propre_j"].notna(), SOURCE_CLIENT, None)
    seg = t["segment_rfm"].map(par_segment)
    manque = t["delai_retenu_j"].isna() & seg.notna()
    t.loc[manque, "delai_retenu_j"], t.loc[manque, "source_delai"] = seg[manque], SOURCE_SEGMENT
    manque = t["delai_retenu_j"].isna()
    t.loc[manque, "delai_retenu_j"], t.loc[manque, "source_delai"] = global_, SOURCE_GLOBAL
    t["date_prochain_achat"] = t["derniere_commande"] + pd.to_timedelta(t["delai_retenu_j"].round(), unit="D")
    t["jours_avant"] = (t["date_prochain_achat"] - date_calcul).dt.days
    t["statut"] = np.select([t["jours_avant"] < 0, t["jours_avant"] <= 30], ["date dépassée", "dans les 30 jours"],
                            "plus tard")
    t["date_calcul"] = date_calcul
    return t.reset_index()


def controle_prochain_achat(commandes: pd.DataFrame, prevision: pd.DataFrame, date_calcul: pd.Timestamp,
                            horizon_j: int) -> pd.DataFrame:
    """Rejeu : compare la date prévue au vrai prochain achat (dans les horizon_j jours qui suivent).

    Renvoie une ligne par client avec l'écart en jours ; les clients sans achat dans l'horizon ont un
    écart vide (on ne peut pas mesurer leur erreur, seulement compter s'ils étaient annoncés).
    """
    date_calcul = pd.Timestamp(date_calcul)
    apres = commandes[(commandes["date"] > date_calcul) & (commandes["date"] <= date_calcul + pd.Timedelta(days=horizon_j))]
    vrai = apres.groupby("client_sk")["date"].min().rename("vrai_prochain_achat")
    t = prevision.set_index("client_sk").join(vrai, how="left")
    # date prévue déjà passée à la date de calcul : la meilleure prévision possible est « maintenant »
    prevue = t["date_prochain_achat"].where(t["date_prochain_achat"] > date_calcul, date_calcul + pd.Timedelta(days=1))
    t["ecart_j"] = (t["vrai_prochain_achat"] - prevue).dt.days
    t["a_rachete"] = t["vrai_prochain_achat"].notna()
    return t.reset_index()


# =====================================================================================
# « Les clients achètent aussi » : popularité dans la catégorie
# =====================================================================================
def recos_categorie(lignes: pd.DataFrame, en_stock: set | None, date_calcul: pd.Timestamp,
                    n: int = 5, jours: int = 90, sans_sous_categorie: bool = False) -> pd.DataFrame:
    """Pour chaque produit vendu ou en stock : les n produits les plus vendus (quantité) de sa catégorie
    sur les `jours` derniers jours, en stock, sans le produit lui-même.

    sans_sous_categorie=True (variante du 22/12/2026) : on écarte aussi les produits de la même
    sous-catégorie que le produit vu (un chargeur ne propose plus d'autres chargeurs : la fiche produit
    les montre déjà dans « Tu aimeras aussi »).

    lignes   : produit_id, categorie, (sous_categorie), date, quantite, est_aboutie
    en_stock : produits avec un stock > 0 (None : pas de filtre)
    """
    date_calcul = pd.Timestamp(date_calcul)
    cle = ["categorie", "sous_categorie"] if sans_sous_categorie else ["categorie"]
    l = lignes[(lignes["date"] <= date_calcul) & (lignes["date"] > date_calcul - pd.Timedelta(days=jours))
               & lignes["est_aboutie"]]
    vendus = l.groupby(cle + ["produit_id"])["quantite"].sum().rename("quantite_periode").reset_index()
    candidats = vendus if en_stock is None else vendus[vendus["produit_id"].isin(en_stock)]
    candidats = candidats.sort_values(["categorie", "quantite_periode", "produit_id"], ascending=[True, False, True])
    produits = lignes[["produit_id"] + cle].drop_duplicates("produit_id")
    if en_stock is not None:
        produits = produits[produits["produit_id"].isin(en_stock) | produits["produit_id"].isin(vendus["produit_id"])]
    if not sans_sous_categorie:
        # Un produit ne se recommande pas lui-même : n + 1 candidats par catégorie suffisent
        candidats = candidats.groupby("categorie").head(n + 1)
    r = produits.merge(candidats.rename(columns={"produit_id": "produit_reco_id", "sous_categorie": "sous_categorie_reco"}),
                       on="categorie")
    r = r[r["produit_id"] != r["produit_reco_id"]]
    if sans_sous_categorie:
        r = r[r["sous_categorie"] != r["sous_categorie_reco"]]
    r = r.sort_values(["produit_id", "quantite_periode", "produit_reco_id"], ascending=[True, False, True])
    r["rang"] = r.groupby("produit_id").cumcount() + 1
    r = r[r["rang"] <= n]
    r["date_calcul"] = date_calcul
    return r[["produit_id", "categorie", "rang", "produit_reco_id", "quantite_periode", "date_calcul"]].reset_index(drop=True)


def controle_recos(lignes: pd.DataFrame, recos: pd.DataFrame, debut: pd.Timestamp, fin: pd.Timestamp) -> dict:
    """Rejeu : dans les commandes de la période qui contiennent au moins 2 produits d'une même catégorie,
    part des paires (produit A, autre produit B de la catégorie) où B figurait dans les recos de A.
    Comparée au hasard : n / (nombre de produits vendus de la catégorie - 1)."""
    l = lignes[(lignes["date"] >= pd.Timestamp(debut)) & (lignes["date"] <= pd.Timestamp(fin)) & lignes["est_aboutie"]]
    l = l[["commande_id", "produit_id", "categorie"]].drop_duplicates()
    paires = l.merge(l, on=["commande_id", "categorie"], suffixes=("", "_b"))
    paires = paires[paires["produit_id"] != paires["produit_id_b"]]
    if paires.empty:
        return {"paires": 0, "taux_reco": float("nan"), "taux_hasard": float("nan")}
    cles = set(zip(recos["produit_id"], recos["produit_reco_id"]))
    touche = [(a, b) in cles for a, b in zip(paires["produit_id"], paires["produit_id_b"])]
    n = int(recos.groupby("produit_id").size().max())
    nb_cat = l.groupby("categorie")["produit_id"].nunique()
    hasard = (n / (paires["categorie"].map(nb_cat) - 1)).clip(upper=1)
    return {"paires": int(len(paires)), "taux_reco": float(np.mean(touche)), "taux_hasard": float(hasard.mean())}


# =====================================================================================
# Test A/B (effet simulé)
# =====================================================================================
def taille_echantillon(p0: float, effet_relatif: float, alpha: float = 0.05, puissance: float = 0.8) -> int:
    """Observations nécessaires PAR GROUPE pour détecter p1 = p0 x (1 + effet) (test bilatéral de deux proportions)."""
    p1 = p0 * (1 + effet_relatif)
    za, zb = _N.inv_cdf(1 - alpha / 2), _N.inv_cdf(puissance)
    pm = (p0 + p1) / 2
    n = (za * math.sqrt(2 * pm * (1 - pm)) + zb * math.sqrt(p0 * (1 - p0) + p1 * (1 - p1))) ** 2 / (p1 - p0) ** 2
    return int(math.ceil(n))


def test_deux_proportions(x_a: int, n_a: int, x_b: int, n_b: int, alpha: float = 0.05) -> dict:
    """Test z bilatéral (B contre A) et intervalle de confiance de la différence et de l'effet relatif."""
    pa, pb = x_a / n_a, x_b / n_b
    p = (x_a + x_b) / (n_a + n_b)
    z = (pb - pa) / math.sqrt(p * (1 - p) * (1 / n_a + 1 / n_b))
    p_valeur = 2 * (1 - _N.cdf(abs(z)))
    se = math.sqrt(pa * (1 - pa) / n_a + pb * (1 - pb) / n_b)
    zc = _N.inv_cdf(1 - alpha / 2)
    diff = pb - pa
    return {"taux_a": pa, "taux_b": pb, "difference": diff, "ic_bas": diff - zc * se, "ic_haut": diff + zc * se,
            "effet_relatif": diff / pa, "effet_relatif_ic_bas": (diff - zc * se) / pa,
            "effet_relatif_ic_haut": (diff + zc * se) / pa, "z": z, "p_valeur": p_valeur,
            "significatif": bool(p_valeur < alpha)}


def simuler_ab(unites: pd.Series, succes: pd.Series, effet_relatif: float, graine: int) -> pd.DataFrame:
    """Répartit les unités (ex. commandes) au hasard en A et B, 50/50, avec une graine fixe.

    A garde son résultat réel. En B, l'effet DÉCLARÉ est ajouté : chaque échec devient un succès avec la
    probabilité qui porte le taux de B à p_A x (1 + effet). C'est une simulation, pas une mesure.
    """
    rng = np.random.default_rng(graine)
    t = pd.DataFrame({"unite": unites.to_numpy(), "succes_reel": succes.astype(int).to_numpy()})
    t["groupe"] = np.where(rng.random(len(t)) < 0.5, "A", "B")
    p0 = t["succes_reel"].mean()
    bascule = (p0 * effet_relatif) / (1 - p0) if p0 < 1 else 0.0
    b = t["groupe"].eq("B") & t["succes_reel"].eq(0)
    t["succes"] = t["succes_reel"]
    t.loc[b, "succes"] = (rng.random(int(b.sum())) < bascule).astype(int)
    t["effet_declare"] = effet_relatif
    return t


def puissance_empirique(n_par_groupe: int, p0: float, effet_relatif: float, repetitions: int = 2000,
                        alpha: float = 0.05, graine: int = 0) -> float:
    """Part des tests significatifs quand l'effet déclaré existe (tirages binomiaux, sans données)."""
    rng = np.random.default_rng(graine)
    xa = rng.binomial(n_par_groupe, p0, repetitions)
    xb = rng.binomial(n_par_groupe, p0 * (1 + effet_relatif), repetitions)
    return float(np.mean([test_deux_proportions(a, n_par_groupe, b, n_par_groupe, alpha)["significatif"]
                          for a, b in zip(xa, xb)]))
