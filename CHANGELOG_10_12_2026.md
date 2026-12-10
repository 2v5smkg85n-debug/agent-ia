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

## Suite du 10 décembre : le créneau 12 h - 16 h et les stops d'urgence

### Le rapport du VPS

508 trades fermés du 24/09 au 06/12/2026 : −109,37 €, 49 % de gagnants, gain moyen 1,00 €, perte moyenne 1,37 €. Les stops d'urgence (27 trades) coûtent −52,54 €, soit −1,95 € par trade contre −1,07 € pour un stop normal. Le créneau 12 h - 16 h UTC ressort à −51,43 € sur 103 trades.

### Le créneau rejoué sur huit ans

Règle écrite avant de regarder : le créneau est déclaré mauvais seulement si son écart avec les autres heures a un intervalle à 95 % entièrement sous zéro (rééchantillonnage par journées) et s'il fait moins bien au moins 6 années sur 9.

Données : bougies d'une heure de Kraken en euros, 37 cryptos, du 01/01/2018 au 30/09/2026, 459 105 trades virtuels (même total que le rejeu du 27/11), dont 448 018 pour les stratégies courtes. Script : `recherche/creneaux_horaires.py`, lancé après `python3 rejeu_historique.py telecharger` puis `tout`.

| Créneau d'entrée (UTC) | Trades | R net moyen [intervalle 95 %] | R avant frais |
|---|---|---|---|
| 00 h - 04 h | 70 314 | −0,107 [−0,142 ; −0,073] | +0,006 |
| 04 h - 08 h | 68 318 | −0,135 [−0,170 ; −0,102] | −0,013 |
| 08 h - 12 h | 77 123 | −0,137 [−0,171 ; −0,104] | −0,009 |
| 12 h - 16 h | 81 310 | −0,133 [−0,165 ; −0,100] | −0,021 |
| 16 h - 20 h | 78 944 | −0,104 [−0,141 ; −0,068] | +0,008 |
| 20 h - 24 h | 72 009 | −0,086 [−0,125 ; −0,052] | +0,027 |

Écart du créneau 12 h - 16 h avec le reste : −0,019 R [−0,043 ; +0,005], moins bien 6 années sur 9. En ne gardant qu'un trade par signal : −0,008 R [−0,041 ; +0,029], 5 années sur 9. Aucune stratégie prise seule n'a un écart dont l'intervalle exclut zéro. Contrôle sur la session américaine du code (13 h - 17 h) : +0,007 R [−0,019 ; +0,034].

Verdict selon la règle : la première condition n'est pas remplie, donc bruit. Le créneau n'est pas pire que les autres de façon démontrable ; tous les créneaux perdent après frais et sont proches de zéro avant frais.

Limites : stratégies nues (ni la porte d'entrée ni les sorties réelles du bot), `ia_autonome` et `essai_bougies` non rejouables, prix Kraken et non Revolut X, heure UTC alors que l'ouverture américaine se déplace d'une heure avec l'heure d'été.

### La commande des stops d'urgence

`python3 ou_part_l_argent.py urgence` : lecture seule, comme le reste du script. Elle affiche la comparaison urgence contre stop normal (mise, perte en %, seuil), le classement « seuil plus loin que le stop prévu / plus serré / stop non noté », les répartitions par crypto, stratégie, mois, heure, durée, la liste un par un, puis les mises et les frais estimés (0,2 % aller-retour) pour tous les trades.

Ce que dit le code (`paper_trading.py`) : le stop d'urgence est testé avant le stop normal, à `stop prévu + 0,3 %` (ou 0,8 % sans stop noté, plafonné à 1,3 % hors tendance), et ferme à ce seuil avec 0,1 % de glissement ; le stop normal ferme au prix du stop avec 0,05 %. La boucle passe toutes les 60 secondes. Deux causes possibles, à départager avec la sortie de la commande : le prix traverse le stop et les 0,3 % entre deux passages, ou le plafond de 1,3 % coupe avant un stop prévu plus large.

Tests : 9 pour ce script (2 nouveaux), 429 pour la suite complète. Rien n'est changé dans le bot.

### Lecture de la sortie du VPS (stops d'urgence)

Les 27 stops d'urgence se rangent en trois groupes :

| Période | Trades | Perte | Seuil d'urgence | Stop prévu noté |
|---|---|---|---|---|
| 26/09 au 01/10 | 11 | −29,89 € | 1,5 % fixe | non |
| 10/10 au 16/10 | 12 | −17,79 € | 0,8 % | non |
| 29/10 au 03/12 | 4 | −4,85 € | stop prévu + 0,3 % | oui |

- Fin septembre, le code fixait le stop normal à 1,0 % et l'urgence à 1,5 % (version du 02/10, commit `3069740`). Huit des onze trades tombent le 28/09 entre 03 h 25 et 09 h 02 UTC.
- Du 10 au 16/10, l'urgence était à 0,8 %, soit le plafond du stop normal. Quand le stop réglé valait 0,8 %, l'urgence, testée en premier, a pris sa place : c'est alors un stop normal sous un autre nom. Les données ne disent pas quel était le stop réglé ces jours-là.
- Depuis le nouveau départ du 17/10 : 4 stops d'urgence sur 108 trades. Le surcoût par rapport à un stop normal (0,35 % de la mise) fait environ 0,60 € au total.

Correction : le surcoût réel des stops d'urgence par rapport à des stops normaux est d'environ 10 à 16 € sur les 52,54 €, pas 52,54 €. Le reste aurait été perdu aussi avec un stop normal. Dire que ces stops pesaient « 48 % de la perte » était trompeur.

Correction : le bot ne regarde pas les stops toutes les 60 secondes seulement. Un contrôle rapide des prix tourne entre deux passages depuis le 15/09 (commit `4a46af7`).

### Les frais

Mise moyenne 128,51 € sur 508 trades, soit environ 65 280 € échangés avec un capital de 1 000 €. Frais estimés à 0,2 % aller-retour : 130,57 €. Résultat : −109,37 € ; avant frais : environ +21,20 €, soit +0,03 % par trade. L'estimation est cohérente avec les lignes : une perte de 3,63 € sur 202,38 € correspond à 1,6 % de baisse plus 0,2 % de frais.

Trois mesures disent la même chose : les 508 trades du bot, le rejeu de huit ans et le rejeu par créneau horaire. Avant frais, les stratégies courtes sont à zéro ; après frais, elles perdent les frais.
