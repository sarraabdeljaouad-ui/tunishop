"""
Moteur d'e-mail de démonstration : rien n'est envoyé.

Le moteur « console » de Django affiche le message encodé (quoted-printable) : une ligne
de plus de 76 caractères y est coupée par un « = », ce qui casse le lien « mot de passe oublié »
copié depuis la console. Celui-ci affiche le texte tel qu'il a été écrit.
"""
import sys
import threading

from django.core.mail.backends.base import BaseEmailBackend


class ConsoleLisible(BaseEmailBackend):
    _verrou = threading.Lock()

    def send_messages(self, messages):
        if not messages:
            return 0
        with self._verrou:
            for m in messages:
                sys.stdout.write(
                    "\n" + "-" * 72 + "\n"
                    "E-MAIL NON ENVOYÉ (démonstration)\n"
                    f"À : {', '.join(m.to)}\n"
                    f"Objet : {m.subject}\n\n"
                    f"{m.body}\n" + "-" * 72 + "\n")
            sys.stdout.flush()
        return len(messages)
