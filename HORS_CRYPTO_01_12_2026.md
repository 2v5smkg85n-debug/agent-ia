# Hors crypto sur Kraken — ce qui est possible, et ce que ça donne

1er décembre 2026. Demande : « On va commencer par faire tout ce qu'il est possible hors des cryptos ».

## En bref

J'ai recensé tout ce que Kraken laisse acheter par programme en dehors des cryptos, puis rejoué la règle du module sur chaque marché avec les vrais frais. Aucun ne passe le rejeu. Je n'ai donc rien ajouté au module : le faire reviendrait à payer des frais sur des trades sans avantage mesuré.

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
