# Changements du 6 décembre 2026 — les 1000 agents d'observation

Demandes : « Crée moi 1000 agent » … « Dans le bot de trading » ; « je voudrais que chaque agent a un travail différent et tout fasse des reunion ensemble » ; « je voudrais que 1 agent a un métier et non que 100 sur un métier ».

## En une phrase

Un nouveau module, à côté du bot, fait travailler 1000 agents qui ont chacun un métier différent, c'est-à-dire une seule question précise à laquelle ils répondent par un calcul sur les bougies publiques de Kraken. Ils se réunissent par famille, puis tous ensemble une fois par jour, et écrivent un compte rendu en français. Ils observent seulement : aucun ne peut ouvrir une position, ni en bloquer une, ni changer un réglage du bot.

## Ce que ce n'est pas

- Ce ne sont pas 1000 intelligences artificielles. Ce sont 1000 calculs. Aucun appel à un modèle d'IA, aucun coût.
- Aucune promesse de gain. Un « oui » décrit le passé mesuré, rien de plus.
- Aucun fichier existant du bot n'est modifié. `paper_trading.py`, `entonnoir.py`, les sécurités, `.env` : rien n'a bougé. Le journal du bot (`paper_trading.json`) est lu, jamais écrit.
- Jamais Binance. Les bougies viennent de Kraken, par `source_kraken.py`, qui existait déjà.

## Les 1000 métiers

Un agent = un métier = une question que personne d'autre ne pose. Les familles ne servent qu'à ranger et à organiser les réunions.

| Famille | Agents | Exemple de métier |
|---|---|---|
| Spécialistes d'une crypto | 160 | Spécialiste du creux d'Ethereum |
| Gardiens d'un indicateur | 100 | Gardien de l'indicateur « bande basse de Bollinger », bougies de 1 heure, horizon 4 heures |
| Lecteurs d'une figure de bougies | 100 | Lecteur du marteau inversé après une baisse, bougies de 4 heures |
| Horlogers | 50 | Horloger de l'agitation du mercredi |
| Veilleurs d'un lien entre cryptos | 90 | Veilleur du lien Solana → Sei |
| Régleurs de risque | 100 | Régleur de la fréquence du stop à 3 fois l'écart habituel |
| Contrôleurs du bot | 80 | Contrôleur du filtre « liquidite_plancher » |
| Météo du marché | 40 | Météo : dispersion forte |
| Scénaristes | 240 | Scénariste de la hausse de 3 % en 1 heure, suite à 12 heures |
| Bureau des réunions | 40 | Contradicteur du témoin ; Auditeur des tirages au sort |
| Total | 1000 | |

Les spécialistes : 32 cryptos (celles du bot), 5 métiers chacune (creux, élan, cassure, volume, force face au Bitcoin). Les liens : 31 « sillage du Bitcoin », 31 « retard sur le Bitcoin », 28 paires de cryptos cousines. Le bureau : un président général, un secrétaire général, 9 présidents et 9 secrétaires de famille, 10 contradicteurs, 10 auditeurs de la chance.

