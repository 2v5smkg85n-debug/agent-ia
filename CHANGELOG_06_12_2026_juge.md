# 6 décembre 2026 — Le juge des refus du bot comparait des euros à des dollars

## En deux phrases

Quand le bot refuse un signal, un « juge » regarde huit heures plus tard si ce refus était une bonne idée.
Ce juge prenait le prix noté par le bot (en euros) et le comparait à des bougies en dollars : il concluait presque
toujours « ce signal aurait gagné », et le bot a coupé à tort neuf de ses filtres.

## Le défaut

- Fichier `entonnoir.py`, fonction `juger`.
- Le prix de départ était celui noté par le bot au moment du refus : il est en euros (les prix du bot viennent de
  KuCoin en euros, de Kraken convertis en euros, ou de Revolut X).
- Les bougies servant à juger viennent de `indicateurs.historique_ohlcv`, qui interroge d'abord KuCoin en dollars.
- Un dollar valant moins qu'un euro, les bougies étaient environ 8,5 % au-dessus du prix de départ. L'objectif
  (+3 %) paraissait donc touché dès la première bougie, et le stop (−1,5 %) jamais.

## La preuve (relevée sur le serveur avant correction)

- Dernier refus : ICP noté 1,5075 par le bot, clôture de la bougie 1,636 : rapport 1,0852.
- Sur 20 000 jugements : 19 914 « objectif touché », 83 « stop touché », 3 « ni l'un ni l'autre ».
- Neuf filtres coupés à tort sur cette base : apprentissage, bougies, meta_ia_confiance, plugin, professeurs,
  score_min, sous_agents, trader_pro, volatilite.

## Le correctif (version ede632bbc10aaf87d845c0ddbd2db190b1d676cb)

- Le juge ne se sert plus du prix noté par le bot. Son point de départ est la clôture de la bougie qui contient
  l'instant du refus : même source, même devise que les bougies qui suivent.
- Il juge sur les bougies d'après (huit heures), stop d'abord en cas de doute, comme avant.
- Les heures des bougies sont remises dans la même unité (certaines sources comptent en millièmes de seconde).
- Si la bougie du refus manque, ou si les huit heures ne sont pas encore complètes, il attend le passage suivant.
- Chaque nouveau jugement porte la marque `"juge": 2` et son prix de départ `"ref"`.
- Rien d'autre n'a changé : ni les seuils (30 jugements, −10 R), ni la liste des filtres protégés, ni le reste du bot.
- Les anciens jugements sont rangés, pas effacés : `sauvegardes/juge_devise/entonnoir_eval.jsonl.<date_heure>`.

## Ce qui change pour les filtres

- Juste après l'installation, les neuf filtres coupés à tort sont de nouveau en service : un filtre qui a moins de
  30 jugements est en service par défaut. **Le bot peut donc ouvrir moins de trades.**
- À partir de 30 jugements justes : un filtre dont les refus auraient rapporté au moins 10 R est coupé ; un filtre
  dont les refus auraient perdu reste en service ; entre les deux, il garde son dernier état noté.
- Rythme : au plus 15 jugements par passage du bot, tous filtres confondus, en commençant par les refus des
  72 dernières heures. Un filtre qui a refusé au moins 30 signaux en trois jours retrouve ses 30 jugements dans la
  journée (estimation, non mesurée sur le serveur).
- Pour garder un filtre coupé pendant cette nouvelle mesure, il suffit d'une ligne `ENTONNOIR_<FILTRE>=0` dans
  `.env` (voir les commandes). Ce n'est pas fait par l'installateur : c'est un choix de l'utilisateur.

## Les commandes (une ligne chacune, depuis le serveur)

Installer :

    cd ~/agent-ia && curl -fsSL -o installer_juge_devise.py https://raw.githubusercontent.com/2v5smkg85n-debug/agent-ia/ede632bbc10aaf87d845c0ddbd2db190b1d676cb/installer_juge_devise.py && python3 installer_juge_devise.py ; echo fin

