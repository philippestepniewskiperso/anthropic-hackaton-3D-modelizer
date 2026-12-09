import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { api, type Agent, type ApiError, type Job, type LogEntry } from '../api'

const STATUS_LABEL: Record<Agent['status'], string> = {
  waiting: 'En attente',
  running: 'En cours',
  done: 'Terminé',
  error: 'Erreur',
}

function time(iso: string) {
  return new Date(iso).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

function useNow(active: boolean) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!active) return
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [active])
  return now
}

export function AgentsPage() {
  const { jobId = '' } = useParams()
  const [job, setJob] = useState<Job | null>(null)
  const [logs, setLogs] = useState<LogEntry[]>([])
  const [error, setError] = useState<ApiError | null>(null)
  const [reconnecting, setReconnecting] = useState(false)

  useEffect(() => {
    return api.subscribe(
      jobId,
      (e) => {
        setReconnecting(false)
        switch (e.type) {
          case 'snapshot':
            setJob(e.job)
            setLogs([])
            break
          case 'agent':
            setJob((j) => j && { ...j, agents: j.agents.map((a) => (a.id === e.agent.id ? e.agent : a)) })
            break
          case 'log':
            setLogs((l) => [...l, e.log])
            break
          case 'progress':
            setJob((j) => j && { ...j, status: 'running', progress: e.progress, phase: e.phase ?? j.phase })
            break
          case 'done':
            setJob((j) => j && { ...j, status: 'done', progress: 100, phase: 'Modèle terminé', finished_at: j.finished_at ?? new Date().toISOString() })
            break
          case 'error':
            setError(e.error)
            setJob((j) => j && { ...j, status: 'error' })
            break
        }
      },
      () => setReconnecting(true),
    )
  }, [jobId])

  const done = job?.status === 'done'
  const now = useNow(!!job && !done && !error)
  const end = job?.finished_at ? Date.parse(job.finished_at) : now
  const secs = job ? Math.max(0, Math.round((end - Date.parse(job.created_at)) / 1000)) : 0
  const agentName = (id: string) => job?.agents.find((a) => a.id === id)?.name ?? id

  if (error && !job) {
    return (
      <main className="page page--narrow">
        <h1>Travail introuvable</h1>
        <p className="notice notice--error">{error.message}</p>
        <Link to="/" className="btn btn--primary">
          Nouvelle modélisation
        </Link>
      </main>
    )
  }

  return (
    <main className="page">
      <div className="row-between row-between--end">
        <div className="page-head">
          <h1>{done ? 'Modèle terminé' : 'Les agents travaillent'}</h1>
          <p className="lead">
            {job ? `${job.images.length} image${job.images.length > 1 ? 's' : ''} · lancé à ${time(job.created_at)} · ${Math.floor(secs / 60)} min ${String(secs % 60).padStart(2, '0')} s` : 'Connexion…'}
            {job?.note ? ` · « ${job.note} »` : ''}
          </p>
        </div>
        {done && (
          <Link to={`/jobs/${jobId}/result`} className="btn btn--primary">
            Voir le résultat
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
              <path d="M5 12h14M13 6l6 6-6 6" />
            </svg>
          </Link>
        )}
      </div>

      {reconnecting && <p className="notice notice--warn">Connexion perdue, reconnexion…</p>}
      {error && <p className="notice notice--error" role="alert">{error.message}</p>}

      <div className="progress-block">
        <div className="row-between muted-strong">
          <span>{job?.phase ?? '…'}</span>
          <span>{job?.progress ?? 0} %</span>
        </div>
        <div className="bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={job?.progress ?? 0} aria-label="Progression globale">
          <div className="bar-fill" style={{ width: `${job?.progress ?? 0}%` }} />
        </div>
      </div>

      <div className="split">
        <section aria-label="Agents" className="agents">
          {(job?.agents ?? []).map((a) => (
            <article key={a.id} className={`agent agent--${a.status}`}>
              <div className="agent-avatar" aria-hidden="true">
                {a.name.slice(0, 2).toUpperCase()}
              </div>
              <div className="agent-body">
                <div className="row-between">
                  <h2>{a.name}</h2>
                  <span className="agent-status">
                    <span className="dot" />
                    {STATUS_LABEL[a.status]}
                  </span>
                </div>
                {a.role && <p className="muted">{a.role}</p>}
                <div className="bar bar--thin">
                  <div className="bar-fill" style={{ width: `${a.progress}%` }} />
                </div>
              </div>
            </article>
          ))}
        </section>

        <section aria-label="Journal d'activité" className="log">
          <div className="log-head">
            <h2>Journal d'activité</h2>
            <span className="muted">{logs.length} événements</span>
          </div>
          <ol className="log-list" aria-live="polite">
            {[...logs].reverse().map((l, i) => (
              <li key={`${l.ts}-${i}`} className={`log-${l.level ?? 'info'}`}>
                <span className="log-time">{time(l.ts)}</span>
                <span className="log-who">{agentName(l.agent_id)}</span>
                <span>{l.message}</span>
              </li>
            ))}
          </ol>
        </section>
      </div>
    </main>
  )
}
