# 27/12/2026 — Kimi K3.1 Pro devient l'analyste du cerveau (adresse de NVIDIA)

## Demande
« Kimi K3.1 Pro je le veux trouve moi une solution ».

## Constat
- Les poids de Kimi K3.1 Pro pesent 1,56 To et demandent une grappe de 16 cartes graphiques : impossible sur le VPS.
- NVIDIA sert ce modele par une adresse compatible OpenAI (`https://integrate.api.nvidia.com/v1/chat/completions`),
  avec une cle de compte gratuite. Verifie le 27/12 depuis le bac d'essai : la liste des modeles contient
  `moonshotai/kimi-k3.1-pro` ; sans cle l'adresse repond 401, avec une fausse cle 403.

## Ce qui change
- `llm_router.py` : nouveau fournisseur `nvidia`, place en premier pour le role `decision` (l'analyste) seulement.
  L'avocat du diable (`critique`), le role `leger` et le chat gardent leur ordre a l'identique.
- Sans `NVIDIA_KEY` dans `.env`, le fournisseur est saute sans compter d'echec : comportement d'avant, a l'identique.
- Demande envoyee : modele, `max_tokens` + 1500 de marge de reflexion, `reasoning_effort: low`, format JSON.
  Refus 400/422 : nouvel essai sans le reglage de reflexion, puis sans le format JSON. 401/403 : pas de nouvel essai.
  429/402 : pause de 300 s. Reponse vide ou reflexion seule : fournisseur suivant. Aucune exception ne remonte.
- `installer_kimi.py` : pose (sauvegarde dans `sauvegardes/kimi/`, controle d'import, retour arriere automatique),
  `cle` (saisie masquee, seule la ligne `NVIDIA_KEY` de `.env` est touchee, droits du fichier gardes), `essai`
  (un appel reel), `etat`, `annuler` (fichier rendu a l'octet pres).
- `.env.example` : reglages `NVIDIA_*`.

## Ajout du meme jour : « cloner le maximum de ce que Kimi propose sur mon VPS »
- Constat : aucun modele de la famille Kimi ne tient sur le VPS. La plus petite version complete de K3.1 Pro demande
  pres de 600 Go de memoire ; le plus petit modele de la famille (Kimi Linear 48B) demande 32 Go de memoire graphique.
- Ce qui peut rester sur le VPS est ce que Kimi produit. `llm_router.py` recopie chaque question posee a Kimi et sa
  reponse dans `kimi_carnet.jsonl` (role, date, tokens ; 20 Mo au plus, un ancien fichier garde ; `NVIDIA_CARNET=0`
  pour couper). Une ecriture impossible ne gene jamais un appel. Le bot ne relit pas ce carnet : c'est une archive.
- `installer_kimi.py partout` : Kimi passe aussi en premier pour le chat Telegram (`NVIDIA_ROLES=decision,chat`).
  `analyste` : retour au reglage de depart. `roles <liste>` : choix libre, `aucun` pour couper. `carnet` : ce qui est garde.
  L'avocat du diable reste hors de NVIDIA par defaut ; meme ajoute a la liste, il evite le fournisseur de l'analyste.

## Ajout de 2 h : premier essai reel sur le VPS, cle acceptee, aucune reponse en 75 s
- Sortie du VPS : `Read timed out. (read timeout=75)`. La cle n'est pas refusee (pas de 401/403) : c'est la file
  d'attente de l'acces gratuit de NVIDIA qui ne rend rien. Erreur de ma part : j'avais verifie que l'adresse listait le
  modele et refusait un appel sans cle, pas qu'elle repondait vraiment.
- `llm_router.py` (bloc K8) : apres un echec de NVIDIA (delai depasse, 5xx, cle refusee), il est laisse de cote
  30 minutes (`NVIDIA_PAUSE_PANNE`, en secondes). Avant, le routeur ne le sautait que 10 minutes apres trois echecs
  d'affilee : trois analyses de suite attendaient 75 s chacune. Une reponse vide ou un reglage refuse (400/422) ne
  declenchent pas cette pause.
- `installer_kimi.py` : mise a niveau propre d'un VPS deja pose (seul K8 est ajoute ; `annuler` retire tout) ;
  `essai long` (attend jusqu'a 5 minutes, sans changer le delai du bot) ; un essai reussi en moins de 75 s leve la
  mise de cote ; `etat` dit par ou passe Kimi et si une mise a niveau reste a faire.
- `installer_kimi.py source openrouter` / `source gratuit` : voie de secours PAYANTE, a la decision de l'utilisateur.
  Le meme modele par OpenRouter avec la cle OpenRouter deja dans `.env` ; la cle NVIDIA est gardee de cote
  (`NVIDIA_KEY_GRATUITE`) et revient au retour ; plafond `NVIDIA_RPD=100` appels par jour. Sans credit sur le compte,
  OpenRouter refuse et le cerveau garde ses modeles d'avant. Aucune ligne de `llm_router.py` ne change pour cela.

## Ce qui ne change pas
- La porte, la garde de baisse, la preselection, les plafonds et tous les filtres. Aucune securite retiree.
- Kimi n'est consulte que si le cerveau arrive jusqu'a l'analyse.

## Tests
- `tests/test_kimi_nvidia.py` (32 tests, reseau simule et faux serveur local), dont : delai depasse -> un seul appel
  perdu sur quatre analyses ; mise a niveau depuis le fichier exact publie en `730afcb` ; essai long ; passage par
  OpenRouter puis retour, `.env` rendu a l'identique.
- Essai sur un vrai terminal : saisie masquee, cle jamais affichee, appel reel a NVIDIA avec une fausse cle -> 403 lu
  comme « cle refusee », repli annonce.
- Verifie sur le reseau : OpenRouter liste `moonshotai/kimi-k3.1-pro` et repond 401 sans cle.
- Non teste : une reponse reelle de Kimi (ni par NVIDIA, ni par OpenRouter), la relance des services du VPS.

## Retour arriere
`python3 installer_kimi.py annuler` ; ou `NVIDIA_ROLES=aucun` dans `.env` puis relance des services.
