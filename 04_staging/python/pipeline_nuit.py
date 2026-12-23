#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Chaîne de staging : la boutique vers RAW, CLEAN et INTEGRATED.

    TuniShop_OLTP  ->  TuniShop_STG_RAW  ->  TuniShop_STG_CLEAN  ->  TuniShop_STG_INTEGRATED

    python pipeline_nuit.py nuit          seulement les changements captés par le CDC (lancé par le job de 22 h)
    python pipeline_nuit.py tout          rechargement complet, puis position CDC remise à jour
    python pipeline_nuit.py evenements    premier chargement des événements, s'ils n'ont pas été chargés par « tout »
    python pipeline_nuit.py calendrier    recharge seulement le calendrier, jusqu'à dw.dim_date
    python pipeline_nuit.py verifier      volumes et codes de la boutique ; n'écrit rien
    python pipeline_nuit.py controler     compare la boutique et INTEGRATED ; n'écrit rien

Options : --suffixe _TEST vise des bases de test ; --source change la base lue (TuniShop_OLTP par défaut) ;
--rejouer relit tous les changements encore gardés par le CDC (bases de test seulement) ;
--forcer ferme un lot resté ouvert.

RAW reçoit les colonnes en texte. Le nettoyage et l'intégration sont ceux de pipeline_staging.py.
    paiement              une ligne JSON par paiement, avec les codes et l'heure UTC d'une plateforme de paiement
    campagne.code_coupon  absent de la boutique : chaîne vide
    calendrier            lu dans 01_donnees_reference/referentiels/dim_calendrier.csv
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pipeline_staging as ps   # noqa: E402

OLTP = "TuniShop_OLTP"
CALENDRIER = str(ps.RACINE / "01_donnees_reference" / "referentiels" / "dim_calendrier.csv")
TESTS = ps.RACINE / "04_staging" / "tests"
log = logging.getLogger("tunishop")

# table RAW → table de TuniShop_OLTP, clé de tri pour num_ligne_fichier
SOURCES_OLTP = {
    "categories": ("categorie", "categorie_id"),
    "fournisseurs": ("fournisseur", "fournisseur_id"),
    "produits": ("produit", "produit_id"),
    "produits_prix_historique": ("prix_historique", "prix_id"),
    "clients": ("client", "client_id"),
    "entrepots": ("entrepot", "entrepot_id"),
    "transporteurs": ("transporteur", "transporteur_id"),
    "livraisons": ("livraison", "livraison_id"),
    "campagnes_marketing": ("campagne", "campagne_id"),
    "coupons": ("coupon", "code_coupon"),
    "marketing_depenses_quotidiennes": ("depense_marketing", "depense_id"),
    "ref_gouvernorats": ("gouvernorat", "gouvernorat_id"),
    "remboursements": ("remboursement", "remboursement_id"),
    "mouvements_stock": ("mouvement_stock", "mouvement_id"),
    "stocks_mensuels": ("inventaire_mensuel", "inventaire_id"),
    "commandes_fournisseurs": ("commande_fournisseur", "commande_fournisseur_id"),
    "lignes_commande_fournisseur": ("ligne_commande_fournisseur", "ligne_cf_id"),
    "avis_clients": ("avis", "avis_id"),
    "commandes": ("commande", "commande_id"),
    "lignes_commande": ("ligne_commande", "ligne_id"),
    "paiements_api": ("paiement", "paiement_id"),
}
# Les événements ont leurs propres procédures
SOURCES_EVT = {"evenements": ("evenement", "evenement_id")}
SOURCES_TOUTES = {**SOURCES_OLTP, **SOURCES_EVT}

# table INTEGRATED → table RAW dont elle reprend le volume
INTEG_DEPUIS = {
    "geographie": "ref_gouvernorats", "entrepot": "entrepots", "transporteur": "transporteurs", "fournisseur": "fournisseurs",
    "coupon": "coupons", "campagne": "campagnes_marketing", "client_correspondance": "clients", "client": "clients",
    "produit": "produits", "produit_version_prix": "produits_prix_historique", "depense_marketing": "marketing_depenses_quotidiennes",
    "commande": "commandes", "ligne_commande": "lignes_commande", "paiement": "paiements_api", "livraison": "livraisons",
    "remboursement": "remboursements", "avis": "avis_clients", "commande_fournisseur": "commandes_fournisseurs",
    "ligne_commande_fournisseur": "lignes_commande_fournisseur", "mouvement_stock": "mouvements_stock",
    "stock_mensuel": "stocks_mensuels",
}
MODES = {"paiement_a_la_livraison": "COD", "carte_bancaire": "CARD", "portefeuille_mobile": "WALLET",
         "carte_prepayee": "PREPAID_CARD", "virement": "BANK_TRANSFER"}
