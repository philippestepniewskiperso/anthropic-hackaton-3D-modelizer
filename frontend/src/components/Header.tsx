import { Link, useLocation, useParams } from 'react-router'
import { USE_MOCK } from '../api'
import { getLastJobId } from '../lastJob'

export function Header() {
  const { jobId: routeJobId } = useParams()
  const { pathname } = useLocation()
  const jobId = routeJobId ?? getLastJobId()

  const current = pathname.endsWith('/result') ? 3 : pathname.endsWith('/images') ? 1 : pathname.startsWith('/jobs/') ? 2 : 1
  const steps = [
    // Inside a job, step 1 shows the photos that were sent (read-only). A new job starts from the logo or that page.
    { n: 1, label: 'Import', to: routeJobId ? `/jobs/${routeJobId}/images` : '/' },
    { n: 2, label: 'Agents', to: jobId ? `/jobs/${jobId}` : null },
    { n: 3, label: 'Résultat', to: jobId ? `/jobs/${jobId}/result` : null },
  ]

  return (
    <header className="header">
      <Link to="/" className="brand">
        <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="#6E9BFF" strokeWidth="1.6" aria-hidden="true">
          <path d="M12 2 21 7v10l-9 5-9-5V7z" />
          <path d="M12 12 21 7M12 12 3 7M12 12v10" />
        </svg>
        <span>3D Modelizer</span>
        {USE_MOCK && <span className="badge" title="Backend simulé dans le navigateur (VITE_USE_MOCK)">démo</span>}
      </Link>
      <nav aria-label="Étapes" className="steps">
        {steps.map((s) => {
          const content = (
            <>
              <span className="step-num">{s.n}</span>
              {s.label}
            </>
          )
          const cls = `step${s.n === current ? ' step--active' : ''}`
          return s.to ? (
            <Link key={s.n} to={s.to} className={cls} aria-current={s.n === current ? 'page' : undefined}>
              {content}
            </Link>
          ) : (
            <span key={s.n} className={`${cls} step--disabled`} aria-disabled="true">
              {content}
            </span>
          )
        })}
      </nav>
    </header>
  )
}
