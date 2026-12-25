"""
Le moteur de la simulation : il avance l'horloge jour par jour et fait passer
des visiteurs simulés par la boutique.

Le socle : horloge, sessions SIM, canal et appareil.
Les clients : chaque session est celle d'un client qui s'inscrit, réactive
son espace ou revient ; il ouvre l'accueil.
Les parcours : le client venu pour commander achète ; d'autres remplissent
un panier puis l'abandonnent (parcours.py).
"""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

import numpy as np
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction

from boutique.models import Panier
from clients.models import Adresse, Client
from commandes.models import Commande
from stocks.models import MouvementStock
from evenements.models import Evenement
from tunishop.horloge import horloge_simulee

from . import calendrier as K
from .identites import Identites, Repartitions
from .models import CommandeSimulee, CompteSimule, Execution, Jour, ModificationSimulee
from .navigateur import VisiteurSimule
from .apres_commande import actions_client, traiter_jour, traiter_retours
from . import approvisionnement as APPRO
from . import marketing as MKT
from .parcours import Catalogue, abandonner, acheter
from .population import TAUX_JOUR_INSCRIPTION, Historique, tirer_acheteurs

# Décision Q2b du 10/12/2026 : un panier abandonné par commande (taux d'abandon 50 %).
# Repère public : 70 % (Baymard, moyenne de 50 études) ; l'écart est documenté.
PANIERS_ABANDONNES_PAR_COMMANDE = 1
from .tirages import Tirages

User = get_user_model()

BASE_PRINCIPALE = "TuniShop_OLTP"


class SimulationRefusee(Exception):
    pass


def nom_base():
    return str(settings.DATABASES["default"]["NAME"])


def verifier_periode(du, au, aujourd_hui=None):
    aujourd_hui = aujourd_hui or date.today()
    if du < K.DEBUT or au > K.FIN:
        raise SimulationRefusee(f"La période simulée va du {K.DEBUT:%d/%m/%Y} au {K.FIN:%d/%m/%Y}.")
    if du > au:
        raise SimulationRefusee("Le premier jour doit précéder le dernier.")
    if au > aujourd_hui:
        raise SimulationRefusee("Aucune date simulée ne peut dépasser aujourd'hui.")
    if au > K.FIN_PREMIERE_PARTIE and aujourd_hui < K.OUVERTURE:
        raise SimulationRefusee(f"Les jours après le {K.FIN_PREMIERE_PARTIE:%d/%m/%Y} se simulent à partir du "
                                f"{K.OUVERTURE:%d/%m/%Y}, une fois l'année terminée.")


def dernier_jour_simule():
    """Le dernier jour écrit par une exécution non annulée (terminée, ou interrompue en cours de route)."""
    return (Jour.objects.exclude(execution__statut="annulee")
            .order_by("-jour").values_list("jour", flat=True).first())


def premier_jour_a_simuler():
    dernier = dernier_jour_simule()
    return dernier + timedelta(days=1) if dernier else K.DEBUT


def verifier_suite(du):
    """
    l'année se simule en plusieurs fois, sans trou ni doublon. Chaque exécution reprend
    le lendemain du dernier jour simulé (le 01/01/2026 s'il n'y en a pas). Une soirée interrompue
    garde ses journées terminées : on relance au jour suivant.
    """
    dernier = dernier_jour_simule()
    attendu = premier_jour_a_simuler()
    if attendu > K.FIN:
        raise SimulationRefusee(f"L'année est déjà simulée jusqu'au {dernier:%d/%m/%Y}.")
    if du != attendu:
        deja = f"La simulation va déjà jusqu'au {dernier:%d/%m/%Y}. " if dernier else "Rien n'est encore simulé. "
        raise SimulationRefusee(deja + f"Reprends au {attendu:%d/%m/%Y} : --du {attendu.isoformat()}")


def cle_session(execution_id, jour, n):
    return f"SIM-{execution_id:04d}-{jour:%Y%m%d}-{n:05d}"