STATUTS = {"reussi": "SUCCESS", "encaisse": "COLLECTED", "echoue": "FAILED"}
COLONNES_TECHNIQUES = ("id_chargement", "fichier_source", "num_ligne_fichier", "date_chargement")


def en_texte(colonne: str, type_sql: str) -> str:
    """Expression SQL qui rend une colonne de l'OLTP au format texte attendu par RAW."""
    c = f"s.[{colonne}]"
    if type_sql == "date":
        e = f"CONVERT(VARCHAR(10), {c}, 23)"                       # aaaa-mm-jj
    elif type_sql in ("datetime2", "datetime", "smalldatetime"):
        e = f"CONVERT(VARCHAR(19), {c}, 120)"                      # aaaa-mm-jj hh:mm:ss (fractions tronquées)
    elif type_sql == "bit":
        e = f"CASE {c} WHEN 1 THEN 'True' WHEN 0 THEN 'False' END"
    elif type_sql in ("decimal", "numeric", "float", "real", "int", "bigint", "smallint", "tinyint"):
        e = f"CONVERT(VARCHAR(50), {c})"
    elif type_sql.endswith("(max)"):
        e = f"CAST({c} AS NVARCHAR(MAX))"                           # evenement.details : pas de coupure à 4000
    else:
        e = f"CAST({c} AS NVARCHAR(4000))"
    return f"COALESCE({e}, '')"


def colonnes_raw(sql: ps.Sql, table: str) -> list[str]:
    cols = [r[0] for r in sql.exec(
        f"SELECT name FROM [{ps.DB_RAW}].sys.columns WHERE object_id = OBJECT_ID(?) ORDER BY column_id", f"{ps.DB_RAW}.raw.{table}")]
    if not cols:
        raise RuntimeError(f"Table {ps.DB_RAW}.raw.{table} introuvable")
    return [c for c in cols if c not in COLONNES_TECHNIQUES]


def colonnes_oltp(sql: ps.Sql, table: str) -> dict[str, str]:
    return {r[0]: r[1] + ("(max)" if r[2] == -1 else "") for r in sql.exec(
        f"SELECT COLUMN_NAME, DATA_TYPE, CHARACTER_MAXIMUM_LENGTH FROM [{OLTP}].INFORMATION_SCHEMA.COLUMNS "
        f"WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = ?", table)}


def requete(sql: ps.Sql, raw: str, lot: int, depuis: str | None = None, filtre: str = "") -> tuple[str, list[str]]:
    """INSERT … SELECT qui copie une table de l'OLTP (ou, avec depuis, ses changements CDC) dans sa table RAW.
    Renvoie aussi les colonnes RAW sans source."""
    table, cle = SOURCES_TOUTES[raw]
    source = f"{OLTP}.dbo.{table}"
    de = depuis or f"[{OLTP}].dbo.[{table}]"
    if raw == "paiements_api":
        cas_mode = " ".join(f"WHEN '{k}' THEN '{v}'" for k, v in MODES.items())
        cas_statut = " ".join(f"WHEN '{k}' THEN '{v}'" for k, v in STATUTS.items())
        json = f"""(SELECT s.paiement_id AS payment_id, s.commande_id AS order_ref, s.num_tentative AS attempt,
                           CASE s.mode_paiement {cas_mode} END AS method,
                           s.montant_ttc AS [amount.value], 'TND' AS [amount.currency],
                           CASE s.statut_paiement {cas_statut} END AS status,
                           NULLIF(s.code_erreur, '') AS error_code,
                           LEFT(CONVERT(VARCHAR(30), DATEADD(HOUR, -1, s.date_paiement), 126), 19) + 'Z' AS created_at,
                           s.prestataire AS provider, s.reference_transaction AS transaction_ref,
                           CONVERT(VARCHAR(10), s.date_reversement, 23) AS settlement_date
                    FOR JSON PATH, WITHOUT_ARRAY_WRAPPER, INCLUDE_NULL_VALUES)"""
        return (f"INSERT INTO [{ps.DB_RAW}].raw.[paiements_api] (ligne_json, id_chargement, fichier_source, num_ligne_fichier) "
                f"SELECT {json}, {lot}, '{source}', ROW_NUMBER() OVER (ORDER BY s.[{cle}]) FROM {de} s {filtre};"), []
    cols = colonnes_raw(sql, raw)
    types = colonnes_oltp(sql, table)
    sans_source = [c for c in cols if c not in types]
    exprs = [en_texte(c, types[c]) if c in types else "''" for c in cols]
    liste = ", ".join(f"[{c}]" for c in cols)
    return (f"INSERT INTO [{ps.DB_RAW}].raw.[{raw}] ({liste}, id_chargement, fichier_source, num_ligne_fichier) "
            f"SELECT {', '.join(exprs)}, {lot}, '{source}', ROW_NUMBER() OVER (ORDER BY s.[{cle}]) "
            f"FROM {de} s {filtre};"), sans_source


