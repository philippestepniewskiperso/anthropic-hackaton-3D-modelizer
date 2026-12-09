# Frontend — 3D Modelizer

React 19 + TypeScript + Vite. Trois pages :

| Route | Page |
|---|---|
| `/` | Import des images (glisser-déposer, sélecteur multiple, coller avec Ctrl+V) |
| `/jobs/:jobId` | Suivi des agents en direct (SSE) |
| `/jobs/:jobId/result` | Visionneuse 3D du `.glb` produit par Blender et téléchargements |

## Lancer

```bash
npm install
npm run dev        # http://localhost:5173
```

Par défaut, l'app tourne avec un **faux backend dans le navigateur** (badge « démo » dans l'en-tête).
Tout le parcours fonctionne ; la page Résultat affiche une chaise de démonstration.

Pour brancher le vrai backend (contrat : [`../docs/api/`](../docs/api/)) :

```bash
cp .env.example .env.local   # puis VITE_USE_MOCK=false
npm run dev                  # /api/* est redirigé vers http://localhost:8000 (BACKEND_URL)
```

## Code

- `src/api/types.ts` — types du contrat d'API (à garder alignés sur `docs/api/openapi.yaml`)
- `src/api/http.ts` — client réel (fetch + EventSource)
- `src/api/mock.ts` — faux backend conforme au contrat
- `src/components/ModelViewer.tsx` — visionneuse three.js (`@react-three/fiber`, `@react-three/drei`) : orbite, vues prédéfinies, filaire, zoom
- `src/pages/` — les trois pages

Vérifications : `npm run build` (types + build) et `npm run lint`.