class Population:
    """
    Les clients connus de la simulation : les clients de la base au lancement,
    puis ceux qu'elle inscrit. Indices dans l'ordre des client_id.
    """

    def __init__(self, du):
        emails = Counter(e.lower() for e in Client.objects.exclude(email=None).values_list("email", flat=True))
        self.fiches = []
        inscriptions = []
        index = {}
        pro = []
        for cid, d, compte, email, tel, type_client in Client.objects.order_by("client_id").values_list(
                "client_id", "date_inscription", "compte_id", "email", "telephone", "type_client"):
            pro.append(type_client == "professionnel")
            index[cid] = len(self.fiches)
            # Sans compte, un client historique doit réactiver son espace : impossible
            # sans email, ou avec un email partagé.
            joignable = compte is not None or (email is not None and emails[email.lower()] == 1)
            self.fiches.append({"client_id": cid, "compte": compte, "email": email, "telephone": tel,
                                "joignable": joignable})
            inscriptions.append(d.date().toordinal())
        par_jour = defaultdict(list)
        for cid, d in Commande.objects.filter(date_commande__lt=du).values_list("client_id", "date_commande"):
            par_jour[d.date().toordinal()].append(index[cid])
        self.historique = Historique(inscriptions, par_jour, du.toordinal())
        self.joignable = np.array([f["joignable"] for f in self.fiches], dtype=bool)
        self.pro = np.array(pro, dtype=bool)                 # taux de retour par type de client
        self.emails_pris = set(emails) | {u.lower() for u in User.objects.values_list("username", flat=True)}

    def ajouter(self, client, jour):
        i = self.historique.ajouter_client(jour.toordinal())
        self.fiches.append({"client_id": client.client_id, "compte": client.compte_id, "email": client.email,
                            "telephone": client.telephone, "joignable": True})
        self.joignable = np.append(self.joignable, True)
        self.pro = np.append(self.pro, client.type_client == "professionnel")
        return i

    def acheteurs_du_jour(self, rng, k):
        h = self.historique
        eligibles = self.joignable & (h.inscription < h.jour)
        return tirer_acheteurs(rng, h.segments(), eligibles, k, self.pro)


PREFIXES_ANNULES = ("CMD", "LIG", "PAY", "LIV", "MVT", "RMB", "AVI")
MODELES_GARDES = {"commandes.commande": "CMD", "logistique.livraison": "LIV",
                  "commandes.paiement": "PAY", "sav.remboursement": "RMB",
                  # les bons de l'historique encore en cours sont réceptionnés pendant l'exécution
                  "achats.commandefournisseur": "CF", "achats.lignecommandefournisseur": "LCF"}


def compteurs():
    from boutique.models import CompteurIdentifiant
    return dict(CompteurIdentifiant.objects.values_list("prefixe", "dernier_numero"))


class Gardien:
    """Garde l'état d'avant des lignes qui existaient avant l'exécution, une fois chacune."""

    def __init__(self, ex):
        self.ex, self.vus = ex, set()

    def __call__(self, objet):
        from django.core import serializers
        modele = objet._meta.label_lower
        prefixe = MODELES_GARDES.get(modele)
        cle = str(objet.pk)
        if prefixe is None or (modele, cle) in self.vus:
            return
        self.vus.add((modele, cle))
        if int(cle[len(prefixe):]) > self.ex.compteurs_debut.get(prefixe, 0):
            return                                   # créée par cette exécution : elle sera supprimée
        frais = type(objet).objects.get(pk=objet.pk)
        ModificationSimulee.objects.get_or_create(execution=self.ex, modele=modele, cle=cle,
                                                  defaults={"avant": serializers.serialize("json", [frais])})


