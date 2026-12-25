"""
Calculs d'affichage sans Streamlit ni base (testables) : cartes KPI du Dashboard.
"""
from __future__ import annotations

import re

import pandas as pd

from commun import format_fr as F


def _evolution(n, n1):
    if n is None or n1 in (None, 0) or pd.isna(n) or pd.isna(n1):
        return None
    return float(n) / float(n1) - 1


def _sens(x, bon_si_hausse: bool = True) -> str:
    if x is None or round(x, 3) == 0:
        return "neutre"
    return "hausse" if (x > 0) == bon_si_hausse else "baisse"


def _div(a, b):
    return None if b in (None, 0) or pd.isna(a) or pd.isna(b) else float(a) / float(b)


def kpi_lignes(k: pd.Series, k1: pd.Series, annee_n1: int) -> list[dict]:
    """Les 11 cartes, prêtes à afficher et à exporter (libellé, valeur, N-1, évolution, sens, complément)."""
    panier, panier1 = _div(k.ca_reconnu_ttc, k.commandes_reconnues), _div(k1.ca_reconnu_ttc, k1.commandes_reconnues)
    retard, retard1 = _div(k.livraisons_en_retard, k.livraisons_livrees), _div(k1.livraisons_en_retard, k1.livraisons_livrees)
    lignes = []

    def ajoute(libelle, valeur, valeur_n1, texte, evolution_txt, sens, complement):
        lignes.append({"libelle": libelle, "valeur": valeur, "valeur_n1": valeur_n1, "texte": texte,
                       "evolution": evolution_txt, "sens": sens, "complement": complement})

    e = _evolution(k.ca_reconnu_ttc, k1.ca_reconnu_ttc)
    ajoute("CA reconnu TTC", k.ca_reconnu_ttc, k1.ca_reconnu_ttc, F.montant(k.ca_reconnu_ttc),
           F.variation(e) if e is not None else None, _sens(e), f"vs {annee_n1}")
    e = _evolution(k.commandes_passees, k1.commandes_passees)
    ajoute("Commandes passées", k.commandes_passees, k1.commandes_passees, F.nombre(k.commandes_passees),
           F.variation(e) if e is not None else None, _sens(e), f"{F.nombre(k.commandes_reconnues)} reconnues")
    e = _evolution(panier, panier1)
    ajoute("Panier moyen TTC", panier, panier1, F.montant(panier, 2),
           F.variation(e) if e is not None else None, _sens(e), f"vs {F.montant(panier1, 2)}")
    e = _evolution(k.clients_actifs, k1.clients_actifs)
    ajoute("Clients actifs", k.clients_actifs, k1.clients_actifs, F.nombre(k.clients_actifs),
           F.variation(e) if e is not None else None, _sens(e), f"sur {F.nombre(k.clients_inscrits)} clients")
    ecart = None if retard is None or retard1 is None else retard - retard1
    ajoute("Taux de retard", retard, retard1, F.pct(retard),
           F.ecart_points(ecart) if ecart is not None else None, _sens(ecart, bon_si_hausse=False),
           f"vs {F.pct(retard1)}")
    ecart_note = None if pd.isna(k.note_moyenne) or pd.isna(k1.note_moyenne) else float(k.note_moyenne) - float(k1.note_moyenne)
    texte_ecart = None
    if ecart_note is not None:
        texte_ecart = F.nombre(ecart_note, 2)
        if not texte_ecart.startswith(F.MOINS) and round(ecart_note, 2) != 0:
            texte_ecart = "+" + texte_ecart
    ajoute("Note moyenne", k.note_moyenne, k1.note_moyenne, f"{F.nombre(k.note_moyenne, 2)} / 5",
           texte_ecart, _sens(ecart_note), f"{F.nombre(k.nb_avis)} avis")
    ajoute("Marge brute HT", k.marge_brute_ht, k1.marge_brute_ht, F.montant(k.marge_brute_ht), None, "neutre",
           f"{F.pct(_div(k.marge_brute_ht, k.ca_ht_reconnu))} du CA HT")
    ajoute("Remboursements", k.rembourse_ttc, k1.rembourse_ttc, F.montant(k.rembourse_ttc), None, "neutre",
           f"{F.pct(_div(k.rembourse_ttc, k.ca_reconnu_ttc))} du CA reconnu, gestes compris")
    e = _evolution(k.achats_ht, k1.achats_ht)
    ajoute("Achats fournisseurs HT", k.achats_ht, k1.achats_ht, F.montant(k.achats_ht),
           F.variation(e) if e is not None else None, "neutre", f"{F.nombre(k.commandes_fournisseur)} commandes")
    ajoute("Livraisons échouées", k.livraisons_echouees, k1.livraisons_echouees, F.nombre(k.livraisons_echouees),
           None, "neutre", f"{F.pct(_div(k.livraisons_echouees, k.commandes_passees))} des commandes")
    ajoute("Paiements échoués", k.paiements_echoues, k1.paiements_echoues, F.nombre(k.paiements_echoues),
           None, "neutre", f"{F.pct(_div(k.paiements_echoues, k.commandes_passees))} des commandes")
    return lignes


