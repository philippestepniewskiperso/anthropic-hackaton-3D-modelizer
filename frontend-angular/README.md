# frontend-angular: Photo → 3D (Blender)

Angular 22 front (standalone components, signals, Vitest) for the agentic workflow that turns a photo into a 3D asset in Blender.

## Getting started

```bash
npm install
npm start          # http://localhost:4200
npm test           # unit tests (Vitest)
npm run build
```

## Mock / real backend

`src/environments/environment.ts`:

- `useMock: true` (default): `MockJobService` simulates a coordinator + 3 specialists run (~15 s) and serves `public/mock/sample.glb`. Good for demoing without the backend.
- `useMock: false`: `HttpJobService` calls `/api/...`, which the dev server proxies to `http://localhost:8000` (`proxy.conf.json`; change the port there if needed).

The API contract with the backend lives in [`../docs/api-contract.md`](../docs/api-contract.md) and its types in `src/app/core/api.models.ts`.

## Structure

```
src/app/
  core/                 API contract, JobService (abstract), HTTP + mock implementations
  features/upload/      upload page (drag & drop, validation, instructions)
  features/job/         job page: JobStore (signals), Three.js viewer, agent lanes
```

## Credits

`public/mock/sample.glb`: *Damaged Helmet* by theblueturtle_, glTF sample from KhronosGroup/glTF-Sample-Assets, licence CC BY 4.0.