class Agir:
    """
    Une décision du client après sa commande : annuler, retourner, donner un avis.
    Chaque décision est une session SIM sur les pages de la boutique, numérotée après les achats.
    """
    URLS = {"annulation": "/compte/commandes/{}/annuler/", "retour": "/compte/commandes/{}/retour/",
            "avis": "/compte/commandes/{}/avis/"}

    def __init__(self, ex, d, deja, graine):
        self.ex, self.d, self.k, self.graine, self.n = ex, d, deja, graine, 0

    def __call__(self, genre, commande, moment, donnees):
        import random as _r
        client = commande.client
        compte = client.compte
        if compte is None and not client.email:
            return False                     # sans compte ni email : il ne peut pas se connecter
        self.k += 1
        self.n += 1
        cle = cle_session(self.ex.execution_id, self.d, self.k)
        t = Tirages(f"{self.graine}-{cle}")
        canal, appareil = t.canal_appareil()
        with horloge_simulee(moment):
            v = VisiteurSimule(cle, canal, appareil)
            if compte is None:
                mdp = "Sim-" + "".join(_r.Random(cle).choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(14))
                r = v.reactiver(client.client_id, client.email, client.telephone, mdp, strict=False)
                if r.status_code != 302:
                    v.fermer()
                    return False             # email partagé, par exemple
                CompteSimule.objects.create(execution=self.ex, client=client, action="reactivation", jour=self.d)
            else:
                v.connecter(compte)
            url = self.URLS[genre].format(commande.commande_id)
            v.get(f"/compte/commandes/{commande.commande_id}/")
            if genre == "annulation":
                v.get(url)
                r = v.post(url)
                ok = r.status_code == 302 and Commande.objects.get(pk=commande.pk).statut_commande == "annulee"
            else:
                v.get(url)
                r = v.post(url, donnees)
                ok = r.status_code == 302
            v.fermer()
        return ok


def plan_du_jour(population, rng, tirages, d, commandes, inscriptions, abandons=None):
    """
    Les sessions du jour : toutes les inscriptions (une partie commande le jour même,
    TAUX_JOUR_INSCRIPTION), puis les clients existants tirés selon leur segment pour
    compléter les commandes visées, puis un panier abandonné par commande visée.
    """
    j = K.jour_calendrier(d)
    acheteurs_inscrits = min(int(rng.binomial(inscriptions, TAUX_JOUR_INSCRIPTION)), commandes)
    revenants = population.acheteurs_du_jour(rng, commandes - acheteurs_inscrits)
    sessions = [("inscription", None, k < acheteurs_inscrits) for k in range(inscriptions)]
    sessions += [("retour", int(i), True) for i in revenants]
    n_abandons = commandes * PANIERS_ABANDONNES_PAR_COMMANDE if abandons is None else abandons
    sessions += [("abandon", int(i), False) for i in population.acheteurs_du_jour(rng, n_abandons)]
    return sorted(((tirages.instant(d, j.ramadan), tirages.canal_appareil(), s) for s in sessions),
                  key=lambda x: x[0])