def volumes_oltp(sql: ps.Sql) -> dict[str, int]:
    return {raw: sql.scalaire(f"SELECT COUNT(*) FROM [{OLTP}].dbo.[{t}]") for raw, (t, _) in SOURCES_OLTP.items()}


def verifier_codes(sql: ps.Sql):
    inconnus = sql.exec(
        f"SELECT mode_paiement, statut_paiement, COUNT(*) FROM [{OLTP}].dbo.paiement "
        f"WHERE mode_paiement NOT IN ({', '.join(repr(k) for k in MODES)}) OR statut_paiement NOT IN ({', '.join(repr(k) for k in STATUTS)}) "
        f"GROUP BY mode_paiement, statut_paiement")
    if inconnus:
        raise RuntimeError(f"Codes de paiement sans traduction : {inconnus}")


def attendus_depuis_oltp(vol: dict[str, int]):
    """Remplace les volumes attendus de l'extrait par ceux de la boutique, pour les journaux et le bilan."""
    for raw, n in vol.items():
        ps.ATTENDUS["raw"][raw] = n
        ps.ATTENDUS["clean"]["paiements" if raw == "paiements_api" else raw] = n
    for integ, raw in INTEG_DEPUIS.items():
        ps.ATTENDUS["integ"][integ] = vol[raw]
    attendus_calendrier()


def jours_fichier(chemin: str) -> int:
    with open(chemin, encoding="utf-8-sig") as f:
        return sum(1 for l in f if l.strip()) - 1


def attendus_calendrier(chemin: str = CALENDRIER):
    """Le bilan attend autant de jours que le fichier du calendrier."""
    if os.path.isfile(chemin):
        n = jours_fichier(chemin)
        ps.ATTENDUS["raw"]["dim_calendrier"] = n
        ps.ATTENDUS["clean"]["dim_calendrier"] = n
        ps.ATTENDUS["integ"]["calendrier"] = n


def raw_calendrier(sql: ps.Sql, lot: int, calendrier: str) -> int:
    """raw.dim_calendrier depuis le fichier du référentiel."""
    src = next(s for s in ps.SOURCES if s.table == "dim_calendrier")
    cols = [r[0] for r in sql.exec(
        f"SELECT name FROM [{ps.DB_RAW}].sys.columns WHERE object_id = OBJECT_ID(?) AND name <> 'date_chargement' ORDER BY column_id",
        f"{ps.DB_RAW}.raw.dim_calendrier")]
    df = ps.lire(calendrier, src)
    df["id_chargement"] = lot
    df["fichier_source"] = "referentiels/" + os.path.basename(calendrier)
    sql.exec(f"TRUNCATE TABLE [{ps.DB_RAW}].raw.[dim_calendrier];")
    cur = sql.cnx.cursor(); cur.fast_executemany = True
    cur.executemany(f"INSERT INTO [{ps.DB_RAW}].raw.[dim_calendrier] ({', '.join('[' + c + ']' for c in cols)}) "
                    f"VALUES ({', '.join('?' * len(cols))})", list(df[cols].itertuples(index=False, name=None)))
    sql.exec("EXEC audit.usp_journaliser_tache @id_chargement=?, @couche='STG_RAW', @objet=?, @nb_lus=?, @nb_inseres=?, @nb_rejetes=0",
             lot, "raw.dim_calendrier", len(df), len(df))
    sql.cnx.commit()
    return len(df)


def verifier_calendrier_complet(sql: ps.Sql, calendrier: str):
    """Refuse un fichier plus court que le calendrier déjà en CLEAN : en mode « marquer », les jours absents
    seraient marqués supprimés et dw.dim_date repasserait en « hors_referentiel »."""
    en_clean = sql.scalaire(f"SELECT COUNT(*) FROM [{ps.DB_CLEAN}].clean.v_dim_calendrier") or 0
    n = jours_fichier(calendrier)
    if n < en_clean:
        raise SystemExit(f"{calendrier} : {n} jours, mais {en_clean} dans clean.dim_calendrier. "
                         f"Utiliser le calendrier du dépôt : --calendrier \"{CALENDRIER}\"")


