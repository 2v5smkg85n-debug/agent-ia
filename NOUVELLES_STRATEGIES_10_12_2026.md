# Nouvelles stratégies mesurées sur huit ans — 10 décembre 2026

Question : quelles stratégies publiées, qu'on n'a pas encore dans le bot, valent la peine d'être ajoutées ?

Méthode : cinq familles choisies dans des publications, règles écrites avant de regarder un résultat, puis rejouées sur les bougies Kraken 1 h en euros déjà téléchargées pour le rejeu (37 cryptos, du 1er janvier 2018 au 30 septembre 2026). Frais retirés : 0,2 % par aller-retour, comme dans la preuve longue. Les intervalles sont à 95 % et tiennent compte du fait que les positions prises le même jour bougent ensemble. Tout a été calculé dans mon environnement, pas sur le VPS. Le calcul complet est dans le dépôt (`rejeu_candidates.py`) avec sa sortie brute (`rejeu_candidates.txt`), y compris les variantes qui échouent.

## Verdict en une page

| Stratégie | Résultat net par trade | Intervalle à 95 % | Verdict |
|---|---|---|---|
| Momentum hebdomadaire : acheter les cryptos en hausse sur 4 semaines, tenir 7 jours | +1,88 % | +0,27 à +3,48 | Seule piste positive. Fragile, et seulement quand le marché monte |
| La même, avec un stop de 2 × ATR 14 jours, en R comme la preuve longue | +0,107 R | −0,010 à +0,224 | « Pas de preuve » de perte, donc au-dessus de toutes les stratégies actuelles |
| Achat de creux en tendance haussière (RSI 2 jours < 10 au-dessus de la moyenne 200 jours) | +1,18 % | −0,06 à +2,41 | Pas démontré. À observer sans droit d'ouvrir |
| Force relative : acheter le cinquième le plus fort de la semaine | +0,5 % d'écart au marché, avant frais | −0,1 à +1,1 | Pas démontré. Ne pas ajouter |
| Cassure de volatilité de Larry Williams | 0,00 % | −0,16 à +0,15 | Les frais mangent tout. Ne pas ajouter |
| Bitcoin acheté à 21 h UTC, vendu à 23 h UTC | −0,13 % | −0,17 à −0,10 | Perdant après frais. Ne pas ajouter |

Pour comparer : dans la preuve longue, les douze stratégies du bot classées perdantes sont entre −0,098 et −0,180 R, et la cassure Donchian à −0,003 R.

Le point le plus important : aucune de ces stratégies ne gagne quand le bitcoin est sous sa moyenne de 84 jours, ce qui est le cas aujourd'hui. Je n'ai donc pas trouvé de stratégie au comptant, acheteuse seule, qui gagne pendant une baisse.

## 1. Momentum hebdomadaire