def simuler(du, au, graine, total=K.TOTAL_CIBLE, a_blanc=False, sortie=print, aujourd_hui=None,
            total_inscriptions=K.TOTAL_INSCRIPTIONS, abandons_par_commande=None):
    """Lance la simulation. À blanc : calcule et affiche le plan sans rien écrire."""
    verifier_periode(du, au, aujourd_hui)
    if not a_blanc:
        verifier_suite(du)
    cibles = K.cibles(total, du, au)
    cibles_insc = K.cibles(total_inscriptions, du, au)
    if a_blanc:
        for d, n in cibles.items():
            j = K.jour_calendrier(d)
            sortie(f"{d:%d/%m/%Y} {j.periode:<18} facteur {j.facteur:5.3f}  {n:4d} commandes visées"
                   f"  {cibles_insc[d]:3d} inscriptions")
        sortie(f"Total visé sur la période : {sum(cibles.values())} commandes, "
               f"{sum(cibles_insc.values())} inscriptions")
        return None

    tirages = Tirages(graine)
    rng = np.random.default_rng(graine)
    population = Population(du)
    identites = Identites(tirages.rng, Repartitions.depuis_la_base(), population.emails_pris, graine=graine)
    catalogue = Catalogue()
    par_commande = PANIERS_ABANDONNES_PAR_COMMANDE if abandons_par_commande is None else abandons_par_commande
    ex = Execution.objects.create(lancee_le=datetime.now().replace(microsecond=0), du=du, au=au,
                                  graine=graine, total_cible=total, base=nom_base(), compteurs_debut=compteurs())
    garder = Gardien(ex)
    plan = MKT.planifier_annee(du.year, graine)          # une seule fois par année
    if plan:
        sortie(f"Plan marketing {du.year} : {plan} campagnes créées.")
    promos = MKT.planifier_promotions(du.year, graine)  # soldes et Black Friday
    if promos:
        sortie(f"Promotions {du.year} : {promos} prix promotionnels créés.")
    for d, n in cibles.items():
        j = K.jour_calendrier(d)
        sessions = plan_du_jour(population, rng, tirages, d, n, cibles_insc[d], abandons=n * par_commande)
        compte = Counter()
        with transaction.atomic():
            # les livraisons des fournisseurs arrivent à 8 h ; les clients de la nuit ne les voient pas
            stocks = None
            mk = MKT.Marketing(d)                     # les campagnes en cours ce jour
            for k, (moment, (canal, appareil), (genre, i, acheteur)) in enumerate(sessions, start=1):
                if stocks is None and moment.time() >= APPRO.ARRIVEE_FOURNISSEURS:
                    stocks = APPRO.receptions_du_jour(d, graine, garder)
                with horloge_simulee(moment):
                    i = visiter(ex, population, identites, catalogue, tirages.rng, d, j.tags,
                                cle_session(ex.execution_id, d, k), canal, appareil, genre, i, acheteur, compte, mk)
                if acheteur:
                    compte["acheteurs"] += 1
            if stocks is None:
                stocks = APPRO.receptions_du_jour(d, graine, garder)
            agir = Agir(ex, d, len(sessions), graine)
            apres = actions_client(d, graine, agir, garder)
            for cle, v in traiter_jour(d, graine, horloge_simulee, garder).n.items():
                apres.n[cle] = apres.n.get(cle, 0) + v
            for cle, v in traiter_retours(d, graine, horloge_simulee, garder).n.items():
                apres.n[cle] = apres.n.get(cle, 0) + v
            # les bons de commande du jour, puis l'inventaire du dernier jour du mois
            stocks.update(APPRO.reapprovisionner(d, graine))
            stocks.update(APPRO.inventaire(d, graine))
            stocks = {k: v for k, v in stocks.items() if v}
            marketing = MKT.depenses_du_jour(d, graine)          # en fin de journée
            marketing["inscriptions_campagne"] = compte["inscriptions_campagne"]
            marketing = {k: v for k, v in marketing.items() if v}
            Jour.objects.create(execution=ex, jour=d, facteur=round(j.facteur, 4), periode=j.periode,
                                apres_commande=apres.n, stocks=stocks, marketing=marketing,
                                tags=",".join(sorted(j.tags)), cible_commandes=n, sessions=len(sessions),
                                inscriptions=compte["inscription"], reactivations=compte["reactivation"],
                                acheteurs=compte["acheteurs"], commandes=compte["commandes"],
                                paiements_echoues=compte["paiement_echoue"], impossibles=compte["impossible"],
                                abandons=compte["abandons"])
        population.historique.jour_suivant()
        ex.sessions += len(sessions) + agir.n
        sortie(f"{d:%d/%m/%Y} : {len(sessions)} sessions, {compte['inscription']} inscriptions, "
               f"{compte['reactivation']} réactivations, {compte['commandes']} commandes sur {n} visées "
               f"(dont {compte['paiement_echoue']} paiements échoués, {compte['impossible']} impossibles), "
               f"{compte['abandons']} paniers abandonnés · après-commande : "
               + (", ".join(f"{v} {k}" for k, v in sorted(apres.n.items())) or "rien")
               + " · stocks : " + (", ".join(f"{v} {k}" for k, v in sorted(stocks.items())) or "rien")
               + " · marketing : " + (", ".join(f"{v} {k}" for k, v in sorted(marketing.items())) or "rien"))
    ex.statut = "terminee"
    ex.compteurs_fin = compteurs()
    ex.save(update_fields=["sessions", "statut", "compteurs_fin"])
    return ex