def charger_calendrier(sql: ps.Sql, calendrier: str, forcer: bool = False) -> int:
    """Recharge seulement le calendrier. RAW → CLEAN → INTEGRATED (mode « ignorer » : aucun jour existant n'est
    marqué supprimé), puis dw.usp_charger_dim_date. Ne touche ni aux autres tables ni aux positions CDC."""
    lot = ps.ouvrir_lot(sql, f"Calendrier de référence {os.path.basename(calendrier)}", forcer)
    log.info("=== Calendrier seul, lot %s, %s", lot, calendrier)
    objet = "raw.dim_calendrier"
    try:
        n = raw_calendrier(sql, lot, calendrier)
        log.info("  %-34s %9d lignes", objet, n)
        for objet, proc, base in (("clean.dim_calendrier", "clean.usp_charger_dim_calendrier", ps.DB_CLEAN),
                                  ("integ.calendrier", "integ.usp_integrer_calendrier", ps.DB_INTEG)):
            sql.exec(f"EXEC [{base}].{proc} @id_chargement = ?, @mode_suppression = 'ignorer'", lot); sql.cnx.commit()
            _, ins, maj, sup, _ = ps.tache(sql, lot, objet)
            log.info("  %-34s ajout %5d  modif %5d  suppr %3d", objet, ins, maj, sup)
        actifs = sql.scalaire(f"SELECT COUNT(*) FROM [{ps.DB_INTEG}].integ.v_calendrier")
        if actifs != n:
            raise RuntimeError(f"integ.v_calendrier : {actifs} jours actifs, {n} dans le fichier")
        sql.exec("EXEC audit.usp_fermer_lot @id_chargement = ?", lot); sql.cnx.commit()
        if sql.scalaire("SELECT DB_ID(?)", ps.DB_DWH) is None:
            log.info("%s absente : la dimension date n'est pas rechargée", ps.DB_DWH)
            return lot
        objet = "dw.usp_charger_dim_date"
        sql.exec(f"EXEC [{ps.DB_DWH}].dw.usp_charger_dim_date @id_chargement = ?", lot); sql.cnx.commit()
        _, ins, maj, sup, _ = ps.tache(sql, lot, "dw.dim_date")
        log.info("  %-34s ajout %5d  modif %5d", "dw.dim_date", ins, maj)
        for a, p, j in sql.exec(f"SELECT annee, periode_commerciale, COUNT(*) FROM [{ps.DB_DWH}].dw.dim_date "
                                f"WHERE annee = 2027 GROUP BY annee, periode_commerciale ORDER BY MIN([date])"):
            log.info("    %s  %-18s %4d jours", a, p, j)
        log.info("Statut du lot : %s", sql.scalaire("SELECT statut FROM audit.execution_lot WHERE id_chargement = ?", lot))
        return lot
    except Exception as e:
        ps.erreur(sql, lot, objet, e)
        raise


def etape_raw_oltp(sql: ps.Sql, calendrier: str, forcer: bool = False) -> int:
    t0 = time.time()
    verifier_codes(sql)
    vol = volumes_oltp(sql)
    attendus_depuis_oltp(vol)
    lot = ps.ouvrir_lot(sql, f"Chargement complet depuis {OLTP}", forcer)
    log.info("=== STG_RAW depuis %s, lot %s", OLTP, lot)
    objet = "raw"
    try:
        for raw in SOURCES_OLTP:
            objet = f"raw.{raw}"
            insert, sans_source = requete(sql, raw, lot)
            sql.exec(f"TRUNCATE TABLE [{ps.DB_RAW}].raw.[{raw}];")
            sql.exec(insert)
            sql.cnx.commit()
            en_base = sql.scalaire(f"SELECT COUNT(*) FROM [{ps.DB_RAW}].raw.[{raw}] WHERE id_chargement = ?", lot)
            if en_base != vol[raw]:
                raise RuntimeError(f"{objet} : {vol[raw]} lignes dans l'OLTP, {en_base} dans RAW")
            if raw == "paiements_api":
                vides = sql.scalaire(f"SELECT COUNT(*) FROM [{ps.DB_RAW}].raw.paiements_api WHERE id_chargement = ? "
                                     "AND (JSON_VALUE(ligne_json, '$.method') IS NULL OR JSON_VALUE(ligne_json, '$.status') IS NULL)", lot)
                if vides:
                    raise RuntimeError(f"{vides} paiements sans code traduit")
            sql.exec("EXEC audit.usp_journaliser_tache @id_chargement=?, @couche='STG_RAW', @objet=?, @nb_lus=?, @nb_inseres=?, @nb_rejetes=0",
                     lot, objet, vol[raw], en_base)
            sql.cnx.commit()
            note = f"  colonnes absentes de la boutique : {', '.join(sans_source)}" if sans_source else ""
            log.info("  %-38s %9d lignes%s", objet, en_base, note)

        # Calendrier : lu dans un fichier
        objet = "raw.dim_calendrier"
        n_cal = raw_calendrier(sql, lot, calendrier)
        log.info("  %-38s %9d lignes  (fichier du référentiel)", objet, n_cal)
        log.info("STG_RAW chargé en %.1f s", time.time() - t0)
        return lot
    except Exception as e:
        ps.erreur(sql, lot, objet, e)
        raise


