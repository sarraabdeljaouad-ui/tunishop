"""
Les clients de la simulation : qui revient commander, et quand.

Le modèle est mesuré dans le jeu de données. Chaque jour,
un client existant est rangé dans un segment selon son historique :

- jamais commandé : J0 (inscrit depuis moins de 30 jours), J1 (30 à 179 jours),
  J2 (180 jours et plus) ;
- déjà commandé : un segment par fréquence (commandes des 365 derniers jours :
  0, 1, 2, 3-4, 5-9, 10-19, 20 et plus) et par récence (jours depuis la dernière
  commande : moins de 30, 30-89, 90-179, 180-364, 365-729, 730 et plus).

La récence compte autant que la fréquence : un client sans commande depuis six
mois revient quatre à dix fois moins qu'un client du mois dernier.

TAUX[segment] = commandes par client et par jour dans ce segment, mesurées sur
2025 (`python manage.py simuler --mesurer-clients`). La simulation ne s'en sert
que comme poids : le nombre de commandes du jour vient du calendrier, le
taux décide QUI les passe. Les commandes d'un client le jour de son inscription
sont à part : TAUX_JOUR_INSCRIPTION.

La population garde en mémoire les commandes du jour, pour que les segments évoluent
pendant l'exécution.
"""
from collections import defaultdict
from datetime import date

import numpy as np

# Fréquence : commandes des 365 derniers jours ; récence : jours depuis la dernière commande.
FREQUENCES = [(0, 0, "F0"), (1, 1, "F1"), (2, 2, "F2"), (3, 4, "F3"), (5, 9, "F5"), (10, 19, "F10"), (20, 10**6, "F20")]
RECENCES = [(0, 29, "r0"), (30, 89, "r30"), (90, 179, "r90"), (180, 364, "r180"), (365, 729, "r365"), (730, 10**9, "r730")]
SEGMENTS = ["J0", "J1", "J2"] + [f"{f}-{r}" for _, _, f in FREQUENCES for _, _, r in RECENCES]

# Mesures 2025 ; 2024 donne des taux proches (contrôle : --mesurer-clients 2024).
# Une case jamais rencontrée en 2025 garde un taux nul.
TAUX = {"J0": 0.012993, "J1": 0.005995, "J2": 0.000177, "F0-r0": 0.000000, "F0-r30": 0.000000,
        "F0-r90": 0.000000, "F0-r180": 0.000000, "F0-r365": 0.000086, "F0-r730": 0.000003, "F1-r0": 0.014108,
        "F1-r30": 0.007766, "F1-r90": 0.003953, "F1-r180": 0.001005, "F1-r365": 0.000000, "F1-r730": 0.000000,
        "F2-r0": 0.016313, "F2-r30": 0.008764, "F2-r90": 0.004428, "F2-r180": 0.001321, "F2-r365": 0.000000,
        "F2-r730": 0.000000, "F3-r0": 0.018221, "F3-r30": 0.011298, "F3-r90": 0.005627, "F3-r180": 0.001600,
        "F3-r365": 0.000000, "F3-r730": 0.000000, "F5-r0": 0.024406, "F5-r30": 0.015687, "F5-r90": 0.006855,
        "F5-r180": 0.000767, "F5-r365": 0.000000, "F5-r730": 0.000000, "F10-r0": 0.036737, "F10-r30": 0.022826,
        "F10-r90": 0.006170, "F10-r180": 0.000000, "F10-r365": 0.000000, "F10-r730": 0.000000,
        "F20-r0": 0.057678, "F20-r30": 0.029847, "F20-r90": 0.002681, "F20-r180": 0.000000,
        "F20-r365": 0.000000, "F20-r730": 0.000000}
TAUX_JOUR_INSCRIPTION = 0.5406

