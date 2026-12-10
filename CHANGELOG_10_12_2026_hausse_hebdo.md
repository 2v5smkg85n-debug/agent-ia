# Changements du 10 décembre 2026 — le momentum hebdomadaire entre dans le bot papier

Demande (20 h 11) : « Ajoute le momentum hebdomadaire sans condition bitcoin au bot papier ».

## Ce qui est ajouté

Une stratégie de plus dans la famille « tendance » du bot papier. Son nom dans le bot est `hausse_hebdo` : le mot « momentum » désigne déjà une ancienne stratégie du bot, mesurée perdante et sur sa liste noire.

| Point | Règle |
|---|---|
| Achat | la dernière bougie journalière terminée clôture plus haut que celle d'il y a 28 jours |
| Condition sur le bitcoin | aucune (ton choix) |
| Tenue | 7 jours, puis sortie au prix du moment |
| Stop | large : 2 × l'amplitude moyenne des 14 derniers jours, borné entre 3 % et 30 % |
| Objectif | 3 × le stop, puis stop suiveur (presque jamais atteint en une semaine) |
| Répétition | un essai par crypto par 7 jours |
| Positions | une seule à la fois (stratégie « candidate » au registre) |

Deux fichiers de code changent : `strategies_tendance.py` (le signal, le stop large, la pause de 7 jours) et `journal_erreurs.py` (la taille). Le droit d'ouvrir est écrit dans `registre_strategies.json`. Rien d'autre n'est touché : la porte d'entrée, la protection du capital, les règles du journal des erreurs et le registre restent en place, aucun filtre n'est retiré ni assoupli.

## La taille, à savoir

Le bot risque environ 1 € par trade : taille = risque ÷ (stop + frais). Avec un stop de 15 %, cela donne 6 à 7 €, sous le minimum du bot (10 €) : toutes les entrées auraient été refusées. La taille est donc portée à 10 €, et la perte au stop devient environ 1,5 € (3,02 € au pire, avec un stop de 30 %). C'est ce vrai risque qui est annoncé à la porte, et le plafond existant de 1 % du capital est vérifié.

## Ce que dit la mesure

Calcul : `rejeu_candidates.py` du dépôt, bougies Kraken en euros, 37 cryptos, 2018 → 30/09/2026, frais 0,2 %, dans l'environnement de travail (pas sur le VPS).

| Mesure | Résultat |
|---|---|
| Net par trade, 4 395 trades | +1,88 % [+0,27 ; +3,48] |
| Avec le stop large, en R | +0,107 R [−0,010 ; +0,224] |
| Bitcoin sous sa moyenne de 84 jours | −0,85 % [−3,27 ; +1,57] |
| Bitcoin au-dessus | +2,72 % [+0,78 ; +4,66] |

La borne basse de la version avec stop touche zéro, et dans un marché baissier comme aujourd'hui il n'y a pas de preuve dans un sens ni dans l'autre. Aucun gain n'est garanti.

Écarts entre le bot et la mesure : le bot peut entrer n'importe quel jour (les sept jours de départ mesurés donnent +1,88 à +2,33 %), il garde un objectif à 3 × le stop, il borne le stop entre 3 % et 30 %, il ne tient qu'une position à la fois au lieu de toutes les cryptos en hausse, et ses filtres peuvent refuser l'entrée.

## Ce qui a été vérifié, et où

Dans l'environnement de travail, pas sur le VPS :

- 29 tests nouveaux (`tests/test_hausse_hebdo.py`) et la suite complète : 539 verts ;
- pose, « déjà posé », `etat`, `annuler` et retour arrière automatique, de bout en bout dans un dossier à part, avec Python 3.10 ;
- la boucle de sorties du bot tient bien une position à −8 % après trois jours, la ferme au stop large et à la barrière de 7 jours ;
- essai sur les prix réels du 10/12 à 19 h 26 UTC : sur six cryptos, seule ALGO est en hausse sur 28 jours (+5,5 %, stop large 28,72 %). Avec le réglage du VPS (règle du bitcoin coupée), la porte refuse à cet instant pour « flux d'ordres vendeur sur 30 minutes ». Ce filtre change d'une minute à l'autre.

## Commandes

Poser : voir le message de livraison (adresse épinglée sur le commit).

État : `cd ~/agent-ia && python3 installer_hausse_hebdo.py etat ; echo fin`

Retirer : `cd ~/agent-ia && python3 installer_hausse_hebdo.py annuler ; echo fin`

Couper sans désinstaller : `HAUSSE_HEBDO=0` dans `.env`, puis redémarrage du bot.