def visiter(ex, population, identites, catalogue, rng, d, tags, cle, canal, appareil, genre, i, acheteur, compte,
            mk=None):
    """
    Une session : le client s'inscrit, réactive son espace ou se connecte, ouvre
    l'accueil (une page vue rattachée au client), puis achète, abandonne son panier
    ou s'en va (inscrit qui ne commande pas). Renvoie son indice.
    mk : l'inscrit ou l'acheteur peut arriver par le lien d'une campagne en cours.
    """
    campagne = None
    if genre == "inscription":
        formulaire, canal_inscription = identites.nouvelle(d)
        campagne = mk.pour_une_inscription(rng) if mk else None
        v = VisiteurSimule(cle, canal, appareil, canal_inscription=canal_inscription)
        v.envoyer_formulaire("/compte/inscription/" + (f"?campagne={campagne.campagne_id}" if campagne else ""),
                             formulaire)
        if campagne:
            compte["inscriptions_campagne"] += 1
        client = Client.objects.get(email=formulaire["email"])
        i = population.ajouter(client, d)
        CompteSimule.objects.create(execution=ex, client=client, action="inscription", jour=d)
        compte["inscription"] += 1
    else:
        fiche = population.fiches[i]
        v = VisiteurSimule(cle, canal, appareil)
        if fiche["compte"] is None:
            # réactivé entre-temps pour annuler, retourner ou noter ?
            fiche["compte"] = Client.objects.filter(client_id=fiche["client_id"]).values_list("compte_id", flat=True).first()
        if fiche["compte"] is None:
            mdp = identites.mot_de_passe()
            v.reactiver(fiche["client_id"], fiche["email"], fiche["telephone"], mdp)        # Par lien
            client = Client.objects.get(client_id=fiche["client_id"])
            fiche["compte"] = client.compte_id
            CompteSimule.objects.create(execution=ex, client=client, action="reactivation", jour=d)
            compte["reactivation"] += 1
        else:
            v.connecter(User.objects.get(pk=fiche["compte"]))
    if acheteur and campagne is None and mk:
        campagne = mk.pour_un_achat(rng)
        v.get("/", {"campagne": campagne.campagne_id} if campagne else None)
    else:
        v.get("/")
    client = Client.objects.get(client_id=population.fiches[i]["client_id"])
    if acheteur:
        premiere = not client.commandes.exclude(statut_commande="paiement_echoue").exists()
        code = mk.code_saisi(campagne, rng) if mk else None
        resultat, commande_id = acheter(v, catalogue, rng, client, tags, premiere, code)
        compte[resultat] += 1
        if commande_id:
            compte["commandes"] += 1
            CommandeSimulee.objects.create(execution=ex, commande_id=commande_id, jour=d)
            population.historique.noter(i, d.toordinal())
    elif genre == "abandon":
        abandonner(v, catalogue, rng, client, tags)
        compte["abandons"] += 1
    v.fermer()
    return i


