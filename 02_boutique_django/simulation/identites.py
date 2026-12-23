"""
Identité des clients inscrits pendant la simulation.

Les répartitions viennent des inscriptions de l'année de référence (2025), lues
dans la base au lancement : genre, gouvernorat et ville, canal d'inscription,
consentements, domaine de l'email, premier chiffre du téléphone, type de client
(particulier ou professionnel) et âge à l'inscription des particuliers. Les prénoms et
les noms viennent des listes du générateur (gen_part1.py, FN_F, FN_M, LN).

Les emails suivent le format du jeu de données (prenom.nom + 3 chiffres @ domaine).
La boutique n'envoie aucun email : ces adresses ne servent qu'à se connecter.
"""
import random
import unicodedata
from collections import Counter
from datetime import timedelta

PRENOMS_F = ["Amira", "Yasmine", "Salma", "Ines", "Mariem", "Rania", "Sarra", "Nour", "Emna", "Fatma", "Asma", "Khadija",
             "Hiba", "Mouna", "Olfa", "Rim", "Siwar", "Wafa", "Leila", "Sonia", "Imen", "Nesrine", "Chaima", "Eya", "Malek",
             "Houda", "Samia", "Dorra", "Aya", "Lamia"]
PRENOMS_M = ["Mohamed", "Ahmed", "Ali", "Youssef", "Amine", "Hamza", "Karim", "Mehdi", "Omar", "Walid", "Sami", "Anis",
             "Bilel", "Firas", "Hichem", "Nizar", "Riadh", "Skander", "Slim", "Tarek", "Wassim", "Zied", "Aymen", "Fares",
             "Habib", "Moez", "Nabil", "Rami", "Seif", "Malek"]
NOMS = ["Ben Ali", "Trabelsi", "Jebali", "Gharbi", "Mejri", "Ayari", "Hammami", "Bouazizi", "Dridi", "Chaabane",
        "Ben Salah", "Ben Ammar", "Khelifi", "Mansouri", "Sassi", "Jlassi", "Saidi", "Hamdi", "Tlili", "Zouari",
        "Ferchichi", "Baccouche", "Masmoudi", "Karoui", "Kammoun", "Ellouze", "Chebbi", "Bouslama", "Mabrouk", "Riahi",
        "Ghannouchi", "Abidi", "Belhadj", "Brahmi", "Fourati", "Haddad", "Jaziri", "Lahmar", "Marzouki", "Nasri",
        "Ouali", "Rekik", "Sfar", "Turki", "Zaouali", "Ben Youssef", "Arfaoui", "Chouchane"]

ACTIVITES = ["Bureautique", "Commerce", "Distribution", "Services", "Équipements"]   # raisons sociales du jeu de données
FORMES = ["SA", "Sarl", "SUARL"]
LETTRES_TVA = "ABDNP"        # 2e code du matricule dans le jeu de données (ex. 3483297X/B/M/000)

ANNEE_REFERENCE = 2025


def sans_accents(texte):
    t = unicodedata.normalize("NFKD", texte)
    return "".join(ch for ch in t if not unicodedata.combining(ch)).lower().replace(" ", "")


class Repartitions:
    """Répartitions mesurées : chaque attribut est une liste triée de (valeur, effectif)."""

    def __init__(self, genre, lieu, canal, consentement, domaine, prefixe, type_client=None, ages=None):
        self.genre, self.lieu, self.canal = genre, lieu, canal
        self.consentement, self.domaine, self.prefixe = consentement, domaine, prefixe
        self.type_client = type_client or [("particulier", 1)]
        self.ages = ages or [365 * 30]   # âges à l'inscription, en jours

    # ces canaux viennent d'une campagne ; la boutique les pose d'après la campagne cliquée
    CANAUX_DE_CAMPAGNE = {"reseaux_sociaux", "moteur_recherche_payant", "emailing", "sms"}

    def canal_sans_campagne(self):
        """Les canaux d'inscription 2025 hors campagne (accès direct, recherche naturelle, parrainage, application)."""
        reste = [(c, n) for c, n in self.canal if c not in self.CANAUX_DE_CAMPAGNE]
        return reste or self.canal

    @classmethod
    def depuis_la_base(cls, annee=ANNEE_REFERENCE):
        from clients.models import Client
        inscrits = list(Client.objects.filter(date_inscription__year=annee).values_list(
            "genre", "gouvernorat_id", "ville", "canal_inscription", "opt_in_email", "opt_in_sms", "email",
            "telephone", "type_client", "date_inscription", "date_naissance"))
        tous = Client.objects.values_list("telephone", flat=True)
        trie = lambda c: sorted(c.items())
        return cls(
            genre=trie(Counter(i[0] for i in inscrits)),
            lieu=trie(Counter((i[1], i[2]) for i in inscrits)),
            canal=trie(Counter(i[3] for i in inscrits)),
            consentement=trie(Counter((i[4], i[5]) for i in inscrits)),
            domaine=trie(Counter(i[6].split("@")[1] for i in inscrits if i[6])),
            # le premier chiffre du numéro (2, 4, 5 ou 9) sur tous les clients
            prefixe=trie(Counter(t[4] for t in tous if t and len(t) == 12)),
            type_client=trie(Counter(i[8] for i in inscrits)),
            ages=sorted((i[9].date() - i[10]).days for i in inscrits if i[10]),
        )


