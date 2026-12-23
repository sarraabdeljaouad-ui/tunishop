# -*- coding: utf-8 -*-
"""Contrôle les données de référence de TuniShop. Lecture seule, sans bibliothèque à installer.

    python 01_donnees_reference/controler_donnees.py             contrôle complet
    python 01_donnees_reference/controler_donnees.py --ecrire    recalcule empreintes.csv (après un changement voulu)

Quatre contrôles : fichiers intacts (SHA-256), volumes, clés primaires, clés étrangères.
Code de sortie : 0 si tout est conforme, 1 sinon.
"""
import csv
import hashlib
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
REFERENCE = ICI / "reference"
EMPREINTES = ICI / "empreintes.csv"
SUIVIS = ("reference", "referentiels", "extrait_sale")

# table : (clé primaire, nombre de lignes attendu)
TABLES = {
    "ref_gouvernorats": ("gouvernorat_id", 24), "dim_calendrier": ("date", 1096), "entrepots": ("entrepot_id", 3),
    "transporteurs": ("transporteur_id", 4), "fournisseurs": ("fournisseur_id", 40), "categories": ("categorie_id", 19),
    "produits": ("produit_id", 596), "produits_prix_historique": ("prix_id", 1601), "clients": ("client_id", 16000),
    "campagnes_marketing": ("campagne_id", 152), "coupons": ("code_coupon", 68),
    "marketing_depenses_quotidiennes": ("depense_id", 3427), "commandes": ("commande_id", 66268),
    "lignes_commande": ("ligne_id", 115903), "paiements": ("paiement_id", 64493), "remboursements": ("remboursement_id", 8815),
    "livraisons": ("livraison_id", 61793), "commandes_fournisseurs": ("commande_fournisseur_id", 10370),
    "lignes_commande_fournisseur": ("ligne_cf_id", 11793), "mouvements_stock": ("mouvement_id", 140184),
    "stocks_mensuels": ("inventaire_id", 56562), "avis_clients": ("avis_id", 9314),
}

# table, clé étrangère, table parent (la clé référencée est la clé primaire du parent)
LIENS = [
    ("clients", "gouvernorat_id", "ref_gouvernorats"), ("clients", "campagne_acquisition_id", "campagnes_marketing"),
    ("produits", "categorie_id", "categories"), ("produits", "fournisseur_id", "fournisseurs"),
    ("produits_prix_historique", "produit_id", "produits"), ("entrepots", "gouvernorat_id", "ref_gouvernorats"),
    ("campagnes_marketing", "categorie_ciblee_id", "categories"), ("coupons", "campagne_id", "campagnes_marketing"),
    ("marketing_depenses_quotidiennes", "campagne_id", "campagnes_marketing"), ("commandes", "client_id", "clients"),
    ("commandes", "gouvernorat_livraison_id", "ref_gouvernorats"), ("commandes", "entrepot_id", "entrepots"),
    ("commandes", "campagne_id", "campagnes_marketing"), ("commandes", "code_coupon", "coupons"),
    ("lignes_commande", "commande_id", "commandes"), ("lignes_commande", "produit_id", "produits"),
    ("paiements", "commande_id", "commandes"), ("remboursements", "commande_id", "commandes"),
    ("remboursements", "ligne_id", "lignes_commande"), ("livraisons", "commande_id", "commandes"),
    ("livraisons", "entrepot_id", "entrepots"), ("livraisons", "transporteur_id", "transporteurs"),
    ("livraisons", "gouvernorat_destination_id", "ref_gouvernorats"),
    ("commandes_fournisseurs", "fournisseur_id", "fournisseurs"),
    ("commandes_fournisseurs", "entrepot_id", "entrepots"),
    ("lignes_commande_fournisseur", "commande_fournisseur_id", "commandes_fournisseurs"),
    ("lignes_commande_fournisseur", "produit_id", "produits"), ("mouvements_stock", "produit_id", "produits"),
    ("mouvements_stock", "entrepot_id", "entrepots"), ("stocks_mensuels", "produit_id", "produits"),
    ("stocks_mensuels", "entrepot_id", "entrepots"), ("avis_clients", "commande_id", "commandes"),
    ("avis_clients", "ligne_id", "lignes_commande"), ("avis_clients", "produit_id", "produits"),
    ("avis_clients", "client_id", "clients"), ("ref_gouvernorats", "entrepot_rattachement_id", "entrepots"),
    ("campagnes_marketing", "code_coupon", "coupons"),
]


def fichiers():
    for dossier in SUIVIS:
        yield from sorted(f for f in (ICI / dossier).rglob("*") if f.is_file())


def empreinte(chemin):
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def ecrire():
    with open(EMPREINTES, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["fichier", "octets", "sha256"])
        for c in fichiers():
            w.writerow([c.relative_to(ICI).as_posix(), c.stat().st_size, empreinte(c)])
    print("empreintes.csv écrit.")


def controler():
    erreurs = []

    def bilan(nom, total, ko):
        print(f"{'OK' if not ko else 'KO'}  {nom} : {total - len(ko)} sur {total}")
        erreurs.extend(ko)

    with open(EMPREINTES, encoding="utf-8", newline="") as f:
        attendus = {r["fichier"]: r["sha256"] for r in csv.DictReader(f)}
    presents = {c.relative_to(ICI).as_posix(): c for c in fichiers()}
    ko = [f"fichier absent : {n}" for n in attendus if n not in presents]
    ko += [f"fichier modifié : {n}" for n, h in attendus.items() if n in presents and empreinte(presents[n]) != h]
    bilan("fichiers intacts", len(attendus), ko)
    erreurs.extend(f"fichier non prévu : {n}" for n in presents if n not in attendus)

    cles, colonnes, ko_volume, ko_cle = {}, {}, [], []
    utiles = {}
    for table, champ, _ in LIENS:
        utiles.setdefault(table, []).append(champ)
    for table, (cle, volume) in TABLES.items():
        chemin = REFERENCE / f"{table}.csv"
        if not chemin.exists():
            ko_volume.append(f"{table} : fichier absent")
            ko_cle.append(f"{table} : fichier absent")
            continue
        vus, n = set(), 0
        valeurs = {c: set() for c in utiles.get(table, [])}
        with open(chemin, encoding="utf-8", newline="") as f:
            for ligne in csv.DictReader(f):
                n += 1
                vus.add(ligne[cle])
                for c in valeurs:
                    if ligne[c]:
                        valeurs[c].add(ligne[c])
        if n != volume:
            ko_volume.append(f"{table} : {n} lignes, {volume} attendues")
        if len(vus) != n or "" in vus:
            ko_cle.append(f"{table} : clé {cle} en double ou vide")
        cles[table], colonnes[table] = vus, valeurs
    bilan("volumes", len(TABLES), ko_volume)
    bilan("clés primaires", len(TABLES), ko_cle)
    ko = []
    for table, champ, parent in LIENS:
        orphelins = colonnes.get(table, {}).get(champ, set()) - cles.get(parent, set())
        if table not in cles or orphelins:
            ko.append(f"{table}.{champ} : {len(orphelins)} valeur(s) absente(s) de {parent}")
    bilan("clés étrangères", len(LIENS), ko)

    for e in erreurs:
        print("   -", e)
    print("Données conformes." if not erreurs else f"{len(erreurs)} écart(s).")
    return 1 if erreurs else 0


if __name__ == "__main__":
    if "--ecrire" in sys.argv[1:]:
        ecrire()
    else:
        sys.exit(controler())