def parts(df: pd.DataFrame, valeur: str) -> pd.DataFrame:
    """Montants en float (pyodbc rend des Decimal, que les graphiques ne lisent pas) et part de chaque ligne."""
    df = df.copy()
    df[valeur] = pd.to_numeric(df[valeur], errors="coerce").astype(float)
    total = df[valeur].sum()
    df["part"] = df[valeur] / total if total else 0.0
    return df.sort_values(valeur, ascending=False, kind="stable").reset_index(drop=True)


evolution = _evolution
sens = _sens


def habituel(valeurs: pd.Series) -> tuple[str | None, int, int]:
    """Valeur la plus fréquente, son nombre et le total (« À la livraison (5 sur 5) »)."""
    v = valeurs.dropna()
    if v.empty:
        return None, 0, 0
    comptes = v.value_counts()
    return str(comptes.index[0]), int(comptes.iloc[0]), int(len(v))


def jours_depuis(date_ref, date_fin) -> int | None:
    if date_ref is None or pd.isna(date_ref):
        return None
    return (pd.Timestamp(date_fin) - pd.Timestamp(date_ref)).days


def fraction(x) -> float | None:
    """Une part stockée en fraction (0,364) ou en pourcentage (36,4) → fraction."""
    if x is None or pd.isna(x):
        return None
    x = float(x)
    return x / 100 if x > 1 else x


def libelle(code) -> str:
    """Code technique lisible : « application_mobile » → « Application mobile », « or » → « Or »."""
    if code is None or (not isinstance(code, str) and pd.isna(code)):
        return "–"
    texte = str(code).replace("_", " ").strip()
    return texte[:1].upper() + texte[1:] if texte else "–"


def debut_version(date_debut, date_inscription):
    """Début d'une version SCD2 : la date technique 1900-01-01 de la 1re version devient la date d'inscription."""
    if date_debut is None or pd.isna(date_debut) or pd.Timestamp(date_debut).year <= 1900:
        return date_inscription
    return date_debut


# Les libellés du dataset sont sans accents ni apostrophes (« Taille inadaptee », « Changement d avis »).
_MOTS = {"inadaptee": "inadaptée", "preparation": "préparation", "defectueux": "défectueux", "preparation": "préparation", "Preparation": "Préparation", "qualite": "qualité",
         "decevante": "décevante", "echec": "échec", "endommage": "endommagé", "livree": "livrée",
         "expediteur": "expéditeur", "expediee": "expédiée", "annulee": "annulée", "retournee": "retournée",
         "recence": "récence", "anciennete": "ancienneté", "electromenager": "électroménager", "arrete": "arrêté", "generale": "générale", "a": "à"}
_EXPRESSIONS = {"d avis": "d'avis", "l article": "l'article", "echec retour": "échec, retour"}
_VARIABLES = {"recence_j": "Récence (jours sans commande)", "nb_livraisons": "Nombre de livraisons",
              "anciennete_j": "Ancienneté (jours)", "montant_reconnu_ttc": "CA reconnu", "segment_rfm": "Segment RFM",
              "frequence": "Nombre de commandes", "panier_moyen_ttc": "Panier moyen", "cluster": "Groupe K-means"}


