# Changements du 10 décembre 2026 — l'apprentissage réparé

Dernier point du plan en quatre étapes : réparer l'apprentissage du bot. Code : commit `14fb1a9`.

## Ce qui était cassé

| Défaut | Où | Conséquence |
|---|---|---|
| L'apprentissage n'analysait que les trades du portefeuille courant | [apprentissage_trader.py](https://github.com/2v5smkg85n-debug/agent-ia/blob/14fb1a98a452c67d6ef33b5bcdafbbe560fea24c/apprentissage_trader.py), fonction `analyser_trades`, appelée par le bot tous les 5 trades fermés | À chaque nouveau départ à 1 000 € (17/10, puis 10/12), les trades partent dans `trades_archive.json`. Au 5e nouveau trade, `learning_trader.json` était refait sur 5 trades : tout ce qui avait été appris sur les 108 précédents, blocages compris, était oublié. |
| Des bonus de score donnés sur de tout petits échantillons | même fichier, fonction `filtrer_signaux_avec_apprentissage` | Heure « favorable » dès 5 trades (+1), crypto « gagnante » dès 8 trades (+3), série de 3 gains (+2), stratégie « en progrès » (+3). Le score sert ensuite à la taille de la position dans [paper_trading.py](https://github.com/2v5smkg85n-debug/agent-ia/blob/14fb1a98a452c67d6ef33b5bcdafbbe560fea24c/paper_trading.py). Le rejeu sur huit ans a mesuré que les créneaux horaires sont du bruit. |

## Ce qui est réparé

- Mémoire : l'apprentissage lit maintenant l'archive et les trades courants, sans doublon, toujours à partir du 13/10/2026 11 h (date de réparation des bougies). À l'installation, il est recalculé une fois sur cet ensemble.
- Preuve : l'apprentissage ne peut monter un score que pour une stratégie prouvée gagnante sur ses vrais trades, c'est-à-dire au moins 30 trades et une borne basse de l'intervalle à 95 % du gain moyen au-dessus de zéro. Un bonus sans preuve ne compense pas non plus une pénalité.
- Rien n'est débloqué : stratégies, cryptos et heures à éviter, pénalités de score, tout cela reste comme avant. Un test vérifie que les mêmes signaux sont bloqués avec ou sans la nouvelle règle.
- Deux interrupteurs dans `.env` : `APPRENTISSAGE_ARCHIVE=0` et `APPRENTISSAGE_PREUVE=0` remettent l'ancien comportement.

## Ce que cela change en pratique

- Les blocages appris avant le nouveau départ reviennent, au lieu de disparaître en silence. Cela peut vouloir dire moins de trades ouverts.
- Tant qu'aucune stratégie n'a 30 trades gagnants prouvés, aucun bonus d'apprentissage n'est donné. Les positions ne sont donc plus grossies par ces bonus.
- Cette réparation ne crée pas d'avantage : elle empêche le bot de se raconter qu'il en a un. Le seul avantage mesuré reste l'achat de tendance lente du module Kraken, en attente du bitcoin au-dessus de sa moyenne 100 jours.

## Ce qui n'est pas dans ce lot

| Sujet | Pourquoi |
|---|---|
| Resserrement automatique des stops (`meta_tuning.py`) | Sans effet sur les positions actuelles, qui ont leur propre stop. C'est un réglage de sécurité : décision à prendre avec toi. |
| Évolution automatique (`auto_evolution.py`, génération 342, 0 trade) | Tourne à vide, sans effet mesuré sur les trades. Le retirer ne changerait rien au résultat. |
| Méta-modèle de la porte (entraîné le 21/10, jamais réentraîné) | Son étiquetage cite des données Binance, ce que tu as refusé. À trancher avec toi. |
| Vente à la baisse | Le témoin vendeur virtuel n'a pas d'avantage mesuré (+0,04 R, intervalle [−0,21 ; +0,32]). À construire à part si tu le veux. |
| Garde de baisse, filtres, module Kraken réel | Non touchés. |

## Installation

```
cd ~/agent-ia && curl -fsSL -o installer_apprentissage_preuve.py https://raw.githubusercontent.com/2v5smkg85n-debug/agent-ia/14fb1a98a452c67d6ef33b5bcdafbbe560fea24c/installer_apprentissage_preuve.py && python3 installer_apprentissage_preuve.py ; echo fin
```

État : `cd ~/agent-ia && python3 installer_apprentissage_preuve.py etat ; echo fin`

Annulation : `cd ~/agent-ia && python3 installer_apprentissage_preuve.py annuler ; echo fin`

L'[installeur](https://github.com/2v5smkg85n-debug/agent-ia/blob/14fb1a98a452c67d6ef33b5bcdafbbe560fea24c/installer_apprentissage_preuve.py) vérifie que le fichier du VPS est bien la version attendue (sinon il s'arrête sans rien changer), essaie le code corrigé à part, arrête le bot et le chat, garde l'ancien code et l'ancien `learning_trader.json` dans `sauvegardes/apprentissage_preuve/`, pose, recalcule, redémarre, et remet tout comme avant si le bot ne repart pas.

## Ce qui a été testé, et où

- Dans mon environnement, en Python 3.10 : [19 tests nouveaux](https://github.com/2v5smkg85n-debug/agent-ia/blob/14fb1a98a452c67d6ef33b5bcdafbbe560fea24c/tests/test_apprentissage_preuve.py), suite complète du dépôt à 461 tests verts.
- Essai de bout en bout dans une copie du dépôt à l'état d'avant, avec de faux services et des trades fabriqués : pose, état, annulation (fichiers identiques à l'octet près), retour arrière quand le bot ne repart pas, arrêt propre quand sudo refuse, deuxième lancement sans effet.
- Non testé : le VPS lui-même. Je ne connais pas la version exacte de `apprentissage_trader.py` qui s'y trouve ; si elle diffère, l'installeur s'arrête et affiche son empreinte.
