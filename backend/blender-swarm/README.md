# Blender Asset Swarm

Un swarm d'agents qui transforme des **photos d'un objet** en **asset 3D texturé** dans Blender : `asset.blend`, `asset.glb` et un rendu `preview.png`.

L'architecture reprend celle du Deal Desk de ce repo (**coordinateur + spécialistes + skills**), mais **tout tourne en local** : l'orchestration est un process Python, Blender est votre installation locale, et seuls les appels LLM partent vers l'API Anthropic (Messages API).

```
python run_asset_swarm.py chaise.jpg --notes "hauteur 90 cm"
        │
        ▼
Asset Director (claude-opus-5-5) ── delegate(agent, task) ─┬─► Analyser  (claude-sonnet-5-5)  photos ➜ analysis.json
   view_image, read_workspace_file                         ├─► Modeler   (claude-sonnet-5-5)  analysis.json ➜ géométrie Blender
                                                           └─► Texturer  (claude-sonnet-5-5)  matériaux procéduraux ➜ export
                                                                        │
outputs/<asset>/  ◄── blender_bridge.py ── blender --background scene.blend --python blender_runner.py
```

| Agent | Rôle | Tools | Skill |
|---|---|---|---|
| **Asset Director** (coordinateur) | regarde les photos, délègue dans l'ordre, contrôle le rendu final, demande au plus 2 corrections, rédige le rapport | `delegate`, `view_image`, `read_workspace_file` | — |
| **Analyser** | identifie l'objet et l'échelle, mesure les proportions, découpe en pièces, ajoute des indices de matériau | `view_image`, `write_analysis` (avec validation du schéma) | `shape-analysis` |
| **Modeler** | construit chaque pièce en bpy, vérifie les dimensions et les vues orthographiques | `read_workspace_file`, `view_image`, `blender_execute`, `blender_scene_info`, `blender_render_preview` | `blender-modeling` |
| **Texturer** | un matériau procédural par pièce, vérification en EEVEE, export | idem + `blender_export` | `procedural-materials` |

## Prérequis

- Python 3.10+ et Blender ≥ 4.2 (testé sur Blender 5.3). Le binaire est détecté via `$BLENDER_BIN`, puis `/Applications/Blender.app`, puis le `PATH`.
- Une clé API dans `ANTHROPIC_API_KEY`, en variable d'environnement ou dans un `.env` (celui du dossier ou celui du repo).

```bash
cd blender-swarm
pip install -r requirements.txt        # ou : uv pip install -r requirements.txt
python blender_bridge.py --selftest    # vérifie Blender, sans appel LLM
```

## Utilisation

```bash
python run_asset_swarm.py photos/tabouret.jpg --name tabouret --notes "hauteur d'assise 75 cm"
python run_asset_swarm.py face.jpg profil.jpg --name lampe --confirm
```

| Option | Effet |
|---|---|
| `--name` | nom du dossier dans `outputs/` (par défaut : nom de la première photo) |
| `--notes` | faits connus (cotes, matériaux). L'Analyser les traite comme vérité terrain : c'est le meilleur levier de précision |
| `--confirm` | affiche chaque script bpy et demande validation avant de l'exécuter |
| `--keep` | réutilise le workspace existant au lieu de repartir de zéro |

Conseils pour les photos : objet entier dans le cadre, lumière diffuse, au moins une vue de face ou de profil peu déformée, et si possible un objet de référence (feuille A4, carte bancaire). Formats acceptés : JPG, PNG, WEBP. Les photos sont réorientées et réduites à 1568 px.

## Mode API (front Angular)

`server.py` expose le swarm selon le contrat `docs/api-contract.md`, sur `http://127.0.0.1:8000`. C'est l'adresse vers laquelle pointe le proxy de `frontend-angular`.

```bash
python server.py                       # puis dans le front : useMock: false, ng serve
```

| Endpoint | Rôle |
|---|---|
| `POST /api/jobs` | multipart `image` (jpg/png/webp, ≤ 15 MB ; ou plusieurs `images`) + `prompt` optionnel, passé au swarm comme `--notes`. Réponse `201 {jobId, status: "queued"}` |
| `GET /api/jobs/{id}` | statut `queued / running / succeeded / failed`, avec `artifacts` une fois le job réussi |
| `GET /api/jobs/{id}/events` | flux SSE. L'historique est rejoué à la connexion, la reprise passe par `Last-Event-ID`, et le flux se ferme après `job.completed` ou `job.failed` |
| `GET /api/jobs/{id}/artifacts` | `{glbUrl, blendUrl, previewPngUrl}` |
| `GET /api/jobs/{id}/files/{asset.glb, asset.blend, preview.png}` | téléchargement des livrables |
| `GET /api/jobs/{id}/result` | (extension) titre, dimensions, polygones, matériaux, rapport |
| `GET /api/jobs/{id}/images/{n}` | (extension) photos envoyées |

Le front React (`frontend/`, `VITE_USE_MOCK=false`) utilise aussi ce serveur, via quelques extensions compatibles avec le front Angular : plusieurs photos (`images` répété), statut de chaque agent, route `/result`. Voir la section *Extensions* de `docs/api-contract.md`.

Correspondance avec les événements du swarm :