def francais(texte) -> str:
    """Remet accents et apostrophes dans un libellé du dataset, puis la majuscule initiale."""
    if texte is None or (not isinstance(texte, str) and pd.isna(texte)):
        return "–"
    t = " " + str(texte).replace("_", " ").strip().lower() + " "
    for brut, juste in _EXPRESSIONS.items():
        t = t.replace(f" {brut} ", f" {juste} ")
    mots = [_MOTS.get(m, m) for m in t.split()]
    phrase = " ".join(mots)
    return phrase[:1].upper() + phrase[1:]


def variable(nom) -> str:
    """Nom lisible d'une variable de modèle (« recence_j » → « Récence (jours sans commande) »)."""
    return _VARIABLES.get(str(nom), francais(nom))


# ====================================================================== catalogue et achats
ETATS_STOCK = {"rupture": "Rupture", "a_commander": "À commander", "en_reception": "Réception attendue", "ok": "Couvert",
               "sans_vente": "Sans vente sur 90 jours"}
COULEUR_ETAT = {"rupture": "baisse", "a_commander": "orange", "en_reception": "neutre", "ok": "hausse",
                "sans_vente": "neutre"}
SOUS_SEUIL = ["rupture", "a_commander", "en_reception"]    # stock sous le point de commande
PLURIEL_STATUT = {"actif": "actifs", "arrete": "arrêtés", "arrêté": "arrêtés"}
SEUIL_BAISSE_PONCTUALITE = 0.05        # baisse de plus de 5 points


def numerique(df: pd.DataFrame, colonnes) -> pd.DataFrame:
    """Decimal de pyodbc → float, pour les calculs et les graphiques."""
    df = df.copy()
    for c in colonnes:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)
    return df


def taux(a, b):
    return _div(a, b)


def est_actif(statut) -> bool:
    """Statut produit actif (le libellé exact du dataset est lu tel quel : « actif », « Actif »…)."""
    return isinstance(statut, str) and statut.strip().lower().startswith("actif")


def produits_indicateurs(df: pd.DataFrame) -> dict:
    """Totaux d'une période à partir de app.fn_produits."""
    d = numerique(df, ["ca_ttc", "quantite", "ca_ht", "marge_ht", "lignes_vendues", "lignes_retour"])
    return {"ca_ttc": d["ca_ttc"].sum(), "quantite": d["quantite"].sum(),
            "taux_marge": taux(d["marge_ht"].sum(), d["ca_ht"].sum()), "marge_ht": d["marge_ht"].sum(),
            "taux_retour": taux(d["lignes_retour"].sum(), d["lignes_vendues"].sum()),
            "vendus": int((d["quantite"] > 0).sum())}


def fournisseurs_compares(f: pd.DataFrame, f1: pd.DataFrame) -> pd.DataFrame:
    """Ajoute la ponctualité et le taux de réception N-1, l'écart en points et le drapeau « en baisse »."""
    colonnes = ["achats_ht", "ca_genere_ttc", "ponctualite", "delai_reel_j", "taux_reception", "delai_annonce_j",
                "fiabilite_annoncee"]
    f, f1 = numerique(f, colonnes), numerique(f1, colonnes)
    f["fiabilite_annoncee"] = f["fiabilite_annoncee"].map(fraction)
    n1 = f1.set_index("fournisseur_id")[["ponctualite", "taux_reception", "achats_ht", "ca_genere_ttc"]]
    n1.columns = [c + "_n1" for c in n1.columns]
    f = f.join(n1, on="fournisseur_id")
    f["ecart_ponctualite"] = f["ponctualite"] - f["ponctualite_n1"]
    f["en_baisse"] = f["ecart_ponctualite"] < -SEUIL_BAISSE_PONCTUALITE
    return f


