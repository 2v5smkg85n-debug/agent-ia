# Changements du 13 décembre 2026 — les agents mis à niveau d'un seul coup

Demande : « Fait moi tout ce que il serait nécessaire et amélioré tout d'un seul coup ».

Une seule commande pose cinq choses. Aucune ne touche aux filtres, aux réglages de trading, au capital papier (1000 €) ni au mode réel. Chaque étape est indépendante : si l'une échoue, elle est annulée et dite, les autres continuent.

## Ce qui n'allait pas

- Les 1000 agents jugeaient sur 30 jours de bougies d'une heure et 120 jours de bougies de 4 heures : 334 agents sur 1000 répondaient « pas assez de preuves ».
- La proposition n° 707 restait « en attente » pour toujours : un des contrôles de la réunion générale répondait « attend » sans jamais pouvoir changer d'avis.
- Aucun agent ne regardait la stratégie que le bot utilise vraiment depuis le 10/12 (`hausse_hebdo`). Un contrôleur surveillait encore `sma_trend`, qui est sur la liste noire du bot.
- Le portefeuille Kraken virtuel gardait des positions que le bot n'a plus (fermées à la main par le chat, prix Kraken absent au moment de la vente, remises à zéro). Son bilan était donc faux.
- Plusieurs services tournaient encore avec un code plus ancien que celui du disque (alertes des veilleurs).
- Le fichier `.env` était lisible par les autres comptes du serveur (alerte des veilleurs).

## Ce qui change

### 1. Agents

- Contrôle « bonferroni » non tenu : la décision devient « prudence » (non bloquante). C'est la tenue sur trois jours qui tranche. Une proposition ne peut plus rester bloquée sans fin.
- 32 agents « Spécialiste de la hausse hebdomadaire de X » (un par crypto) remplacent les 32 « Spécialiste de la cassure de X ». Ils mesurent exactement la règle du bot : clôture du jour au-dessus de celle d'il y a 28 jours, tenue 7 jours, un seul achat à la fois par crypto.
- 4 scénaristes « hausse sur 28 jours » (suites à 1, 3, 7, 14 jours) remplacent les 4 « mois à +50 % ».
- Le contrôleur de `sma_trend` devient le contrôleur de `hausse_hebdo`.
- Toujours 1000 métiers différents. Les numéros des autres agents ne bougent pas (566 et 707 gardent leur métier).
- Mémoire autorisée du service : 1 500 Mo au lieu de 500 Mo. La mémoire des calculs intermédiaires est rendue entre deux familles d'agents.

### 2. Historique long

Nouveau fichier `agents_mille_archive.py`. Il lit l'archive publique de Kraken (un fichier de 9,5 Go lu à distance, par morceaux : environ 150 Mo réellement lus) et colle les bougies anciennes devant celles que les agents gardent déjà.

- 1 heure : un an (8 760 bougies) au lieu de 30 jours.
- 4 heures : jusqu'à huit ans (17 600 bougies) au lieu de 120 jours.
- 1 jour : jusqu'à huit ans (3 000 bougies).
- Les petits trous (heures sans échange) sont comblés par une bougie plate de volume nul. Tout ce qui précède un grand trou est écarté, ainsi que la première semaine de cotation (prix aberrants).
- En 1 heure, l'archive s'arrête au 30/09/2026 et le direct ne remonte qu'à 30 jours : le morceau manquant est lu chez Coinbase (prix publics, sans clé), volumes ramenés à l'échelle de Kraken. Si le morceau est incomplet, la série d'une heure est laissée telle quelle.
- Le script refuse d'écrire si le service des agents tourne, et n'écrit que dans `agents_mille_etat/`.

### 3. Portefeuille Kraken virtuel

`kraken_paper.py` gagne une remise en ordre :

- une position que le bot n'a plus est soldée au prix de sortie du bot, transposé sur Kraken, quand le trade fermé est retrouvé dans le portefeuille du bot ;
- sinon elle est soldée au prix Kraken du moment (frais de vente au marché) ;
- rien n'est fait pour une position de moins de 60 minutes, ni si le portefeuille du bot est illisible, ni si Kraken ne donne pas de prix ;
- la remise en ordre est refaite après chaque achat rejoué.

Commandes : `python3 kraken_paper.py orphelines` (liste, ne change rien) et `python3 kraken_paper.py reconcilier`.

Conséquence à connaître : le bilan du Kraken virtuel va changer d'un coup le jour de la pose, puisque des positions anciennes seront soldées. C'est le chiffre juste qui remplace un chiffre faux, pas une perte nouvelle. Le portefeuille d'avant est gardé dans `sauvegardes_13_12/`.

### 4. Programmes au code ancien

Les services qui tournent avec un code plus ancien que celui du disque sont relancés, après contrôle que le code se compile. Ne sont pas relancés : un service lié au mode réel, une tâche ponctuelle, un programme lancé à la main.

### 5. Réglages

`.env` passe en droits 600 (lisible par ton seul compte), seulement si tout ce qui tourne dans le dossier tourne sous ce compte. Son contenu n'est jamais lu.

## Mesures faites

Faites dans le bac à sable de travail, pas sur le VPS.

