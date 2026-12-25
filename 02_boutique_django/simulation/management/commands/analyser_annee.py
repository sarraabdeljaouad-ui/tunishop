"""
L'analyse de l'année simulée, en deux parties.

Partie 1, le contrôle de passage : chaque répartition de 2026
à moins de 3 points de 2025, et le volume à 5 % près de la cible de l'année.
Partie 2, l'analyse descriptive : ce que les données racontent, mois par mois et jour par jour.

Les deux années sont comparées sur la même fenêtre : du 1er janvier au 31 décembre.
Les statuts finaux, les retours et les avis ne sont comparés que sur les commandes passées
jusqu'au 30 novembre : une commande de fin décembre n'a pas encore eu le temps d'être livrée,
retournée ou notée.

Lecture seule. Écrit des fichiers CSV (séparateur « ; », virgule décimale, pour Excel)
et un résumé texte dans le dossier choisi.

    python manage.py analyser_annee
    python manage.py analyser_annee --dossier ..\\03_simulation\\analyse_2026
"""
import csv
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db.models import Count, Sum

from achats.models import CommandeFournisseur
from clients.models import Client
from commandes.models import Commande, LigneCommande, Paiement
from logistique.models import Livraison
from marketing.models import DepenseMarketing
from sav.models import Avis, Remboursement
from simulation import calendrier as K
from simulation.models import Jour
from stocks.models import InventaireMensuel

ANNEES = (2025, 2026)
JOUR_FIN, MOIS_FIN = K.FIN.day, K.FIN.month # fenêtre du 01/01 au 31/12
MATURITE = (11, 30)                          # statuts, retours, avis : commandes jusqu'au 30/11
SEUIL_POINTS = 3.0
CIBLE_VOLUME, TOLERANCE_VOLUME = K.TOTAL_CIBLE, 0.05
MODES_EN_LIGNE = {"carte_bancaire", "carte_prepayee", "portefeuille_mobile"}
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def fenetre(annee, mois=MOIS_FIN, jour=JOUR_FIN):
    return datetime(annee, 1, 1), datetime.combine(date(annee, mois, jour), time(23, 59, 59))


def pct(n, total):
    return 100.0 * n / total if total else 0.0


def nombre(x, decimales=1):
    """Pour Excel en français : virgule décimale."""
    if x is None:
        return ""
    if isinstance(x, (int,)) and not isinstance(x, bool):
        return str(x)
    return f"{float(x):.{decimales}f}".replace(".", ",")