| Swarm | SSE |
|---|---|
| premier `Agent.run()` d'un agent | `agent.thread_created` (`agent` : `Coordinator`, `Analyser`, `Modeler`, `Texturer`) |
| bloc texte d'un agent | `agent.message` |
| appel de tool | `agent.tool_use` (`text` = `tool(args)`) |
| `delegate` vers analyser / modeler / texturer, puis correction | `job.progress` 10 / 35 / 65 / 85 |
| `asset.glb` présent en fin de run | `job.progress` 100, puis `job.completed` |
| pas de GLB ou exception | `job.failed` |

Chaque job travaille dans `outputs/job_<id>/` et l'image envoyée est conservée dans `outputs/_uploads/`. Les jobs sont gardés en mémoire et disparaissent quand le serveur redémarre. Ils s'exécutent un par un : `SWARM_MAX_CONCURRENT_JOBS` permet d'en lancer plusieurs en parallèle. `--confirm` n'existe pas en mode API, les scripts bpy s'exécutent donc sans validation.

## Ce qui est produit

```
outputs/<asset>/
├── photos/            photos normalisées (01.jpg, …)
├── analysis.json      analyse structurée (pièces, dimensions en m, indices de matériau)
├── scene.blend        scène de travail (sauvegardée après chaque script réussi)
├── scripts/           chaque script bpy exécuté, numéroté (traçabilité, rejouable)
├── renders/           rendus de contrôle demandés par les agents
├── asset.blend        livrable Blender
├── asset.glb          livrable glTF binaire
├── preview.png        rendu EEVEE 1024 px
└── report.md          rapport final du coordinateur
```

La console affiche la répartition du travail : `[delegate →] Modeler`, puis les `[tool] blender_execute(...)` du spécialiste en retrait, puis `[reply ←] Modeler`. En fin de run, un tableau récapitule les tokens et le coût estimé par agent.

## Configuration

Dans `config.py`, ou par variables d'environnement :

| Variable | Défaut |
|---|---|
| `SWARM_COORDINATOR_MODEL` | `claude-opus-5-5` |
| `SWARM_SPECIALIST_MODEL` | `claude-sonnet-5-5` |
| `SWARM_COORDINATOR_EFFORT` / `SWARM_SPECIALIST_EFFORT` | `high` / `medium` |
| `BLENDER_BIN` | détection automatique |

Les limites (timeout Blender, nombre max d'appels modèle par délégation) sont aussi dans `config.py`.

## Comment ça marche

- **Boucle agent** (`agent.py`) : une boucle tool-use explicite sur `client.messages.stream`. Les `tool_result` peuvent contenir des **images** (rendus, photos), ce qui permet aux agents de comparer visuellement leur travail aux photos. Le prompt système et le skill sont mis en cache (prompt caching), comme le préfixe de la conversation.
- **Délégation** : `delegate` est un tool du coordinateur qui exécute la boucle du spécialiste et renvoie son rapport. Chaque spécialiste garde son historique pendant le job, donc une correction (« le repose-pied est trop bas ») arrive dans son contexte.
- **Workspace partagé** : les agents ne partagent pas leurs conversations, seulement des fichiers (`analysis.json`, `scene.blend`, `renders/`), comme le filesystem partagé du container dans le Deal Desk.
- **Blender** : chaque appel lance un `blender --background` qui ouvre `scene.blend`, exécute l'action (`blender_runner.py`), puis sauvegarde. Il n'y a pas de process Blender permanent ; un verrou sérialise les appels.
- **Skills** : les fichiers `skills/*/SKILL.md` ont le même format que dans le Deal Desk. Ils sont chargés en local dans le prompt système de l'agent concerné.

### Correspondance avec le Deal Desk

| Deal Desk (Managed Agents, cloud) | Blender Asset Swarm (local) |
|---|---|
| `create_specialists.py` / `create_coordinator.py` | `agents_config.py` (`SPECIALISTS`, `COORDINATOR_SYSTEM`) |
| `multiagent: coordinator` + roster | tool `delegate(agent, task)` |
| threads persistants des sous-agents | `Agent.messages` conservé entre délégations |
| filesystem partagé du container | `outputs/<asset>/` |
| `upload_skills.py` (Skills API) | skills chargés dans le prompt système |
| flux d'événements (`run_deal_desk.py`) | logs console `[delegate →]` / `[tool]` / `[reply ←]` |

## Sécurité

Les agents **écrivent du code Python exécuté sur votre machine**, dans Blender. Garde-fous en place :
- sous-processus avec timeout (`BLENDER_TIMEOUT_S`) et répertoire de travail limité à `outputs/<asset>/` ;
- les tools de lecture refusent les chemins hors du workspace ;
- chaque script est archivé dans `scripts/` avant exécution ;
- `--confirm` permet de relire et valider chaque script.

Le code bpy n'est pas sandboxé : un script peut techniquement accéder au système de fichiers. Utilisez `--confirm` sur une machine sensible.

## Limites connues

- La précision des dimensions dépend surtout de `--notes` et de la présence d'un objet de référence. Avec une seule photo en perspective, les profondeurs restent estimées.
- Le modèle est construit à partir de primitives, de profils révolués ou extrudés et de modifiers. Il convient bien aux objets manufacturés (mobilier, vaisselle, luminaires, outils), moins aux formes organiques (personnages, végétaux).
- Les matériaux procéduraux ne s'exportent pas tels quels en glTF : le `.glb` reçoit la couleur de base, la rugosité et le metallic de chaque matériau. Le `.blend` conserve les node trees complets.