def annuler(execution_id, sortie=print):
    """
    Efface les traces d'une exécution, sur la base d'essai seulement, et seulement
    la dernière : l'après-commande fait avancer des commandes d'exécutions
    précédentes, qu'on ne saurait plus démêler dans le désordre.
    """
    from django.apps import apps
    from django.core import serializers

    from boutique.identifiants import FORMATS

    if nom_base() == BASE_PRINCIPALE:
        raise SimulationRefusee("Annulation refusée sur la base principale.")
    ex = Execution.objects.get(execution_id=execution_id)
    if Execution.objects.filter(execution_id__gt=execution_id).exclude(statut="annulee").exists():
        raise SimulationRefusee("Annule d'abord les exécutions suivantes : on défait de la plus récente à la plus ancienne.")
    with transaction.atomic():
        evts = Evenement.objects.filter(session_cle__startswith=f"SIM-{execution_id:04d}-")
        touches = set(evts.exclude(client=None).values_list("client_id", flat=True))
        cmd = list(ex.commandes.values_list("commande_id", flat=True))
        supprimees = nb_modifs = 0
        # les événements de l'exécution partent d'abord, et les autres qui citent une commande
        # numérotée pendant l'exécution perdent ce lien par un seul UPDATE sur l'intervalle. Laissé à
        # Django (SET_NULL), ce lien a fait échouer l'annulation d'une exécution de 7 000 commandes
        # sur SQL Server (contrainte evenement -> commande).
        n, _ = evts.delete()
        if ex.compteurs_debut and "CMD" in ex.compteurs_debut:
            fin_cmd = (ex.compteurs_fin or compteurs()).get("CMD", 0)
            Evenement.objects.filter(commande_id__gt=f"CMD{ex.compteurs_debut['CMD']:07d}",
                                     commande_id__lte=f"CMD{fin_cmd:07d}").update(commande=None)
        if ex.compteurs_debut:
            # toute ligne numérotée pendant l'exécution, puis l'état d'avant des lignes modifiées
            fin = ex.compteurs_fin or compteurs()
            for prefixe in ("PRM", "MKT", "INV", "MVT", "LCF", "CF", "AVI", "RMB", "PAY", "LIV", "LIG", "CMD"):
                if prefixe not in ex.compteurs_debut:
                    continue          # compteur créé après l'exécution : elle n'a rien numéroté avec
                app_label, nom, largeur = FORMATS[prefixe]
                modele = apps.get_model(app_label, nom)
                bas = f"{prefixe}{ex.compteurs_debut.get(prefixe, 0):0{largeur}d}"
                haut = f"{prefixe}{fin.get(prefixe, 0):0{largeur}d}"
                n_suppr, _ = modele.objects.filter(pk__gt=bas, pk__lte=haut).delete()
                supprimees += n_suppr
            for m in ex.modifications.all():
                for objet in serializers.deserialize("json", m.avant):
                    objet.save()
            nb_modifs = ex.modifications.count()
        else:
            MouvementStock.objects.filter(reference_id__in=cmd,
                                         type_mouvement__in=["vente", "annulation_commande"]).delete()
            Commande.objects.filter(commande_id__in=cmd).delete()      # lignes, paiements et livraisons suivent
        ex.commandes.all().delete()
        ex.modifications.all().delete()
        fin_p = datetime.combine(ex.au, datetime.max.time())
        debut_p = datetime.combine(ex.du, datetime.min.time())
        Panier.objects.filter(client_id__in=touches, cree_le__range=(debut_p, fin_p)).delete()
        Adresse.objects.filter(client_id__in=touches, cree_le__range=(debut_p, fin_p)).delete()
        ex.jours.all().delete()
        inscrits = list(ex.comptes.filter(action="inscription").values_list("client_id", flat=True))
        reactives = list(ex.comptes.filter(action="reactivation").values_list("client_id", flat=True))
        comptes = list(Client.objects.filter(client_id__in=inscrits + reactives).values_list("compte_id", flat=True))
        ex.comptes.all().delete()
        Client.objects.filter(client_id__in=reactives).update(compte=None)
        for k in range(0, len(inscrits), 1000):            # même précaution pour les événements qui citent un inscrit
            Evenement.objects.filter(client_id__in=inscrits[k:k + 1000]).update(client=None)
        Client.objects.filter(client_id__in=inscrits).delete()
        User.objects.filter(pk__in=[c for c in comptes if c]).delete()
        if "CMP" in (ex.compteurs_debut or {}):
            # le plan marketing créé par cette exécution, après les clients et les commandes qui le citent
            from marketing.models import Campagne, Coupon
            fin_c = (ex.compteurs_fin or compteurs()).get("CMP", 0)
            bas, haut = f"CMP{ex.compteurs_debut['CMP']:04d}", f"CMP{fin_c:04d}"
            Coupon.objects.filter(campagne_id__gt=bas, campagne_id__lte=haut).delete()
            Campagne.objects.filter(campagne_id__gt=bas, campagne_id__lte=haut).delete()
        ex.statut = "annulee"
        ex.save(update_fields=["statut"])
    from django.core.cache import cache
    cache.delete("boutique:stock")
    sortie(f"Exécution {execution_id} annulée : {n} événements effacés, {len(cmd)} commandes supprimées, "
           f"{len(inscrits)} clients inscrits supprimés, {len(reactives)} espaces remis sans compte, "
           f"{nb_modifs} lignes d'avant l'exécution remises en état.")
    return n
