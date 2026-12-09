import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { api, type ApiError } from '../api'
import { setLastJobId } from '../lastJob'

const MAX_FILES = 20
const MAX_BYTES = 15 * 1024 * 1024
const ACCEPTED = ['image/jpeg', 'image/png', 'image/webp']

interface Picked {
  id: string
  file: File
  preview: string
}

function formatSize(n: number) {
  return n > 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1).replace('.', ',')} Mo` : `${Math.round(n / 1024)} Ko`
}

export function UploadPage() {
  const navigate = useNavigate()
  const inputRef = useRef<HTMLInputElement>(null)
  const [items, setItems] = useState<Picked[]>([])
  const [over, setOver] = useState(false)
  const [note, setNote] = useState('')
  const [warning, setWarning] = useState<string | null>(null)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const add = useCallback((list: FileList | File[] | null) => {
    if (!list) return
    const rejected: string[] = []
    setItems((prev) => {
      const next = [...prev]
      for (const file of Array.from(list)) {
        if (!ACCEPTED.includes(file.type)) rejected.push(`${file.name} (format non accepté)`)
        else if (file.size > MAX_BYTES) rejected.push(`${file.name} (plus de 15 Mo)`)
        else if (next.some((p) => p.file.name === file.name && p.file.size === file.size)) continue
        else if (next.length >= MAX_FILES) rejected.push(`${file.name} (limite de ${MAX_FILES} images)`)
        else next.push({ id: crypto.randomUUID(), file, preview: URL.createObjectURL(file) })
      }
      return next
    })
    setWarning(rejected.length ? `Ignoré : ${rejected.join(', ')}` : null)
  }, [])

  // Ctrl+V / Cmd+V pastes images from the clipboard (screenshots, copied images).
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const files = Array.from(e.clipboardData?.files ?? [])
      if (files.length) {
        e.preventDefault()
        add(files.map((f, i) => (f.name === 'image.png' ? new File([f], `colle-${Date.now()}-${i}.png`, { type: f.type }) : f)))
      }
    }
    window.addEventListener('paste', onPaste)
    return () => window.removeEventListener('paste', onPaste)
  }, [add])

  const remove = (id: string) =>
    setItems((prev) => {
      const gone = prev.find((p) => p.id === id)
      if (gone) URL.revokeObjectURL(gone.preview)
      return prev.filter((p) => p.id !== id)
    })

  const clear = () => {
    items.forEach((p) => URL.revokeObjectURL(p.preview))
    setItems([])
    setWarning(null)
  }

  const submit = async () => {
    setSending(true)
    setError(null)
    try {
      const job = await api.createJob(
        items.map((p) => p.file),
        note.trim() || undefined,
      )
      setLastJobId(job.id)
      navigate(`/jobs/${job.id}`)
    } catch (e) {
      setError((e as ApiError).message ?? 'Envoi impossible.')
      setSending(false)
    }
  }

  const n = items.length

  return (
    <main className="page page--narrow">
      <div className="page-head">
        <h1>Importez vos images</h1>
        <p className="lead">
          Une ou plusieurs photos de l'objet, idéalement sous différents angles. Les agents s'en servent pour reconstruire le modèle dans Blender.
        </p>
      </div>

      <label
        className={`drop${over ? ' drop--over' : ''}`}
        onDragOver={(e) => {
          e.preventDefault()
          setOver(true)
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault()
          setOver(false)
          add(e.dataTransfer.files)
        }}
      >
        <svg width="44" height="44" viewBox="0 0 24 24" fill="none" stroke="#6E9BFF" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M12 16V4M7 9l5-5 5 5" />
          <path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" />
        </svg>
        <span className="drop-title">Glissez-déposez vos images ici</span>
        <span className="muted">
          ou <span className="linkish">parcourez vos fichiers</span>, ou collez-les (Ctrl+V) · JPG, PNG, WEBP · {MAX_FILES} images max, 15 Mo chacune
        </span>
        <input
          ref={inputRef}
          className="sr-only"
          type="file"
          accept={ACCEPTED.join(',')}
          multiple
          onChange={(e) => {
            add(e.target.files)
            e.target.value = ''
          }}
        />
      </label>

      {warning && (
        <p className="notice notice--warn" role="status">
          {warning}
        </p>
      )}

      <div className="row-between">
        <h2 className="section-title">{n === 0 ? 'Aucune image pour le moment' : `${n} image${n > 1 ? 's' : ''} prête${n > 1 ? 's' : ''}`}</h2>
        {n > 0 && (
          <button type="button" className="btn btn--ghost" onClick={clear}>
            Tout retirer
          </button>
        )}
      </div>

      {n > 0 && (
        <ul className="thumbs">
          {items.map((p) => (
            <li key={p.id} className="thumb">
              <div className="thumb-img">
                <img src={p.preview} alt={p.file.name} />
                <button type="button" className="thumb-x" aria-label={`Retirer ${p.file.name}`} onClick={() => remove(p.id)}>
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                    <path d="M6 6l12 12M18 6 6 18" />
                  </svg>
                </button>
              </div>
              <div className="thumb-cap">
                <span className="ellipsis">{p.file.name}</span>
                <span className="muted">{formatSize(p.file.size)}</span>
              </div>
            </li>
          ))}
          <li>
            <button type="button" className="thumb-add" onClick={() => inputRef.current?.click()}>
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                <path d="M12 5v14M5 12h14" />
              </svg>
              Ajouter
            </button>
          </li>
        </ul>
      )}

      <div className="submit-row">
        <div className="field">
          <label htmlFor="note">Précisions pour les agents (facultatif)</label>
          <input id="note" type="text" maxLength={500} placeholder="Ex. : chaise en bois, hauteur 85 cm" value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
        <button type="button" className="btn btn--primary" disabled={n === 0 || sending} onClick={submit}>
          {sending ? 'Envoi…' : 'Lancer la modélisation'}
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <path d="M5 12h14M13 6l6 6-6 6" />
          </svg>
        </button>
      </div>
      {error && (
        <p className="notice notice--error" role="alert">
          {error}
        </p>
      )}
    </main>
  )
}