class Command(BaseCommand):
    help = "Analyse de l'année simulée : contrôle de passage et analyse descriptive, 2026 contre 2025."

    def add_arguments(self, parser):
        parser.add_argument("--dossier", default=str(Path("..") / "03_simulation" / "analyse_2026"))

    # ------------------------------------------------------------------ lecture
    def charger(self, annee):
        debut, fin = fenetre(annee)
        lignes = list(Commande.objects.filter(date_commande__range=(debut, fin)).values_list(
            "commande_id", "date_commande", "canal", "appareil", "mode_paiement", "statut_commande",
            "coupon_id", "est_premiere_commande", "nb_articles", "montant_total_ttc", "client_id",
            "gouvernorat_livraison__gouvernorat", "campagne_id", "client__type_client", "motif_annulation"))
        cles = ["id", "date", "canal", "appareil", "mode", "statut", "coupon", "premiere", "articles", "montant",
                "client", "gouvernorat", "campagne", "type_client", "motif"]
        return [dict(zip(cles, l)) for l in lignes]

    # ------------------------------------------------------------------ partie 1
    def repartition(self, nom, valeurs_par_annee, lignes_sortie, verdicts):
        totaux = {a: sum(v.values()) for a, v in valeurs_par_annee.items()}
        modalites = sorted(set().union(*[set(v) for v in valeurs_par_annee.values()]), key=str)
        pire = 0.0
        for m in modalites:
            p = {a: pct(valeurs_par_annee[a].get(m, 0), totaux[a]) for a in ANNEES}
            ecart = p[2026] - p[2025]
            pire = max(pire, abs(ecart))
            lignes_sortie.append([nom, m, nombre(p[2025]), nombre(p[2026]), nombre(ecart),
                                  "OK" if abs(ecart) < SEUIL_POINTS else "ÉCART"])
        verdicts.append((nom, pire, pire < SEUIL_POINTS))

    def taux(self, nom, valeurs, lignes_sortie, verdicts):
        """valeurs : {annee: (numérateur, dénominateur)}"""
        p = {a: pct(*valeurs[a]) for a in ANNEES}
        ecart = p[2026] - p[2025]
        lignes_sortie.append([nom, "taux", nombre(p[2025]), nombre(p[2026]), nombre(ecart),
                              "OK" if abs(ecart) < SEUIL_POINTS else "ÉCART"])
        verdicts.append((nom, abs(ecart), abs(ecart) < SEUIL_POINTS))

    def partie1(self, cmd, dossier):
        sortie, verdicts, infos = [], [], []
        mature = {a: [c for c in cmd[a] if c["date"] <= fenetre(a, *MATURITE)[1]] for a in ANNEES}

        for nom, cle in [("Mode de paiement", "mode"), ("Canal", "canal"), ("Appareil", "appareil"),
                         ("Type de client", "type_client"), ("Gouvernorat de livraison", "gouvernorat")]:
            self.repartition(nom, {a: Counter(c[cle] for c in cmd[a]) for a in ANNEES}, sortie, verdicts)
        self.repartition("Statut final (commandes jusqu'au 30/11)",
                         {a: Counter(c["statut"] for c in mature[a]) for a in ANNEES}, sortie, verdicts)
        self.repartition("Heure de commande", {a: Counter(f"{c['date'].hour:02d} h" for c in cmd[a]) for a in ANNEES},
                         sortie, verdicts)
        self.repartition("Jour de la semaine", {a: Counter(JOURS[c["date"].weekday()] for c in cmd[a]) for a in ANNEES},
                         sortie, verdicts)
        self.repartition("Articles par commande",
                         {a: Counter(str(min(c["articles"], 6)) + ("+" if c["articles"] >= 6 else "") for c in cmd[a])
                          for a in ANNEES}, sortie, verdicts)

        transporteurs, rayons = {}, {}
        for a in ANNEES:
            debut, fin = fenetre(a)
            transporteurs[a] = Counter(dict(Livraison.objects.filter(commande__date_commande__range=(debut, fin))
                                            .values_list("transporteur__nom_transporteur").annotate(n=Count("pk"))
                                            .values_list("transporteur__nom_transporteur", "n")))
            rayons[a] = Counter(dict(LigneCommande.objects.filter(commande__date_commande__range=(debut, fin))
                                     .exclude(commande__statut_commande="paiement_echoue")
                                     .values_list("produit__categorie__categorie").annotate(q=Sum("quantite"))
                                     .values_list("produit__categorie__categorie", "q")))
        self.repartition("Transporteur", transporteurs, sortie, verdicts)
        self.repartition("Rayon (articles vendus)", rayons, sortie, verdicts)

        echec, coupon, premiere = {}, {}, {}
        for a in ANNEES:
            debut, fin = fenetre(a)
            essais = Paiement.objects.filter(commande__date_commande__range=(debut, fin), num_tentative=1,
                                             mode_paiement__in=MODES_EN_LIGNE)
            echec[a] = (essais.filter(statut_paiement="echoue").count(), essais.count())
            coupon[a] = (sum(1 for c in cmd[a] if c["coupon"]), len(cmd[a]))
            premiere[a] = (sum(1 for c in cmd[a] if c["premiere"]), len(cmd[a]))
        self.taux("Échec du paiement en ligne au premier essai", echec, sortie, verdicts)
        self.taux("Commandes avec coupon", coupon, sortie, verdicts)
        self.taux("Premières commandes", premiere, sortie, verdicts)

        # volume, panier, clients : informations et critère de volume
        n26 = len(cmd[2026])
        volume_ok = abs(n26 - CIBLE_VOLUME) <= CIBLE_VOLUME * TOLERANCE_VOLUME
        for a in ANNEES:
            valides = [c for c in cmd[a] if c["statut"] != "paiement_echoue"]
            infos.append([a, len(cmd[a]), len(valides),
                          nombre(sum(c["montant"] for c in valides) / len(valides) if valides else 0, 3),
                          nombre(sum(c["articles"] for c in valides) / len(valides) if valides else 0, 2),
                          len({c["client"] for c in valides}),
                          Client.objects.filter(date_inscription__range=fenetre(a)).count()])

        self.ecrire(dossier / "1_controle_repartitions.csv",
                    ["dimension", "modalite", "pct_2025", "pct_2026", "ecart_points", "verdict"], sortie)
        self.ecrire(dossier / "1_controle_volumes.csv",
                    ["annee", "commandes", "commandes_hors_paiement_echoue", "panier_moyen_ttc",
                     "articles_par_commande", "clients_actifs", "inscriptions"], infos)
        return verdicts, n26, volume_ok

    # ------------------------------------------------------------------ partie 2
    def partie2(self, cmd, dossier):
        mois = []
        for a in ANNEES:
            debut, fin = fenetre(a)
            par_mois = defaultdict(lambda: Counter())
            for c in cmd[a]:
                m = c["date"].month
                par_mois[m]["commandes"] += 1
                if c["statut"] not in ("paiement_echoue", "annulee"):
                    par_mois[m]["commandes_valides"] += 1
                    par_mois[m]["ca_ttc"] += float(c["montant"])
                if c["premiere"] and c["statut"] != "paiement_echoue":
                    par_mois[m]["nouveaux_clients"] += 1
                if c["campagne"] and c["statut"] != "paiement_echoue":
                    par_mois[m]["commandes_campagne"] += 1
                if c["motif"] == "rupture_stock":
                    par_mois[m]["ruptures"] += 1
            for m, n in (Client.objects.filter(date_inscription__range=(debut, fin))
                         .values_list("date_inscription__month").annotate(n=Count("pk"))
                         .values_list("date_inscription__month", "n")):
                par_mois[m]["inscriptions"] += n
            for d_prevue, d_reelle in (Livraison.objects.filter(date_livraison_reelle__range=(debut, fin))
                                       .values_list("date_livraison_prevue", "date_livraison_reelle")):
                par_mois[d_reelle.month]["livraisons"] += 1
                par_mois[d_reelle.month]["livraisons_en_retard"] += d_reelle.date() > d_prevue
            for m, n in (Remboursement.objects.filter(type_remboursement="retour", date_demande__range=(debut, fin))
                         .values_list("date_demande__month").annotate(n=Count("pk"))
                         .values_list("date_demande__month", "n")):
                par_mois[m]["retours"] += n
            for d, note in Avis.objects.filter(date_avis__range=(debut, fin)).values_list("date_avis", "note"):
                par_mois[d.month]["avis"] += 1
                par_mois[d.month]["somme_notes"] += note
            for d, dep, ca in (DepenseMarketing.objects.filter(date__range=(debut.date(), fin.date()))
                               .values_list("date", "depense_ht", "ca_attribue_ttc")):
                par_mois[d.month]["depense_marketing_ht"] += float(dep)
                par_mois[d.month]["ca_attribue_ttc"] += float(ca)
            for d, mt in (CommandeFournisseur.objects.filter(date_commande__range=(debut, fin))
                          .values_list("date_commande", "montant_total_ht")):
                par_mois[d.month]["achats_fournisseurs_ht"] += float(mt)
            for d, val, zero in (InventaireMensuel.objects.filter(date_inventaire__range=(debut.date(), fin.date()))
                                 .values_list("date_inventaire").annotate(v=Sum("valeur_stock_ht"), z=Count("pk"))
                                 .values_list("date_inventaire", "v", "z")):
                par_mois[d.month]["valeur_stock_ht"] = float(val)
            for d, zero in (InventaireMensuel.objects.filter(date_inventaire__range=(debut.date(), fin.date()),
                                                             stock_fin_mois=0, produit__statut_produit="actif")
                            .values_list("date_inventaire").annotate(z=Count("pk")).values_list("date_inventaire", "z")):
                par_mois[d.month]["couples_a_zero"] = zero
            if a == 2026:
                for j in Jour.objects.exclude(execution__statut="annulee").filter(jour__year=2026):
                    par_mois[j.jour.month]["achats_impossibles"] += j.impossibles or 0
            for m in range(1, 13):
                x = par_mois.get(m)
                if not x:
                    continue
                mois.append([a, m, x["commandes"], x["commandes_valides"], nombre(x["ca_ttc"], 0),
                             nombre(x["ca_ttc"] / x["commandes_valides"] if x["commandes_valides"] else 0, 1),
                             x["nouveaux_clients"], x["inscriptions"],
                             nombre(pct(x["commandes_campagne"], x["commandes"] - 0)),
                             x["livraisons"], nombre(pct(x["livraisons_en_retard"], x["livraisons"])),
                             x["retours"], x["avis"], nombre(x["somme_notes"] / x["avis"] if x["avis"] else None, 2),
                             nombre(x["depense_marketing_ht"], 0), nombre(x["ca_attribue_ttc"], 0),
                             nombre(x["achats_fournisseurs_ht"], 0), nombre(x.get("valeur_stock_ht"), 0),
                             x.get("couples_a_zero", ""), x["ruptures"] if a == 2025 else x["achats_impossibles"]])
        self.ecrire(dossier / "2_mois.csv",
                    ["annee", "mois", "commandes", "commandes_valides", "ca_ttc", "panier_moyen_ttc", "nouveaux_clients",
                     "inscriptions", "pct_commandes_campagne", "livraisons", "pct_livraisons_en_retard", "retours",
                     "avis", "note_moyenne", "depense_marketing_ht", "ca_attribue_ttc", "achats_fournisseurs_ht",
                     "valeur_stock_fin_mois_ht", "couples_produit_entrepot_a_zero",
                     "ruptures_2025_ou_achats_impossibles_2026"], mois)

        # jour par jour : commandes et ruptures, pour comparer la rentrée, les Aïds, le Black Friday
        jours = []
        impossibles = {j.jour: j.impossibles or 0
                       for j in Jour.objects.exclude(execution__statut="annulee").filter(jour__year=2026)}
        for a in ANNEES:
            par_jour = defaultdict(Counter)
            for c in cmd[a]:
                par_jour[c["date"].date()]["commandes"] += 1
                par_jour[c["date"].date()]["ruptures"] += c["motif"] == "rupture_stock"
            d, fin = date(a, 1, 1), date(a, MOIS_FIN, JOUR_FIN)
            while d <= fin:
                x = par_jour.get(d, Counter())
                jours.append([d.isoformat(), a, JOURS[d.weekday()], x["commandes"],
                              x["ruptures"] if a == 2025 else impossibles.get(d, "")])
                d += timedelta(days=1)
        self.ecrire(dossier / "2_jours.csv",
                    ["date", "annee", "jour", "commandes", "ruptures_2025_ou_achats_impossibles_2026"], jours)

        # rayons : chiffre d'affaires, part promo, retours, notes
        rayons = []
        for a in ANNEES:
            debut, fin = fenetre(a)
            lignes = (LigneCommande.objects.filter(commande__date_commande__range=(debut, fin))
                      .exclude(commande__statut_commande__in=["paiement_echoue", "annulee"])
                      .values_list("produit__categorie__categorie")
                      .annotate(ca=Sum("montant_ligne_ttc"), q=Sum("quantite"), n=Count("pk"))
                      .values_list("produit__categorie__categorie", "ca", "q", "n"))
            promo = dict(LigneCommande.objects.filter(commande__date_commande__range=(debut, fin),
                                                      remise_promo_unitaire_ttc__gt=0)
                         .exclude(commande__statut_commande__in=["paiement_echoue", "annulee"])
                         .values_list("produit__categorie__categorie").annotate(n=Count("pk"))
                         .values_list("produit__categorie__categorie", "n"))
            fin_m = fenetre(a, *MATURITE)[1]
            retours = dict(Remboursement.objects.filter(type_remboursement="retour",
                                                        commande__date_commande__range=(debut, fin_m))
                           .values_list("ligne__produit__categorie__categorie").annotate(n=Count("pk"))
                           .values_list("ligne__produit__categorie__categorie", "n"))
            lignes_m = dict(LigneCommande.objects.filter(commande__date_commande__range=(debut, fin_m))
                            .exclude(commande__statut_commande__in=["paiement_echoue", "annulee"])
                            .values_list("produit__categorie__categorie").annotate(n=Count("pk"))
                            .values_list("produit__categorie__categorie", "n"))
            notes = {r: (n, s) for r, n, s in Avis.objects.filter(commande__date_commande__range=(debut, fin_m))
                     .values_list("produit__categorie__categorie").annotate(n=Count("pk"), s=Sum("note"))
                     .values_list("produit__categorie__categorie", "n", "s")}
            for r, ca, q, n in sorted(lignes, key=lambda x: -x[1]):
                nn, s = notes.get(r, (0, 0))
                rayons.append([a, r, nombre(ca, 0), q, nombre(pct(promo.get(r, 0), n)),
                               nombre(pct(retours.get(r, 0), lignes_m.get(r, 0))),
                               nombre(s / nn if nn else None, 2)])
        self.ecrire(dossier / "2_rayons.csv",
                    ["annee", "rayon", "ca_ttc", "articles", "pct_lignes_en_promo",
                     "pct_lignes_retournees_jusqu_au_30_11", "note_moyenne"], rayons)

        # marketing : par canal
        canaux = []
        for a in ANNEES:
            debut, fin = fenetre(a)
            for canal, dep, imp, cl, n, ca in (DepenseMarketing.objects.filter(date__range=(debut.date(), fin.date()))
                                               .values_list("canal").annotate(
                                                   d=Sum("depense_ht"), i=Sum("impressions"), c=Sum("clics"),
                                                   n=Sum("commandes_attribuees"), ca=Sum("ca_attribue_ttc"))
                                               .values_list("canal", "d", "i", "c", "n", "ca")):
                canaux.append([a, canal, nombre(dep, 0), imp, cl, n, nombre(ca, 0),
                               nombre(float(ca) / float(dep) if dep else None, 2),
                               nombre(float(dep) / n if n else None, 1)])
        self.ecrire(dossier / "2_marketing_canaux.csv",
                    ["annee", "canal", "depense_ht", "impressions", "clics", "commandes_attribuees",
                     "ca_attribue_ttc", "roas", "cout_par_commande_ht"], canaux)

    # ------------------------------------------------------------------ commun
    def ecrire(self, chemin, entetes, lignes):
        with open(chemin, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(entetes)
            w.writerows(lignes)
        self.stdout.write(f"  {chemin.name} : {len(lignes)} lignes")

    def handle(self, *args, **o):
        dossier = Path(o["dossier"])
        dossier.mkdir(parents=True, exist_ok=True)
        self.stdout.write(f"Lecture des commandes du 01/01 au {JOUR_FIN:02d}/{MOIS_FIN:02d} de 2025 et 2026…")
        cmd = {a: self.charger(a) for a in ANNEES}
        verdicts, n26, volume_ok = self.partie1(cmd, dossier)
        self.partie2(cmd, dossier)

        resume = [f"Analyse de l'année simulée · {datetime.now():%d/%m/%Y %H:%M}",
                  f"Fenêtre : 01/01 au {JOUR_FIN:02d}/{MOIS_FIN:02d} ; statuts, retours et avis : commandes jusqu'au 30/11.",
                  "",
                  f"Volume 2026 : {n26} commandes (cible {CIBLE_VOLUME}, ± 5 %) : {'OK' if volume_ok else 'ÉCART'}",
                  f"2025 sur la même fenêtre : {len(cmd[2025])} commandes",
                  "",
                  f"Répartitions (seuil : moins de {SEUIL_POINTS:.0f} points d'écart sur chaque modalité) :"]
        for nom, pire, ok in verdicts:
            resume.append(f"  {'OK   ' if ok else 'ÉCART'} {nom} : plus grand écart {pire:.1f} point(s)")
        n_ok = sum(ok for _, _, ok in verdicts)
        resume += ["", f"Bilan : {n_ok} répartitions sur {len(verdicts)} sous le seuil ; volume "
                       f"{'dans' if volume_ok else 'hors de'} la tolérance."]
        (dossier / "0_resume.txt").write_text("\n".join(resume) + "\n", encoding="utf-8")
        self.stdout.write("\n".join(resume))
        self.stdout.write(f"\nFichiers écrits dans {dossier.resolve()}")
