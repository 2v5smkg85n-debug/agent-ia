# Changements du 10 décembre 2026 — où part l'argent, et la vente à la baisse

Demande : « Pourquoi je reste bloqué et mon bot évolue pas ? », puis accord sur le plan en quatre points et « je voudrais que il trade pas que dans la hausse ».

## En une phrase

Un script de lecture seule, `ou_part_l_argent.py`, découpe tous les trades fermés du bot papier pour montrer où l'argent s'est perdu ; et une recherche mesure sur dix ans ce qu'aurait donné la vente à la baisse. Rien n'est changé au bot, aucun réglage, aucun service.

## 1. `ou_part_l_argent.py`

- Ouvre `agent_ia.sqlite` en lecture seule (`mode=ro`), n'importe aucun module du bot, n'appelle aucun réseau, n'écrit aucun fichier.
- Tableaux : ensemble (avec le taux de réussite qu'il faudrait pour être à zéro), avant et depuis le nouveau départ du 17/10, par mois, par stratégie, par crypto, par type de sortie, par durée, par heure d'ouverture, par taille du mouvement, les dix pires trades, les plus gros trous.
- Les groupes de moins de 5 trades sont fondus dans « autres ». Les types de sortie ne figurent pas dans « les plus gros trous » : un stop perd toujours, ce n'est pas une information.
- Commande : `python3 ou_part_l_argent.py` (tout l'historique) ou `python3 ou_part_l_argent.py 2026-10-17` (depuis une date).
- Tests : `tests/test_ou_part_l_argent.py`, 7 tests (totaux exacts, découpes qui se recoupent, valeurs manquantes, base absente ou illisible, base inchangée à l'octet près après passage, aucun fichier créé, aucun appel réseau). Suite complète : 427 tests verts en Python 3.10.
- Non vérifié : le résultat sur le serveur. Je n'ai testé que sur des bases d'essai qui reprennent le schéma de `etat_sqlite.py`.

## 2. La vente à la baisse, mesurée

Fichier : `recherche/vente_a_la_baisse.py`. Hors du bot : importé par rien, ne tourne pas sur le serveur.

Règles fixées avant de voir un résultat, miroir exact de la stratégie du module réel : vente quand la clôture du jour passe sous le plus bas des 20 jours précédents, stop à 2 fois l'amplitude moyenne de 20 jours au-dessus, sortie quand la clôture repasse au-dessus du plus haut des 10 jours précédents, 8 positions au plus, les 20 paires les plus échangées, et seulement quand le bitcoin clôture sous sa moyenne de 100 jours.

Données : archive publique des bougies journalières Kraken, 617 paires en euros, du 1er janvier 2017 au 30 septembre 2026 (source : https://support.kraken.com/articles/360047124832). « R » = la somme risquée par trade.

Contrôle : le même code, côté achat avec 0,8 % de frais par côté, redonne les chiffres du 29/11 année par année de 2018 à 2026 (−25, +20, +225, +21, −17, −10, +52, −19, +3 contre −24, +23, +227, +37, −16, −9, +52, −19, +3). 2017 diffère (+368 contre +73) à cause d'un seul trade sur l'ether ouvert le 4 janvier 2017.

| Variante de vente | Trades | Moyenne par trade [intervalle 95 %] | Années gagnantes | Total |
|---|---|---|---|---|
| Miroir, frais des contrats 0,05 % par côté | 377 | +0,04 R [−0,21 ; +0,32] | 3 sur 10 | +16 R |
| Miroir, frais 0,8 % par côté | 377 | −0,07 R [−0,32 ; +0,20] | 2 sur 10 | −27 R |
| Miroir, avec un coût de portage de 0,03 % par jour | 377 | −0,01 R [−0,25 ; +0,26] | 3 sur 10 | −3 R |
| Bitcoin et ether seulement | 71 | +0,22 R [−0,24 ; +0,72] | 5 sur 10 | +15 R |
| Paires qui ont un contrat Kraken aujourd'hui | 375 | +0,04 R [−0,20 ; +0,29] | 4 sur 10 | +14 R |
| Sans le filtre bitcoin | 551 | −0,00 R [−0,20 ; +0,22] | 3 sur 10 | −1 R |

Par année, variante miroir : 2017 −11, 2018 +39, 2019 −9, 2020 −2, 2021 −5, 2022 +23, 2023 −12, 2024 −6, 2025 −5, 2026 +5. À comparer à l'achat sur la même période : +618 R (dont +368 en 2017).

Frais des contrats : 0,02 % pour un ordre posé, 0,05 % pour un ordre exécuté tout de suite, premier palier (source : https://www.kraken.com/pro/fees).

### Ce que cela veut dire

- La vente à la baisse n'a pas d'avantage prouvé : la moyenne est proche de zéro et l'intervalle contient zéro dans toutes les variantes.
- Elle gagne pendant les deux grandes baisses (2018, 2022) et perd un peu les huit autres années. C'est une assurance, pas un moteur.
- L'achat de cassures quand le bitcoin est sous sa moyenne fait pire les années de baisse (2022 : −33 R contre −17 ; 2025 : −29 contre −19).

### Limites

- Bougies au comptant en euros, pas les prix des contrats ; le coût de portage réel n'est pas rejoué (la variante à 0,03 % par jour est une hypothèse).
- Six variantes regardées : aucune n'est retenue comme « la bonne », pour ne pas choisir après coup.
- Les cryptos sorties de la cote pendant une vente ne sont pas comptées.
- La liste des contrats est celle d'aujourd'hui : en 2018, la plupart n'existaient pas.

## Ce qui n'a pas été fait

Aucune vente à la baisse n'est installée, ni en réel ni en virtuel. La décision reste à prendre.
