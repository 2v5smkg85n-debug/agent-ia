# Changements du 6 décembre 2026 — plafond d'achats de creux

## Ce qui change

Un seul ajout : `plugins/plafond_creux.py`. Le bot refuse un nouvel achat de creux (`rsi_oversold`) tant que deux achats de creux sont déjà ouverts. Les autres stratégies ne sont pas touchées, aucune position n'est fermée, `paper_trading.py` n'est pas modifié : le bot charge ce module tout seul.

## Pourquoi

Le 24 novembre 2026, le bot a ouvert sept achats de creux dans un marché qui baissait toute la journée, dont quatre en même temps avant le premier stop. Résultat : sept stops, −16,13 € sur une journée à −17,67 €. Plusieurs achats de creux ouverts ensemble sont le même pari répété.

## Mesures faites sur le journal du VPS

Rejeu sur les 107 lignes du journal papier (96 positions, du 18 octobre au 3 décembre 2026, total −25,73 €). Le rejeu retire des positions sans deviner ce que le bot aurait fait à la place.

| Règle | Positions évitées | Dont gagnantes | Effet le 24/11 | Effet les autres jours | Effet total |
|---|---|---|---|---|---|
| Deux stops dans la journée, puis plus d'ouverture | 10 | 5 | +2,74 € | −2,08 € | +0,66 € |
| Plafond à 1 achat de creux | 10 | 4 | +12,50 € | −5,16 € | +7,34 € |
| Plafond à 2 (retenu) | 4 | 0 | +9,51 € | aucun | +9,51 € |
| Plafond à 3 | 2 | 0 | +5,48 € | aucun | +5,48 € |

- La règle des deux stops est écartée : elle coûte de l'argent en dehors du 24 novembre.
- Achats de creux hors 24 novembre : 18 positions, 13 gagnantes, +8,76 €.

## Réserves

- Tout le bénéfice mesuré du plafond vient d'une seule journée, et le seuil a été choisi après avoir vu les données. C'est une limite de risque, pas une promesse de gain.
- Le veto passe par l'entonnoir du bot. Contrôle fait à 3 h 03 sur le VPS : la couche commune « plugin » y est désarmée, donc le plafond installé ne bloquait rien (voir la section suivante).
- `plugin_sante.py` déplace un module vers `plugins_disabled/` s'il refuse plus de 95 % des entrées sur 15 tentatives ou plus.

## Réglages et retour arrière

Dans le `.env` du VPS, relu à chaque appel, sans redémarrage :

- `PLAFOND_CREUX=2` (valeur par défaut ; `0` coupe la règle)
- `PLAFOND_CREUX_STRATEGIES=rsi_oversold` (familles comptées, séparées par des virgules)

Retour arrière : `PLAFOND_CREUX=0`, ou supprimer `plugins/plafond_creux.py`.

État : `python3 plugins/plafond_creux.py`

## Tests

`tests/test_plafond_creux.py` (4 tests, dont le rejeu des huit trades du 24 novembre). Suite complète : 313 tests réussis en Python 3.10.

## Correction : une couche propre au plafond

Constat sur le VPS après l'installation : la couche « plugin » de l'entonnoir est désarmée (mesurée nuisible), à cause des trois autres modules du dossier `plugins/`. Un refus de module y est noté, puis le signal continue. Le plafond était donc posé mais sans effet.

Ce qui change :

- `plugins/plafond_creux.py` déclare sa couche : `COUCHE = "plafond_creux"`.
- `paper_trading.py`, une ligne : la couche d'un refus de module n'est plus « plugin » en dur, c'est celle que le module déclare, et « plugin » pour ceux qui n'en déclarent pas. Les trois autres modules gardent leur état (désarmés).
- `installer_plafond_couche.py` pose cette ligne sur le VPS : contrôle que la ligne attendue est présente une seule fois, sauvegarde dans `sauvegardes/plafond_couche/`, contrôle de syntaxe, redémarrage de `paper_trading.service`, et retour automatique à l'ancienne version si le bot ne repart pas. Annuler : `python3 installer_plafond_couche.py annuler`.

La nouvelle couche démarre armée et reste mesurée par l'entonnoir comme les autres filtres : il la désarmerait s'il la mesurait nuisible (30 refus jugés ou plus, et un bilan de −10 R ou moins). Pour la forcer : `ENTONNOIR_PLAFOND_CREUX=1` dans `.env` (toujours bloquante) ou `=0` (jamais).

Vérifié ici, pas sur le VPS : 317 tests réussis en Python 3.10, dont 4 nouveaux ; l'installateur essayé sur une copie du fichier du dépôt dans sept cas (module ancien, pose, relance, annulation, bot qui ne repart pas, service arrêté, couche coupée). Le `paper_trading.py` du VPS est plus ancien que celui du dépôt : l'installateur s'arrête sans rien changer s'il n'y trouve pas exactement la ligne attendue.

## Autres pistes mesurées sur le journal

Mesure du 6 décembre à 3 h 03 sur les 96 positions du journal (18/10 au 3/12/2026). Aucune de ces pistes n'est installée.

| Piste | Mesure | Lecture |
|---|---|---|
| Périodes | avant le 11/11 : 68 positions, −0,56 € ; du 11 au 25/11 : 14 positions, −20,97 €, mise moyenne 70 € ; depuis le 26/11 : 14 positions, −4,20 €, mise moyenne 44 € | l'essentiel de la perte vient des deux semaines où la mise était multipliée par 2,5 (corrigé le 25/11) |
| Frais | 9,30 € payés ; total avant frais −16,43 € ; 1 position gagnante avant frais et perdante après | les frais ne sont pas la cause principale |
| Positions déjà ouvertes à l'entrée | 0 ou 1 : 74 positions, −15,65 € ; 2 : 17, +0,70 € ; 3 ou plus : 5, 0 gagnante, −10,77 € | les 5 positions « 3 ou plus » sont presque sûrement celles du 24/11 : même événement que le plafond, pas une preuve de plus |
| Rachat après un stop | moins de 6 h : 8 positions, 3 gagnantes, −1,53 € ; 6 à 24 h : 5, 5 gagnantes, +4,08 € ; 1 à 3 jours : 14, 4 gagnantes, −7,01 € | pas de règle défendable, les groupes sont trop petits et se contredisent |
| Durée | moins de 12 h : 66 positions, 20 gagnantes, −30,28 € ; 12 à 24 h : 27, 18 gagnantes, +4,52 € | effet mécanique : une position stoppée est courte par construction |
| Stratégies | donchian_breakout 4 positions, 0 gagnante, −4,05 € ; consensus_reversion 4, 0 gagnante, −2,72 € ; volume_spike 15, 6 gagnantes, −3,95 € | échantillons trop petits pour retirer une stratégie ; le registre du bot tranche à 15 ou 30 trades |

Point à creuser : la part des positions stoppées monte de 31 % avant le 11/11 (21 sur 68) à 57 % depuis le 26/11 (8 sur 14). Sur 14 positions l'écart peut venir du hasard ; la distance des stops avant et après le 11/11 n'a pas encore été mesurée.
