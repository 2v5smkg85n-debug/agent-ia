# Changements du 10 décembre 2026 — la réparation et le nouveau départ

Demande : réparer le bot avec tout ce qui a été mesuré, et repartir de zéro sans rien perdre.

## Ce que disent les mesures

Trois mesures indépendantes donnent le même résultat.

- Les 508 trades du bot papier : environ +21 € avant frais, −109 € après. Les frais (0,2 % par aller-retour, environ 131 € sur 65 280 € échangés) mangent tout.
- Le rejeu sur huit ans (bougies Kraken d'une heure en euros, 37 cryptos, 2018 à 2026, 459 105 trades virtuels) : toutes les stratégies courtes sont à zéro avant frais et perdantes après, 9 années sur 9.
- Le rejeu par créneau horaire : aucun créneau ne gagne après frais.

## Le défaut réparé

Le rejeu de huit ans n'était lu par aucune partie du bot. Une stratégie perdante 9 années sur 9 pouvait recevoir le droit d'ouvrir de deux façons : une remise en service (26/10), ou 60 trades virtuels récents au laboratoire (22/11). Elle perdait ensuite ses trades de probation, était retirée, puis pouvait revenir. Chaque tour coûtait des frais.

## La règle posée

Une stratégie mesurée perdante sur huit ans n'ouvre plus de position, même si un droit lui a été accordé.

- Critère fixé avant d'appliquer : au moins 300 trades virtuels et borne haute de l'intervalle à 95 % du R net sous zéro.
- La stratégie reste observée (laboratoire, professeurs) et continue de nourrir l'IA.
- Le droit accordé n'est pas effacé du registre : il est suspendu. Il rejoue si un nouveau rejeu ne la donne plus perdante (nouveau `preuve_longue.json`) ou si `PREUVE_LONGUE=0` est écrit dans `.env`.
- `ia_autonome` et le chat ne sont jamais concernés : ils ne sont pas rejouables et restent jugés sur leurs vrais trades.
- Le laboratoire ne propose plus à la promotion une stratégie perdante sur huit ans (plus de message Telegram trompeur).
- Aucun filtre, aucun seuil, aucune sécurité n'est retiré.

| Stratégie | Trades virtuels | R net [intervalle à 95 %] | Effet |
|---|---|---|---|
| pattern_reversal | 64 022 | −0,116 [−0,142 ; −0,091] | n'ouvre pas |
| macd_cross | 54 846 | −0,098 [−0,129 ; −0,067] | n'ouvre pas |
| vwap_bounce | 53 726 | −0,099 [−0,129 ; −0,069] | n'ouvre pas |
| volume_spike | 49 884 | −0,120 [−0,148 ; −0,092] | n'ouvre pas |
| breakout | 44 641 | −0,120 [−0,152 ; −0,088] | n'ouvre pas |
| bollinger_bounce | 40 170 | −0,152 [−0,184 ; −0,119] | n'ouvre pas |
| sma_trend | 39 960 | −0,102 [−0,134 ; −0,071] | n'ouvre pas |
| rsi_oversold | 38 254 | −0,158 [−0,191 ; −0,124] | n'ouvre pas |
| momentum | 32 384 | −0,110 [−0,144 ; −0,076] | n'ouvre pas |
| divergence_rsi | 29 534 | −0,106 [−0,138 ; −0,075] | n'ouvre pas |
| tsmom | 2 756 | −0,128 [−0,223 ; −0,032] | n'ouvre pas |
| technique | 597 | −0,180 [−0,290 ; −0,069] | n'ouvre pas |
| donchian_breakout | 6 526 | −0,003 [−0,072 ; +0,066] | pas de preuve contre elle |
| tendance_multi | 1 805 | −0,009 [−0,122 ; +0,104] | pas de preuve contre elle |

Cas limite : `tsmom`. Sa borne haute (−0,032) est la plus proche de zéro, sur le plus petit échantillon des stratégies bloquées hors `technique`. Le rejeu la joue avec les sorties courtes communes, pas avec sa sortie propre.

## Le nouveau départ

`nouveau_depart.py --oui`, lancé par l'installeur une fois le bot arrêté : portefeuille virtuel à 1 000 €, 0 position, protections remises à 1 000.

- Tous les trades sont déplacés dans `trades_archive.json`, une copie complète de l'ancien portefeuille va dans `archives/`.
- En plus, l'installeur garde l'état complet d'avant dans `sauvegardes/preuve_longue/etat_avant_<date>/` : `paper_trading.json`, `trades_archive.json`, `protection_capital.json`, `learning_trader.json`, `registre_strategies.json`.
- Ne sont pas touchés : le casier des stratégies et des cryptos, l'apprentissage, les agents, la base SQLite, le `.env`, le module Kraken.

## L'installeur

`installer_preuve_longue.py`, dans l'ordre :

1. contrôle que `registre_strategies.py` et `laboratoire.py` contiennent chacun une fois le bloc attendu ; sinon arrêt sans rien changer, avec l'empreinte du fichier trouvé ;
2. prépare le code corrigé à part, vérifie qu'il se compile et que la règle répond juste ;
3. arrête `paper_trading.service` et `chat_naturel.service` ;
4. sauvegarde le code et l'état ;
5. pose le code et `preuve_longue.json` ;
6. lance le nouveau départ ;
7. redémarre et vérifie ; si le bot ne repart pas, il remet l'ancien code et l'ancien état.

Sous-commandes : `etat` (la règle et les droits), `annuler` (ancien code), `annuler-depart` (portefeuille d'avant ; ce qui s'est passé depuis est rangé, jamais effacé). `SANS_DEPART=1` pose la règle sans toucher au portefeuille.

## Ce que ça ne fait pas

- Ça ne crée pas d'avantage. Ça arrête de payer des frais sur des paris mesurés perdants.
- `ia_autonome` n'est pas mesurable par le rejeu : il continue d'ouvrir comme avant, avec les mêmes filtres.
- Le bot ouvrira moins de trades. C'est un compromis assumé contre la demande « un maximum de trades » : plus de trades courts, c'est plus de frais.
- L'apprentissage (point 4 du plan) reste à réparer.
- L'examen `pret_pour_le_reel.py` repart de zéro trade.
- Tant que la garde de baisse bloque les achats, le bot n'ouvre rien, avec ou sans cette réparation.

## Vérifications

- Suite complète : 442 tests verts en Python 3.10 (429 avant, 13 nouveaux). Un réglage d'un test existant : le montage commun de `tests/test_laboratoire.py` isole désormais la preuve longue, parce qu'un de ses tests se sert de `pattern_reversal` comme exemple.
- Installeur joué de bout en bout dans une copie du dépôt à l'état d'avant (`96c6af0`), Python 3.10, faux `sudo` et faux `systemctl`, faux portefeuille de 188 trades et archive de 320 : pose, nouveau départ, puis les deux annulations, avec retour à l'identique de l'état (empreintes comparées).
- Cas d'échec testés : version inconnue d'un fichier, `sudo` qui demande un mot de passe, nouveau départ qui échoue, bot qui ne redémarre pas. Dans chaque cas, rien n'est changé ou tout est remis.
- Non vérifié : le VPS lui-même. L'installeur n'y a pas tourné ; la liste des droits réellement suspendus ne sera connue qu'à la sortie de la commande.

## Fichiers

- `registre_strategies.py` : `preuve_longue()`, `perdantes_longues()`, `droits_accordes()`, `droits_supplementaires()` (droits accordés moins perdantes longues), `rapport_preuve()`.
- `laboratoire.py` : `candidats()` écarte les perdantes longues.
- `preuve_longue.json` : les 14 verdicts.
- `installer_preuve_longue.py`, `tests/test_preuve_longue.py`.

Code : https://github.com/2v5smkg85n-debug/agent-ia/commit/0614853f8c7865186b534241d89371d0bc6d7249
