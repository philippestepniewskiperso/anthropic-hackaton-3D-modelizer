import { lazy, Suspense, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { api, USE_MOCK, type ApiError, type Job, type Result } from '../api'

const ModelViewer = lazy(() => import('../components/ModelViewer').then((m) => ({ default: m.ModelViewer })))

const FORMAT_HINT: Record<string, string> = {
  glb: 'glTF · web, AR',
  blend: 'Projet Blender',
  stl: 'Impression 3D',
  obj: 'Wavefront OBJ',
}

export function ResultPage() {
  const { jobId = '' } = useParams()
  const [result, setResult] = useState<Result | null>(null)
  const [job, setJob] = useState<Job | null>(null)
  const [error, setError] = useState<ApiError | null>(null)

  useEffect(() => {
    let alive = true
    Promise.all([api.getResult(jobId), api.getJob(jobId)])
      .then(([r, j]) => {
        if (!alive) return
        setResult(r)
        setJob(j)
      })
      .catch((e: ApiError) => alive && setError(e))
    return () => {
      alive = false
    }
  }, [jobId])

  if (error) {
    return (
      <main className="page page--narrow">
        <h1>{error.code === 'not_ready' ? 'Pas encore prêt' : 'Résultat indisponible'}</h1>
        <p className="notice notice--warn">{error.message}</p>
        <div className="row">
          {error.code === 'not_ready' && (
            <Link to={`/jobs/${jobId}`} className="btn btn--primary">
              Suivre les agents
            </Link>
          )}
          <Link to="/" className="btn btn--ghost">
            Nouvelle modélisation
          </Link>
        </div>
      </main>
    )
  }

  if (!result) {
    return (
      <main className="page">
        <p className="muted">Chargement du modèle…</p>
      </main>
    )
  }

  const d = result.dimensions_cm
  const stats = [
    ['Dimensions', d ? `${d.x} × ${d.z} × ${d.y} cm` : '—'],
    ['Polygones', result.polygon_count?.toLocaleString('fr-FR') ?? '—'],
    ['Matériaux', result.materials?.join(', ') || '—'],
    ['Durée', result.duration_s ? `${Math.floor(result.duration_s / 60)} min ${String(Math.round(result.duration_s % 60)).padStart(2, '0')} s` : '—'],
  ]
  const images = job?.images.filter((i) => i.url) ?? []

  return (
    <main className="page page--wide result">
      <section aria-label="Visionneuse 3D" className="result-viewer">
        <Suspense fallback={<div className="viewer viewer--loading">Chargement de la visionneuse…</div>}>
          <ModelViewer url={api.fileUrl(result.preview_url)} />
        </Suspense>
      </section>

      <aside className="result-side">
        <div className="page-head">
          <span className="ok">
            <span className="dot" />
            Modèle prêt
          </span>
          <h1>{result.title}</h1>
          {result.description && <p className="lead">{result.description}</p>}
        </div>

        <dl className="stats">
          {stats.map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>

        <div className="stack">
          <h2 className="section-title">Télécharger</h2>
          {result.files.map((f, i) =>
            f.url ? (
              <a key={f.name} href={api.fileUrl(f.url)} download={f.name} className={`dl${i === 0 ? ' dl--primary' : ''}`}>
                {f.name}
                <span>{FORMAT_HINT[f.format] ?? f.format}</span>
              </a>
            ) : (
              <span key={f.name} className="dl dl--disabled" title="Disponible avec le vrai backend">
                {f.name}
                <span>{USE_MOCK ? 'démo : pas de fichier' : 'indisponible'}</span>
              </span>
            ),
          )}
        </div>

        {images.length > 0 && (
          <div className="stack">
            <h2 className="section-title">Images sources</h2>
            <div className="sources">
              {images.map((img) => (
                <img key={img.url} src={api.fileUrl(img.url)} alt={img.name} />
              ))}
            </div>
          </div>
        )}

        <div className="row side-actions">
          <Link to="/" className="btn btn--ghost">
            Nouvelle modélisation
          </Link>
          <Link to={`/jobs/${jobId}`} className="btn btn--ghost">
            Revoir le journal
          </Link>
        </div>
      </aside>
    </main>
  )
}
