"""
Retours et avis du client.

Règles :
- un retour se demande dans les 14 jours après la livraison (bandeau « Retours sous 14 jours »),
  pour une commande livrée ou déjà partiellement retournée, article par article ;
- le remboursement suit le moyen de paiement ; payé à la livraison, le client choisit
  virement ou bon d'achat (règle du générateur) ;
- un avis par article livré, noté de 1 à 5, commentaire facultatif.
Les effets sont ceux de logistique/operations.py, comme pour le back-office.
"""
from datetime import timedelta

from django import forms

from sav.models import Remboursement
from tunishop.horloge import maintenant

DELAI_RETOUR_JOURS = 14
MOTIFS_RETOUR = [m for m in Remboursement.MOTIFS if m[0] in (
    "taille_inadaptee", "ne_correspond_pas_a_la_description", "qualite_decevante", "changement_d_avis",
    "produit_defectueux", "erreur_de_preparation", "colis_endommage", "livraison_trop_tardive")]
MODES_REMBOURSEMENT_LIVRAISON = [("virement", "Virement bancaire"), ("bon_achat", "Bon d'achat")]


def date_limite_retour(commande):
    liv = getattr(commande, "livraison", None)
    if liv is None or liv.date_livraison_reelle is None:
        return None
    return liv.date_livraison_reelle + timedelta(days=DELAI_RETOUR_JOURS)


def lignes_retournables(commande):
    """[(ligne, quantité encore retournable)] ; vide si la commande ne s'y prête pas ou si le délai est passé."""
    if commande.statut_commande not in ("livree", "partiellement_retournee"):
        return []
    limite = date_limite_retour(commande)
    if limite is None or maintenant() > limite:
        return []
    rendu = {}
    for r in commande.remboursements.filter(type_remboursement="retour").exclude(statut="refuse"):
        rendu[r.ligne_id] = rendu.get(r.ligne_id, 0) + (r.quantite or 0)
    return [(l, l.quantite - rendu.get(l.ligne_id, 0)) for l in commande.lignes.select_related("produit").order_by("num_ligne")
            if l.quantite - rendu.get(l.ligne_id, 0) > 0]


def lignes_sans_avis(commande):
    if commande.statut_commande not in ("livree", "partiellement_retournee", "retournee"):
        return []
    notees = set(commande.avis.values_list("ligne_id", flat=True))
    return [l for l in commande.lignes.select_related("produit").order_by("num_ligne") if l.ligne_id not in notees]


class RetourForm(forms.Form):
    ligne = forms.ChoiceField(label="Article", widget=forms.RadioSelect)
    quantite = forms.IntegerField(label="Quantité", min_value=1, initial=1)
    motif = forms.ChoiceField(label="Motif", choices=MOTIFS_RETOUR)
    mode_remboursement = forms.ChoiceField(label="Remboursement", choices=MODES_REMBOURSEMENT_LIVRAISON,
                                           widget=forms.RadioSelect, required=False)

    def __init__(self, *args, commande, retournables, **kwargs):
        super().__init__(*args, **kwargs)
        self.commande, self.maxi = commande, {l.ligne_id: q for l, q in retournables}
        self.fields["ligne"].choices = [(l.ligne_id, f"{l.produit.nom_produit}{' · ' + l.taille if l.taille else ''}"
                                                    f" (jusqu'à {q})") for l, q in retournables]
        if commande.mode_paiement != "paiement_a_la_livraison":
            del self.fields["mode_remboursement"]

    def clean(self):
        d = super().clean()
        lid, q = d.get("ligne"), d.get("quantite")
        if lid and q and q > self.maxi.get(lid, 0):
            self.add_error("quantite", f"Tu peux retourner {self.maxi.get(lid, 0)} article(s) au plus.")
        if "mode_remboursement" in self.fields and not d.get("mode_remboursement"):
            self.add_error("mode_remboursement", "Choisis comment être remboursé.")
        return d

    def mode(self):
        if "mode_remboursement" in self.fields:
            return self.cleaned_data["mode_remboursement"]
        return self.commande.mode_paiement          # carte, portefeuille, virement : même moyen


class AvisForm(forms.Form):
    ligne = forms.ChoiceField(label="Article", widget=forms.RadioSelect)
    note = forms.TypedChoiceField(label="Note", coerce=int, choices=[(i, f"{i} étoile{'s' if i > 1 else ''}") for i in range(5, 0, -1)],
                                  widget=forms.RadioSelect)
    commentaire = forms.CharField(label="Commentaire (facultatif)", required=False, max_length=500,
                                  widget=forms.Textarea(attrs={"rows": 4}))

    def __init__(self, *args, lignes, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["ligne"].choices = [(l.ligne_id, l.produit.nom_produit) for l in lignes]