# ---------------------------------------------------------------- chargement incrémental par le CDC
def lsn_hex(b: bytes) -> str:
    return "0x" + bytes(b).hex().upper()


def oltp_valeur(sql: ps.Sql, requete_sql: str):
    """Exécute une requête dans le contexte de TuniShop_OLTP (fonctions sys.fn_cdc_*) et renvoie la 1re valeur."""
    r = sql.exec(f"EXEC [{OLTP}].sys.sp_executesql N'{requete_sql.replace(chr(39), chr(39) * 2)}'")
    return r[0][0] if r else None


def etape_raw_cdc(sql: ps.Sql, forcer: bool = False, avec_evenements: bool = False, rejouer: bool = False):
    """RAW ne reçoit que les lignes insérées ou modifiées depuis la dernière nuit ; les suppressions sont rendues à part."""
    t0 = time.time()
    verifier_codes(sql)
    vol = volumes_oltp(sql)
    attendus_depuis_oltp(vol)
    jusqua = oltp_valeur(sql, "SELECT sys.fn_cdc_get_max_lsn()")
    if jusqua is None:
        raise RuntimeError("Aucun LSN capté : CDC inactif sur TuniShop_OLTP, ou travail de capture arrêté")
    positions = {r[0]: r[1] for r in sql.exec("SELECT capture_instance, dernier_lsn FROM audit.cdc_position")}
    if rejouer:                                            # repart du plus ancien changement encore gardé
        positions = {k: None for k in positions}
    if len(positions) < len(SOURCES_OLTP):
        raise RuntimeError("audit.cdc_position incomplète : lancer « pipeline_staging.py deployer »")
    lot = ps.ouvrir_lot(sql, f"Chargement incrémental (CDC) depuis {OLTP} jusqu'au LSN {lsn_hex(jusqua)}", forcer)
    log.info("=== STG_RAW depuis le CDC de %s, lot %s, jusqu'au LSN %s", OLTP, lot, lsn_hex(jusqua))
    suppressions: dict[str, list[str]] = {}
    objet = "raw"
    try:
        sources = dict(SOURCES_TOUTES if avec_evenements else SOURCES_OLTP)
        for raw in list(sources) + ["dim_calendrier"]:                 # RAW ne garde que les changements de la nuit
            sql.exec(f"TRUNCATE TABLE [{ps.DB_RAW}].raw.[{raw}];")
        sql.cnx.commit()
        for raw, (table, cle) in sources.items():
            objet = f"raw.{raw}"
            instance = f"dbo_{table}"
            minimum = oltp_valeur(sql, f"SELECT sys.fn_cdc_get_min_lsn('{instance}')")
            if minimum is None or bytes(minimum) == bytes(10):
                raise RuntimeError(f"Instance de capture {instance} introuvable")
            dernier = positions.get(instance)
            depuis = minimum if dernier is None else oltp_valeur(sql, f"SELECT sys.fn_cdc_increment_lsn({lsn_hex(dernier)})")
            if bytes(depuis) < bytes(minimum):
                raise RuntimeError(f"{instance} : changements purgés depuis la dernière nuit (rétention dépassée). "
                                   "Rechargement complet nécessaire : pipeline_nuit.py tout")
            if bytes(depuis) > bytes(jusqua):
                n_ecrits, n_supp = 0, 0
            else:
                fonction = f"[{OLTP}].cdc.fn_cdc_get_net_changes_{instance}({lsn_hex(depuis)}, {lsn_hex(jusqua)}, 'all')"
                insert, _ = requete(sql, raw, lot, depuis=fonction, filtre="WHERE s.__$operation IN (2, 4)")
                sql.exec(insert); sql.cnx.commit()
                n_ecrits = sql.scalaire(f"SELECT COUNT(*) FROM [{ps.DB_RAW}].raw.[{raw}] WHERE id_chargement = ?", lot)
                cles = [str(r[0]) for r in sql.exec(f"SELECT [{cle}] FROM {fonction} WHERE __$operation = 1")]
                n_supp = len(cles)
                if cles:
                    suppressions[raw] = cles
            sql.exec("EXEC audit.usp_journaliser_tache @id_chargement=?, @couche='STG_RAW', @objet=?, @nb_lus=?, @nb_inseres=?, "
                     "@nb_supprimes=?, @nb_rejetes=0", lot, objet, n_ecrits + n_supp, n_ecrits, n_supp)
            sql.cnx.commit()
            log.info("  %-38s %7d insérées ou modifiées  %5d supprimées", objet, n_ecrits, n_supp)
        log.info("STG_RAW (CDC) chargé en %.1f s", time.time() - t0)
        return lot, jusqua, suppressions
    except Exception as e:
        ps.erreur(sql, lot, objet, e)
        raise


