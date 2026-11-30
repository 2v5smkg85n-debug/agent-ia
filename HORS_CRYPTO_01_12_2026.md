# Hors crypto sur Kraken — ce qui est possible, et ce que ça donne

1er décembre 2026. Demande : « On va commencer par faire tout ce qu'il est possible hors des cryptos ».

## En bref

J'ai recensé tout ce que Kraken laisse acheter par programme en dehors des cryptos, puis rejoué la règle du module sur chaque marché avec les vrais frais. Aucun ne passe le rejeu. Je n'ai donc rien ajouté au module : le faire reviendrait à payer des frais sur des trades sans avantage mesuré.

Mise à jour du même jour : j'ai rejoué la règle sur les actions les plus échangées avec le financement réel des contrats Kraken. Le seul chiffre qui était positif (les actions) devient négatif : −0,26 R par trade à 20 % de financement par an, niveau mesuré ces derniers mois. Détail dans la section « Les actions les plus échangées, avec le vrai financement ».

Aujourd'hui, l'or ne donnerait de toute façon aucun achat : il baisse lui aussi (3 366 € à la clôture du 29/11, contre un plus haut de 20 jours à 3 688 €).

## Comment lire les chiffres

- La règle rejouée est celle du module : achat quand la clôture dépasse le plus haut des 20 jours, stop à 2 fois l'amplitude moyenne, sortie sous le plus bas des 10 jours.
- 1 R = le risque d'un trade, soit 1 € avec votre réglage. « −0,56 R » veut dire 56 centimes perdus en moyenne par trade.
- La fourchette entre crochets est l'intervalle de confiance à 95 %. Si elle contient zéro, on ne peut pas dire que la règle gagne.
- Référence crypto du module : +0,78 R par trade [+0,30 ; +1,34] sur 444 trades.

## Ce que le module peut acheter avec votre clé

| Marché | Frais par côté | Rejeu | Résultat par trade |
|---|---|---|---|
| Or, jeton PAXG/EUR | 0,80 % | Données Kraken, 2019 à 09/2026, 40 trades | −0,56 R [−1,28 ; +0,15] |
| Or en euros (cours mondial) | 0,80 % | 2003 à 2026, 94 trades | −0,20 R [−0,67 ; +0,28] |
| Dollar, USDC/EUR | 0,20 % | Données Kraken, 2020 à 09/2026, 37 trades | −0,96 R [−1,20 ; −0,71] |
| Dollar, USDT/EUR | 0,20 % | Données Kraken, 2019 à 09/2026, 36 trades | −0,63 R [−0,94 ; −0,32] |
| Six devises contre l'euro (dollar, franc suisse, livre, yen, dollars canadien et australien) | 0,20 % | 2000-2003 à 2026, 469 trades | −0,35 R [−0,56 ; −0,14] |

Pourquoi l'or perd : avant frais, la règle y gagne un peu (+0,14 R sur les données Kraken, +0,46 R sur 23 ans). Mais l'or bouge peu, son stop est à environ 2,7 % du prix, et 0,80 % de frais à l'achat puis à la vente mangent à eux seuls environ 0,6 R par trade. Le jeton PAXG n'est pas classé parmi les stablecoins par Kraken, il paie donc les frais ordinaires.

J'ai aussi essayé huit variantes de la règle sur l'or (canaux de 20 ou 55 jours, sorties de 10 ou 20 jours, stop à 2 ou 3 amplitudes). Sur les données Kraken, sept sur huit perdent et aucune n'a une fourchette au-dessus de zéro.

Les devises perdent déjà avant frais : elles ne font pas de tendances assez longues pour cette règle.

Autre obstacle pratique : avec 1 € de risque, un trade sur l'or pèse environ 20 à 37 €. Votre solde de 10,53 € ne le permettrait pas.

## Ce que le module ne peut pas acheter

- Actions tokenisées (xStocks) : pour un client européen, ni carnet d'ordres ni API, seulement le bouton « Convertir », avec 1 % de frais par conversion.
- Vraies actions américaines : dans Kraken Pro et l'appli, à la main. Aucun accès par programme trouvé.

## La piste des contrats perpétuels

Kraken propose des contrats sur l'or, l'argent, le pétrole, le gaz, le cuivre, le Nasdaq 100 et une trentaine d'actions. Sa liste publique les ouvre à sa plateforme européenne, et la France n'y est pas exclue. Les contrats sur devises, eux, ne sont pas ouverts à l'Europe.

Ce n'est pas la même chose que ce que fait le module :

