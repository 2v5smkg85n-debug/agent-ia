# Changements du 25 décembre 2026 (soir) — l'équipe de hausse_hebdo

## Ta demande

« Fais tout, construis les quatre chantiers et teste ici avant de me donner la commande. »

Les quatre chantiers :

1. une équipe d'agents dédiée à `hausse_hebdo`, la seule stratégie qui ouvre ;
2. un classement quotidien des candidats, sans aucun droit, comparé à ce que le bot a pris ;
3. un message quand un carnet devient « confirmé », et un chemin « carnet confirmé → essai dans le bot à blanc » que toi seul déclenches ;
4. ranger les carnets qui ne peuvent rien apprendre, et faire noter par le banc le régime du bitcoin de chaque cas `hausse_hebdo`.

## Ce qui ne change pas

- Les agents n'ont toujours aucun droit d'ouvrir. Ils n'écrivent dans aucun fichier du bot.
- Aucune sécurité n'est retirée. La garde de baisse, les 200 € de liquidités, les places, la protection du capital et les filtres restent comme ils sont.
- Sans essai lancé par toi, le bot à blanc fait exactement ce qu'il faisait : même règle, même stop, même tenue de 7 jours.
- Les 945 autres métiers gardent leur numéro, leur question et leur code.

## Chantier 1 — 55 régleurs de hausse_hebdo

55 agents changent de métier. Ils occupaient les numéros 520 à 571 et 589 à 591 : réglages des achats de creux et de cassure, fréquence des stops courts, achat retardé — des stratégies qui n'ouvrent plus. Il y a toujours 1 000 métiers, un agent par métier.

Chacun rejoue la règle exacte du bot sur les bougies d'un jour (hausse sur 28 jours, stop à 2 fois l'écart habituel de 14 jours borné entre 3 % et 30 %, revente après 7 jours, un essai par crypto tous les 7 jours), puis change un seul point :

| Numéros | Question |
|---|---|
| 520 à 528 | le bitcoin : au-dessus ou sous sa moyenne de 84 jours, en hausse ou en baisse sur 28 jours |
| 529 | la règle exacte du bot, sans rien changer (le point de repère) |
| 530 à 535 | la tenue : 3, 14, 21 ou 28 jours au lieu de 7 |
| 536 à 546 | le stop : plus serré, plus large, sans stop, jugé à la clôture, remonté au prix d'achat |
| 547 à 550 | combien de fois le stop est touché en 7 jours |
| 551 à 554 | vendre dès un objectif de gain, stop suiveur |
| 555 à 562 | la force de la hausse, le rang parmi les cryptos, la hausse sur 7 jours |
| 563 à 567 | la part des cryptos en hausse |
| 568 à 571 | hausse regardée sur 14, 42 ou 56 jours ; volume de la semaine |
| 589 à 591 | la taille du stop calculé ; l'achat après un stop touché |

Conséquence : les carnets des métiers remplacés sont rangés dans `carnets_fermes.json` avec la raison « métier remplacé ». Ils ne sont pas effacés.

## Chantier 2 — le classement du jour

Une fois par jour, après la clôture, les agents notent la liste des cryptos que la règle `hausse_hebdo` accepterait, de la plus forte hausse à la plus faible, avec le stop calculé, le régime du bitcoin et la part des cryptos en hausse. C'est une note : le bot ne la lit pas.

```
cd ~/agent-ia && python3 agents_mille.py classement ; echo fin
```

La commande montre le classement du jour, puis pour chaque essai `hausse_hebdo` du bot : son rang ce jour-là et son résultat. Après quelques semaines, elle dit aussi si le haut du classement fait mieux que le bas.

Fichiers : `agents_mille_etat/classement_hebdo.jsonl` (400 jours gardés) et `classement_hebdo.json`. Au premier passage, les 35 derniers jours sont reconstitués à partir des bougies et marqués comme tels.

## Chantier 3 — du carnet confirmé à l'essai

Le message Telegram d'un carnet qui change de statut existait depuis le 13/12. Il reçoit une ligne de plus quand le carnet d'un régleur de `hausse_hebdo` devient « confirmé » et que sa règle est essayable : la commande pour l'essayer.

