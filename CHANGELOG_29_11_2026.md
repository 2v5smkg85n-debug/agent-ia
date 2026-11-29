# Changements du 29 novembre 2026 — le mode réel Kraken

Demande : « Fait adapter les stratégies pour kraken et améliore les stratégies et passe en réel ».

## En une phrase

Un nouveau module, `kraken_reel.py`, sait passer de vrais ordres sur Kraken avec une stratégie choisie pour survivre aux frais de Kraken. Il s'installe en une commande, tourne d'abord à blanc (aucun argent), et ne passe en réel que lorsque vous aurez enregistré votre clé Kraken sur le VPS et tapé la confirmation. Je n'ai pas pu actionner l'interrupteur à votre place : je n'ai pas accès au VPS, et la clé ne doit jamais passer par cette conversation.

## Pourquoi les stratégies du bot ne pouvaient pas passer telles quelles

- Sous 2 500 $ échangés sur 30 jours, Kraken Pro prélève 0,40 % par ordre posé dans le carnet et 0,80 % par ordre exécuté tout de suite, à l'achat comme à la vente (source : https://www.kraken.com/fr/pro/fees). L'achat instantané hors Kraken Pro coûte 1 % plus un écart de prix (source : https://www.kraken.com/features/fee-schedule).
- Un aller-retour coûte donc environ 1,6 % avant tout gain. Les stratégies actuelles du bot visent des mouvements courts : le rejeu du 27 novembre, sur huit ans, les donnait à zéro avant frais et perdantes de 0,10 à 0,18 fois le risque par trade avec seulement 0,2 % de frais par aller-retour. Avec des frais huit fois plus élevés, la perte serait de l'ordre de 0,5 à 1 fois le risque par trade (ordre de grandeur calculé, pas un nouveau rejeu).
- Conclusion : les mettre en réel aurait fait perdre de l'argent de façon quasi certaine. Elles restent sur le bot papier, dont aucun réglage n'a été modifié.

## La stratégie retenue pour Kraken

Suivi de tendance journalier, une décision par jour, des trades de trois semaines en moyenne pour que les frais pèsent peu.

- Achat : la clôture du jour dépasse le plus haut des 20 jours précédents. L'ordre part après minuit UTC, dans une fenêtre de 6 heures.
- Stop : prix d'achat moins 2 fois l'amplitude moyenne des 20 derniers jours. Le stop est posé chez Kraken lui-même, donc il protège même si le VPS tombe.
- Sortie : la clôture passe sous le plus bas des 10 jours précédents. Pas d'objectif de gain : on laisse courir.
- Filtre de marché : aucun achat tant que le bitcoin est sous sa moyenne des 100 derniers jours.
- Univers : les 20 paires en euros les plus échangées sur Kraken (médiane sur 30 jours, au moins 100 000 € par jour), cotées depuis au moins 120 jours, hors jetons stables.
- Taille : chaque trade risque la même somme (1 € par défaut) entre le prix d'achat et le stop. Mise moyenne constatée : environ 10 € par trade.
- Exécution : ordre limite « exécuté tout de suite ou annulé » à 0,5 % au-dessus du prix vendeur ; refus si l'écart achat-vente dépasse 1 % ; frais payés en euros.

## Ce que disent les chiffres

Données : archive officielle Kraken, bougies journalières de 2017 au 30 septembre 2026, 649 paires en euros dont 579 cryptos retenues, y compris celles qui ont disparu (source : https://support.kraken.com/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-close-volume-trades-data). Frais comptés : 0,8 % à l'achat et 0,8 % à la vente. « R » = la somme risquée par trade (1 R = 1 € avec le réglage par défaut).

### Recherche (tous les signaux, sans limite de positions)

- 16 variantes essayées (canal d'achat 20 ou 55 jours, canal de sortie 10 ou 20 jours, stop à 2 ou 3 amplitudes, avec ou sans filtre bitcoin) : toutes positives après frais, de +0,44 à +0,72 R par trade.
- Variante retenue, limitée aux 20 paires les plus échangées : 648 trades, +0,83 R par trade, intervalle à 95 % de +0,18 à +1,48. Avec un glissement de 0,5 % en plus : +0,72 R.
- 2017-2021 : +1,36 R. 2022-2026 : +0,43 R, intervalle de −0,24 à +1,09. 2025-2026 : +0,34 R, intervalle de −0,68 à +1,36. L'avantage n'est donc pas prouvé sur la période récente.
- Avec 8 positions au plus : 426 trades, +395 R, pire creux 54 R, 47 % des fenêtres de six mois et 35 % des fenêtres de douze mois négatives (pire année glissante : −44 R).

### Rejeu du module livré (le code lui-même, 8 positions au plus, 1 € de risque)

| Mesure | Valeur |
|---|---|
| Trades terminés | 444 (environ 46 par an) |
| Résultat total | +345,8 R |
| Moyenne par trade | +0,78 R (intervalle à 95 % : +0,30 à +1,34) |
| Trades gagnants | 32 % |
| Trade médian | −1,07 R |
| Meilleur trade | +74 R |
| Moyenne sans le 1 % de meilleurs trades | +0,39 R |
| Pire creux | 59,7 R |
| Plus longue série de pertes | 28 trades d'affilée |
| Durée moyenne d'un trade | 21,6 jours |

Par année : 2017 +73 R, 2018 −24, 2019 +23, 2020 +227, 2021 +37, 2022 −16, 2023 −9, 2024 +52, 2025 −19, 2026 +3 (7 positions encore ouvertes à la fin de l'archive ne sont pas comptées).

Le rejeu du module donne un peu moins que la recherche (présélection des 60 paires les plus échangées sur 24 h, écart achat-vente et glissement de stop simulés) : ce sont ses chiffres, les plus prudents, qu'il faut retenir.

Le même rejeu a été fait par le chemin « réel » du module, face à un faux Kraken qui vérifie les signatures : résultat identique, 451 achats, 453 stops, 217 ventes au marché, aucune erreur, et il ne restait à la fin sur le faux compte que les 7 positions ouvertes.

### Ce qu'il faut retenir honnêtement

- Depuis 2022 : 228 trades, +0,05 R par trade, total +10,7 R, intervalle de −0,24 à +0,37. Autrement dit, à peu près zéro sur les cinq dernières années. L'avantage mesuré vient surtout de 2017, 2020 et 2024.
- Deux trades sur trois perdent. Le gain tient à quelques très gros gagnants ; en retirer une poignée divise la moyenne par deux.
- Une date de départ sur dix, dans l'historique, a été suivie d'une perte de plus de 50 R avant de remonter.
- Les bougies journalières ne montrent ni le carnet d'ordres ni l'écart réel des petites paires : le réel sera un peu moins bon que le rejeu.
- 16 variantes ont été comparées ; le ratio de Sharpe corrigé du nombre d'essais (méthode : https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2460551), calculé sur la variante de base et 106 mois, reste élevé (0,998). Il mesure le passé dans son ensemble, pas les cinq dernières années, et ne garantit rien pour la suite.
- Rien de tout cela n'est une promesse de gain.

## Aujourd'hui, il n'achèterait rien

Essai sur les vrais prix Kraken, journée du 28 novembre 2026 : bitcoin à 54 271 €, moyenne 100 jours à 68 311 €. Le filtre de marché bloque tous les achats. Même en réel, le module restera en attente tant que le bitcoin n'est pas repassé au-dessus de sa moyenne.

## Les sécurités

- À blanc par défaut. Le réel exige trois choses : une clé enregistrée, une clé vérifiée, et la commande `reel` avec le mot REEL tapé à la main.
- La vérification de la clé ne place aucun ordre (essai « validation seule ») et refuse toute clé qui a le droit de retrait.
- La clé est rangée dans `~/.kraken_reel.cle`, lisible par vous seul, hors du dépôt et hors de `.env`. La saisie est masquée.
- Bornes en dur, que le module ne peut pas dépasser : risque 0,5 à 10 € par trade, 1 à 12 positions, 10 à 2 000 € investis, perte maximale 5 à 500 €.
- Réglages par défaut (choisis faute de réponse de votre part) : 1 € de risque par trade, 8 positions, 150 € investis au plus, arrêt définitif à 60 € de perte.
- Arrêt définitif : au-delà de la perte maximale, tout est vendu, un fichier `kraken_reel.STOP` est créé et le module n'achète plus jamais tant que vous ne l'avez pas retiré vous-même. 60 € correspond au pire creux de l'historique : cet arrêt peut donc se déclencher même si la stratégie se comporte comme par le passé.
- Arrêt d'urgence à la main : créer ce même fichier.
- Le module ne vend jamais que ce qu'il a acheté lui-même. Il ne touche pas au reste de votre compte Kraken.
- Coupure réseau, réponse perdue, redémarrage au milieu d'un achat : chaque ordre porte une référence écrite avant l'envoi, et le module la recherche chez Kraken avant de refaire quoi que ce soit (pas de double achat).
- Stop impossible à poser : vente immédiate et alerte.
- Alertes Telegram pour chaque achat, chaque sortie et chaque anomalie, avec l'en-tête « [KRAKEN RÉEL] » ou « [Kraken à blanc, aucun argent] ».
- Module autonome : bibliothèque standard de Python uniquement, aucun lien avec le bot papier, qui n'est ni modifié ni redémarré.

## Installation (à blanc)

```
rm -rf /tmp/maj && mkdir -p /tmp/maj && curl -sL https://github.com/2v5smkg85n-debug/agent-ia/archive/refs/heads/main.tar.gz | tar xz -C /tmp/maj --strip-components=1 agent-ia-main/kraken_reel.py agent-ia-main/installer_kraken_reel.sh && grep -q "KRAKEN_REEL_INSTALLE" /tmp/maj/installer_kraken_reel.sh && python3 -m py_compile /tmp/maj/kraken_reel.py && cp /tmp/maj/kraken_reel.py /tmp/maj/installer_kraken_reel.sh ~/agent-ia/ && cd ~/agent-ia && bash installer_kraken_reel.sh; echo fin
```

La dernière ligne doit contenir `KRAKEN_REEL_INSTALLE`. Le module passe ensuite tout seul toutes les 15 minutes.

## Passer en réel

1. Sur Kraken, créer une clé API avec ces droits et aucun autre : consulter les fonds, consulter les ordres ouverts et fermés, créer et modifier des ordres, annuler des ordres. Ne pas cocher le retrait.
2. Enregistrer la clé sur le VPS (saisie masquée, vérification automatique) :

```
cd ~/agent-ia && python3 kraken_reel.py cle; echo fin
```

3. Activer le réel (il faut taper REEL) :

```
cd ~/agent-ia && python3 kraken_reel.py reel; echo fin
```

## Les autres commandes

```
cd ~/agent-ia && python3 kraken_reel.py etat; echo fin
```

```
cd ~/agent-ia && python3 kraken_reel.py signaux; echo fin
```

```
cd ~/agent-ia && python3 kraken_reel.py regler risque 2; echo fin
```

```
cd ~/agent-ia && python3 kraken_reel.py blanc; echo fin
```

```
cd ~/agent-ia && python3 kraken_reel.py liquider; echo fin
```

```
touch ~/agent-ia/kraken_reel.STOP; echo fin
```

- `etat` : mode, positions, résultat. `signaux` : ce que la stratégie voit aujourd'hui (environ 80 secondes).
- `regler` accepte `risque`, `positions`, `plafond`, `perte_max`.
- `blanc` : retour à blanc ; s'il reste des positions réelles, elles sont gérées jusqu'à leur sortie, sans nouvel achat.
- `liquider` : vend toutes les positions du module (il faut taper VENDRE).
- La dernière commande est l'arrêt d'urgence.
- Désinstaller : `cd ~/agent-ia && bash installer_kraken_reel.sh desinstaller; echo fin` (refusé tant que des positions réelles sont ouvertes).

## Correctif du soir : clé refusée par Kraken (« Invalid key »)

Au premier essai sur le VPS, Kraken a répondu « EAPI:Invalid key » à tous les contrôles. D'après Kraken, cette erreur veut dire que la clé API envoyée est absente, mal formée, supprimée, expirée ou désactivée (sources : https://docs.kraken.com/exchange/guides/general/errors et https://support.kraken.com/fr/articles/360001491786-api-error-messages). Kraken prévient aussi qu'insister avec une clé inconnue bloque temporairement le serveur.

Ce qui a été corrigé dans le module :

- La ligne « annulation d'ordre » affichait OK alors que la clé était refusée : c'était une erreur du contrôle, corrigée.
- La vérification s'arrête maintenant au premier appel si Kraken ne reconnaît pas la clé (un appel au lieu de six) et explique les causes possibles.
- Elle affiche la longueur des deux textes enregistrés, jamais leur contenu, pour voir tout de suite si le collage est incomplet (d'habitude 56 et 88 caractères).
- La saisie retire les caractères parasites d'un collage sur téléphone, remet les deux textes dans l'ordre s'ils ont été collés à l'envers, et refuse le même texte collé deux fois.
- Messages dédiés si la clé privée est fausse ou si Kraken a bloqué le serveur.

Essai fait contre le vrai Kraken avec une clé inventée de la bonne forme : même réponse « Invalid key », un seul appel, explication affichée. Trois tests ajoutés (177 au total).

Mise à jour et nouvelle vérification de la clé déjà enregistrée :

```
rm -rf /tmp/maj && mkdir -p /tmp/maj && curl -sL https://github.com/2v5smkg85n-debug/agent-ia/archive/refs/heads/main.tar.gz | tar xz -C /tmp/maj --strip-components=1 agent-ia-main/kraken_reel.py && grep -q "CAUSES_CLE_INCONNUE" /tmp/maj/kraken_reel.py && python3 -m py_compile /tmp/maj/kraken_reel.py && cp /tmp/maj/kraken_reel.py ~/agent-ia/ && cd ~/agent-ia && python3 kraken_reel.py verifier; echo fin
```

## Ajout du soir : la commande d'essai réel

Demande : « On peut faire un essai, une ouverture avec TP et SL correcte ». La clé venait d'être vérifiée par Kraken.

Nouvelle commande `essai` : un aller-retour réel, une seule fois, pour contrôler tout le circuit avant de laisser le module tourner.

1. Elle annonce le montant (la taille normale d'un trade du module, environ 10 € de bitcoin avec 1 € de risque), le prix du stop et le coût attendu (environ 0,16 € au cours du 29/11 au soir).
2. Avant tout achat, elle fait contrôler par Kraken la forme de l'ordre de stop et de l'ordre de vente, sans les placer. En cas de refus, rien n'est acheté.
3. Elle demande de taper ESSAI.
4. Elle achète, pose le stop chez Kraken, puis relit le stop chez Kraken et compare : ordre ouvert, type stop-loss à la vente, prix, volume.
5. Elle retire le stop, revend au marché, vérifie qu'il ne reste ni ordre ni position, et affiche le résultat en euros.

Points à savoir :

- L'essai passe par les mêmes fonctions que le module (achat, protection, sortie) : c'est le vrai circuit qui est essayé.
- Il n'active pas le mode réel et ne compte pas dans les trades de la stratégie (il est rangé à part, visible dans `etat`).
- S'il est interrompu après l'achat, la position reste protégée par son stop chez Kraken et le module la reprend au passage suivant.
- Pas d'objectif de gain (TP) : c'est voulu. La stratégie retenue n'en a pas, son gain vient de quelques très gros trades qu'un objectif couperait (raisonnement, pas une mesure). Côté Kraken, l'ordre de clôture attaché à un achat ne peut pas porter à la fois un objectif et un stop (source : https://support.kraken.com/fr/articles/360038640052-conditional-close). La sortie en gain se fait donc par la règle journalière : vente quand la clôture passe sous le plus bas des 10 jours précédents.

Cinq tests ajoutés (182 au total) : essai complet, refus sans confirmation ou sans clé vérifiée, arrêt avant l'achat si Kraken refuse la forme d'un ordre ou si les euros manquent, stop impossible à poser, essai interrompu repris par le module.

```
rm -rf /tmp/maj && mkdir -p /tmp/maj && curl -sL https://github.com/2v5smkg85n-debug/agent-ia/archive/refs/heads/main.tar.gz | tar xz -C /tmp/maj --strip-components=1 agent-ia-main/kraken_reel.py && grep -q "ESSAI_REUSSI" /tmp/maj/kraken_reel.py && python3 -m py_compile /tmp/maj/kraken_reel.py && cp /tmp/maj/kraken_reel.py ~/agent-ia/ && cd ~/agent-ia && python3 kraken_reel.py essai; echo fin
```

## Vérifications faites

- 182 tests passent (134 anciens, 48 nouveaux), sous Python 3.10 comme sur le VPS.
- Les mesures du module ont été comparées à la recherche sur 579 cryptos et 23 122 jours : aucun écart.
- Rejeu complet du module sur 9 ans, à blanc puis par le chemin réel face à un faux Kraken : mêmes résultats.
- Installation, premier passage, `etat` et désinstallation essayés sur une copie du VPS.
- Essai en direct sur les vrais prix publics de Kraken (sans clé).

## Ce qui n'a pas pu être vérifié

- Aucun ordre réel n'a été passé : la partie privée n'a été essayée que contre un faux Kraken construit d'après la documentation (https://docs.kraken.com/api/docs/rest-api/add-order, https://docs.kraken.com/api/docs/guides/spot-rest-auth). La commande `cle` fait le premier vrai contrôle, sans placer d'ordre.
- Je ne sais pas s'il y a de l'argent sur votre compte Kraken, ni combien.
- Je ne sais pas ce qui tourne en ce moment sur le VPS.

## Fichiers

- `kraken_reel.py` : le module.
- `installer_kraken_reel.sh` : installation et désinstallation.
- `tests/test_kraken_reel.py`, `tests/faux_kraken.py` : les 40 tests et le faux Kraken.
- `.gitignore` : états, réglages, journal et clé exclus du dépôt.