def points_attention(r: pd.Series, annee: int) -> list[tuple[str, str, str]]:
    """Points d'attention d'un fournisseur : (couleur, titre, texte), calculés sur les mesures réelles."""
    points = []
    if pd.notna(r.get("ecart_ponctualite")):
        e = r["ecart_ponctualite"]
        if e < -SEUIL_BAISSE_PONCTUALITE:
            points.append(("rouge", "Ponctualité", f"{F.pct(r['ponctualite'])} des lignes reçues à temps en {annee}, "
                           f"contre {F.pct(r['ponctualite_n1'])} en {annee - 1} ({F.ecart_points(e)})."))
        elif e < 0:
            points.append(("orange", "Ponctualité", f"{F.pct(r['ponctualite'])} à temps, en léger recul "
                           f"({F.ecart_points(e)})."))
    if pd.notna(r.get("taux_reception")) and pd.notna(r.get("taux_reception_n1")):
        e = r["taux_reception"] - r["taux_reception_n1"]
        if e < -SEUIL_BAISSE_PONCTUALITE:
            points.append(("orange", "Réception", f"{F.pct(r['taux_reception'])} des quantités reçues en {annee}, "
                           f"contre {F.pct(r['taux_reception_n1'])} en {annee - 1}."))
    if pd.notna(r.get("delai_reel_j")) and pd.notna(r.get("delai_annonce_j")) and r["delai_reel_j"] > r["delai_annonce_j"] + 1:
        points.append(("orange", "Délai", f"{F.nombre(r['delai_reel_j'], 1)} jours réels pour "
                       f"{F.nombre(r['delai_annonce_j'])} annoncés : à prendre en compte dans les commandes."))
    if not points:
        points.append(("bleu", "Aucun point", "ponctualité, réception et délai conformes à l'année précédente."))
    return points


def mois_prevision(valeur) -> tuple[int, int] | None:
    """Mois d'une prévision (date, datetime ou texte) → (année, mois)."""
    if valeur is None or (not isinstance(valeur, str) and pd.isna(valeur)):
        return None
    t = pd.Timestamp(valeur)
    return t.year, t.month


# ====================================================================== logistique, finance, supervision
from datetime import datetime, timedelta  # noqa: E402

STATUTS_LIVRAISON = {"livree": "Livrée", "echec_retour_expediteur": "Échec, retour à l'expéditeur",
                     "en_transit": "En transit", "en_preparation": "En préparation"}
JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
STATUTS_AGENT = {0: "Échec", 1: "Réussi", 2: "Nouvelle tentative", 3: "Annulé", 4: "En cours"}


def statut_livraison(code) -> str:
    return STATUTS_LIVRAISON.get(str(code), francais(code))


def duree_agent(n) -> int | None:
    """Durée de msdb (entier HHMMSS : 154 = 1 min 54 s) → secondes."""
    if n is None or pd.isna(n):
        return None
    n = int(n)
    return n // 10000 * 3600 + n // 100 % 100 * 60 + n % 100