D'où ça vient : dans le Journal of Finance, Liu, Tsyvinski et Wu mesurent qu'acheter les cryptos qui ont le plus monté et vendre celles qui ont le moins monté rapporte environ 3 % par semaine, avec un effet concentré sur les grosses capitalisations ([Yale, Common Risk Factors in Cryptocurrency](https://economics.yale.edu/sites/default/files/2022-10/LiuTsyvinskiWu2019%20COMMON%20RISK%20FACTORS.pdf)). Sur 2 000 cryptos de 2014 à 2020, Victoria Dobrynskaya trouve un momentum positif jusqu'à 2 à 4 semaines, puis un retournement au-delà d'un mois ([SSRN, Cryptocurrency Momentum and Reversal](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3913263)). D'autres auteurs trouvent le momentum dans le temps solide et le momentum entre cryptos faible ([AUT, Time-Series and Cross-Sectional Momentum](https://acfr.aut.ac.nz/__data/assets/pdf_file/0009/918729/Time_Series_and_Cross_Sectional_Momentum_in_the_Cryptocurrency_Market_with_IA.pdf)).

Règle rejouée : chaque lundi à 00 h UTC, acheter les cryptos dont le prix a monté sur les 4 dernières semaines closes, revendre le lundi suivant.

Ce que j'ai mesuré (4 395 trades, 2019 à 2026) :

| Mesure | Résultat |
|---|---|
| Cryptos en hausse sur 4 semaines | +1,88 % net par trade, intervalle +0,27 à +3,48 |
| Cryptos en baisse sur 4 semaines (le contraire) | −0,05 %, intervalle −1,37 à +1,27 |
| Acheter toutes les cryptos chaque lundi (référence) | +0,82 %, intervalle −0,36 à +1,99 |
| Même règle en partant un autre jour de la semaine (7 essais) | +1,88 à +2,33 %, borne basse toujours au-dessus de zéro (+0,27 à +0,85) |
| Avec un stop 2 × ATR 14 jours (15 % en moyenne) | +0,107 R, intervalle −0,010 à +0,224 ; 25 % de trades stoppés |
| Par année, en % par trade | 2019 −3,22 ; 2020 +3,07 ; 2021 +6,91 ; 2022 −2,01 ; 2023 +3,23 ; 2024 +2,49 ; 2025 −0,28 ; 2026 −0,06 |
| Bitcoin au-dessus de sa moyenne 84 jours | +2,72 %, intervalle +0,78 à +4,66 (3 355 trades) |
| Bitcoin au-dessous | −0,85 %, intervalle −3,27 à +1,57 (1 040 trades) |

Réserves, à lire avant de décider :

1. Quatre années gagnantes sur huit. Elle perd en 2019, 2022 et 2025, les années de baisse.
2. Chaque moitié prise seule ne prouve rien : 2019-2022 donne −0,15 à +5,09, 2023-2026 donne −0,44 à +3,60.
3. Ce n'est pas un talent pour choisir les bonnes cryptos. Semaine par semaine, le panier « en hausse » ne fait pas mieux que le panier « tout le marché » (écart −0,01 %). Le gain vient du fait qu'on est beaucoup investi quand le marché monte et peu quand il baisse. C'est la même idée que l'achat de tendance lente du module Kraken, déjà mesuré positif.
4. J'ai essayé une vingtaine de variantes au total. Avec autant d'essais, une borne basse à +0,27 n'est pas une preuve solide.
5. Les 37 cryptos sont celles qui existent encore aujourd'hui. Celles qui ont disparu manquent, ce qui embellit un peu tous les chiffres.

Pourquoi le « tsmom » déjà dans le bot perd alors que celle-ci non : même famille, mais le bot la joue avec un stop serré et un objectif à 3 fois le stop, et la preuve longue la mesure à −0,128 R. La version publiée tient une semaine avec un stop large.

## 2. Achat de creux en tendance

D'où ça vient : la règle popularisée par Larry Connors, acheter quand le RSI sur 2 jours passe sous 10 au-dessus de la moyenne 200 jours et vendre à la première clôture au-dessus de la moyenne 5 jours ([RIP Backtest](https://ripbacktest.com/posts/rsi-2-strategy-spy/)). Elle est documentée sur les indices d'actions ; sur le bitcoin, un test indépendant ne lui trouve pas d'avantage sur une entrée au hasard en tendance haussière ([FX Backtest](https://fxbacktest.app/rsi-2-strategy/)), et un autre la trouve perdante sur les cryptos ([Notes Before the Bell](https://notesbeforethebell.com/research/rsi-2-strategy-backtest/)).

Ce que j'ai mesuré (1 051 trades, durée moyenne 4 jours) :

| Mesure | Résultat |
|---|---|
| Achat de creux | +1,18 % net, intervalle −0,06 à +2,41 ; 62 % de gagnants |
| Témoin : même tendance, n'importe quel jour, tenu 4 jours | +0,52 %, intervalle +0,07 à +0,97 |
| 2018-2022 | +1,14 %, intervalle −1,82 à +4,10 |
| 2023-2026 | +1,20 %, intervalle +0,11 à +2,29 |
| Bitcoin au-dessus de sa moyenne 84 jours | +1,68 %, intervalle +0,11 à +3,25 |
| Bitcoin au-dessous | −0,26 %, intervalle −1,83 à +1,30 |

Lecture : le résultat est positif mais l'intervalle touche zéro, et une partie du gain vient simplement de la tendance haussière (le témoin gagne aussi). Je ne la propose qu'en observation.

## 3. Force relative entre cryptos

Règle : chaque lundi, acheter le cinquième des cryptos qui a le plus monté. Écart au marché avant frais : +0,48 % sur 1 semaine (−0,12 à +1,09), +0,53 % sur 2 semaines (−0,07 à +1,12), +0,59 % sur 3 semaines (−0,19 à +1,38), +0,01 % sur 4 semaines. Rien de démontré. Seul signe net : le cinquième le plus faible sur 2 semaines fait moins bien que le marché (−0,52 %, intervalle −1,01 à −0,03). Cela confirme la conclusion du document du 7 novembre, cette fois avec nos propres chiffres.

## 4. Cassure de volatilité

Règle de Larry Williams : acheter quand le prix dépasse l'ouverture du jour plus la moitié de l'amplitude de la veille, vendre à l'ouverture du lendemain. Les tests publiés sur les cryptos sont contradictoires, de −62 % sur le bitcoin entre 2024 et 2026 ([Zenn](https://zenn.dev/neetux/articles/3b5fb3cc7f66fd?locale=en)) à un résultat légèrement négatif sur l'ensemble 2021-2026 ([Follow Finance](https://follow.finance/guides/volatility-breakout-strategy)).

Ce que j'ai mesuré (29 677 trades) : +0,20 % avant frais (+0,04 à +0,35), 0,00 % après frais (−0,16 à +0,15). Avec un filtre de tendance : +0,11 % (−0,08 à +0,30). L'effet existe mais il est de la taille des frais.

## 5. Heures du soir

Quantpedia propose d'acheter le bitcoin à 21 h UTC et de le vendre à 23 h UTC ([Quantpedia](https://quantpedia.com/the-seasonality-of-bitcoin/)). L'effet est bien là dans nos données : +0,07 % par jour avant frais (+0,03 à +0,10), 7 années positives sur 9. Mais les frais font 0,2 % : −0,13 % après frais, aucune année gagnante. Inutilisable comme stratégie.

## Ce que je propose d'ajouter

| Ajout | Droit d'ouvrir | Remarque |
|---|---|---|
| Momentum hebdomadaire (hausse sur 4 semaines, tenue 7 jours, stop 2 × ATR 14 jours, sortie au bout d'une semaine) | Oui, en papier | Seule candidate non perdante. Avec ou sans condition sur le bitcoin : à toi de choisir |
| Achat de creux en tendance | Non, observation seule | Ses trades virtuels nourrissent l'apprentissage et les agents |
| Les trois autres | Rien | Mesurées, écartées |

Sur la condition bitcoin : avec elle (acheter seulement si le bitcoin est au-dessus de sa moyenne 84 jours), la stratégie mesure +0,151 R (intervalle +0,006 à +0,296) mais elle n'ouvrira rien tant que le marché baisse. Sans elle, elle ouvrirait dès lundi sur les rares cryptos en hausse sur un mois, dans une situation où la mesure donne −0,85 % par trade sans preuve dans un sens ni dans l'autre.

Rien n'est installé sur le VPS à ce stade. Aucune garantie de gain : ce sont des mesures sur le passé, sur un bot papier.