Nouveau fichier `essai_papier.py` :

| Commande | Effet |
|---|---|
| `python3 essai_papier.py` | l'essai en cours, et les régleurs essayables |
| `python3 essai_papier.py lancer N` | lance l'essai du régleur n° N, refusé si son carnet n'est pas « confirmé » |
| `python3 essai_papier.py lancer N sans-preuve` | lance quand même ; c'est écrit en clair dans le bilan |
| `python3 essai_papier.py bilan` | trades avant et pendant l'essai, refus comptés |
| `python3 essai_papier.py arreter` | remet les réglages d'avant |

Deux sortes d'essai :

- un réglage (tenue, stop, durée de la hausse) : une ligne `HAUSSE_HEBDO_…` est écrite dans `.env`, la valeur d'avant est gardée, le bot est relancé. Les positions déjà ouvertes gardent leur stop et leur date de sortie ;
- une condition (bitcoin, force, rang, part des cryptos en hausse, volume, taille du stop) : elle ne peut que refuser un achat que la règle aurait fait. Elle n'ajoute jamais d'achat. Le bot la calcule lui-même sur ses propres bougies fermées ; il ne lit aucun fichier des agents. Si elle ne peut pas être calculée, le bot fait comme d'habitude.

Garde-fous : un seul essai à la fois ; 42 régleurs sur 55 sont essayables ; les 13 autres sont refusés avec la raison. Un essai « sans aucun stop » est toujours refusé, parce qu'il retirerait une sécurité.

Pour que le bot puisse tenir autre chose que 7 jours, `hausse_hebdo` a maintenant sa propre durée de tenue (`HAUSSE_HEBDO_BARRIERE_H`). Sans réglage, elle vaut 168 heures comme avant.

## Chantier 4 — carnets muets, régime du bitcoin

- Un carnet « presque oui » est rangé s'il n'a reçu aucun cas 14 jours après la première tenue possible, ou si 20 cas lui demanderaient plus d'un an au rythme de son historique. Un carnet de « oui » n'est jamais rangé par cette règle. Un carnet trop lent n'est plus ouvert.
- Un carnet sans cas dit maintenant pourquoi : « aucun cas possible avant le JJ/MM » tant que la tenue n'est pas écoulée.
- Le banc note, à l'ouverture de chaque cas `hausse_hebdo`, si le bitcoin est au-dessus ou sous sa moyenne de 84 jours. Son compte rendu sépare les deux groupes. Les cas ouverts avant la pose sont dits « régime non noté ».

## Ce que la mesure dit ici

Mesuré ici sur 8 ans de bougies Kraken et 32 cryptos, frais Kraken de 1,6 % par aller-retour. Pas encore mesuré sur le VPS. Ces chiffres n'ont pas la correction d'ensemble que les agents appliquent aux 1 000 questions : ce sont des pistes, pas des preuves.

| Question | Résultat net par achat |
|---|---|
| Règle exacte du bot (5 012 cas) | −0,26 % (environ +1,14 % aux frais du bot à blanc, 0,2 %) |
| Bitcoin au-dessus de sa moyenne de 84 jours (3 671 cas) | +0,50 % |
| Bitcoin sous sa moyenne de 84 jours (1 330 cas) | −2,29 % |
| Bitcoin en baisse sur 28 jours | −2,78 % |
| Moins de la moitié des cryptos en hausse | −1,9 à −2,7 % |
| Plus des trois quarts des cryptos en hausse | +1,02 % |
| Tenue de 14 / 21 / 28 jours | +0,72 % / +1,76 % / +2,37 % |
| Hausse de plus de 50 % sur 28 jours (575 cas) | +1,92 % |
| Stop à 1 fois / 1,5 fois l'écart | −0,30 % / −0,21 % par rapport au réglage du bot |
| Sans stop / stop jugé à la clôture | +0,38 % / +0,37 % par rapport au réglage du bot |
| Vente dès 10, 20 ou 30 % de gain | −0,67 % / −0,45 % / −0,25 % par rapport au réglage du bot |