- Ce sont des produits à effet de levier, à débloquer sur votre compte par un questionnaire.
- Ils passent par une autre API, avec une autre clé. Il faudrait écrire un second module.
- Les frais sont faibles (0,05 % par côté, tarif promotionnel jusqu'au 10 février 2027), mais l'acheteur paie un financement chaque heure.

Financement mesuré le 29/11 sur l'historique public de Kraken, en rythme annuel :

| Contrat | Depuis | Moyenne | 30 derniers jours |
|---|---|---|---|
| Or | août 2026 | 16,7 % | 7,6 % |
| Argent | juillet 2026 | 27,7 % | 13,4 % |
| Nasdaq 100 | août 2026 | 52,4 % | 16,4 % |
| Apple (xStock) | février 2026 | 2,7 % | 3,4 % |
| Nvidia (xStock) | février 2026 | 10,0 % | 22,9 % |
| AMD | octobre 2026 | 27,1 % | 20,9 % |

Rejeu de la même règle à l'achat, frais de 0,05 % et financement supposé à 8 % par an :

| Groupe | Trades | Résultat par trade |
|---|---|---|
| Or, argent, pétrole (deux), gaz, cuivre, Nasdaq 100 | 828 | +0,03 R [−0,14 ; +0,19] |
| Fonds indiciels (SPY, QQQ, GLD, EWZ, EWY) | 594 | −0,03 R [−0,17 ; +0,12] |
| 14 actions (Apple, Tesla, Nvidia, Amazon...) | 1 258 | +0,39 R [+0,21 ; +0,57] |

Sans financement, les matières premières donnent +0,21 R ; à 17 % par an, −0,18 R. Tout dépend donc d'un coût qui varie beaucoup et qu'on ne connaît que depuis quelques mois.

Le seul chiffre positif, celui des actions, est gonflé : ce sont les actions que Kraken a choisies parce qu'elles sont célèbres aujourd'hui, donc celles qui ont le plus monté. La seule de la liste qui a mal tourné, Intel, perd (−0,24 R). Je ne m'appuierais pas dessus.

La vente à découvert par ces contrats perd aussi sur ces marchés (−0,04 à −0,15 R).

## Les actions les plus échangées, avec le vrai financement

Demande du 1er décembre : « Rejoue la règle sur les actions les plus échangées en incluant les frais de financement réels ». Le rejeu est fait en deux temps, et il retourne le seul chiffre positif du tableau précédent : il devient négatif.

### Sur les vrais contrats de Kraken

J'ai pris les 28 contrats d'actions et de fonds ouverts aux clients européens, leurs prix heure par heure, et le financement réellement prélevé chaque heure pendant chaque trade. Frais de 0,05 % par côté, écart mesuré contrat par contrat.

| Mesure | Résultat |
|---|---|
| Trades (19 contrats ; les 9 autres sont trop récents) | 51 |
| Avant tous frais | +0,05 R |
| Après frais, écart et financement réel | −0,13 R [−0,68 ; +0,42] |
| Financement payé par trade | 0,16 R |
| Frais et écart par trade | 0,02 R |

Le financement coûte donc huit fois plus que les frais. L'historique est court (les plus anciens contrats datent de décembre 2025), la fourchette est large et ne prouve rien seule. Elle sert surtout à mesurer le vrai niveau du financement :

| Financement payé par l'acheteur | Par an |
|---|---|
| Pendant les trades de la règle, depuis avril 2026 (45 trades) | 19,2 % |
| Moyenne des 28 contrats sur 90 jours | 21,7 % |
| Moyenne des 28 contrats sur 30 jours | 15,8 % |
| Pendant tous les trades de la règle | 9,9 % |
| Toutes les heures depuis l'ouverture | 5,7 % |

Les premiers mois (décembre 2025 à avril 2026) affichaient un financement négatif, puis il est resté entre +16 et +36 % par an chaque mois depuis juillet. Le niveau réaliste aujourd'hui est donc de 10 à 20 % par an. Je supposais 8 % dans le rejeu précédent : c'était trop optimiste.

Je pensais que le financement serait plus cher juste après une cassure à la hausse. Les données ne le confirment pas nettement : il est plus cher pendant les trades sur 8 contrats seulement sur 19.

### Sur 27 ans d'historique

Univers : les 503 actions du S&P 500 d'aujourd'hui, plus celles que Kraken cote en contrat. À chaque date, seules les 20 actions au plus gros volume en dollars (médiane sur 30 jours, comme dans le module) ont le droit d'ouvrir. Le classement change donc avec le temps : en 2002 il contient Microsoft, Intel, Cisco, General Electric, Citigroup ; en 2026, Nvidia, Micron, Tesla, SanDisk, AMD.

| Financement supposé | Trades | Résultat par trade | Années gagnantes |
|---|---|---|---|
| 0 % (sans financement) | 2 505 | +0,12 R [+0,01 ; +0,23] | 18 sur 27 |
| 10 % par an | 2 505 | −0,07 R [−0,17 ; +0,04] | 14 sur 27 |
| 20 % par an | 2 505 | −0,26 R [−0,35 ; −0,16] | 2 sur 27 |
| 30 % par an | 2 505 | −0,45 R [−0,54 ; −0,36] | — |

La règle a bien un petit avantage sur les actions, mais il disparaît dès que le financement dépasse 6 % par an. Chaque point de financement coûte 0,019 R par trade, parce que les trades gagnants durent longtemps (31 jours en moyenne) et que le financement se paie chaque heure.

Par période, à 20 % par an :

| Période | Trades | Résultat par trade |
|---|---|---|
| 2000-2009 | 835 | −0,35 R [−0,48 ; −0,22] |
| 2010-2019 | 992 | −0,29 R [−0,44 ; −0,15] |
| 2020-2026 | 694 | −0,09 R [−0,32 ; +0,14] |
| 2023-2026 | 395 | +0,05 R [−0,29 ; +0,39] |

Autres vérifications, à 20 % par an :

- Filtre de marché (indice S&P 500 au-dessus de sa moyenne de 100 jours, l'équivalent du filtre bitcoin) : −0,29 R [−0,39 ; −0,18] sur 2 183 trades. Il n'aide pas.
- Univers plus étroit ou plus large : 10 actions −0,17 R ; 50 actions −0,32 R ; 100 actions −0,33 R.
- Sans les cinq meilleures actions (Apple, Tesla, AMD, Nvidia, Robinhood) : −0,34 R. Les pires sont Exxon, Intel, Cisco, Pfizer.
- Les 17 actions que Kraken cote, sans classement : +0,25 R [+0,07 ; +0,43]. C'est le chiffre positif du tableau précédent. Il vient du choix après coup des gagnantes : dès qu'on prend les actions les plus échangées à chaque date, sans connaître la suite, il devient négatif.
- Vente à découvert, où le vendeur reçoit le financement : −0,26 R sans financement, +0,01 R [−0,09 ; +0,11] à 20 % par an. Nul.

### Conclusion

Sur les actions par contrat perpétuel, la règle du module perd de l'argent au niveau de financement mesuré aujourd'hui. Je n'ajoute donc pas ce marché au module. La crypto au comptant reste le seul marché où la règle montre un avantage mesuré (+0,78 R), et il n'y a pas de financement à payer puisque le module achète les pièces elles-mêmes.

### Limites propres à ce rejeu

- L'univers long ne contient que des sociétés encore cotées aujourd'hui. Les disparues (Lehman, Yahoo, Sun...) manquent, ainsi que les sociétés étrangères. Ce biais embellit le résultat, qui est pourtant déjà négatif.
- Le financement réel n'est connu que depuis décembre 2025. Sur l'historique long, il est appliqué comme un taux constant.
- Sur l'historique long, les prix viennent de Yahoo Finance (séances américaines). Les contrats Kraken cotent jour et nuit, week-end compris.
- Dividendes et change dollar-euro ignorés. Le tarif de 0,05 % est promotionnel jusqu'au 10 février 2027.
- Sur les contrats réels, 51 trades seulement, dont un encore ouvert.

## Limites de ces mesures

- Les rejeux sur l'or mondial, les devises, les matières premières et les actions utilisent des historiques journaliers de Yahoo Finance, pas ceux des contrats Kraken, trop récents. L'or en euros est reconstitué à partir de l'or en dollars et du cours euro-dollar.
- Le financement est supposé constant dans le rejeu, alors qu'il varie.
- Les séries propres à Kraken (PAXG, USDC, USDT) comptent seulement 36 à 40 trades.
- Je n'ai rejoué que la règle du module et ses variantes proches. D'autres règles donneraient d'autres résultats, mais il faudrait les prouver de la même façon.

## Sources

- Actions tokenisées pour les clients européens : https://support.kraken.com/articles/xstocks-availability
- Frais de conversion des xStocks : https://support.kraken.com/articles/xstocks-faq
- Actions américaines en Europe : https://support.kraken.com/fr/articles/getting-started-with-equities
- Frais Kraken Pro : https://www.kraken.com/fr/pro/fees
- Frais des paires de devises et de stablecoins : https://support.kraken.com/articles/360039299431-how-do-stablecoin-fx-fees-work-
- Liste des cryptos, où PAXG n'est pas marqué stablecoin : https://support.kraken.com/articles/360000678446-cryptocurrencies-available-on-kraken
- Frais des dérivés pour les clients européens : https://support.kraken.com/articles/fees-for-derivatives-trading-eea
- Paires au comptant (API publique) : https://api.kraken.com/0/public/AssetPairs
- Contrats perpétuels (API publique) : https://futures.kraken.com/derivatives/api/v3/instruments
- Historique des financements (API publique) : https://futures.kraken.com/derivatives/api/v3/historical-funding-rates?symbol=PF_XAUUSD
- Archive journalière Kraken : https://support.kraken.com/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-close-volume-trades-data
- Historiques des sous-jacents : https://finance.yahoo.com/quote/GC=F/history
- Sens et calcul du financement des contrats perpétuels : https://support.kraken.com/articles/4844359082772-linear-multi-collateral-derivatives-contract-specifications
- Cours et volumes des contrats (API publique) : https://futures.kraken.com/derivatives/api/v3/tickers
- Bougies des contrats (API publique) : https://futures.kraken.com/api/charts/v1/mark/PF_NVDAXUSD/1d
- Composition du S&P 500 : https://en.wikipedia.org/wiki/List_of_S%26P_500_companies
- Historiques des actions : https://finance.yahoo.com/quote/NVDA/history
