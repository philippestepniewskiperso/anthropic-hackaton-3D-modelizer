import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { api, type ApiError, type Job } from '../api'

function formatSize(n: number) {
  return n > 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1).replace('.', ',')} Mo` : `${Math.round(n / 1024)} Ko`
}

/** Step 1 once a job is launched: the photos that were sent, read-only. */
export function JobImagesPage() {
  const { jobId = '' } = useParams()
  const [job, setJob] = useState<Job | null>(null)
  const [error, setError] = useState<ApiError | null>(null)

  useEffect(() => {
    let alive = true
    api
      .getJob(jobId)
      .then((j) => alive && setJob(j))
      .catch((e: ApiError) => alive && setError(e))
    return () => {
      alive = false
    }
  }, [jobId])

  if (error) {
    return (
      <main className="page page--narrow">
        <h1>Images indisponibles</h1>
        <p className="notice notice--warn">{error.message}</p>
        <Link to="/" className="btn btn--primary">
          Nouvelle modélisation
        </Link>
      </main>
    )
  }

  const n = job?.images.length ?? 0

  return (
    <main className="page page--narrow">
      <div className="page-head">
        <h1>Images envoyées</h1>
        <p className="lead">Les photos transmises aux agents pour ce modèle. Elles ne peuvent plus être modifiées : pour changer d'images, lancez une nouvelle modélisation.</p>
      </div>

      {!job ? (
        <p className="muted">Chargement…</p>
      ) : (
        <>
          <h2 className="section-title">
            {n} image{n > 1 ? 's' : ''}
          </h2>
          <ul className="thumbs">
            {job.images.map((img, i) => (
              <li key={`${img.name}-${i}`} className="thumb">
                <div className="thumb-img">
                  {img.url ? <img src={api.fileUrl(img.url)} alt={img.name} /> : <span className="thumb-missing muted">Aperçu indisponible</span>}
                </div>
                <div className="thumb-cap">
                  <span className="ellipsis">{img.name}</span>
                  {img.size_bytes !== undefined && <span className="muted">{formatSize(img.size_bytes)}</span>}
                </div>
              </li>
            ))}
          </ul>

          <div className="readonly-note">
            <span>Précisions pour les agents</span>
            <p className={job.note ? '' : 'muted'}>{job.note || 'Aucune'}</p>
          </div>
        </>
      )}

      <div className="row">
        <Link to={`/jobs/${jobId}`} className="btn btn--primary">
          Suivre les agents
        </Link>
        <Link to="/" className="btn btn--ghost">
          Nouvelle modélisation
        </Link>
      </div>
    </main>
  )
}