def marquer_suppressions(sql: ps.Sql, lot: int, suppressions: dict[str, list[str]]):
    """Une ligne supprimée dans l'OLTP est marquée est_supprime = 1 dans CLEAN, comme le mode « marquer ».
    INTEGRATED (mode marquer) puis le DWH la marquent à leur tour."""
    for raw, cles in suppressions.items():
        table_clean = "paiements" if raw == "paiements_api" else raw
        cle = SOURCES_TOUTES[raw][1]
        n = 0
        for i in range(0, len(cles), 500):
            paquet = cles[i:i + 500]
            n += sql.nombre(
                f"UPDATE [{ps.DB_CLEAN}].clean.[{table_clean}] SET est_supprime = 1, id_chargement = ?, date_traitement = SYSDATETIME() "
                f"WHERE est_supprime = 0 AND [{cle}] IN ({', '.join('?' * len(paquet))})", lot, *paquet)
        sql.exec("EXEC audit.usp_journaliser_tache @id_chargement=?, @couche='STG_CLEAN', @objet=?, @nb_lus=?, @nb_supprimes=?, @nb_rejetes=0",
                 lot, f"clean.{table_clean} (suppressions CDC)", len(cles), n)
        sql.cnx.commit()
        log.info("  clean.%-32s %5d lignes marquées supprimées (CDC)", table_clean, n)


def avancer_positions(sql: ps.Sql, lot: int, jusqua: bytes, avec_evenements: bool):
    # Seules les tables lues avancent : sinon, les événements captés entre deux nuits seraient perdus.
    condition = "" if avec_evenements else " WHERE capture_instance <> N'dbo_evenement'"
    sql.exec("UPDATE audit.cdc_position SET dernier_lsn = ?, id_chargement = ?, date_maj = SYSDATETIME()" + condition, jusqua, lot)
    sql.cnx.commit()
    log.info("Position CDC avancée au LSN %s (lot %s)%s", lsn_hex(jusqua), lot, "" if avec_evenements else ", sauf dbo_evenement")


# ---------------------------------------------------------------- les événements
def evenements_charges(sql: ps.Sql) -> bool:
    """Tant que le premier chargement n'est pas fait, la nuit ne lit pas les événements et leur position ne bouge pas."""
    return bool(sql.scalaire(f"SELECT COUNT(*) FROM [{ps.DB_CLEAN}].clean.evenements"))


def raw_evenements_complet(sql: ps.Sql, lot: int) -> int:
    t0 = time.time()
    attendu = sql.scalaire(f"SELECT COUNT(*) FROM [{OLTP}].dbo.evenement")
    insert, _ = requete(sql, "evenements", lot)
    sql.exec(f"TRUNCATE TABLE [{ps.DB_RAW}].raw.[evenements];")
    sql.exec(insert); sql.cnx.commit()
    n = sql.scalaire(f"SELECT COUNT(*) FROM [{ps.DB_RAW}].raw.evenements WHERE id_chargement = ?", lot)
    if n != attendu:
        raise RuntimeError(f"raw.evenements : {attendu} lignes dans l'OLTP, {n} dans RAW")
    sql.exec("EXEC audit.usp_journaliser_tache @id_chargement=?, @couche='STG_RAW', @objet=?, @nb_lus=?, @nb_inseres=?, @nb_rejetes=0",
             lot, "raw.evenements", attendu, n)
    sql.cnx.commit()
    log.info("  %-38s %9d lignes  (%.1f s)", "raw.evenements", n, time.time() - t0)
    return n


