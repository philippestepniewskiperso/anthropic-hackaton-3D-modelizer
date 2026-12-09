# Design — 3D Modelizer

Maquette interactive (canevas Claude) : https://claude.ai/artifact/42oCYjAAUoTuuguCRqUvcx

Trois pages, reliées par une barre d'étapes commune :

| Fichier | Page | Contenu |
|---|---|---|
| `Main.dc.html` | 1 · Import | Glisser-déposer ou sélecteur multi-fichiers, miniatures retirables, champ « précisions », bouton « Lancer la modélisation ». |
| `Agents.dc.html` | 2 · Agents | Progression globale, une carte par agent (en attente / en cours / terminé), journal d'activité en direct. |
| `Resultat.dc.html` | 3 · Résultat | Visionneuse 3D (rotation à la souris, vues Face/Profil/Dessus/Iso, filaire, zoom), métadonnées, téléchargements `.glb` / `.blend` / `.stl`. |

Les fichiers `.dc.html` sont la source du canevas, pas du code de production.
Ils servent de référence visuelle pour le frontend React (`frontend/`).

## Notes d'implémentation

- **Visionneuse 3D** : Blender exporte en glTF (`.glb`), puis on l'affiche avec
  [`@react-three/fiber`](https://github.com/pmndrs/react-three-fiber) et `@react-three/drei`
  (`useGLTF`, `OrbitControls`, `Stage`). Alternative plus légère : le web component
  [`<model-viewer>`](https://modelviewer.dev/).
- **Suivi des agents** : flux Server-Sent Events, voir [`../api/`](../api/).
- **Upload** : `multipart/form-data`, champ `images` répété.
- Palette : fond `#0E1014`, surfaces `#171A21`, accent `#6E9BFF`, succès `#5FD39A`.
  Polices : Space Grotesk (titres), Inter (texte), JetBrains Mono (journal).
