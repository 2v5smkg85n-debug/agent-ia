# Changements du 25 décembre 2026 — les places de hausse_hebdo

## Ta demande

« On pourrait faire 20 places pour hausse_hebdo, je valide la garde de baisse et à chaque trade gagné ouvre encore 10 places en plus, il faut 5 trades gagnants pour ouvrir les places. »

## La règle, telle que je l'ai comprise

- `hausse_hebdo` a 20 places au départ : jusqu'à 20 positions ouvertes en même temps.
- Tous les 5 trades `hausse_hebdo` gagnants, 10 places de plus : 20, puis 30, 40, 50…
- Plafond à 80 places. Avec des mises de 10 € et les 200 € de réserve que tu veux garder, 1 000 € ne peuvent pas porter plus de 80 positions.
- Les gagnants sont comptés à partir de la pose. Les trois trades déjà gagnés (ALGO, VVV, BASED) ne comptent pas. Si tu veux les compter, c'est une option de la commande (`DEPUIS=2026-12-10`).
- Un trade perdant n'enlève pas de place et n'en ouvre pas. Une position vendue en plusieurs fois compte une seule fois, sur son gain total.

Formule : `places = 20 + 10 × (gagnants // 5)`, 80 au plus.

## Ce qui est assoupli, pour hausse_hebdo seulement

| Plafond | Avant | Après |
|---|---|---|
| Garde de baisse, partie « 2 positions quand le bitcoin baisse » | bloque | remplacée par les places (validé par toi) |
| Limite du registre pour une stratégie en probation | 1 à 4 positions | remplacée par les places |
| Limite du bot à 5 positions | bloque | ne s'applique plus à un signal `hausse_hebdo` |
| Chaleur de la porte : 4 positions et risque ouvert de 2 % du capital | bloque | remplacée par les places |

Tu as validé la garde de baisse. Les trois autres lignes sont nécessaires pour que 20 places soient possibles : sans elles, le bot s'arrêterait à 4 positions.

## Ce qui ne change pas

- La garde de baisse, partie « 2 stops en 24 heures » : elle arrête toujours tout, `hausse_hebdo` comprise.
- Les 200 € de liquidités.
- 6 ouvertures par jour au plus, 1 ouverture par cycle.
- Un essai par crypto tous les 7 jours.
- La perte au stop d'un trade : 1 % du capital au plus.
- La protection du capital, le coupe-circuit, et les autres filtres (flux, liquidité, régime, multitemporel).
- Les autres stratégies : tous leurs plafonds restent. Quand `hausse_hebdo` occupe plus de 4 places, elles ne peuvent de fait plus ouvrir.

## Le risque, en chiffres

- 20 positions de 10 € : 200 € engagés.
- Risque ouvert si les 20 stops sont touchés : environ 46 € (2,30 € par position, valeur lue sur les positions actuelles), 60 € dans le pire cas d'un stop à 30 %. Avant, le plafond était de 20 €.
- À 80 places : 800 € engagés, environ 184 € de risque ouvert.
- Le marché est baissier : environ 7 cryptos montent sur 28 jours en ce moment. Les 20 places ne se rempliront donc pas tout de suite, et avec 6 ouvertures par jour au plus il faut au moins quatre jours.
- Aucune mesure ne montre que `hausse_hebdo` gagne quand le bitcoin baisse. Trois trades gagnants, c'est trop peu pour conclure. C'est un essai en argent virtuel.

## Les fichiers

| Fichier | Rôle |
|---|---|
| `places_hebdo.py` | la règle ; `python3 places_hebdo.py` affiche l'état |
| `installer_places_hebdo.py` | pose, `etat`, `annuler` ; sauvegarde, et retour arrière si le code ne se charge pas |
| `paper_trading.py` | la limite de 5 positions ne s'applique plus à un signal `hausse_hebdo` |
| `registre_strategies.py` | les places remplacent la limite de probation |
| `porte_entree.py` | les places remplacent la chaleur et la partie « positions » de la garde de baisse |
| `pourquoi_pas_de_trade.py` | une ligne montre les places |
| `tests/test_places_hebdo.py` | 20 tests |

Réglages écrits dans `.env` : `HEBDO_PLACES=20`, `HEBDO_PLACES_PAS=10`, `HEBDO_PLACES_GAGNANTS=5`, `HEBDO_PLACES_DEPUIS=<date de la pose>`. `HEBDO_PLACES_MAX` (80) est facultatif. Sans `HEBDO_PLACES`, ou à 0, tout redevient comme avant. Si `places_hebdo.py` ne se charge pas, les anciens plafonds jouent.

## Ce qui a été testé, et où

Testé ici, pas sur le VPS :

- la règle : 20, 30, 40… jusqu'à 80, perdants ignorés, vieux trades ignorés, ventes partielles ;
- le registre et la porte : `hausse_hebdo` passe avec 12 positions quand le bitcoin est sous sa moyenne, est arrêtée à places pleines et après 2 stops en 24 heures ; `rsi_oversold`, `ia_autonome` et `donchian_breakout` restent bloquées comme avant ;
- sans le réglage, ou module en panne : rien ne change ;
- l'installateur dans un dossier vide : pose, deuxième pose sans effet, `etat`, `annuler` qui rend les fichiers à l'identique, version inconnue d'un fichier = rien n'est changé, `.env` : seules les lignes `HEBDO_PLACES*` bougent.

Non testé : le comportement sur le VPS, et le résultat en argent.

## Pour revenir en arrière

```
cd ~/agent-ia && python3 installer_places_hebdo.py annuler ; echo fin
```
