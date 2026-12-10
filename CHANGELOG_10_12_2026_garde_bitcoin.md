# Changements du 10 décembre 2026 — la règle du bitcoin coupée à ta demande

Demande : « Enlève le bitcoin comme garde fou ». Bot papier seulement, argent virtuel. Code : commit `3a1289f`.

## Ce que fait la commande

Le script [garde_bitcoin.py](https://github.com/2v5smkg85n-debug/agent-ia/blob/3a1289f285d22807952a9c053fae60b98bf422cf/garde_bitcoin.py) écrit `PORTE_TENDANCE_LENTE=0` dans `.env`, relance le bot et le chat, puis vérifie que le réglage est bien lu. La porte d'entrée ([porte_entree.py](https://github.com/2v5smkg85n-debug/agent-ia/blob/3a1289f285d22807952a9c053fae60b98bf422cf/porte_entree.py)) ne refuse alors plus les achats quand le bitcoin est sous sa moyenne de 84 jours. Le filtre reste mesuré : chaque candidat est toujours noté et jugé 8 heures après.

```
cd ~/agent-ia && curl -fsSL -o garde_bitcoin.py https://raw.githubusercontent.com/2v5smkg85n-debug/agent-ia/3a1289f285d22807952a9c053fae60b98bf422cf/garde_bitcoin.py && python3 garde_bitcoin.py ; echo fin
```

Tout remettre : `cd ~/agent-ia && python3 garde_bitcoin.py remettre ; echo fin`

État : `cd ~/agent-ia && python3 garde_bitcoin.py etat ; echo fin`

## Ce que disent les mesures

Rejeu de huit ans, 459 113 trades virtuels, résultat moyen par trade après frais (1 R = la perte quand le stop est touché) :

| Situation à l'achat | Résultat | Intervalle à 95 % | Années gagnantes |
|---|---|---|---|
| Bitcoin en hausse | −0,101 R | [−0,140 ; −0,063] | 0 sur 9 |
| Bitcoin en baisse | −0,133 R | [−0,167 ; −0,094] | 0 sur 9 |
| Bitcoin en baisse, crypto en hausse seule | −0,175 R | [−0,233 ; −0,114] | 1 sur 9 |
| Bitcoin à −20 % ou pire sous sa moyenne | +0,021 R | [−0,044 ; +0,110] | 4 sur 8 |

La règle est donc coupée par décision de l'utilisateur, pas parce qu'elle serait mesurée nuisible. Une seule piste positive, fragile et non confirmée : les achats sur signal d'élan quand le bitcoin est à −20 % ou pire (+0,149 R, intervalle [+0,091 ; +0,217], 1 132 trades).

## Ce qui reste en place

| Barrière | État |
|---|---|
| Veto des professeurs (meilleurs traders Hyperliquid vendeurs) | Toujours armé. Il bloquait tous les achats le 10/12 à 15 h 52 UTC. Option : `python3 garde_bitcoin.py professeurs` le fait laisser passer, tout en le mesurant. |
| Garde de baisse | Non touchée : au plus 2 positions crypto et pause après 2 stops tant que le bitcoin est sous sa moyenne. |
| Droits d'ouvrir, apprentissage, autres filtres | Non touchés. |
| Module d'argent réel Kraken | Non touché. Il a sa propre règle et ne lit pas ces réglages (vérifié par un test). |

## Ce qui a été testé, et où

- Dans mon environnement, en Python 3.10 : [7 tests nouveaux](https://github.com/2v5smkg85n-debug/agent-ia/blob/3a1289f285d22807952a9c053fae60b98bf422cf/tests/test_garde_bitcoin.py), suite complète à 468 tests verts.
- Essai de bout en bout avec de faux services : coupure, état, remise, retour arrière quand le bot ne repart pas, arrêt propre quand sudo refuse. Les autres lignes de `.env` ne sont ni affichées ni modifiées.
- Non testé : le VPS lui-même.