def date_agent(run_date, run_time) -> datetime | None:
    """Date et heure de msdb (20261218 et 220000) → datetime."""
    if run_date is None or pd.isna(run_date):
        return None
    d, t = int(run_date), int(run_time or 0)
    return datetime(d // 10000, d // 100 % 100, d % 100, t // 10000, t // 100 % 100, t % 100)


def statut_lot(statut, date_debut, maintenant: datetime, delai_h: int = 24) -> str:
    """Statut lisible d'un lot ; un lot « en cours » depuis plus de 24 h est montré « interrompu » (règle
    d'affichage, aucune donnée modifiée)."""
    s = str(statut or "").strip().upper()
    if s == "SUCCES":
        return "Réussi"
    if s == "AVERTISSEMENT":
        return "Réussi avec avertissements"
    if s.startswith("ECHEC") or s.startswith("ERREUR"):
        return "Échec"
    if s in ("EN_COURS", "EN COURS", "ENCOURS", ""):
        debut = pd.Timestamp(date_debut) if date_debut is not None and not pd.isna(date_debut) else None
        if debut is None or maintenant - debut.to_pydatetime() > timedelta(hours=delai_h):
            return "Interrompu"
        return "En cours"
    return francais(statut)


def valeur_controle(v) -> str:
    """Mesure ou seuil d'un contrôle : entier sans décimales, sinon 2 décimales."""
    if v is None or pd.isna(v):
        return "–"
    f = float(v)
    return F.nombre(f, 0 if f.is_integer() else 2)


def alertes_controles(controles: pd.DataFrame) -> pd.DataFrame:
    """contrôles d'un lot qui ne sont pas OK, les bloquants d'abord, avec mesure et seuil lisibles."""
    a = controles[controles["resultat"] != "OK"].copy()
    a["niveau"] = ["Bloquant" if (int(b) == 1 and r == "ECHEC") else "Avertissement"
                   for b, r in zip(a["bloquant"], a["resultat"])]
    a["mesure"] = a["valeur_mesuree"].map(valeur_controle)
    a["seuil_txt"] = a["seuil"].map(valeur_controle)
    a["ordre"] = (a["niveau"] != "Bloquant").astype(int)
    return a.sort_values(["ordre", "code_controle"]).drop(columns="ordre").reset_index(drop=True)


def passages_job(histo: pd.DataFrame) -> list[dict]:
    """Regroupe l'historique msdb d'un job (lignes step_id 0 = passage, > 0 = étapes) en passages,
    du plus récent au plus ancien, chacun avec ses étapes."""
    if histo.empty:
        return []
    h = histo.sort_values("instance_id", kind="stable")
    passages, etapes = [], []
    for r in h.itertuples():
        if int(r.step_id) == 0:
            passages.append({"debut": date_agent(r.run_date, r.run_time), "statut": STATUTS_AGENT.get(int(r.run_status), "?"),
                             "duree_s": duree_agent(r.run_duration), "message": r.message,
                             "etapes": [{"step_id": int(e.step_id), "nom": e.step_name,
                                         "statut": STATUTS_AGENT.get(int(e.run_status), "?"),
                                         "debut": date_agent(e.run_date, e.run_time),
                                         "duree_s": duree_agent(e.run_duration)} for e in etapes]})
            etapes = []
        else:
            etapes.append(r)
    return list(reversed(passages))


def sans_chemin(texte) -> str:
    """Remplace un chemin complet du poste (C:\\Users\\...) par « … » et le nom du dernier élément."""
    if texte is None or (not isinstance(texte, str) and pd.isna(texte)):
        return "–"
    return re.sub(r"[A-Za-z]:\\(?:[^\\\r\n]+\\)*([^\\\r\n]*)", lambda m: "…\\" + m[1] if m[1] else "…", str(texte))


def _sans_accents(t) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", str(t or "").lower()) if unicodedata.category(c) != "Mn")


def texte_mesure(mesure, valeur) -> str:
    """« AUC 0,822 », « MAPE 8,4 % », « WAPE 0,551 »."""
    if mesure is None or (isinstance(mesure, float) and pd.isna(mesure)) or str(mesure).lower() == "nan":
        mesure = ""                                  # « nan – » s'affichait pour les modèles sans mesure
    if valeur is None or pd.isna(valeur):
        return f"{mesure} –".strip()
    v = float(valeur)
    if "MAPE" in str(mesure).upper() or "%" in str(mesure):
        return f"{mesure} {F.pct(v if v < 1 else v / 100)}"
    return f"{mesure} {F.nombre(v, 3)}"


def modeles_production(registre: pd.DataFrame, modeles: pd.DataFrame) -> pd.DataFrame:
    """
    Modèles en production (courant.v_ml_registre, rôle « production ») avec leur mesure de validation, lue dans
    courant.v_ml_modeles (rôles « candidat » et « référence »). Le modèle retenu est le candidat nommé dans les notes
    du registre, sinon celui dont le nom porte la version du registre (« demande_v2 » → « (v2) »), sinon le meilleur
    candidat selon le sens de la mesure. La référence est la ligne de rôle « référence » la mieux notée.
    """
    lignes = []
    reg = registre
    if "role" in reg.columns:
        reg = reg[reg["role"].astype(str).str.lower().str.contains("production")]
    for r in reg.itertuples():
        cas = _sans_accents(getattr(r, "cas", ""))
        notes = _sans_accents(getattr(r, "notes", ""))
        m = modeles[modeles["cas"].map(_sans_accents).str.contains(cas, regex=False)] if cas and "cas" in modeles.columns \
            else modeles.iloc[0:0]
        roles = m["role"].map(_sans_accents) if "role" in m.columns else pd.Series(dtype=str)
        cand, ref = m[roles.str.startswith("candidat")], m[roles.str.startswith("referen")]
        choix = cand[cand["modele"].map(lambda x: _sans_accents(x) in notes)] if len(cand) else cand
        if choix.empty and len(cand):
            version = str(getattr(r, "nom", "")).rsplit("_", 1)[-1]
            choix = cand[cand["modele"].astype(str).str.contains(f"({version})", regex=False)]
        valides = cand.dropna(subset=["valeur_validation"]) if len(cand) else cand
        if choix.empty and len(valides):
            haut = str(valides["mesure"].iloc[0]).upper() in ("AUC", "F1", "R2")
            choix = valides.sort_values("valeur_validation", ascending=not haut, kind="stable").head(1)
        ref_v = ref.dropna(subset=["valeur_validation"]) if len(ref) else ref
        if len(ref_v):
            haut = str(ref_v["mesure"].iloc[0]).upper() in ("AUC", "F1", "R2")
            ref_v = ref_v.sort_values("valeur_validation", ascending=not haut, kind="stable").head(1)
        c = choix.iloc[0] if len(choix) else None
        lignes.append({
            "nom": getattr(r, "nom", None), "cas": c["cas"] if c is not None else francais(getattr(r, "cas", None)),
            "modele": c["modele"] if c is not None else None, "mesure": c["mesure"] if c is not None else None,
            "valeur": c["valeur_validation"] if c is not None else None,
            "reference": ref_v["modele"].iloc[0] if len(ref_v) else None,
            "valeur_reference": ref_v["valeur_validation"].iloc[0] if len(ref_v) else None,
            "version": getattr(r, "version", None), "appris_le": getattr(r, "appris_le", None),
            "periode": getattr(r, "periode_apprentissage", None), "seuil": getattr(r, "seuil", None),
            "notes": getattr(r, "notes", None)})
    return pd.DataFrame(lignes)


# --- libellés lisibles
# Photos RFM relues sur la base : trimestrielles du 30/06/2023 au 30/09/2025, sans le 31/12/2024 ni le 31/12/2025.
PHOTO_RFM = "30/09/2025"

_MOTS_ACCENTS = {"inadaptee": "inadaptée", "rembourse": "remboursé", "refuse": "refusé", "defectueux": "défectueux", "preparation": "préparation", "Preparation": "Préparation",
            "endommage": "endommagé", "recu": "reçu", "accepte": "accepté", "traite": "traité",
            "annule": "annulé", "rejete": "rejeté", "verifie": "vérifié"}


def texte_lisible(x) -> str:
    """Libellé saisi sans accents (motifs, statuts de retour), corrigé à l'affichage seulement."""
    if x is None or (not isinstance(x, str) and pd.isna(x)):
        return ""
    t = str(x)
    t = re.sub(r"\b([dDlLjJ]) (?=[aeiouhéèAEIOUH])", r"\1'", t)          # « d avis » → « d'avis »
    t = re.sub(r"\bpas a la\b", "pas à la", t)
    t = re.sub(r"\b(\w+)\b", lambda m: _MOTS_ACCENTS.get(m.group(1), m.group(1)), t)
    return t


_VARIABLES = {"recence_j": "Récence (jours sans commande)", "anciennete_j": "Ancienneté (jours)",
              "nb_livraisons": "Nombre de livraisons", "nb_commandes": "Nombre de commandes",
              "montant_reconnu_ttc": "CA reconnu TTC", "segment_rfm": "Segment RFM", "panier_moyen": "Panier moyen",
              "panier_moyen_ttc": "Panier moyen TTC", "taux_retour": "Taux de retour", "nb_retours": "Nombre de retours",
              "nb_avis": "Nombre d'avis", "note_moyenne": "Note moyenne", "nb_retards": "Nombre de retards",
              "taux_retard": "Taux de retard", "frequence": "Fréquence d'achat", "cluster": "Groupe K-means"}


def variable_modele(cle) -> str:
    """Nom de variable du modèle → libellé lisible (repli : soulignés en espaces, _j en jours)."""
    c = str(cle)
    if c in _VARIABLES:
        return _VARIABLES[c]
    c = re.sub(r"_j$", " (jours)", c).replace("_", " ")
    return c[:1].upper() + c[1:]


def dates_fr(x) -> str:
    """Dates ISO écrites dans un libellé → format français (« 2023-06-30 » → « 30/06/2023 »,
    « 2026-12-15 23:37:00 » → « 15/12/2026 à 23 h 37 »)."""
    if x is None or (not isinstance(x, str) and pd.isna(x)):
        return "–"
    t = str(x)
    t = re.sub(r"\b(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?", r"\3/\2/\1 à \4 h \5", t)
    return re.sub(r"\b(\d{4})-(\d{2})-(\d{2})\b", r"\3/\2/\1", t)
