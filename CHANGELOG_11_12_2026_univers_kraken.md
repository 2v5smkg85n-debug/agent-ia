# Changements du 11 décembre 2026 — le bot regarde les autres cryptos de Kraken

## Ta demande

« Il faut trouver d'autre crypto sur kraken et autoriser l'ouverture. » Le bot papier ne regardait que sa liste fixe de 43 cryptos, dont 42 étaient en baisse sur 28 jours.

## Ce qui change

Une fois par jour, le bot lit la liste publique de Kraken ([AssetPairs](https://api.kraken.com/0/public/AssetPairs) et [Ticker](https://api.kraken.com/0/public/Ticker)), sans clé et sans ordre, et ajoute à sa liste les cryptos qui passent ce tri :

1. paire en euros, en ligne, avec aussi une paire en dollars ;
2. ni monnaie stable, ni copie d'une autre crypto, ni or, ni action jetonisée ;
3. pas déjà dans la liste du bot ;
4. volume sur 24 h d'au moins 100 000 € (réglage `UNIVERS_KRAKEN_VOL_MIN`), 40 candidates au plus ;
5. en hausse sur 28 jours, sur bougie journalière terminée, avec un prix qui bouge vraiment et du volume au moins 6 jours sur 7.

Une crypto qui ne monte plus sort de la liste le lendemain, sauf si une position est ouverte dessus : dans ce cas elle reste suivie jusqu'à la fermeture.

| Fichier | Rôle |
|---|---|
| `univers_kraken.py` | le tri quotidien, l'état `univers_kraken.json`, les prix Kraken de ces cryptos |
| `installer_univers_kraken.py` | pose, `etat`, `annuler` ; sauvegarde et retour arrière si le bot ne repart pas |
| `paper_trading.py` | appel du tri dans la boucle ; ces cryptos ne s'ouvrent que par `hausse_hebdo` |
| `prix_revolut.py`, `indicateurs.py` | pour ces cryptos, prix, écart et bougies viennent de Kraken seulement |
| `registre_strategies.py` | réglage `HAUSSE_HEBDO_MAX_POSITIONS` (1 par défaut : rien ne change) |
| `rejeu_univers_kraken.py` et `.txt` | la mesure sur deux ans et sa sortie |

## Ce qui est différent pour ces cryptos

- Elles ne sont pas forcément négociables sur Revolut X. Le filtre « négociable sur Revolut X » est sauté pour elles seulement, puisque tu as demandé des cryptos de Kraken. Tous les autres filtres restent.
- Elles ne peuvent s'ouvrir que par la stratégie `hausse_hebdo` (hausse sur 28 jours, tenue 7 jours). Aucune autre stratégie n'y a droit.
- Leur prix et leurs bougies viennent de Kraken seulement, pour ne jamais confondre avec une crypto du même sigle ailleurs.
- Les modules consultatifs (le professeur Hyperliquid par exemple) peuvent encore chercher ces sigles chez leur propre source. Ils n'ont pas le droit d'ouvrir.

## Ce qui ne change pas

Aucune sécurité n'est retirée : écart achat/vente de 0,15 % au plus, profondeur d'au moins 10 fois le montant, 5 positions au plus, 200 € de liquidités gardées, une nouvelle position par cycle, un essai par crypto par 7 jours, taille de 10 €, filtres en réglage automatique. Les 43 cryptos d'origine sont traitées exactement comme avant. Tout reste virtuel.

## Une position à la fois, sauf si tu le décides

La stratégie `hausse_hebdo` est en période d'essai : le registre lui accorde une seule position à la fois. Algorand occupe cette place jusqu'au 17 décembre 19 h 52 UTC au plus tard. Je n'ai pas levé cette limite de moi-même. Le réglage `HAUSSE_HEBDO_MAX_POSITIONS` dans `.env` (2 à 4) le fait si tu le veux ; sans lui, rien ne change.

## Essai sur les vrais prix, le 11 décembre

Fait sur une copie du bot dans mon environnement, pas sur ton serveur.

- 464 paires en euros ; 21 liquides hors de la liste du bot ; 4 en hausse sur 28 jours : Starknet (STRK) +12,3 %, Venice (VVV) +22,1 %, PROS +23,8 %, TRUST +54,1 %. Le passage dure environ 8 secondes.
- Les 4 arrivent bien devant les filtres du bot avec `hausse_hebdo`. Ce jour-là, les filtres existants les refusent toutes :

| Crypto | Refus constaté |
|---|---|
| STRK | volatilité sur 1 h de 3,6 % (limite 2,5 %), puis écart Kraken 0,162 % (limite 0,15 %) |
| VVV | volatilité 2,8 à 2,9 %, puis confirmation multi-échelles (score 0,5 pour 2 demandés) |
| PROS | volatilité 7,3 %, puis volume très faible |
| TRUST | volatilité 6,5 %, puis volume très faible |

- Je ne sais pas si le filtre de volatilité est armé sur ton serveur en ce moment : il est en réglage automatique.
- Dans la copie seulement, en desserrant ces deux limites pour voir la suite du chemin : STRK s'ouvre en virtuel (10 €, stop 30 %, objectif 90 %, 168 h, prix Kraken), en deuxième position à côté d'Algorand avec le réglage à 3 ; le contrôle des stops la suit au prix Kraken ; après un redémarrage simulé, la position est retrouvée ; `annuler` refuse tant qu'elle est ouverte. Ces limites ne sont pas touchées dans le dépôt.

## Mesure sur deux ans : pas de gain démontré

`python3 rejeu_univers_kraken.py` rejoue la règle sur les 120 paires en euros de plus de 20 000 € de volume. Résultat net par trade, frais et écart déduits :

| Groupe | Trades | Moyenne | Intervalle à 95 % |
|---|---|---|---|
| Cryptos déjà dans le bot | 1 580 | −0,43 % | −1,00 à +0,13 |
| Hors bot, toutes | 2 927 | −0,39 % | −0,99 à +0,22 |
| Hors bot, volume ≥ 100 000 € | 753 | +0,79 % | −0,39 à +1,97 |
| Hors bot, 50 000 à 100 000 € | 653 | −1,13 % | −2,40 à +0,14 |
| Hors bot, moins de 50 000 € | 1 521 | −0,65 % | −1,49 à +0,19 |

Lecture honnête : aucun groupe n'a un intervalle entièrement au-dessus de zéro. Le palier de 100 000 € est le seul dont la moyenne n'est pas négative, c'est pourquoi il sert de seuil ; ce n'est pas une preuve. Limites : deux ans seulement (Kraken ne rend que 720 bougies journalières), cryptos choisies sur leur volume d'aujourd'hui (celles qui ont disparu manquent, ce qui embellit le résultat), trades d'une même semaine non indépendants. La médiane est négative partout : la plupart des trades perdent un peu, quelques-uns gagnent beaucoup.

## Ce qui est vérifié, et où

- 17 tests sans réseau dans `tests/test_univers_kraken.py` ; suite complète du dépôt verte (564 tests) ; `pyflakes` propre sur les nouveaux fichiers. Dans mon environnement, Python 3.10.
- L'installateur posé puis annulé rend les quatre fichiers identiques à l'octet près (test).
- Essai de bout en bout sur les prix réels de Kraken, dans une copie.
- Non vérifié : ton serveur. La pose y redémarre le bot et vérifie qu'il repart ; sinon elle remet les fichiers d'avant.

## Trouvé en passant, non corrigé

Le filtre de volatilité divise une amplitude en dollars par un prix en euros, pour toutes les cryptos. Il lit donc un peu trop haut (de l'ordre du taux de change). Le corriger ferait passer un peu plus de cryptos : c'est ta décision, je n'y ai pas touché.

## Revenir en arrière

- `UNIVERS_KRAKEN=0` dans `.env` : plus aucune nouvelle crypto, les positions ouvertes restent suivies.
- `python3 installer_univers_kraken.py annuler` : retire tout le code, refuse si une position est ouverte sur une de ces cryptos.
