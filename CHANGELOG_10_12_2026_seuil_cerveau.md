# Changements du 10 décembre 2026 — le seuil du cerveau repart de sa base

## Le constat

Une fois les modèles réparés, le cerveau a de nouveau proposé un achat : Aave, le 10/12 à 17:51 UTC, avec une confiance de 68. Il a été refusé : « confiance 68 < seuil 80 ».

Ce seuil est réglé tout seul par `cerveau.py`. Il part de 60 et monte d'un cran chaque fois qu'une tranche de confiance atteint son objectif moins de 45 % du temps, sur 8 cas au moins. Les notes relevées sur le VPS à 18:15 UTC :

| Tranche de confiance | Objectifs atteints | Cas tranchés | Réussite |
|---|---|---|---|
| moins de 60 | 143 | 336 | 43 % |
| 60 à 69 | 21 | 100 | 21 % |
| 70 à 79 | 45 | 160 | 28 % |
| 80 à 89 | 1 | 2 | 50 % |

Deux défauts en ressortent :

- le seuil de 80 ferme le cerveau presque pour de bon : l'analyste n'a proposé 80 ou plus que 4 fois (2 cas tranchés, 2 neutres) ;
- les notes sont cumulées depuis octobre, sans oubli. Elles ne peuvent presque plus redescendre, alors que les modèles qui répondent ont changé le 10/12 (Gemini refuse l'adresse du serveur, Groq et OpenRouter répondent depuis la réparation).

## Ce que fait `nouveau_depart_cerveau.py`

À ta demande (« corrige le problème pour que le bot puisse ouvrir des trades ») :

- il arrête le bot papier et le chat le temps de l'écriture, puis les relance ;
- il garde une copie de `journal_decisions.json` dans `sauvegardes/nouveau_depart_cerveau/` ;
- il range les notes actuelles dans une archive à l'intérieur du fichier (rien n'est effacé) et repart d'une calibration vide : le seuil revient à 60 ;
- la suite reste automatique : chaque proposition est notée 8 heures plus tard, et le seuil remonte de lui-même si les nouvelles propositions perdent.

Aucun code du bot n'est modifié et aucune sécurité n'est retirée : checklist de l'analyste, avocat du diable, porte, garde de baisse, protection du capital et registre restent en place.

Commandes : `python3 nouveau_depart_cerveau.py` (pose), `… etat` (lecture seule), `… annuler` (remet les anciennes notes ; les nouvelles s'y ajoutent).

## Ce qui est vérifié, et ce qui ne l'est pas

- Vérifié dans mon environnement : 13 nouveaux tests, la suite complète, et un essai complet (état, pose, relance, retour arrière) sur un fichier portant les notes du VPS : seuil 80 avant, 60 après, 80 après retour arrière.
- Non vérifié : l'arrêt et la relance réels des services, que je ne peux tester que simulés.
- Aucun achat n'est garanti. Et rien ne dit que les nouveaux modèles jugeront mieux : entre 60 et 79 de confiance, les anciennes propositions touchaient leur objectif une fois sur quatre (66 sur 260), alors qu'il en faut environ 40 % pour ne pas perdre avec un objectif à deux fois le stop. Les trades ouverts peuvent donc perdre, en argent virtuel.

## Reste à décider

Les notes restent cumulées sans oubli : si les premières propositions perdent, le seuil remontera et pourra de nouveau se bloquer. Une correction durable serait de ne noter que les propositions récentes (une fenêtre glissante), pour que le cerveau se rouvre tout seul quand il redevient juste. Elle modifie le réglage automatique, donc elle attend ton accord.
