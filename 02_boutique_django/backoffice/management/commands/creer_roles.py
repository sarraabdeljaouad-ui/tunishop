"""
Crée (ou met à jour) les 7 groupes du back-office et leurs droits. Rejouable.

    python manage.py creer_roles
    python manage.py creer_roles --ajouter <nom_utilisateur> "Administrateur"

Ne crée aucun utilisateur et ne touche à aucun mot de passe.
"""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError

from backoffice.roles import DROIT_LECTURE, ROLES


class Command(BaseCommand):
    help = "Crée les 7 rôles du back-office (groupes Django) et leurs droits."

    def add_arguments(self, parser):
        parser.add_argument("--ajouter", nargs=2, metavar=("UTILISATEUR", "ROLE"),
                            help="ajoute un utilisateur existant à un rôle")

    def handle(self, *args, **options):
        droits = {p.codename: p for p in Permission.objects.filter(content_type__app_label="backoffice")}
        manquants = {d for perms in ROLES.values() for d in perms} | {DROIT_LECTURE}
        manquants -= set(droits)
        if manquants:
            raise CommandError(f"Droits absents (migration backoffice non appliquée ?) : {sorted(manquants)}")
        for nom, perms in ROLES.items():
            groupe, cree = Group.objects.get_or_create(name=nom)
            groupe.permissions.set([droits[DROIT_LECTURE]] + [droits[p] for p in perms])
            if options["verbosity"]:
                self.stdout.write(f"{'créé' if cree else 'mis à jour'} : {nom} ({len(perms)} droits d'action)")
        if options["ajouter"]:
            nom_u, role = options["ajouter"]
            if role not in ROLES:
                raise CommandError(f"Rôle inconnu : {role}. Rôles : {', '.join(ROLES)}")
            try:
                u = get_user_model().objects.get(username=nom_u)
            except get_user_model().DoesNotExist:
                raise CommandError(f"Utilisateur inconnu : {nom_u}")
            u.groups.add(Group.objects.get(name=role))
            self.stdout.write(f"{nom_u} ajouté au rôle {role}")
