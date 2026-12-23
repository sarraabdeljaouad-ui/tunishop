from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import views, views_commande, views_comptes, views_espace, views_panier, views_service

app_name = "boutique"

urlpatterns = [
    path("", views.accueil, name="accueil"),
    path("rayon/<slug:slug>/", views.rayon, name="rayon"),
    path("produit/<str:produit_id>/", views.produit, name="produit"),
    path("recherche/", views.recherche, name="recherche"),
    path("recherche/suggestions/", views.suggestions_recherche, name="suggestions"),
    # Comptes
    path("compte/", views_espace.vue_ensemble, name="compte"),
    path("compte/connexion/", views_comptes.Connexion.as_view(), name="connexion"),
    path("compte/deconnexion/", views_comptes.deconnexion, name="deconnexion"),
    path("compte/inscription/", views_comptes.inscription, name="inscription"),
    path("compte/reactivation/", views_comptes.reactivation, name="reactivation"),
    # La réactivation passe par un lien envoyé à l'email du client
    path("compte/reactivation/envoyee/", views_comptes.reactivation_envoyee, name="reactivation_envoyee"),
    path("compte/reactivation/<str:jeton>/", views_comptes.reactivation_confirmer, name="reactivation_confirmer"),
    # mot de passe oublié. Le lien part par le moteur d'e-mail de Django (console) : rien n'est envoyé.
    path("compte/mot-de-passe-oublie/", auth_views.PasswordResetView.as_view(
        template_name="boutique/comptes/mdp_oublie.html",
        email_template_name="boutique/comptes/mdp_courriel.txt",
        subject_template_name="boutique/comptes/mdp_sujet.txt",
        success_url=reverse_lazy("boutique:mdp_envoye")), name="mdp_oublie"),
    path("compte/mot-de-passe-oublie/envoye/", auth_views.PasswordResetDoneView.as_view(
        template_name="boutique/comptes/mdp_envoye.html"), name="mdp_envoye"),
    path("compte/reinitialiser/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="boutique/comptes/mdp_nouveau.html",
        success_url=reverse_lazy("boutique:mdp_termine")), name="mdp_reinitialiser"),
    path("compte/reinitialiser/termine/", auth_views.PasswordResetCompleteView.as_view(
        template_name="boutique/comptes/mdp_termine.html"), name="mdp_termine"),
    # Panier et favoris
    path("panier/", views_panier.panier, name="panier"),
    path("panier/ajouter/<str:produit_id>/", views_panier.ajouter, name="panier_ajouter"),
    path("panier/ligne/<int:ligne_id>/modifier/", views_panier.modifier, name="panier_modifier"),
    path("panier/ligne/<int:ligne_id>/supprimer/", views_panier.supprimer, name="panier_supprimer"),
    path("panier/vider/", views_panier.vider, name="panier_vider"),
    path("panier/ligne/<int:ligne_id>/de-cote/", views_panier.mettre_de_cote, name="panier_de_cote"),
    path("panier/coupon/", views_panier.appliquer_coupon, name="panier_coupon"),
    path("panier/coupon/retirer/", views_panier.retirer_coupon, name="panier_coupon_retirer"),
    path("favoris/", views_panier.favoris, name="favoris"),
    path("favoris/<str:produit_id>/", views_panier.basculer_favori, name="favori_basculer"),
    # Commande
    path("commande/", views_commande.livraison_paiement, name="commande"),
    path("commande/adresse/", views_commande.adresse_nouvelle, name="commande_adresse"),
    path("commande/paiement/", views_commande.paiement, name="commande_paiement"),
    path("commande/<str:commande_id>/confirmation/", views_commande.confirmation, name="confirmation"),
    # Espace client et suivi
    path("compte/commandes/", views_espace.commandes, name="mes_commandes"),
    path("compte/commandes/<str:commande_id>/", views_espace.suivi, name="suivi"),
    path("compte/commandes/<str:commande_id>/annuler/", views_espace.annuler, name="annuler_commande"),
    path("compte/commandes/<str:commande_id>/retour/", views_espace.retour, name="retour"),
    path("compte/commandes/<str:commande_id>/avis/", views_espace.donner_avis, name="donner_avis"),
    path("compte/commandes/<str:commande_id>/racheter/", views_espace.racheter, name="racheter"),
    path("compte/adresses/", views_espace.adresses, name="mes_adresses"),
    path("compte/adresses/<int:adresse_id>/principale/", views_espace.adresse_principale, name="adresse_principale"),
    path("compte/avis/", views_espace.mes_avis, name="mes_avis"),
    path("compte/avantages/", views_espace.avantages, name="mes_avantages"),
    path("compte/parametres/", views_service.parametres, name="parametres"),
    path("compte/demandes/", views_service.mes_demandes, name="mes_demandes"),
    path("compte/demandes/nouvelle/", views_service.nouvelle_demande, name="nouvelle_demande"),
    path("service-client/", views_service.service_client, name="service_client"),
]