Annuler (remet l'ancien code et les anciens jugements) :

    cd ~/agent-ia && python3 installer_juge_devise.py annuler ; echo fin

Regarder sans rien écrire (ne pas utiliser `python3 entonnoir.py bilan`, qui écrit) :

    cd ~/agent-ia && systemctl is-active paper_trading.service ; python3 -B -c "import collections, entonnoir; l=entonnoir._lire(entonnoir.LOG_EVAL); c=collections.Counter(str(e.get('resultat'))+(' (juge 2)' if e.get('juge')==2 else ' (ancien juge)') for e in l); print('jugements :', dict(c)); print('juges par couche (juge 2) :', dict(collections.Counter(str(e.get('couche')) for e in l if e.get('juge')==2 and e.get('resultat') in ('tp','sl','neutre')))); print('desarmees :', entonnoir.desarmees()); print('etat :', {k: ('armee' if entonnoir.armee(k) else 'DESARMEE') for k in 'apprentissage bougies meta_ia_confiance plugin professeurs score_min sous_agents trader_pro volatilite'.split()})" ; echo fin

Garder les neuf filtres coupés à la main pendant la nouvelle mesure (copie de `.env` gardée dans `.env.avant_couches`) :

    cd ~/agent-ia && cp -p .env .env.avant_couches && python3 -c "p='.env'; n=['ENTONNOIR_'+c+'=0' for c in 'APPRENTISSAGE BOUGIES META_IA_CONFIANCE PLUGIN PROFESSEURS SCORE_MIN SOUS_AGENTS TRADER_PRO VOLATILITE'.split()]; l=open(p).read().splitlines(); g=[x for x in l if x.strip() not in n]+n; open(p,'w').write(chr(10).join(g)+chr(10)); print('couches coupees a la main :', len(n))" ; echo fin

Rendre la main au bot (retire ces neuf lignes et redémarre le bot) :

    cd ~/agent-ia && python3 -c "p='.env'; n=['ENTONNOIR_'+c+'=0' for c in 'APPRENTISSAGE BOUGIES META_IA_CONFIANCE PLUGIN PROFESSEURS SCORE_MIN SOUS_AGENTS TRADER_PRO VOLATILITE'.split()]; l=open(p).read().splitlines(); g=[x for x in l if x.strip() not in n]; open(p,'w').write(chr(10).join(g)+chr(10)); print('lignes retirees :', len(l)-len(g))" && sudo -n systemctl restart paper_trading.service ; systemctl is-active paper_trading.service ; echo fin

## Les 1000 agents : fiches des contrôleurs de filtres

- Avant : la fiche d'un contrôleur de filtre affichait « NON … −1,99 R par cas », ce qui se lisait à l'envers
  (les signaux refusés auraient en réalité gagné 2 R, d'après l'ancien juge faussé).
- Maintenant : la fiche dit en toutes lettres « les signaux refusés auraient gagné 1,99 R chacun en moyenne, selon le
  juge du bot » ou « auraient perdu … », avec une ligne de lecture (OUI = le filtre a évité des pertes ; 1 R = la somme
  risquée sur un trade).
- Les agents ne comptent plus que les jugements du juge corrigé (marque `"juge": 2`). Les anciens sont comptés à
  part et ignorés. Fichier absent, ou trop peu de jugements nouveaux : verdict « pas assez de preuves ».
- Fichiers touchés : `agents_mille.py`, `agents_mille_metiers.py`, `tests/test_agents_mille.py`. Le bot n'est pas touché.
- La commande de réinstallation des agents est donnée dans le message de livraison (elle dépend de la version déposée).

## Vérifié, et où

Tout a été vérifié sur la machine de travail, en Python 3.10, pas sur le serveur.

- Suite complète des tests du dépôt, verte (chiffre exact dans le message de livraison).
- 17 tests du juge : prix en euros contre bougies en dollars (8 % d'écart) donnant bien « stop », « objectif » ou
  « ni l'un ni l'autre » selon les bougies ; heures en millièmes de seconde ; bougie manquante ; série incomplète ;
  filtres après mise de côté ; filtre coupé à la main ; installateur (pose, relance, annulation, bloc introuvable,
  redémarrage qui échoue, sudo refusé, option sans redémarrage).
- Commande d'installation jouée telle quelle sur une copie du dépôt avec un faux `systemctl` : pose, mise de côté de
  120 anciens jugements, arrêt puis démarrage ; puis 60 refus fabriqués jugés avec les vraies bougies : 34 objectifs,
  20 stops, 6 ni l'un ni l'autre ; commande de lecture ; annulation (fichier revenu à l'identique).
- Les deux commandes `.env` jouées sur un faux `.env` (droits conservés, autres lignes intactes).
- 2 tests des agents : anciens jugements ignorés, fiche en clair, « pas assez de preuves » sans jugements nouveaux.

## Non vérifié

- Rien n'a tourné sur le serveur : ni l'installateur, ni le vrai `sudo`, ni le vrai `systemd`.
- Le `entonnoir.py` du serveur n'a pas été lu. S'il diffère à l'endroit corrigé, l'installateur s'arrête sans rien
  changer et affiche l'empreinte du fichier trouvé.
- Le nombre réel de refus par filtre, donc le délai exact avant 30 jugements justes.
- La façon dont le service du serveur charge `.env` au démarrage.

## Limites

- Seuls les refus de moins de 72 heures sont rejugés ; les plus vieux sont marqués « expiré » et ne comptent pas.
- Le jugement reste une mesure « avant frais », sur des bougies d'une heure, sans carnet d'ordres.
- Les bougies en dollars et le prix en euros ne bougent pas exactement pareil (le taux de change varie un peu en
  huit heures) : l'écart est petit devant un stop de 1,5 %, mais il existe.

## La même erreur ailleurs dans le bot (recherche en lecture seule, rien n'a été corrigé)

Le prix du bot est en euros ; les bougies de `indicateurs.historique_ohlcv` sont d'abord en dollars (KuCoin), parfois
en euros (repli CoinGecko). L'écart mesuré est de 8,5 %. « Certain » veut dire : lu dans le code, calcul fait à la
main ; aucun de ces points n'a été observé sur le serveur.

Faussent une décision d'ouverture ou de sortie :

1. `paper_trading.py`, `ouvrir_position`, lignes 1411 à 1420 — filtre support / résistance. La résistance (dollars)
   est comparée au prix du bot (euros). La distance paraît toujours d'au moins 8 % : le refus « trop proche de la
   résistance » (moins de 0,5 %) ne se déclenche presque jamais, et le bonus « proche du support » tombe au hasard.
   Certain.
2. `paper_trading.py`, `ouvrir_position`, lignes 1515 à 1567 — filtre « attendre un repli ». Écart entre le prix du
   bot (euros) et la moyenne des 20 dernières clôtures (dollars) : toujours autour de −8 %. La pénalité « prix trop
   au-dessus de la moyenne » (plus de 3,5 %) et le bonus « proche de la moyenne » (1,5 %) ne jouent presque jamais.
   Certain.
3. `paper_trading.py`, `ouvrir_position`, lignes 1083 à 1101 — filtre de volatilité. L'amplitude moyenne des bougies
   (dollars) est divisée par le prix du bot (euros) : le résultat est gonflé de 8,5 %. Le seuil affiché de 2,5 %
   agit en réalité vers 2,3 %. Certain, effet faible.
4. `gestion_position_live.py`, `analyser_position_live`, lignes 127 et 128 (appelée par `paper_trading.py` ligne
   2162) — sortie « proche de la résistance : encaisser » et attente « proche du support ». Support et résistance en
   dollars, prix en euros : ces deux règles de sortie ne se déclenchent presque jamais. Certain.
5. `professeurs_externes.py`, `journaliser_votes` ligne 311 et `evaluer_votes` lignes 322 à 356 — même défaut que le
   juge des refus. Le vote est noté au prix du bot (euros, transmis par `chat_naturel.py` ligne 2614) puis jugé sur
   des bougies en dollars : presque tous les votes sortent « objectif touché ». Un professeur devient « fiable » à
   tort (20 votes, 45 % d'objectifs) et donne alors un bonus de présélection (`cerveau.py` ligne 301, +0,5 par
   professeur). Certain dans le code ; à vérifier sur le serveur en lisant `professeurs_externes.json`.
6. `paper_trading.py`, `ouvrir_position`, lignes 1893 à 1909 — objectif de la stratégie `macd_cross` calé sur la
   résistance (dollars) vue depuis le prix du bot (euros) : toujours calé au maximum de 5 %. Certain dans le code,
   mais sans effet tant que `macd_cross` n'a pas le droit d'ouvrir (elle est dans la liste noire ligne 1121).

Faussent seulement une mesure :

7. `laboratoire.py`, `jouer`, lignes 248 à 250 — le laboratoire juge correctement (point de départ pris dans les
   bougies), mais il écarte un trade virtuel si le prix du bot et la bougie diffèrent de plus de 10 %. Avec un
   écart de devise de 8,5 %, il reste 1,5 point de marge : si l'euro monte encore un peu, tous les trades virtuels
   seront classés « écart » et le laboratoire ne mesurera plus rien. À vérifier sur le serveur (compter les
   « ecart » dans `laboratoire_eval.jsonl`).
8. `porte_entree.py`, `evaluer_contrefactuel`, lignes 597 à 612, et `journal_erreurs.py`, lignes 324 à 330 et 391
   à 398 — la devise est bien traitée (point de départ pris dans les bougies), mais l'heure des bougies n'est pas
   remise en secondes. Quand les bougies viennent du repli CoinGecko (millièmes de seconde), le point de départ est
   la plus vieille bougie reçue au lieu de celle du moment. À vérifier ; ne joue que les jours où KuCoin ne répond pas.
9. `professeur_hyperliquid.py`, `_prix_actuel` ligne 637 et `evaluer_votes` lignes 687 à 708 — le prix du vote et
   les bougies du jugement viennent tous deux des bougies : même devise en temps normal. À vérifier : si l'un vient
   de KuCoin (dollars) et l'autre du repli CoinGecko (euros), le jugement est faux ce jour-là.

Sans effet (regardé, rien trouvé) :

10. `stop_atr.py` — tout est calculé en pourcentage, bougie contre bougie.
11. `kraken_paper.py` — prix Kraken en euros comparés au prix du bot en euros. Seule approximation : un taux fixe
    de 1,12 dollar pour un euro, ligne 41, qui ne sert qu'à choisir le palier de frais.
12. `journee.py` (mode journée) — paires Kraken en euros d'un bout à l'autre.
13. `strategies_tendance.py`, `professeur_virtuel.py`, `apprentissage_continu.py`, `trader_pro.py`, `regime.py`,
    `signaux_gagnants.py` — comparent des bougies entre elles (ou des prix CoinGecko en euros entre eux).

Non regardé en détail : `agent.py`, `flash_crash.py`, `protection.py`, `meta_intelligence.py`, `ml_pipeline.py`,
`backtest_moteur.py`, `dashboard_premium.py`, et les fichiers d'apprentissage qui n'appellent pas les bougies
(`apprentissage.py`, `apprentissage_session.py`, `apprentissage_trader.py`).
