# Changements du 1er décembre 2026 — suivi du réel, bot papier sans Binance

Code livré dans la version `ac69423` du dépôt [github.com/2v5smkg85n-debug/agent-ia](https://github.com/2v5smkg85n-debug/agent-ia). 232 tests passent, y compris sur GitHub.

Rien de ce qui suit ne change un réglage du module réel ni du bot papier. Les décisions qui touchent à l'argent réel ou à une sécurité restent les vôtres ; elles sont listées à la fin.

## 1. Portefeuille témoin (toujours à blanc)

Le module réel applique vos réglages serrés (risque 1 €, filtre `oi` allumé, capital d'environ 10 €). Le témoin fait tourner la même règle, sur les mêmes prix, mais sans clé et sans ordre, avec les réglages larges d'origine (8 positions, plafond 150 €, `oi` éteint). Dans quelques semaines, la comparaison dira ce que vos réglages vous ont fait éviter ou manquer.

- Passage toutes les 15 minutes, décalé de 7 minutes par rapport au module réel.
- Fichiers à part, dans `~/agent-ia/temoin/`. Il ne lit jamais la clé Kraken et n'envoie rien sur Telegram.
- Commandes : `python3 kraken_reel.py temoin etat`, `temoin regler NOM VALEUR`.

## 2. Veille du module réel

- Chaque heure, une vérification en lecture seule : si aucun passage du module réel n'a réussi depuis 3 heures, un message part sur Telegram, puis un rappel toutes les 24 heures tant que la panne dure, et un message quand tout repart.
- Un résumé part le lundi à 7 h UTC (et une première fois à l'installation) : passages, positions, résultat du réel et du témoin.
- J'avais annoncé un seuil de 36 heures. Je l'ai ramené à 3 heures, car les passages ont lieu toutes les 15 minutes : 36 heures de silence auraient été bien trop longues.
- Limite : si le serveur entier tombe, la veille tombe avec lui et rien ne vous prévient.

## 3. Le bot papier ne passe plus par Binance

Vous l'aviez demandé dès le début. Il restait des appels à Binance en dernier secours dans dix fichiers (bougies, prix, taux de financement).

- Nouveau fichier `source_kraken.py` : bougies, prix, résumé sur 24 heures et taux de financement lus sur l'interface publique de Kraken, sans clé.
- Les dix fichiers appellent maintenant Kraken à la place : `indicateurs`, `agent`, `strategies`, `prix_revolut`, `flash_crash`, `social_consensus`, `master_traders`, `super_intelligence`, `backtest`, `paper_trading`.
- Mesuré depuis mon environnement : les 43 cryptos du bot sont couvertes ; 86 lectures de bougies en 30 secondes environ, sans blocage.
- Kraken compte les lectures de bougies par adresse IP et par paire ([support Kraken](https://support.kraken.com/articles/206548367-what-are-the-api-rate-limits-)) et conseille de les espacer ([documentation Kraken](https://docs.kraken.com/exchange/guides/general/historical-data)). Le module réel lit les paires en euros et le bot papier celles en dollars : ils ne se gênent pas. Le nouveau fichier fait un appel à la fois, garde les réponses en mémoire et se tait 60 secondes si Kraken demande de ralentir.

Ce qu'il faut savoir :

- Les prix viennent des paires en dollars de Kraken, alors que Binance cotait en USDT. L'écart est de l'ordre de 0,1 %.
- Le résumé sur 24 heures est recalculé à partir de 24 bougies d'une heure : il est juste à une heure près.
- Kraken ne donne que 720 bougies par lecture, contre 1000 chez Binance. La seule fonction qui pouvait en demander davantage n'est appelée par aucun autre fichier du bot.
- Le taux de financement vient de Kraken Futures. Il est ramené sur 8 heures pour rester comparable aux seuils déjà en place.
- Si Binance ne répondait pas depuis votre serveur (le code le notait « géo-bloqué »), ces secours échouaient en silence. Ils répondent maintenant. Aucun réglage n'a changé, mais le score de financement, la détection de chute brutale et les « maîtres » reçoivent des données qu'ils n'avaient peut-être plus : le comportement peut différer légèrement.
- Reste volontairement : `donnees_1m.py`, un outil de téléchargement d'archives que le bot ne lance jamais seul.

L'installateur est prudent :

- Il ne remplace un fichier que si la copie du serveur est exactement celle du dépôt d'avant. Un fichier différent n'est pas touché, il est signalé (`SANS_BINANCE_PARTIEL`).
- Il ne remplace pas `paper_trading.py` sur le serveur. La version du dépôt contient aussi le laboratoire du 22 novembre, que je ne veux pas installer par surprise. L'ancien `paper_trading.py` fonctionne avec les nouveaux fichiers (vérifié).
- Il sauvegarde les anciens fichiers et s'annule avec `bash ~/agent-ia/installer_sans_binance.sh annuler`.

## 4. Deux positions avec 10 € : la mesure

Les ordres minimums de Kraken vont de 2,5 à 4,3 € selon la paire. Avec 10 € et un risque de 1 € par trade, une position prend souvent presque tout le capital.

Rejeu de la règle de 2017 à septembre 2026, moyenne sur des capitaux de 9 à 12 €, gains non réinvestis :

| Risque par trade | Signaux achetables, compte vide | Trades | Résultat moyen | Creux moyen | Arrêt à −5 € dans l'année |
|---|---|---|---|---|---|
| 1 € (actuel) | 55 % | 71 | +13 € (de +3 à +44) | 15,5 € | 15 % des départs |
| 0,75 € | 81 % | 88 | +46 € (de +34 à +54) | 11,8 € | 9 % |
| 0,50 € | 95 % | 121 | +43 € (de +21 à +58) | 9,6 € | 6 % |

Lecture honnête :

- L'argument solide est mécanique : à 0,50 €, presque tous les signaux deviennent achetables et deux à trois positions tiennent ensemble.
- Les écarts de résultat sont bruités (peu de trades, cinq années sur dix en perte dans tous les cas). Ce n'est pas une promesse de gain.
- Les séries de 8 à 10 pertes d'affilée existent dans le rejeu. Le creux moyen dépasse votre perte maximale de 5 € dans tous les cas : l'arrêt définitif peut se déclencher, il est seulement moins probable avec un risque plus petit.

Ma recommandation : passer le risque à 0,50 €. C'est de l'argent réel, donc la décision est la vôtre.

## 5. Les décisions qui restaient en attente sur le bot papier

**Plafonds dépassés le 24 novembre.** Déjà corrigé le 25 novembre (garde de baisse : deux positions au plus et arrêt des achats après deux stops en 24 heures tant que le bitcoin est sous sa moyenne lente). Il reste seulement à vérifier que c'est bien actif sur le serveur, avec une commande de lecture.

**Pause du coupe-circuit.** Aujourd'hui, la pause dure 30 minutes quelle que soit la série de pertes. J'ai ajouté une option, éteinte par défaut : 30 minutes à partir de 5 pertes d'affilée, 2 heures à partir de 7, 6 heures à partir de 9. Le bot reprend toujours seul, il ne s'arrête jamais définitivement. La pause pour baisse du capital reste à 30 minutes. Tant que vous ne l'allumez pas, rien ne change.

**Laboratoire du 22 novembre.** Je ne sais pas s'il tourne sur votre serveur ni avec quelle option. Par défaut, il peut promouvoir seul une variante après 60 trades virtuels favorables. Une commande de lecture donne son état ; ensuite vous choisirez entre garder ces promotions automatiques ou le laisser seulement observer.

## 6. Tirelire bitcoin dans le module réel (éteinte par défaut)

Ajoutée dans la nuit du 1er décembre. Une cagnotte en euros grossit d'un montant fixe par jour et/ou d'une part des gains réalisés ; dès qu'elle couvre le plus petit ordre bitcoin de Kraken (environ 3,40 €), le module achète du bitcoin et le laisse sur le compte. Il ne le revend jamais, ne le protège par aucun stop et ne le compte pas dans la perte maximale. Aucun achat sous la réserve d'euros gardée pour le trading, ni pendant un arrêt définitif.

Trois réglages : `tirelire` (euros par jour, 0 à 20), `tirelire_part` (% des gains réalisés), `tirelire_reserve` (euros laissés libres, 10 au départ). Commandes : `python3 kraken_reel.py tirelire`, `python3 kraken_reel.py tirelire eteindre`, et l'essai sans argent sur le témoin avec `python3 kraken_reel.py temoin regler tirelire 1`.

C'est un achat avec vos euros : rien n'est gratuit et le bitcoin peut baisser. Le détail, ce que je n'ai pas construit et les solutions hors bitcoin sont dans `TIRELIRE_01_12_2026.md`. 13 nouveaux tests, 245 au total.

## Aussi corrigé

Les tests automatiques de GitHub échouaient depuis plusieurs jours parce qu'une bibliothèque n'y était pas installée. C'est réparé, ils passent.

## Ce que je n'ai pas pu vérifier

- Je n'ai pas accès à votre serveur. Tout a été essayé sur une copie du dépôt, avec de vraies lectures chez Kraken, mais pas sur votre machine.
- Si les fichiers de votre serveur diffèrent de ceux du dépôt, l'installateur en laissera certains de côté et l'écrira. Renvoyez-moi alors ce qu'il affiche.