# les professionnels reviennent plus souvent que les particuliers du même segment,
# surtout quand leur dernière commande est ancienne (F1-r30 : 0,0170 contre 0,0077 par jour).
# Taux mesurés sur 2025 par segment ET par type de client, ramenés vers TAUX quand le
# segment compte peu de clients : (commandes + K × TAUX) / (clients-jours + K), K = 2 000.
# Rejeu de 2025 : part des professionnels par trimestre 3,8 / 4,2 / 4,6 / 4,3 % (réel :
# 4,1 / 4,5 / 4,8 / 4,3 %) ; sans le type, 3,2 / 3,2 / 3,2 / 2,9 %.
K_LISSAGE_TYPE = 2000
TAUX_PAR_TYPE = {
    "particulier": {
        "J0": 0.012987, "J1": 0.005899, "J2": 0.000177, "F0-r0": 0.000000, "F0-r30": 0.000000,
        "F0-r90": 0.000000, "F0-r180": 0.000000, "F0-r365": 0.000086, "F0-r730": 0.000003, "F1-r0": 0.014007,
        "F1-r30": 0.007659, "F1-r90": 0.003892, "F1-r180": 0.000998, "F1-r365": 0.000000,
        "F1-r730": 0.000000, "F2-r0": 0.016165, "F2-r30": 0.008645, "F2-r90": 0.004359, "F2-r180": 0.001325,
        "F2-r365": 0.000000, "F2-r730": 0.000000, "F3-r0": 0.018001, "F3-r30": 0.011169, "F3-r90": 0.005438,
        "F3-r180": 0.001616, "F3-r365": 0.000000, "F3-r730": 0.000000, "F5-r0": 0.024437, "F5-r30": 0.015541,
        "F5-r90": 0.006823, "F5-r180": 0.000712, "F5-r365": 0.000000, "F5-r730": 0.000000,
        "F10-r0": 0.036810, "F10-r30": 0.022656, "F10-r90": 0.005939, "F10-r180": 0.000000,
        "F10-r365": 0.000000, "F10-r730": 0.000000, "F20-r0": 0.058466, "F20-r30": 0.029652,
        "F20-r90": 0.002702, "F20-r180": 0.000000, "F20-r365": 0.000000, "F20-r730": 0.000000},
    "professionnel": {
        "J0": 0.013109, "J1": 0.010975, "J2": 0.000176, "F0-r0": 0.000000, "F0-r30": 0.000000,
        "F0-r90": 0.000000, "F0-r180": 0.000000, "F0-r365": 0.000123, "F0-r730": 0.000001, "F1-r0": 0.016956,
        "F1-r30": 0.012097, "F1-r90": 0.006997, "F1-r180": 0.001486, "F1-r365": 0.000000,
        "F1-r730": 0.000000, "F2-r0": 0.019593, "F2-r30": 0.012199, "F2-r90": 0.006871, "F2-r180": 0.001195,
        "F2-r365": 0.000000, "F2-r730": 0.000000, "F3-r0": 0.023090, "F3-r30": 0.014766, "F3-r90": 0.010355,
        "F3-r180": 0.001251, "F3-r365": 0.000000, "F3-r730": 0.000000, "F5-r0": 0.023934, "F5-r30": 0.017995,
        "F5-r90": 0.007304, "F5-r180": 0.001607, "F5-r365": 0.000000, "F5-r730": 0.000000,
        "F10-r0": 0.035938, "F10-r30": 0.024401, "F10-r90": 0.007987, "F10-r180": 0.000000,
        "F10-r365": 0.000000, "F10-r730": 0.000000, "F20-r0": 0.053017, "F20-r30": 0.030359,
        "F20-r90": 0.002653, "F20-r180": 0.000000, "F20-r365": 0.000000, "F20-r730": 0.000000},
}

JAMAIS = -10**9


def segments(jour, inscription, derniere, n365):
    """Numéro de segment (indice dans SEGMENTS) de chaque client, au début du jour `jour`."""
    anciennete = jour - inscription
    jamais = derniere == JAMAIS
    seg_j = np.where(anciennete < 30, 0, np.where(anciennete < 180, 1, 2))
    f = np.searchsorted([hi for _, hi, _ in FREQUENCES], n365)
    r = np.searchsorted([hi for _, hi, _ in RECENCES], np.where(jamais, 0, jour - 1 - derniere))
    return np.where(jamais, seg_j, 3 + f * len(RECENCES) + r)


