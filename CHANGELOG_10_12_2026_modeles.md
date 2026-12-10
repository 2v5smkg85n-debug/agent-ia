# Changements du 10 décembre 2026 — le cerveau retrouve des modèles qui répondent

## Le constat

Après la coupure de la règle du bitcoin, le cerveau arrivait enfin jusqu'à la question posée au modèle. Le diagnostic lancé sur le VPS à 17:06 UTC (`diagnostic_modeles.py`) a montré que les quatre modèles échouaient à chaque décision (8 échecs sur 8 appels, à 16:18 et 16:48 UTC). Ce n'était pas une sécurité : c'était une panne.

| Fournisseur | Erreur lue sur le VPS | Cause | Réparé ici |
|---|---|---|---|
| Groq (`openai/gpt-oss-120b`) | HTTP 400 `json_validate_failed` | Le modèle « réfléchit » avant de répondre, et cette réflexion est prise sur les 500 tokens accordés : il ne restait plus de place pour écrire la réponse (comportement décrit dans ce [guide sur les modèles gpt-oss de Groq](https://walterpinem.com/getting-started-with-groq/) ; le réglage `reasoning_effort` est dans la [documentation Groq](https://console.groq.com/docs/reasoning)) | Oui |
| OpenRouter | HTTP 404 sur le dernier modèle, HTTP 429 sur un autre | `nvidia/nemotron-3-super-120b-a12b:free` n'est plus gratuit ; l'échec du premier modèle ne laissait aucune trace | Oui |
| Gemini | HTTP 400 « User location is not supported » | Google refuse l'adresse du serveur ; d'autres serveurs OVH en France signalent la même chose sur le [forum Google](https://discuss.ai.google.dev/t/gemini-api-returns-user-location-is-not-supported-from-france-vps-ovhcloud-51-83-42-50/210742/2) | Non (hors de portée du code) |
| Modèle local (`qwen3.5:4b`) | délai de 180 s dépassé | La question fait environ 16 000 caractères, trop pour ce modèle sur processeur | Non (non touché) |

Le petit essai de 20 mots passait chez Groq, OpenRouter et le modèle local : c'est bien la vraie question, longue, qui cassait.

## Ce qui change dans `llm_router.py`

- **Groq** : réflexion réglée sur « low » (`GROQ_REASONING_EFFORT`) et 700 tokens de place en plus (`LLM_MARGE_REFLEXION`). Si Groq refuse encore la réponse, le routeur prend l'objet JSON complet qui s'y trouve ; sinon il repose la question une seule fois sans le mode JSON strict. Si Groq juge la demande trop grosse pour sa limite par minute (HTTP 413), elle est refaite sans la place en plus.
- **OpenRouter** : même place en plus ; le modèle devenu payant est remplacé par `nvidia/nemotron-3.5-super-vl:free` (présent dans la [liste publique d'OpenRouter](https://openrouter.ai/api/v1/models) le 10/12) ; une réponse vide compte comme un échec ; le journal garde la raison de l'échec de chaque modèle.
- **Gemini** : pause de 6 heures quand Google refuse l'adresse du serveur, au lieu d'un essai perdu à chaque question.
- Aucune règle de trading, aucun filtre, aucun seuil, aucune sécurité n'est touché. `LLM_LIBRE` reste comme tu l'as réglé (fournisseurs sans clé coupés).

## L'installateur `reparer_modeles.py`

- Vérifie que `llm_router.py` du VPS est bien la version connue (sinon il s'arrête sans rien changer).
- Essaie le routeur corrigé dans un dossier à part, sans réseau.
- Garde l'ancien fichier dans `sauvegardes/reparer_modeles/`, pose le nouveau, redémarre `paper_trading.service` et `chat_naturel.service`, et remet l'ancien si le bot ne repart pas.
- Pose une vraie question longue (environ 15 000 caractères, sur des cryptos inventées) à Groq et à OpenRouter pour vérifier dans les conditions réelles.
- Retour arrière : `python3 reparer_modeles.py annuler`.

## Ce qui est vérifié, et ce qui ne l'est pas

- Vérifié dans mon environnement : 17 nouveaux tests hors ligne (réseau simulé), la suite complète, et un essai complet de pose, de retour arrière et de refus d'un fichier inconnu.
- Non vérifié : la réponse réelle de Groq et d'OpenRouter à une question longue, car je n'ai pas tes clés. C'est la vraie question posée par l'installateur sur le VPS qui le dira.
- Réparer les modèles rend sa voix au cerveau. Cela ne garantit aucun achat : il peut très bien répondre « rien » dans un marché en baisse.

## Options laissées à ta décision

- Rallumer les fournisseurs sans clé (`LLM_LIBRE=1`) : OVH et Pollinations répondaient depuis le VPS au petit essai. Tu les avais coupés parce que les dossiers d'analyse partent alors vers des services tiers sans garantie.
- Raccourcir la question du cerveau pour que le modèle local puisse servir de dernier filet.