| Mesure | Résultat |
|---|---|
| Pose réelle de l'historique (lecture chez Kraken et Coinbase) | 94 séries sur 96 allongées, en 82 à 96 secondes |
| Séries après la pose | aucun trou, aucune bougie incohérente |
| Non allongées | BNB en 1 jour (rien de plus ancien), TRX en 1 heure (pas de pont) |
| Un tour complet, profondeur d'avant | 15 s de calcul, 311 Mo |
| Un tour complet, historique long | 107 s de calcul, 697 Mo |
| Même tour sans rendre la mémoire | 106 s, 1 168 Mo |
| Verdicts avec et sans rendu de mémoire | identiques pour les 980 agents de mesure |
| Verdicts sur l'historique long (ici) | 32 oui, 796 non, 172 « pas assez de preuves » |
| Suite de tests | 584 passés (564 avant) |
| Installateur sur une copie de la version du 11/12 | 5 étapes sur 5, puis `etat`, puis `annuler` : fichiers d'avant retrouvés |

Sur le VPS, le service des agents est limité à 30 % d'un cœur : le tour, qui prenait 108 secondes, devrait prendre de l'ordre de dix à quinze minutes par heure. C'est une estimation, non mesurée sur le VPS.

Le nombre de « pas assez de preuves » passe ici de 334 (ton relevé du 13/12) à 172. Les « oui » ne sont pas plus nombreux : davantage d'historique sert surtout à trancher, et la plupart des règles tranchées le sont en « non ».

## Correctif du soir : la vraie sortie du bot

Après la pose sur le VPS (5 étapes sur 5), cinq positions d'octobre ont été soldées « au prix Kraken du moment », avec des pertes de 36 à 63 %. C'était un défaut de la remise en ordre : elle cherchait la sortie du bot dans `paper_trading.json` seulement, alors que les trades d'avant le nouveau départ du 10/12 sont rangés dans `trades_archive.json`.

- `kraken_paper.py` cherche maintenant la sortie du bot dans le portefeuille puis dans l'archive. Une position simplement rangée lors d'un nouveau départ (sortie notée au prix d'entrée) ne compte pas comme une vraie sortie.
- Nouvelle commande `python3 kraken_paper.py recalculer` : chaque position soldée au prix du moment est recomptée à la vraie sortie du bot quand elle est retrouvée, et les liquidités sont corrigées de la différence. Si la sortie n'est pas retrouvée, rien ne bouge.
- L'installateur, relancé avec `ETAPES=3`, met à jour le bloc déjà posé et lance ce recalcul (bot arrêté quelques secondes).
- Suite de tests : 586 passés.

## Inventaire de l'apprentissage

Lecture seule, rien n'a été rebranché. Trois alertes des veilleurs signalaient des fichiers d'apprentissage qui ne bougent plus.

| Fichier | Programme qui l'écrit |
|---|---|
| `equity_history.jsonl` | `observabilite.py` |
| `apprentissage_log.jsonl` | `apprentissage_continu.py` |
| `lecons_apprises.jsonl`, `actions_executor_log.jsonl` | `apprentissage.py` |
| `ml_performances.json` | `performance.py`, `ml_filtre.py`, `ml_pipeline.py` |
| `dernier_scan.json` | `indicateurs.py` |

`paper_trading.py` n'importe ni `observabilite`, ni `apprentissage_continu`, ni `apprentissage`. Ces fichiers ne sont donc écrits que si un autre programme tourne. Tant que le bot ne ferme pas de trade (508 fermés, inchangé depuis le 8/12), il n'y a de toute façon rien à apprendre de nouveau. Rebrancher ces modules demande une mesure avant, ce n'est pas fait ici.

## Ce qui n'est pas inclus

Ce sont des décisions qui te reviennent ou des sujets qui demandent une sortie du VPS :

- les filtres d'entrée (chaleur, cadence, multi-échelles, score) restent en réglage automatique, comme demandé le 9/12 ;
- les stops à 0,3 % proposés par `meta_tuning` ;
- le mode réel et le mode journée ;
- les messages Telegram des agents ;
- l'auto-évolution ;
- les appels d'IA à zéro depuis 46 heures ;
- le fichier `meta_intelligence_log.jsonl` de 69 Mo ;
- de nouveaux veilleurs pour l'univers Kraken (on reste à 70) ;
- les cryptos suivies par les agents : toujours les 32 du catalogue.

## Commandes

Pose (5 à 15 minutes ; le bot est arrêté quelques secondes à l'étape 3) :

```
cd ~/agent-ia && curl -fsSL https://raw.githubusercontent.com/2v5smkg85n-debug/agent-ia/<version>/installer_ameliorations_13_12.py -o installer_ameliorations_13_12.py && python3 installer_ameliorations_13_12.py <version> ; echo fin
```

État :

```
cd ~/agent-ia && python3 installer_ameliorations_13_12.py etat ; echo fin
```

Annulation (agents d'avant, `kraken_paper.py` d'avant, droits d'avant ; les positions soldées le restent, le portefeuille d'avant est gardé dans `sauvegardes_13_12/`) :

```
cd ~/agent-ia && python3 installer_ameliorations_13_12.py annuler ; echo fin
```

## Sources

- Archive des bougies Kraken : https://support.kraken.com/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-close-volume-trades-data
- Bougies publiques de Coinbase : https://docs.cdp.coinbase.com/exchange/reference/exchangerestapi_getproductcandles