def clean_evenements(sql: ps.Sql, lot: int, mode: str):
    t0 = time.time()
    try:
        sql.exec(f"EXEC [{ps.DB_CLEAN}].clean.usp_charger_evenements @id_chargement = ?, @mode_suppression = ?", lot, mode); sql.cnx.commit()
    except Exception as e:
        ps.erreur(sql, lot, "clean.usp_charger_evenements", e)
        raise SystemExit(f"Échec de clean.usp_charger_evenements : {e}")
    _, ins, maj, sup, rej = ps.tache(sql, lot, "clean.evenements")
    n = sql.scalaire(f"SELECT COUNT(*) FROM [{ps.DB_CLEAN}].clean.v_evenements")
    log.info("  %-34s %9d %8d %8d %8d %8d  (%.1f s)", "clean.evenements", n, ins, maj, sup, rej, time.time() - t0)


def integ_evenements(sql: ps.Sql, lot: int, mode: str = "marquer"):
    t0 = time.time()
    try:
        sql.exec(f"EXEC [{ps.DB_INTEG}].integ.usp_integrer_evenement @id_chargement = ?, @mode_suppression = ?", lot, mode); sql.cnx.commit()
    except Exception as e:
        ps.erreur(sql, lot, "integ.usp_integrer_evenement", e)
        raise SystemExit(f"Échec de integ.usp_integrer_evenement : {e}")
    _, ins, maj, sup, _ = ps.tache(sql, lot, "integ.evenement")
    n = sql.scalaire(f"SELECT COUNT(*) FROM [{ps.DB_INTEG}].integ.v_evenement")
    log.info("  %-34s %9d %8d %8d %8d  (%.1f s)", "integ.evenement", n, ins, maj, sup, time.time() - t0)


def attendus_evenements(sql: ps.Sql, couche: str):
    """Ajoute les événements aux volumes contrôlés par le bilan (lignes actives = lignes de l'OLTP)."""
    n = sql.scalaire(f"SELECT COUNT(*) FROM [{OLTP}].dbo.evenement")
    ps.ATTENDUS[couche]["evenements" if couche == "clean" else "evenement"] = n


def charger_evenements_complet(sql: ps.Sql, forcer: bool = False) -> int:
    """Premier chargement (ou rechargement) complet des événements, dans un lot à part. La position CDC de dbo_evenement
    ne bouge pas : la nuit suivante relit les changements depuis cette position, et les MERGE absorbent ce qui est déjà là."""
    attendus_depuis_oltp(volumes_oltp(sql))
    lot = ps.ouvrir_lot(sql, f"Chargement complet des événements depuis {OLTP}", forcer)
    log.info("=== Événements, chargement complet, lot %s", lot)
    try:
        raw_evenements_complet(sql, lot)
    except Exception as e:
        ps.erreur(sql, lot, "raw.evenements", e)
        raise
    log.info("  %-34s %9s %8s %8s %8s %8s", "table", "actives", "ajout", "modif", "suppr", "rejets")
    clean_evenements(sql, lot, "marquer")
    integ_evenements(sql, lot, "marquer")
    for couche in ("clean", "integ"):
        attendus_evenements(sql, couche)
    ps.bilan(sql, lot, fermer=True)
    return lot

def position_actuelle(sql: ps.Sql) -> bytes | None:
    """Dernier changement capté par le CDC, ou None si le CDC n'est pas actif sur la base lue."""
    if not sql.scalaire("SELECT CONVERT(INT, is_cdc_enabled) FROM sys.databases WHERE name = ?", OLTP):
        return None
    return oltp_valeur(sql, "SELECT sys.fn_cdc_get_max_lsn()")


def controler(sql: ps.Sql) -> int:
    """Lecture seule : joue tests/controle_volumes.sql et affiche le verdict."""
    texte = ps.adapter((TESTS / "controle_volumes.sql").read_text(encoding="utf-8-sig")).replace("TuniShop_OLTP.", f"{OLTP}.")
    lots = [b for b in ps.re.split(r"^\s*GO\s*$", texte, flags=ps.re.M) if b.strip()]
    ecarts = -1
    for lot in lots:
        cur = sql.cnx.cursor()
        cur.execute(lot)
        while True:
            if cur.description:
                noms = [c[0] for c in cur.description]
                lignes = cur.fetchall()
                if "statut" in noms:
                    ecarts = 0
                    for r in lignes:
                        ecarts += r[-1] != "OK"
                        log.info("  %-34s %16s %16s  %s", *[str(x) for x in r])
            if not cur.nextset():
                break
    log.info("=== %s", "STAGING CONFORME A LA BOUTIQUE" if ecarts == 0 else f"{ecarts} ECART(S)")
    return 0 if ecarts == 0 else 1