Le stop du bot est touché dans 22 % des cas en 7 jours ; 53 % avec un stop deux fois plus serré, 10 % avec un stop une fois et demie plus large.

Le constat le plus net : sur 8 ans, la règle perd quand le bitcoin est sous sa moyenne de 84 jours (écart de 2,79 points avec l'autre régime). C'est le cas en ce moment, et 20 places viennent d'être ouvertes. Je ne change rien à ta décision ; le régleur n° 524 (« pas d'achat quand le bitcoin est sous sa moyenne ») est essayable quand tu veux.

La tenue plus longue ressort bien dans le calcul, mais la revente à 14 jours au lieu de 7 n'est pas confirmée sur la période de validation.

## Les fichiers

| Fichier | Rôle |
|---|---|
| `agents_mille_metiers.py` | les 55 régleurs et leur mesure |
| `agents_mille_hebdo.py` | nouveau : le classement quotidien |
| `agents_mille.py` | carnets muets, message, classement dans le compte rendu, commande `classement` |
| `essai_papier.py` | nouveau : l'essai dans le bot à blanc |
| `strategies_tendance.py` | durée de tenue propre, régime du bitcoin pour le banc, crochet d'essai (ne peut que refuser) |
| `journal_erreurs.py` | la barrière de temps de `hausse_hebdo` lit sa propre durée |
| `banc_essai.py` | régime du bitcoin noté et montré |
| `installer_equipe_hebdo.py` | pose, `etat`, `annuler` |
| `tests/test_equipe_hebdo.py` | 27 tests |

## Ce qui a été testé, et où

Testé ici, pas sur le VPS :

- 1 000 métiers, questions et codes différents ; seuls les 55 numéros prévus changent ;
- la règle de référence des régleurs est celle du bot, stop compris ;
- aucune condition ne regarde après la clôture du jour du signal ;
- le classement : noté une fois par jour, rien n'est écrit hors du dossier des agents, comparaison avec un faux portefeuille ;
- l'essai : refusé sans carnet confirmé, refusé sans stop, un seul à la fois, `.env` remis à l'identique à l'arrêt, une condition ne fait que refuser, une panne de l'essai ne bloque rien ;
- le banc : régime noté pour `hausse_hebdo` seulement, compte rendu séparé ;
- l'installateur sur une copie de la version publiée et sur une copie proche du VPS (agents du 13/12, sans l'agent n° 1071) : pose, seconde pose sans effet, `etat`, `annuler` qui rend les fichiers à l'identique, version inconnue d'un fichier = rien n'est changé ;
- un tour complet des 1 000 agents sur 8 ans de bougies : 1 000 verdicts en 88 secondes, 589 Mo de mémoire (la limite du service est de 1 500 Mo), trois carnets d'anciens métiers rangés « métier remplacé », 35 jours de classement notés, tour suivant en 3 secondes ;
- la suite complète des tests du dépôt.

Non testé : le comportement sur le VPS, la relance des services, le message Telegram réel, et le résultat en argent.

## À savoir

- Un carnet ne compte que les cas terminés après son ouverture. « Confirmé » demande 60 cas sur 10 périodes de tenue : des semaines, parfois des mois.
- Au premier tour après la pose, les agents recalculent tout : ce tour est plus long que les suivants.
- Les agents rafraîchissent leurs bougies d'un jour toutes les 20 heures au plus : le classement peut arriver plusieurs heures après minuit UTC.
- Pendant un essai avec condition, le banc ne voit pas non plus les achats refusés.
- Pour défaire `hausse_hebdo` avec son installateur du 10/12, il faut d'abord annuler celui-ci : il le refuse sinon, sans rien casser.
- Le message Telegram des carnets est activé à la pose s'il n'avait jamais été réglé. Un choix déjà écrit n'est pas changé.
- Un essai à blanc ne promet aucun gain.

## Pour revenir en arrière

```
cd ~/agent-ia && python3 installer_equipe_hebdo.py annuler ; echo fin
```

Un essai en cours est d'abord arrêté, puis les fichiers d'avant sont remis.
