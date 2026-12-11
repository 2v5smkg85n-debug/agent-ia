# Changements du 11 décembre 2026 — l'écran montre enfin le vrai stop et le vrai objectif

## Ce que tu as vu

Tu as regardé la position Algorand : l'objectif affiché avait été touché, le prix est repassé en négatif, puis il est remonté, et rien ne s'est fermé.

## Ce qui se passait vraiment

À l'ouverture d'une position, le bot écrit deux couples de valeurs.

| Champ | Rôle | Valeur pour Algorand |
|---|---|---|
| `tp_risque` / `sl_risque` | objectif et stop que le bot applique | +86,16 % / −28,72 % |
| `barriere_h` | durée maximale de la position | 168 h, soit 7 jours |
| `tp_adaptatif` / `sl_adaptatif` | anciennes valeurs génériques, que le bot n'applique plus | +2 % / −1 % par défaut |

Le tableau de bord, la notification Telegram et le chat affichaient le troisième couple. Tu voyais donc « TP +2 % / SL −1 % » pour une position que le bot gère avec un stop à −28,72 %, un objectif à +86,16 % et une sortie au plus tard au bout de 7 jours.

Le bot n'a pas raté une sortie : il a suivi la règle de la stratégie `hausse_hebdo`, celle qui a été mesurée sur huit ans (tenue d'une semaine, stop large). C'est l'affichage qui était faux, et c'est une erreur de ma part de ne pas l'avoir aligné en posant la stratégie le 10 décembre.

Les valeurs +2 % / −1 % du tableau ci-dessus sont celles par défaut du code ; je n'ai pas vu ton écran, donc je ne peux pas confirmer le chiffre exact qui s'y affichait.

## Ce qui change

Un seul fichier du bot est modifié, `paper_trading.py`, sur deux lignes : à l'ouverture, les valeurs affichées deviennent celles appliquées quand elles existent, sinon elles restent comme avant.

L'installateur `affichage_stop_reel.py` fait aussi la correction pour les positions déjà ouvertes, dans `paper_trading.json` (les deux champs d'affichage seulement).

## Ce qui ne change pas

- Aucun stop appliqué, aucun objectif appliqué, aucune durée, aucun filtre, aucune taille de position.
- La stratégie `hausse_hebdo` continue de tenir ses positions 7 jours avec un stop large.
- `journal_erreurs.py` plafonne déjà la valeur lue à 1,5 % : son comportement est identique.
- Le chat contient un vieux bloc « fermeture automatique si la perte dépasse 0,7 × le stop affiché ». Il ne s'applique pas aux positions du bot, car il exige un champ `prix_actuel` que le bot n'écrit jamais. Je ne l'ai pas touché ; un test signale le jour où cela changerait.

## Ce que fait l'installateur

1. Il vérifie que `paper_trading.py` contient une seule fois le bloc attendu ; sinon il s'arrête sans rien changer.
2. Il arrête `paper_trading.service` et `chat_naturel.service`, car les deux écrivent le portefeuille.
3. Il garde `paper_trading.py` et `paper_trading.json` dans `sauvegardes/affichage_stop_reel/`.
4. Il corrige le code et les positions ouvertes, puis relance les deux services.
5. Si le bot ne redémarre pas, il remet l'ancien code et l'ancien portefeuille.

Commandes : sans argument pour poser, `etat` pour lister chaque position avec son vrai stop, son vrai objectif et sa date limite, `annuler` pour revenir à l'ancien affichage.

## Ce qui est vérifié, et où

Tout ce qui suit a été fait dans mon environnement de travail, en Python 3.10, pas sur ton VPS.

- 8 nouveaux tests dans `tests/test_affichage_stop_reel.py` ; la suite complète passe : 547 tests verts.
- Essai de bout en bout sur une copie du bot avec une position Algorand identique à celle annoncée par ton journal du 10 décembre : pose, deuxième pose (« déjà posée »), `etat`, `annuler` (code et portefeuille redevenus identiques à l'original).
- Essais des cas d'arrêt avec de faux services : bot qui ne redémarre pas (retour arrière complet), sudo refusé, version inconnue du fichier (rien n'est changé dans les trois cas).

Non vérifié : l'état réel de ton portefeuille sur le VPS. Je n'ai pas reçu la confirmation de la position après l'achat ; la commande `etat` la montrera.

## Limite restante

Le tableau de bord n'affiche pas la date limite de 7 jours. Elle n'apparaît que dans la commande `etat` de cet installateur. L'ajouter à l'écran est possible si tu le veux.
