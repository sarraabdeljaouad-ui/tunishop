"""
Bons de livraison imprimables (HTML, une page par commande).
Le navigateur imprime ou enregistre en PDF (Ctrl+P). Ni e-mail, ni téléphone du client.
"""
from __future__ import annotations

import html

from commun import format_fr as F

PAIEMENTS = {"carte_bancaire": "carte bancaire", "carte_prepayee": "carte prépayée",
             "paiement_a_la_livraison": "paiement à la livraison", "portefeuille_mobile": "portefeuille mobile",
             "virement": "virement"}


def _ligne(l: dict) -> str:
    taille = f" · taille {html.escape(str(l['taille']))}" if l.get("taille") else ""
    return (f"<tr><td>{html.escape(l['produit_id'])}</td><td>{html.escape(l['nom_produit'])}{taille}</td>"
            f"<td class='n'>{l['quantite']}</td></tr>")


def _bon(e: dict) -> str:
    liv = e.get("livraison") or {}
    lignes = "".join(_ligne(l) for l in e["lignes"])
    adresse = html.escape(e.get("adresse") or f"{e['ville']}, {e['gouvernorat']}")
    return f"""
<section class="bon">
  <header><div><b>TuniShop</b><br>Bon de livraison</div>
  <div class="d">Commande <b>{html.escape(e['commande_id'])}</b><br>du {F.date_fr(e['date_commande'])}</div></header>
  <table class="info">
    <tr><th>Destinataire</th><td>{html.escape(e['client'])} ({html.escape(e['client_id'])})<br>{adresse}</td></tr>
    <tr><th>Expédition</th><td>{html.escape(liv.get('livraison_id') or '–')} · {html.escape(liv.get('transporteur') or '–')}
      · entrepôt {html.escape(liv.get('entrepot') or '–')} · prévue le {F.date_fr(liv.get('date_prevue'))}</td></tr>
    <tr><th>Paiement</th><td>{html.escape(PAIEMENTS.get(e['mode_paiement'], str(e['mode_paiement'])))}
      · total {F.montant(e['montant_total_ttc'], 3)}</td></tr>
  </table>
  <table class="lignes"><tr><th>Produit</th><th>Désignation</th><th class="n">Qté</th></tr>{lignes}</table>
  <p class="sig">Reçu en bon état · date et signature du client :</p>
</section>"""


def html_bons(etats: list[dict]) -> str:
    corps = "".join(_bon(e) for e in etats)
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>Bons de livraison TuniShop</title>
<style>
body {{ font-family: Arial, sans-serif; color: #1F2933; margin: 0; }}
.bon {{ padding: 18mm 16mm; page-break-after: always; }}
header {{ display: flex; justify-content: space-between; border-bottom: 2px solid #0F4C5C; padding-bottom: 6px; }}
.d {{ text-align: right; }}
table {{ width: 100%; border-collapse: collapse; margin-top: 14px; font-size: 13px; }}
th, td {{ text-align: left; padding: 6px; border-bottom: 1px solid #D9DEE3; vertical-align: top; }}
.info th {{ width: 22%; color: #52606D; font-weight: normal; }}
.n {{ text-align: right; }}
.sig {{ margin-top: 40px; border-top: 1px dashed #8D99A6; padding-top: 8px; color: #52606D; font-size: 12px; }}
</style></head><body>{corps}</body></html>"""
