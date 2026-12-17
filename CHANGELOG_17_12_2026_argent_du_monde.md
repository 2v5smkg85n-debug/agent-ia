# Changements du 17 décembre 2026 — l'agent n° 1071, l'argent du monde

## Ce qui a été demandé

1. « Je pourrais avoir un seul agent sur tout l'argent du monde ? », puis « Je voudrais vraiment tout l'argent mondial ».
2. Le même jour : « Il faut qu'il trouve le maximum d'informations même s'il faut rajouter des clés ».

## Ce qui est construit

Un seul agent, le n° 1071, dans un fichier à part : `argent_monde.py`. Il observe, il n'ouvre rien.

La première version lisait 24 compteurs chez dix maisons. La version élargie compte 45 sources chez dix-huit maisons :

- 44 sources tournent sans clé et sans compte ; au relevé réel du 17 décembre 2026 à 11 h 48 UTC, elles donnaient 130 lignes suivies en 46 demandes.
- 1 source reste éteinte tant que sa clé gratuite n'est pas posée : la Réserve fédérale de Saint-Louis (13 lignes de plus).

Chaque ligne du compte rendu porte la date de la donnée.

| Réservoir | Ce qu'il lit | Chez qui | Rythme de la donnée |
|---|---|---|---|
| Robinets | bilans de six grandes banques centrales ; taux directeurs de toutes les banques centrales suivies, avec le compte de celles qui baissent ou montent | [Banque des règlements internationaux](https://stats.bis.org/api/v2/data/dataflow/BIS/WS_CBTA/1.0/M.US+XM+JP+CN+GB+CH.B.USD+XDC.USD+_Z.B?lastNObservations=14&format=csv) | mois |
| Liquidité américaine | argent garé chaque soir à la Réserve fédérale ; taux et volume des prêts d'un jour | [Réserve fédérale de New York](https://markets.newyorkfed.org/api/rates/secured/sofr/last/270.json) | jour |
| Liquidité américaine | compte courant du Trésor américain | Trésor américain (`api.fiscaldata.treasury.gov`) | jour |
| Liquidité américaine | fonds monétaires des États-Unis | Bureau de la recherche financière (`data.financialresearch.gov`) | mois |
| Monnaie | M2 des États-Unis | [Réserve fédérale](https://www.federalreserve.gov/datadownload/Output.aspx?rel=H6&series=798e2796917702a5f8423426ba7e6b42&lastobs=14&from=&to=&filetype=csv&label=include&layout=seriescolumn) | mois |
| Monnaie | M3 de la zone euro | [Banque centrale européenne](https://data-api.ecb.europa.eu/service/data/BSI/M.U2.Y.V.M30.X.1.U2.2300.Z01.E?format=csvdata&lastNObservations=14) | mois |
| Monnaie | monnaie du monde au sens large, production du monde | Banque mondiale (`api.worldbank.org`) | année |
| Dettes | tout le crédit aux États, aux ménages, aux entreprises ; monde, États-Unis, Chine, zone euro, Japon | [Banque des règlements internationaux](https://stats.bis.org/api/v2/data/dataflow/BIS/WS_TC/2.0/Q.5A+US+CN+XM+JP.C+G+H+N.A.M+N.USD.A?lastNObservations=6&format=csv) | trimestre |
| Dettes | dette de l'État américain | [Trésor américain](https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/debt_to_penny?sort=-record_date&page%5Bsize%5D=300&fields=record_date,tot_pub_debt_out_amt) | jour |
| Actions | quatorze places (monde, États-Unis, Europe, Allemagne, France, Royaume-Uni, Japon, Hong Kong, Chine, Inde, Brésil, pays émergents, technologie, petites entreprises) ; onze secteurs américains | [Yahoo Finance](https://query1.finance.yahoo.com/v8/finance/chart/ACWI?range=1y&interval=1d) | jour |
| Actions | valeur de toutes les entreprises cotées ; actions échangées en un an | [Banque mondiale](https://api.worldbank.org/v2/country/WLD/indicator/CM.MKT.LCAP.CD?format=json&mrnev=3) | année |
| Obligations et taux | taux américains de 3 mois à 30 ans ; obligations du monde ; dette américaine longue | Yahoo Finance | jour |
| Crédit | obligations d'entreprises solides, d'entreprises risquées, des pays émergents | Yahoo Finance | jour |
| Matières premières | or (jeton PAXG) | [Kraken](https://api.kraken.com/0/public/OHLC?pair=PAXGUSD&interval=1440) | jour |
| Matières premières | pétrole, gaz, argent métal, cuivre, blé | Yahoo Finance | jour |
| Monnaies | dollar et euro contre 64 monnaies | [Banque des règlements internationaux](https://stats.bis.org/api/v2/data/dataflow/BIS/WS_EER/1.0/D.N.B.US+XM?lastNObservations=270&format=csv) | jour |
| Monnaies | six grandes paires et l'indice du dollar | Yahoo Finance | jour |
| Immobilier | prix des logements : monde, pays riches, pays émergents | [Banque des règlements internationaux](https://stats.bis.org/api/v2/data/dataflow/BIS/WS_SPP/1.0/Q.XW+5R+4T.R.628?lastNObservations=6&format=csv) | trimestre |
| Immobilier | immobilier coté du monde et des États-Unis ; sociétés qui placent dans le non coté | Yahoo Finance | jour |
| Frontières | crédit en dollars hors des États-Unis, en euros hors de la zone euro | [Banque des règlements internationaux](https://stats.bis.org/api/v2/data/dataflow/BIS/WS_GLI/1.0/Q.USD+EUR.3P.N.A.I.B.USD+EUR?lastNObservations=6&format=csv) | trimestre |
| Frontières | prêts des banques d'un pays à l'autre | [Banque des règlements internationaux](https://stats.bis.org/api/v2/data/dataflow/BIS/WS_GLI/1.0/Q.TO1.5J.A.B.I.A.USD?lastNObservations=6&format=csv) | trimestre |
| Frontières | investissements entre pays ; argent envoyé au pays par les migrants | Banque mondiale | année |
| Paris financiers | produits dérivés de gré à gré : sommes engagées et valeur de marché | [Banque des règlements internationaux](https://stats.bis.org/api/v2/data/dataflow/BIS/WS_OTC_DERIV2/1.0/H.A+D.A.A.5J.A.5J.A.TO1.TO1.A.A.3.C?lastNObservations=4&format=csv) | semestre |
| Gros acteurs | positions des fonds spéculatifs et des gérants sur le bitcoin, les actions, la dette à 10 ans, l'euro, l'or, l'argent, le cuivre, le pétrole | autorité américaine des marchés à terme (`publicreporting.cftc.gov`) | semaine |
| Peur | indice de peur des actions (VIX) | Yahoo Finance | jour |
| Peur | peur et avidité des cryptos | [alternative.me](https://api.alternative.me/fng/?limit=400) | jour |
| Cryptos | valeur totale, part du bitcoin et de l'ether, largeur du marché, bitcoins des entreprises cotées | [CoinGecko](https://api.coingecko.com/api/v3/global) | jour |
| Cryptos | bitcoin, ether, un ether en bitcoins | Kraken | jour |
| Cryptos | paris ouverts sur les contrats sans échéance | [Kraken, marchés à terme](https://futures.kraken.com/derivatives/api/v3/tickers) | relevé du moment |
| Cryptos | monnaies stables : total, USDT, USDC, par réseau | [DefiLlama](https://stablecoins.llama.fi/stablecoincharts/all) | jour |
| Cryptos | finance décentralisée : total et par réseau ; échanges décentralisés | [DefiLlama](https://api.llama.fi/v2/historicalChainTvl) | jour |
| Cryptos | sommes déplacées sur le réseau bitcoin | [blockchain.info](https://api.blockchain.info/charts/estimated-transaction-volume-usd?timespan=1year&format=json&sampled=true) | jour |
| Cryptos | échanges en 24 heures : cryptos, monnaies stables, produits dérivés, finance décentralisée ; valeur des cryptos hors bitcoin | [CoinMarketCap, porte sans clé](https://pro-api.coinmarketcap.com/public-api/v1/global-metrics/quotes/latest) | jour |

## Les clés, toutes facultatives

L'agent tourne sans aucune clé. Trois clés gratuites existent ; une seule ajoute des compteurs.

| Clé | Ce qu'elle change | Où la créer |
|---|---|---|
| `fred` | allume la source de la Réserve fédérale de Saint-Louis : bilan et réserves de la Réserve fédérale, liquidité nette, supplément de taux du crédit risqué et du crédit solide, écart 10 ans moins 2 ans, taux réel à 10 ans, tension financière (Chicago, Saint-Louis), crédit et dépôts des banques, fortune et crédit des ménages. 13 lignes, 15 demandes | [page des clés de la Réserve fédérale de Saint-Louis](https://fred.stlouisfed.org/docs/api/api_key.html) |
| `coingecko` | aucun compteur de plus ; moins de refus « trop de demandes » | [page des offres de CoinGecko](https://www.coingecko.com/en/api/pricing) |
| `coinmarketcap` | rien de plus aujourd'hui : les volumes se lisent déjà par la porte sans clé. Utile seulement si cette porte se ferme | [page des offres de CoinMarketCap](https://coinmarketcap.com/api/pricing/) |

Comment une clé est tenue :

- Elle se pose par saisie cachée (`python3 argent_monde.py cle fred`) : rien ne s'affiche pendant la frappe. Sa forme est contrôlée, puis elle est essayée tout de suite auprès de sa maison.
- Elle est rangée dans `agents_mille_etat/argent_monde/cles.json`, lisible par le seul propriétaire (droits 600), et ce fichier est exclu du dépôt. Une variable d'environnement (`ARGENT_CLE_FRED`, `ARGENT_CLE_COINGECKO`, `ARGENT_CLE_COINMARKETCAP`) passe avant le fichier.
- Elle ne part que vers la maison qui l'a donnée ; un renvoi vers une autre adresse est refusé.
- Elle est masquée dans les messages d'erreur, les fichiers et l'écran.
- L'agent ne lit jamais le fichier `.env` du bot.
- `python3 argent_monde.py cle fred --retirer` l'enlève.

## Ce que dit le compte rendu

L'essentiel (commande `passage` ou `resume`) :

1. « Où va l'argent » sur un mois : ce qui monte ou grossit, ce qui baisse ou fond, puis une lecture prudente (vers le risque, vers l'abri, ou pas de direction nette).
2. Une ligne pour les cryptos (les monnaies stables grossissent ou fondent) et une pour les banques centrales (elles ajoutent ou retirent de la monnaie sur trois mois).
3. « Les signaux » : peur sur les actions, humeur des cryptos, banques centrales qui baissent ou montent leur taux, position des fonds spéculatifs sur le bitcoin, largeur des cryptos, secteurs en tête et en queue.

Le détail (commande `rapport`) : seize réservoirs sans clé, dix-huit avec la clé de Saint-Louis (qui ajoute les banques et les ménages américains), avec pour chaque ligne l'écart sur une semaine, un mois, trois mois, un an quand la donnée le permet ; puis les ordres de grandeur en milliards de dollars (avec l'avertissement : ces sommes se recoupent, il ne faut pas les additionner), les sources en panne avec leur dernier relevé daté, les sources éteintes, et ce que l'agent ne voit pas. `rapport cryptos` n'affiche que les réservoirs dont le titre contient le mot.

## Ce qu'il ne voit pas

- L'argent placé hors des marchés (entreprises non cotées, prêts privés, objets d'art).
- La valeur totale des logements et des terres : seuls les prix sont suivis.
- Les billets gardés chez soi et l'argent caché.
- Les paris financiers passés sur les marchés organisés, et les fonds de placement à court terme hors des États-Unis.
- Les sommes qui passent d'un réservoir à l'autre : un prix qui monte ne dit pas combien d'argent est entré.

Personne ne mesure tout l'argent du monde en direct. L'agent en donne les grandes masses, chacune à sa date : certaines sont du jour, d'autres ont un mois, un trimestre, un semestre ou un an de retard.

## Les règles tenues

- Observation seule : aucun ordre, aucun droit d'ouvrir, aucun import d'un module du bot.
- Il n'écrit que dans `agents_mille_etat/argent_monde/` ; toute écriture ailleurs est refusée par le code.
- Bibliothèque standard seulement, Python 3.10.
- Pas de Binance. Dix-huit maisons permises, écrites dans le fichier ; toute autre adresse est refusée, même sur renvoi.
- Politesse : une seconde entre deux demandes ; vingt cours au plus par demande ; les cours du jour sont relus au plus une fois par heure, les données du mois une fois par jour, celles du trimestre ou de l'année une fois par semaine ; une source en panne n'est pas redemandée avant trois heures.
- Après un « trop de demandes », l'agent attend huit secondes et ne réessaie qu'une fois.
- Un passage dure au plus 300 secondes : ce qui reste est remis au passage suivant.
- Une source qui tombe ne gêne pas les autres : son dernier relevé reste affiché avec sa date.
- Les 1000 agents et les 70 veilleurs ne changent pas : le n° 1071 est à côté, pas dans leur catalogue. `agents_mille.py` ne contient toujours aucune adresse.

## Le branchement

Inchangé depuis la première version :

- Le service des 1000 agents appelle l'agent n° 1071 une fois par tour, après les veilleurs. `AGENTS_ARGENT=0` le coupe.
- Le compte rendu des 1000 agents porte une section « L'ARGENT DU MONDE (agent n° 1071) » de quelques lignes.
- `python3 agents_mille.py etat` affiche une ligne sur lui.

## Les commandes

```
python3 argent_monde.py passage          # lit les sources dont c'est l'heure et affiche l'essentiel
python3 argent_monde.py passage --tout   # relit tout
python3 argent_monde.py resume           # l'essentiel du dernier relevé, sans rien demander à personne
python3 argent_monde.py rapport          # le détail complet du dernier relevé
python3 argent_monde.py rapport cryptos  # seulement les réservoirs dont le titre contient ce mot
python3 argent_monde.py etat             # les sources une par une
python3 argent_monde.py cles             # les clés : posée ou absente, jamais la valeur
python3 argent_monde.py cle fred         # pose une clé par saisie cachée, puis l'essaie
python3 argent_monde.py cle fred --retirer
```

Réglages (variables d'environnement) : `ARGENT_MONDE_PAUSE_S` (1), `ARGENT_MONDE_DELAI_S` (20), `ARGENT_MONDE_ATTENTE_S` (8), `ARGENT_MONDE_BUDGET_S` (300).

## Ce qui a été vérifié, et où

Tout a été fait dans le bac à sable, rien sur le VPS.

- 40 tests dédiés (`tests/test_argent_monde.py`), sans réseau, avec un faux transport. La suite complète du dépôt passe : 675 tests.
- Contrôle des tests eux-mêmes : douze erreurs glissées exprès dans les sécurités (clé envoyée à la mauvaise maison, clé non masquée, renvoi accepté, fichier de clés lisible par tous, source allumée sans clé, durée d'un passage non bornée, etc.) ont toutes fait échouer au moins un test.
- Relevés réels du 17 décembre 2026 sans clé : 43 sources sur 43 à 11 h 04 et à 11 h 22 UTC, puis 44 sur 44 à 11 h 25 et à 11 h 48 UTC une fois la porte sans clé de CoinMarketCap branchée (46 demandes, 130 lignes).
- Refus réels, avec des clés inventées : la Réserve fédérale de Saint-Louis a répondu par un refus (code 400), CoinMarketCap aussi (code 401). L'agent a écrit « refus de la maison … clé à vérifier », et aucune clé n'a été écrite dans ses fichiers. Avec une clé CoinMarketCap refusée, la porte sans clé a pris le relais et les volumes ont été lus.
- Pannes réelles vues pendant ces essais : CoinGecko a répondu « trop de demandes » et blockchain.info a dépassé le délai ; les deux ont été traitées comme des pannes, sans gêner le reste.
- Unités des séries de Saint-Louis lues sur leurs pages : [WALCL](https://fred.stlouisfed.org/series/WALCL), [WRESBAL](https://fred.stlouisfed.org/series/WRESBAL), [WTREGEN](https://fred.stlouisfed.org/series/WTREGEN), [TNWBSHNO](https://fred.stlouisfed.org/series/TNWBSHNO) et [TOTALSL](https://fred.stlouisfed.org/series/TOTALSL) en millions de dollars ; [RRPONTSYD](https://fred.stlouisfed.org/series/RRPONTSYD), [TOTBKCR](https://fred.stlouisfed.org/series/TOTBKCR) et [DPSACBW027SBOG](https://fred.stlouisfed.org/series/DPSACBW027SBOG) en milliards.

Non vérifié :

- La source de Saint-Louis avec une vraie clé : elle n'a tourné qu'avec le faux transport, d'après le format décrit dans la [documentation de la Réserve fédérale de Saint-Louis](https://fred.stlouisfed.org/docs/api/fred/series_observations.html).
- La clé de démonstration de CoinGecko avec une vraie clé (en-tête décrit dans la [documentation de CoinGecko](https://docs.coingecko.com/demo/reference/authentication)).
- La porte officielle de CoinMarketCap avec une vraie clé. La [page des offres de CoinMarketCap](https://coinmarketcap.com/api/pricing/) annonce une offre gratuite mais ne dit pas noir sur blanc que ces volumes en font partie.
- Le comportement depuis le VPS : une maison peut y répondre autrement.

## Limites à garder en tête

- Yahoo Finance n'est pas une interface officielle : elle peut refuser ou changer sans prévenir. Elle porte les actions, les secteurs, les taux, les matières premières et les monnaies.
- La porte sans clé de CoinMarketCap peut fermer ou changer. Ses chiffres suivent ses propres règles de comptage : au relevé de 11 h 48 UTC, les échanges de monnaies stables (72,8 Md$) dépassaient le total des échanges de cryptos (69,7 Md$). L'agent les affiche tels quels, côte à côte, sans les additionner.
- Le réseau bitcoin (blockchain.info) avait neuf jours de retard à la source le 17 décembre.
- La valeur totale des cryptos, la largeur du marché, les bitcoins des entreprises, les contrats sans échéance et les volumes de CoinMarketCap ne donnent que le jour : l'agent tient son propre carnet, un point par jour. La tendance de ces lignes arrive après une semaine de relevés.
- Le total des six banques centrales s'arrête au dernier mois que toutes ont publié.
- Les positions des fonds ne couvrent que les marchés à terme américains.
- La « lecture » est une règle simple sur les écarts d'un mois. Elle décrit le passé et ne promet aucun gain.
