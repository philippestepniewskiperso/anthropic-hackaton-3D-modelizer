# anthropic-hackaton-3D-modelizer

Monorepo :

- `backend/` — swarm d'agents (coordinateur + spécialistes), basé sur [rosscrooke/specialist-swarm](https://github.com/rosscrooke/specialist-swarm). Voir `backend/README.md`.
- `frontend/` — interface React + TypeScript (Vite). Voir `frontend/README.md`.
- `frontend-angular/` — Angular front (photo upload → agent tracking → 3D viewer). See `frontend-angular/README.md`.
- `docs/api-contract.md` — front ↔ backend API contract (REST + SSE).

## Démarrage rapide

```bash
# Backend
cd backend
pip install -r requirements.txt
export ANTHROPIC_API_KEY="sk-ant-..."

# Frontend
cd frontend
npm install
npm run dev

# Angular frontend (mock mode by default)
cd frontend-angular
npm install
npm start
```