class Identites:
    def __init__(self, rng, repartitions, emails_pris, graine=None):
        self.rng, self.r = rng, repartitions
        self.emails_pris = emails_pris  # emails déjà utilisés (en minuscules)
        # avec une graine, chaque identité a son propre tirage, fixé par
        # sa date et son rang dans la journée. Avant, la suite repartait du début à chaque lancement
        # de simuler : un bloc rejouait les prénoms, noms et téléphones du bloc précédent.
        self.graine, self._jour, self._rang = graine, None, 0

    def _rng_identite(self, jour):
        if self.graine is None:
            return self.rng
        if jour != self._jour:
            self._jour, self._rang = jour, 0
        self._rang += 1
        return random.Random(f"{self.graine}-identite-{jour.isoformat()}-{self._rang}")

    def _tirer(self, couples):
        valeurs, poids = zip(*couples)
        return self.rng.choices(valeurs, weights=poids, k=1)[0]

    def nouvelle(self, jour):
        """Les champs du formulaire d'inscription, plus le canal d'inscription porté par la session."""
        rng = self._rng_identite(jour)
        tirer = lambda couples: rng.choices(*zip(*couples), k=1)[0]
        type_client = tirer(self.r.type_client)
        genre = tirer(self.r.genre)
        prenom = rng.choice(PRENOMS_F if genre == "F" else PRENOMS_M)
        nom = rng.choice(NOMS)
        gouvernorat, ville = tirer(self.r.lieu)
        opt_email, opt_sms = tirer(self.r.consentement)
        domaine = tirer(self.r.domaine)
        while True:
            email = f"{sans_accents(prenom)}.{sans_accents(nom)}{rng.randint(100, 999)}@{domaine}"
            if email not in self.emails_pris:
                break
        self.emails_pris.add(email)
        telephone = tirer(self.r.prefixe) + "".join(str(rng.randrange(10)) for _ in range(7))
        mot_de_passe = self.mot_de_passe()
        formulaire = {
            "type_client": type_client, "prenom": prenom, "nom": nom, "genre": genre, "email": email, "telephone": telephone,
            "gouvernorat": gouvernorat, "ville": ville, "mot_de_passe": mot_de_passe, "confirmation": mot_de_passe,
        }
        if type_client == "particulier":
            # un âge d'inscrit 2025, pris tel quel : de 19 à 75 ans dans le jeu de données
            formulaire["date_naissance"] = (jour - timedelta(days=rng.choice(self.r.ages))).isoformat()
        else:
            formulaire["raison_sociale"] = f"{nom} {rng.choice(ACTIVITES)} {rng.choice(FORMES)}"
            formulaire["matricule_fiscal"] = (f"{rng.randrange(10**6, 10**7)}{rng.choice('ABCDEFGHJKLMNPQRSTUVWXYZ')}"
                                              f"/{rng.choice(LETTRES_TVA)}/M/000")
        if opt_email:
            formulaire["opt_in_email"] = "on"
        if opt_sms:
            formulaire["opt_in_sms"] = "on"
        return formulaire, tirer(self.r.canal_sans_campagne())

    def mot_de_passe(self):
        return "Sim-" + "".join(self.rng.choice("abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789")
                                for _ in range(14))