def verifier(sql: ps.Sql):
    """Lecture seule : volumes de l'OLTP, codes de paiement, colonnes RAW sans source. N'écrit rien."""
    verifier_codes(sql)
    log.info("Codes de paiement : tous traduits")
    for raw, n in volumes_oltp(sql).items():
        sans = [] if raw == "paiements_api" else [c for c in colonnes_raw(sql, raw) if c not in colonnes_oltp(sql, SOURCES_OLTP[raw][0])]
        log.info("  %-34s %9d lignes  %s", f"{SOURCES_OLTP[raw][0]} → raw.{raw}", n, f"sans source : {', '.join(sans)}" if sans else "")


def main(argv=None) -> int:
    global OLTP
    p = argparse.ArgumentParser(description="TuniShop : de la boutique au staging intégré")
    p.add_argument("commande", choices=["nuit", "tout", "evenements", "calendrier", "verifier", "controler"])
    p.add_argument("--suffixe", default="", help="suffixe des bases écrites, par exemple _TEST")
    p.add_argument("--source", default=OLTP, choices=["TuniShop_OLTP", "TuniShop_OLTP_TEST"], help="base de la boutique à lire")
    p.add_argument("--calendrier", default=CALENDRIER, help="fichier du calendrier de référence")
    p.add_argument("--rejouer", action="store_true", help="nuit : relire tous les changements gardés par le CDC (avec --suffixe)")
    p.add_argument("--forcer", action="store_true", help="fermer un lot resté ouvert avant d'en ouvrir un nouveau")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
    ps.configurer(a.suffixe)
    OLTP = a.source
    if a.rejouer:
        ps.exiger_suffixe("--rejouer")
    if OLTP != "TuniShop_OLTP" and not a.suffixe and a.commande not in ("verifier", "controler"):
        raise SystemExit("La base d'essai de la boutique ne peut pas alimenter les bases de la chaîne réelle. Ajouter --suffixe _TEST.")
    log.info("Lecture : %s. Écriture : %s, %s, %s, %s", OLTP, ps.DB_RAW, ps.DB_CLEAN, ps.DB_INTEG, ps.DB_ADMIN)
    sql = ps.Sql()

    if a.commande == "verifier":
        verifier(sql)
        return 0
    if a.commande == "controler":
        return controler(sql)
    if a.commande == "evenements":
        print(charger_evenements_complet(sql, a.forcer))
        return 0
    if a.commande == "nuit":
        avec_evt = evenements_charges(sql)
        if not avec_evt:
            log.info("Événements non lus cette nuit : lancer d'abord « pipeline_nuit.py evenements »")
        lot, jusqua, suppressions = etape_raw_cdc(sql, a.forcer, avec_evt, a.rejouer)
        ps.etape_clean(sql, lot, "ignorer")         # RAW ne contient que les changements : rien n'est « disparu »
        if avec_evt:
            attendus_evenements(sql, "clean")
            clean_evenements(sql, lot, "ignorer")
        marquer_suppressions(sql, lot, suppressions)
        ps.etape_integ(sql, lot, "marquer")         # INTEGRATED relit tout CLEAN : les lignes marquées disparaissent
        if avec_evt:
            integ_evenements(sql, lot, "marquer")
            attendus_evenements(sql, "integ")
        ps.bilan(sql, lot, fermer=True)
        avancer_positions(sql, lot, jusqua, avec_evt)
        print(lot)
        return 0

    if not os.path.isfile(a.calendrier):
        raise SystemExit(f"Calendrier introuvable : {a.calendrier}")
    verifier_calendrier_complet(sql, a.calendrier)
    attendus_calendrier(a.calendrier)
    if a.commande == "calendrier":
        print(charger_calendrier(sql, a.calendrier, a.forcer))
        return 0
    depart = position_actuelle(sql)                 # notée avant la lecture : ce qui arrive ensuite sera relu la nuit suivante
    lot = etape_raw_oltp(sql, a.calendrier, a.forcer)
    try:
        raw_evenements_complet(sql, lot)
    except Exception as e:
        ps.erreur(sql, lot, "raw.evenements", e)
        raise
    ps.etape_clean(sql, lot, "marquer")
    attendus_evenements(sql, "clean")
    clean_evenements(sql, lot, "marquer")
    ps.etape_integ(sql, lot, "marquer")
    integ_evenements(sql, lot, "marquer")
    attendus_evenements(sql, "integ")
    ps.bilan(sql, lot, fermer=True)
    if depart is None:
        log.info("CDC inactif sur %s : position non enregistrée", OLTP)
    else:
        avancer_positions(sql, lot, depart, True)
    print(lot)
    return 0


if __name__ == "__main__":
    sys.exit(main())
