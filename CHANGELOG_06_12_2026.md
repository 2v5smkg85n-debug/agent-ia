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
- Le veto passe par l'entonnoir du bot (couche « plugin ») : si cette couche est désarmée sur le VPS, le plafond ne bloque pas. À contrôler avec `python3 entonnoir.py desarmees`.
- `plugin_sante.py` déplace un module vers `plugins_disabled/` s'il refuse plus de 95 % des entrées sur 15 tentatives ou plus.

## Réglages et retour arrière

Dans le `.env` du VPS, relu à chaque appel, sans redémarrage :

- `PLAFOND_CREUX=2` (valeur par défaut ; `0` coupe la règle)
- `PLAFOND_CREUX_STRATEGIES=rsi_oversold` (familles comptées, séparées par des virgules)

Retour arrière : `PLAFOND_CREUX=0`, ou supprimer `plugins/plafond_creux.py`.

État : `python3 plugins/plafond_creux.py`

## Tests

`tests/test_plafond_creux.py` (4 tests, dont le rejeu des huit trades du 24 novembre). Suite complète : 313 tests réussis en Python 3.10.
