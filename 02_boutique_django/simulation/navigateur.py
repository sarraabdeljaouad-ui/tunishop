"""
Un visiteur simulé : il passe par les vraies pages de la boutique (vues,
gabarits, journal), comme un navigateur, mais sans serveur web.
"""
from django.test import Client

from .tirages import NAVIGATEUR


class VisiteurSimule:
    def __init__(self, cle, canal, appareil, **reglages):
        self.cle, self.canal, self.appareil = cle, canal, appareil
        # localhost : accepté par ALLOWED_HOSTS en développement
        self.client = Client(SERVER_NAME="localhost", HTTP_USER_AGENT=NAVIGATEUR[appareil])
        s = self.client.session
        # Réglages posés côté serveur : un vrai visiteur ne peut pas les écrire.
        s["sim"] = {"cle": cle, "canal": canal, "appareil": appareil, **reglages}
        s.save()

    def get(self, url, params=None):
        r = self.client.get(url, params or {})
        if r.status_code >= 400:
            raise RuntimeError(f"{self.cle} : {url} a répondu {r.status_code}")
        return r

    def post(self, url, donnees=None):
        r = self.client.post(url, donnees or {})
        if r.status_code >= 400:
            raise RuntimeError(f"{self.cle} : {url} a répondu {r.status_code}")
        return r

    def envoyer_formulaire(self, url, donnees):
        """Ouvre la page du formulaire puis l'envoie ; un formulaire refusé arrête la simulation."""
        self.get(url)
        r = self.post(url, donnees)
        if r.status_code != 302:
            erreurs = r.context["form"].errors.as_json() if r.context and "form" in r.context else ""
            raise RuntimeError(f"{self.cle} : formulaire {url} refusé {erreurs}")
        return r

    def reactiver(self, client_id, email, telephone, mdp, strict=True):
        """
        Réactivation en deux temps, comme un vrai client. La demande (email + téléphone) envoie
        un lien ; le visiteur simulé « ouvre sa boîte » : le lien est recalculé ici (même jeton signé) au lieu
        d'être lu dans un e-mail, et aucun e-mail n'est écrit pendant la simulation. Puis le mot de passe.
        strict=True : ouvre les pages et arrête la simulation si un formulaire est refusé (comme envoyer_formulaire).
        strict=False : renvoie la réponse de la demande si elle est refusée (email partagé, par exemple).
        """
        from unittest import mock

        from boutique.comptes import jeton_reactivation
        from clients.models import Client as FicheClient

        url = "/compte/reactivation/"
        with mock.patch("boutique.comptes.send_mail"):
            if strict:
                self.get(url)
            r = self.post(url, {"email": email, "telephone": telephone})
        if r.status_code != 302:
            if strict:
                erreurs = r.context["form"].errors.as_json() if r.context and "form" in r.context else ""
                raise RuntimeError(f"{self.cle} : formulaire {url} refusé {erreurs}")
            return r
        lien = f"{url}{jeton_reactivation(FicheClient.objects.get(client_id=client_id))}/"
        if strict:
            self.get(lien)
        r = self.post(lien, {"mot_de_passe": mdp, "confirmation": mdp})
        if strict and r.status_code != 302:
            raise RuntimeError(f"{self.cle} : formulaire {lien} refusé")
        return r

    def connecter(self, compte):
        """
        Ouvre la session d'un client qui a déjà son compte :
        connexion directe de Django, sans le calcul du mot de passe. Le formulaire de
        connexion a ses propres tests.
        """
        self.client.force_login(compte, backend="django.contrib.auth.backends.ModelBackend")
        s = self.client.session
        s["sim"] = {"cle": self.cle, "canal": self.canal, "appareil": self.appareil}
        s.save()

    def fermer(self):
        """La session Django du visiteur est supprimée : seule sa trace dans le journal reste."""
        self.client.session.delete()