Voir la liste : `python3 agents_mille.py liste` (les familles), `python3 agents_mille.py liste crypto` (une famille), `python3 agents_mille.py agent 123` (la fiche d'un agent, avec sa question et son dernier verdict).

## Comment un agent répond

Trois réponses possibles seulement : **oui**, **non**, **pas assez de preuves**. Chaque réponse vient avec ses chiffres (nombre de cas, effet mesuré).

Le garde-fou contre la chance (avec 1000 questions, le hasard seul en ferait « réussir » des dizaines) :

1. Deux périodes séparées. Les 60 % les plus anciens servent à découvrir, les 40 % les plus récents à vérifier. Un résultat vu seulement dans la première période est refusé.
2. Correction pour le grand nombre de questions (méthode de Benjamini-Hochberg), appliquée en découverte puis en validation.
3. Un minimum de cas : 30 en découverte et 20 en validation, étalés sur 8 et 5 jours différents au moins. En dessous : « pas assez de preuves ».
4. Les frais de Kraken sont retirés de chaque achat testé : 0,80 % à l'achat et 0,80 % à la vente, soit 1,60 % l'aller-retour (les frais de `kraken_paper.py`).
5. Une idée d'achat qui gagne, mais pas plus qu'un achat fait n'importe quand sur la même période, reçoit « non ».

## Les réunions

- Réunion de famille, toutes les 4 heures. Dix contradicteurs attaquent chaque « oui » : frais majorés, retrait de la meilleure crypto, retrait de la meilleure journée, retrait des 5 % de meilleurs cas, dernier tiers de la période seul, comparaison à un achat au hasard, retrait du mouvement du Bitcoin, achat passé une bougie plus tard, doublons, cryptos les plus échangées seulement. Une seule objection qui tient fait tomber la proposition. Trois propositions au plus par famille montent en réunion générale.
- Réunion générale, une fois par jour (à partir de 6 h UTC). Dix auditeurs de la chance repassent derrière : tirages au sort, correction la plus sévère (Bonferroni), persistance (le « oui » doit avoir été vu sur 2 jours différents au moins, 3 s'il ne passe pas Bonferroni), jumeau aléatoire, fraîcheur des données, suivi. Cinq propositions au plus par jour.
- Conséquence voulue : le premier jour, rien ne peut être retenu.

## Ce que deviennent les propositions retenues

Elles ne sont **pas** envoyées au laboratoire du bot (`laboratoire.py`). Raison : pour y entrer il faut appeler une fonction qui écrit dans un fichier du bot (`laboratoire_log.jsonl`), et le laboratoire peut, à terme, donner à une stratégie le droit d'ouvrir. C'était interdit par la consigne. Elles sont donc écrites dans des fichiers du module (`agents_mille_etat/propositions_labo.jsonl` pour les idées d'achat, `agents_mille_etat/constats.jsonl` pour les simples constats), avec la mention `droit_ouverture: false`. Le module les suit lui-même sur les cas nouveaux, avec les mêmes seuils que le laboratoire (60 cas sur 10 jours). Aucune proposition ne donne un droit d'ouvrir.

## Lire le compte rendu

`python3 agents_mille.py rapport` affiche le dernier compte rendu, en lignes courtes pour un téléphone :

- EN BREF : combien de oui, de non, de « pas assez de preuves ».
- GARDE-FOU CONTRE LA CHANCE : combien de questions étaient jugeables, combien ont passé chaque étape.
- CE QUE LA RÉUNION GÉNÉRALE A RETENU, EN ATTENTE DE CONFIRMATION, CE QUI EST TOMBÉ EN RÉUNION (avec l'objection qui a fait tomber).
- PAR FAMILLE : le décompte de chaque famille.
- POINT SUIVI : LES STOPS DU BOT : le bot sort-il plus souvent par un stop depuis le 26/11, les stops sont-ils plus près, le prix remonte-t-il après un stop, et la part des stops touchés en 24 heures selon leur distance.
- MÉTÉO DU MARCHÉ, SUIVI DES PROPOSITIONS TRANSMISES.

Autres commandes : `etat` (résumé en quelques lignes), `tour` (un passage tout de suite), `reunion`, `generale`, `boucle` (ce que fait le service). Telegram : coupé par défaut ; pour recevoir le résumé de la réunion générale, mettre `AGENTS_TELEGRAM=1` dans `agents_mille_etat/reglages.env` puis relancer le service (l'envoi passe par `telegram_alerte.py` du bot et ses identifiants déjà en place, lus sans être modifiés).

## Installation

Une commande, donnée dans la conversation, télécharge `installer_agents_mille.py` à une version exacte puis le lance. L'installateur contrôle le dossier, télécharge les trois fichiers du module à la même version, vérifie qu'ils comptent bien 1000 métiers différents, crée un service séparé `agents_mille.service` en priorité basse (Nice=19, disque en « idle », 30 % d'un cœur au plus, mémoire plafonnée à 500 Mo), le démarre et vérifie qu'il tourne. Si une étape échoue, il remet tout comme avant et le dit (« RETOUR ARRIERE »). Si `sudo` demande un mot de passe, il pose les fichiers sans créer de service et le dit. `python3 installer_agents_mille.py annuler` enlève le service et le module (les comptes rendus restent) ; `annuler tout` enlève aussi le dossier `agents_mille_etat/`.

Charge : un passage par heure. Le premier demande 97 bougies à Kraken, espacées de 2 secondes ; les suivants ne redemandent que ce qui a vieilli. Tout est gardé sur disque dans `agents_mille_etat/`.

## Ce qui a été testé

- 32 tests nouveaux dans `tests/test_agents_mille.py` : exactement 1000 agents ; intitulés, questions et calculs tous différents ; aucun module d'IA importé ; aucune adresse Binance ; aucune écriture hors du dossier d'état ; fichiers du bot jamais touchés ; trois verdicts seulement ; bruit pur (marché tiré au hasard) → quasi aucun « oui » ; les contradicteurs et les auditeurs font réellement tomber une proposition ; réunions et compte rendu sans réseau ; installateur (pose, sans sudo, relance, retour arrière, annulation). Suite complète du dépôt : 349 tests verts sous Python 3.10.
- Essai réel sur les vraies bougies Kraken, le 6/12/2026, sous Python 3.10, fait deux fois (une fois à la main, une fois par le service lancé par l'installateur). Mêmes chiffres les deux fois : 97 demandes à Kraken, environ 3 min 40 pour le premier passage (dont 9 secondes de calcul), 143 à 150 Mo de mémoire au plus, 4,4 Mo sur le disque.
- Installateur essayé sur une copie du bot avec un faux `sudo` et un faux `systemctl` : pose normale (téléchargement réel depuis GitHub), sans sudo, relance, relance d'une version qui ne démarre pas (la précédente est remise), première pose qui échoue (tout est enlevé), annulation. Les fichiers du bot sont restés identiques à chaque étape (empreintes comparées).

## Résultat de l'essai réel du 6/12/2026

- 1000 agents : 32 oui, 561 non, 407 « pas assez de preuves » (après les réunions ; juste après le passage, avant que le bureau ne se prononce : 23 / 550 / 427).
- 559 questions avaient assez de cas. 14 ont passé la découverte, 11 la validation.
- Aucune idée d'achat n'a obtenu « oui » : sur les 551 agents qui testent une idée d'achat (frais de 1,60 % retirés), 302 répondent « non » et 249 « pas assez de preuves ».
- Les 11 « oui » hors bureau sont des constats : 10 sur la fréquence des stops (par exemple « un stop à 0,5 fois l'écart habituel est touché plus d'une fois sur deux en 24 heures » : 91 % des cas) et 1 de météo (après une journée où les cryptos s'écartent beaucoup les unes des autres, le lendemain est plus agité : +1,52 point, 169 cas). Les 21 autres « oui » sont des agents du bureau (présidents, secrétaires, auditeurs) qui constatent que leur réunion s'est bien tenue.
- En réunion de famille : 11 propositions examinées, 9 tombées (doublons), 2 montées en générale. En générale : 0 retenue, 2 en attente (il faut les revoir un autre jour).
- Stops : sur 2624 achats réguliers (un toutes les 8 heures sur chacune des 32 cryptos, 28 jours différents), le stop est touché dans les 24 heures dans 68 % des cas avec le réglage du bot (2 fois l'écart habituel), 50 % à 3 fois, 85 % à 1 fois. C'est une mesure sur les bougies, pas sur les trades du bot.
- Les 80 contrôleurs du bot répondent tous « pas assez de preuves » : le journal lu pendant l'essai est celui du dépôt (36 trades). Sur le VPS ils liront le vrai journal.

## Ce qui n'a pas été testé

- Rien n'a tourné sur le VPS.
- Le vrai `systemd` n'a pas été exercé (seulement `systemd-analyze verify` sur le texte du service, sans erreur signalée pour lui, et un faux `systemctl`). Les plafonds de processeur et de mémoire ne sont donc pas éprouvés en vrai.
- `sudo -n` réel non éprouvé.
- L'envoi Telegram n'a pas été essayé en vrai (seulement : coupé par défaut, et appel fait quand la variable vaut 1).
- Un fonctionnement sur plusieurs jours (persistance, suivi des propositions, croissance du cache) n'a été essayé qu'en simulation.

## Limites honnêtes

- Kraken ne donne que 720 bougies par demande : au départ, 30 jours en bougies d'une heure, 120 jours en 4 heures, environ 2 ans en bougies d'un jour. Le cache grossit ensuite (jusqu'à 90 jours en 1 heure, 360 jours en 4 heures). Beaucoup d'agents, surtout les spécialistes d'une seule crypto et les veilleurs de liens, diront « pas assez de preuves » pendant des semaines.
- Le garde-fou limite la part de faux « oui », il ne la met pas à zéro. Sur un marché tiré au hasard avec les frais de Kraken, 3 essais ont donné 0 idée d'achat « oui » ; avec des frais mis à zéro, 6 essais ont donné 0, 0, 0, 3, 0, 0.
- Pour les régleurs de risque, « meilleur » peut vouloir dire « perd moins ». Leurs mesures reposent sur des bougies d'une heure : quand le stop et l'objectif sont dans la même bougie, le stop est compté d'abord.
- Le point sur les stops du bot depuis le 26/11 restera « pas assez de preuves » tant que le journal ne contient pas assez de trades des deux côtés (au moins une quinzaine de jours après le 26/11). Les dates du journal sont lues comme des heures UTC.
- Les agents ne voient ni le carnet d'ordres, ni les nouvelles, ni le glissement réel : seulement des bougies.
- `source_kraken.py` doit être présent sur le VPS ; sinon l'installateur s'arrête sans rien changer.

## Fichiers ajoutés

`agents_mille.py`, `agents_mille_calculs.py`, `agents_mille_metiers.py`, `installer_agents_mille.py`, `tests/test_agents_mille.py`, ce journal. Aucun fichier existant modifié.
