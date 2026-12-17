# Changements du 17 décembre 2026 — l'agent n° 1071, l'argent du monde

## Ce qui a été demandé

« Je pourrais avoir un seul agent sur tout l'argent du monde ? », puis « Je voudrais vraiment tout l'argent mondial ».

## Ce qui est construit

Un seul agent, le n° 1071, dans un fichier à part : `argent_monde.py`. Il observe, il n'ouvre rien.

Il lit 24 compteurs publics, sans clé et sans compte, chez dix maisons. Chaque ligne de son compte rendu porte la date de la donnée.

| Réservoir | Ce qu'il lit | Chez qui | Rythme de la donnée |
|---|---|---|---|
| Dettes | tout le crédit aux États, aux ménages, aux entreprises | [Banque des règlements internationaux](https://stats.bis.org/api/v2/data/dataflow/BIS/WS_TC/2.0/Q.5A.C+G+H+N.A.M+N.USD.A?lastNObservations=6&format=csv) | trimestre |
| Robinets | bilans de six grandes banques centrales, cinq taux directeurs | [Banque des règlements internationaux](https://stats.bis.org/api/v2/data/dataflow/BIS/WS_CBPOL/1.0/M.US+XM+JP+GB+CN?lastNObservations=14&format=csv) | mois |
| Monnaie | M2 des États-Unis | [Réserve fédérale](https://www.federalreserve.gov/datadownload/Output.aspx?rel=H6&series=798e2796917702a5f8423426ba7e6b42&lastobs=14&from=&to=&filetype=csv&label=include&layout=seriescolumn) | mois |
| Monnaie | M3 de la zone euro | [Banque centrale européenne](https://data-api.ecb.europa.eu/service/data/BSI/M.U2.Y.V.M30.X.1.U2.2300.Z01.E?format=csvdata&lastNObservations=14) | mois |
| Monnaie | monnaie du monde au sens large | [Banque mondiale](https://api.worldbank.org/v2/country/WLD/indicator/FM.LBL.BMNY.GD.ZS?format=json&mrnev=3) | année |
| Actions | monde, États-Unis, Europe, Japon, pays émergents | [Yahoo Finance](https://query1.finance.yahoo.com/v8/finance/chart/ACWI?range=1y&interval=1d) | jour |
| Actions | valeur de toutes les entreprises cotées | [Banque mondiale](https://api.worldbank.org/v2/country/WLD/indicator/CM.MKT.LCAP.CD?format=json&mrnev=3) | année |
| Obligations | dette de l'État américain | [Trésor américain](https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/debt_to_penny?sort=-record_date&page%5Bsize%5D=2) | jour |
| Obligations | taux à 10 ans, obligations du monde | [Yahoo Finance](https://query1.finance.yahoo.com/v8/finance/chart/ACWI?range=1y&interval=1d) | jour |
| Or, pétrole | or (jeton PAXG), pétrole | [Kraken](https://api.kraken.com/0/public/OHLC?pair=PAXGUSD&interval=1440), [Yahoo Finance](https://query1.finance.yahoo.com/v8/finance/chart/ACWI?range=1y&interval=1d) | jour |
| Dollar, euro | valeur contre 64 monnaies | [Banque des règlements internationaux](https://stats.bis.org/api/v2/data/dataflow/BIS/WS_EER/1.0/D.N.B.US+XM?lastNObservations=100&format=csv) | jour |
| Logements | prix, monde, pays riches, pays émergents | [Banque des règlements internationaux](https://stats.bis.org/api/v2/data/dataflow/BIS/WS_SPP/1.0/Q.XW+5R+4T.R.628?lastNObservations=6&format=csv) | trimestre |
| Dollars hors des États-Unis | crédit en dollars à l'étranger | [Banque des règlements internationaux](https://stats.bis.org/api/v2/data/dataflow/BIS/WS_GLI/1.0/Q.USD.3P.N.A.I.B.USD?lastNObservations=6&format=csv) | trimestre |
| Cryptos | valeur totale, part du bitcoin | [CoinGecko](https://api.coingecko.com/api/v3/global) | jour |
| Cryptos | bitcoin | [Kraken](https://api.kraken.com/0/public/OHLC?pair=PAXGUSD&interval=1440) | jour |
| Cryptos | monnaies stables, finance décentralisée | [DefiLlama](https://stablecoins.llama.fi/stablecoincharts/all) | jour |

## Ce que dit le compte rendu

1. « Où va l'argent » sur un mois : ce qui monte ou grossit, ce qui baisse ou fond, ce qui est stable, puis une lecture prudente (vers le risque, vers l'abri, ou pas de direction nette).
2. Une ligne pour les cryptos : les monnaies stables grossissent ou fondent.
3. Une ligne pour les banques centrales : elles ajoutent ou retirent de la monnaie sur trois mois.
4. Chaque réservoir en détail, avec l'écart sur une semaine, un mois, trois mois quand la donnée le permet.
5. Les ordres de grandeur, en milliards de dollars, avec l'avertissement : ces sommes se recoupent, il ne faut pas les additionner.
6. Les sources en panne, avec le dernier relevé gardé et sa date.
7. Ce que l'agent ne voit pas.

## Ce qu'il ne voit pas

- L'argent placé hors des marchés (entreprises non cotées, prêts privés, objets d'art).
- La valeur totale des logements et des terres : seuls les prix sont suivis.
- Les billets gardés chez soi et l'argent caché.
- Les produits dérivés et les fonds de placement à court terme.
- Les sommes qui passent d'un réservoir à l'autre : un prix qui monte ne dit pas combien d'argent est entré.

Personne ne mesure tout l'argent du monde en direct. L'agent en donne les grandes masses, chacune à sa date : certaines sont du jour, d'autres ont un mois, un trimestre ou un an de retard.

## Les règles tenues

- Observation seule : aucun ordre, aucun droit d'ouvrir, aucun import d'un module du bot.
- Il n'écrit que dans `agents_mille_etat/argent_monde/` ; toute écriture ailleurs est refusée par le code.
- Aucune clé, aucun compte, bibliothèque standard seulement, Python 3.10.
- Pas de Binance. Dix maisons permises, écrites dans le fichier ; toute autre adresse est refusée, même sur renvoi.
- Politesse : une seconde entre deux demandes ; les cours du jour sont relus au plus une fois par heure, les données du mois une fois par jour, celles du trimestre ou de l'année une fois par semaine ; une source en panne n'est pas redemandée avant trois heures.
- Une source qui tombe ne gêne pas les autres : son dernier relevé reste affiché avec sa date.
- Les 1000 agents et les 70 veilleurs ne changent pas : le n° 1071 est à côté, pas dans leur catalogue. `agents_mille.py` ne contient toujours aucune adresse.

## Le branchement

- Le service des 1000 agents appelle l'agent n° 1071 une fois par tour, après les veilleurs. `AGENTS_ARGENT=0` le coupe.
- Le compte rendu des 1000 agents gagne une section « L'ARGENT DU MONDE (agent n° 1071) » de quelques lignes.
- `python3 agents_mille.py etat` affiche une ligne sur lui.

## Les commandes

```
python3 argent_monde.py passage     # lit les sources dont c'est l'heure et affiche le compte rendu
python3 argent_monde.py rapport     # affiche le dernier compte rendu, sans rien demander à personne
python3 argent_monde.py etat        # les sources une par une
python3 argent_monde.py passage --tout   # relit tout
```

## Ce qui a été vérifié, et où

- Dans le bac à sable (pas sur le VPS) : 23 tests dédiés (`tests/test_argent_monde.py`), sans réseau, avec un faux transport.
- Deux relevés réels depuis le bac à sable le 17 décembre 2026 vers 09 h 45 UTC : 24 sources sur 24 au premier, 23 sur 24 au second (CoinGecko a répondu « trop de demandes » ; le dernier relevé a été gardé, comme prévu).
- Non vérifié : le comportement depuis le VPS. Une maison peut y répondre autrement (Yahoo Finance n'est pas une interface officielle et peut refuser).
- Le site de données de la Réserve fédérale de Saint-Louis (FRED) et Stooq n'ont pas répondu depuis le bac à sable : elles ne sont pas utilisées.

## Limites à garder en tête

- La valeur totale des cryptos vient de CoinGecko, qui ne donne que le jour : l'agent tient son propre carnet, un point par jour. La tendance de cette ligne arrive après une semaine de relevés.
- Le total des six banques centrales s'arrête au dernier mois que toutes ont publié.
- La « lecture » est une règle simple sur les écarts d'un mois. Elle décrit le passé et ne promet aucun gain.