class Historique:
    """
    État glissant des clients : dernière commande et commandes des 365 derniers
    jours, mis à jour jour après jour. Les jours sont des ordinaux (date.toordinal()).
    """

    def __init__(self, inscriptions, commandes_par_jour, premier_jour):
        self.inscription = np.array(inscriptions, dtype=np.int64)
        self.derniere = np.full(len(inscriptions), JAMAIS, dtype=np.int64)
        self.n365 = np.zeros(len(inscriptions), dtype=np.int64)
        self.par_jour = defaultdict(list, {j: list(c) for j, c in commandes_par_jour.items()})
        for j in sorted(k for k in self.par_jour if k < premier_jour):
            for c in self.par_jour[j]:
                self.derniere[c] = max(self.derniere[c], j)
                if j >= premier_jour - 365:
                    self.n365[c] += 1
        self.jour = premier_jour

    def ajouter_client(self, jour_inscription):
        self.inscription = np.append(self.inscription, jour_inscription)
        self.derniere = np.append(self.derniere, JAMAIS)
        self.n365 = np.append(self.n365, 0)
        return len(self.inscription) - 1

    def noter(self, client, jour):
        self.par_jour[jour].append(client)

    def jour_suivant(self):
        """Passe au jour suivant : les commandes du jour entrent, celles d'il y a 365 jours sortent."""
        for c in self.par_jour.get(self.jour, []):
            self.derniere[c] = self.jour
            self.n365[c] += 1
        for c in self.par_jour.get(self.jour - 365, []):
            self.n365[c] -= 1
        self.jour += 1

    def segments(self):
        return segments(self.jour, self.inscription, self.derniere, self.n365)


def mesurer_taux(clients, commandes, annee=2025):
    """
    clients : [(indice, date d'inscription)] ; commandes : [(indice client, date)].
    Renvoie ({segment: (commandes, clients-jours, taux)}, taux du jour d'inscription).
    """
    debut, fin = date(annee, 1, 1).toordinal(), date(annee + 1, 1, 1).toordinal()
    inscription = {i: d.toordinal() for i, d in clients}
    n = max(inscription) + 1 if inscription else 0
    insc = np.full(n, 10**9, dtype=np.int64)
    for i, d in inscription.items():
        insc[i] = d
    par_jour = defaultdict(list)
    for c, d in commandes:
        par_jour[d.toordinal()].append(c)
    h = Historique(insc, par_jour, debut)
    cmd = np.zeros(len(SEGMENTS))
    jours = np.zeros(len(SEGMENTS))
    for j in range(debut, fin):
        presents = insc < j
        seg = h.segments()
        jours += np.bincount(seg[presents], minlength=len(SEGMENTS))
        for c in par_jour.get(j, []):
            if presents[c]:
                cmd[seg[c]] += 1
        h.jour_suivant()
    inscrits = [i for i, d in inscription.items() if debut <= d < fin]
    jour_meme = {c for c, d in commandes if d.toordinal() == inscription.get(c)}
    taux_insc = sum(1 for i in inscrits if i in jour_meme) / len(inscrits) if inscrits else 0.0
    mesures = {s: (int(cmd[k]), int(jours[k]), cmd[k] / jours[k] if jours[k] else 0.0)
               for k, s in enumerate(SEGMENTS)}
    return mesures, taux_insc


def mesurer_depuis_la_base(annee=2025):
    """Lit les clients et les commandes de l'historique (avant le 01/01 de l'année suivante)."""
    from clients.models import Client
    from commandes.models import Commande

    ids = {}
    clients = []
    for cid, d in Client.objects.order_by("client_id").values_list("client_id", "date_inscription"):
        ids[cid] = len(ids)
        clients.append((ids[cid], d.date()))
    fin = date(annee + 1, 1, 1)
    commandes = [(ids[c], d.date()) for c, d in Commande.objects.filter(date_commande__lt=fin)
                 .values_list("client_id", "date_commande")]
    return mesurer_taux(clients, commandes, annee)


def tirer_acheteurs(rng, segments_jour, eligibles, k, pro=None):
    """
    Tire k clients différents parmi les éligibles, avec un poids égal au taux de leur segment,
    propre à leur type de client si `pro` (un booléen par client) est donné.
    """
    idx = np.flatnonzero(eligibles)
    if k <= 0 or len(idx) == 0:
        return np.array([], dtype=np.int64)
    if pro is None:
        p = np.array([TAUX[s] for s in SEGMENTS])[segments_jour[idx]]
    else:
        t_part = np.array([TAUX_PAR_TYPE["particulier"][s] for s in SEGMENTS])
        t_pro = np.array([TAUX_PAR_TYPE["professionnel"][s] for s in SEGMENTS])
        seg = segments_jour[idx]
        p = np.where(pro[idx], t_pro[seg], t_part[seg])
    if p.sum() == 0:
        return np.array([], dtype=np.int64)
    k = min(k, int(np.count_nonzero(p)))
    return rng.choice(idx, size=k, replace=False, p=p / p.sum())

