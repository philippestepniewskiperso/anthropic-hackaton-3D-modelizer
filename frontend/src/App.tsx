import type { ComponentType } from 'react'
import { BrowserRouter, Link, Outlet, Route, Routes, useParams } from 'react-router'
import { Header } from './components/Header'
import { AgentsPage } from './pages/AgentsPage'
import { JobImagesPage } from './pages/JobImagesPage'
import { ResultPage } from './pages/ResultPage'
import { UploadPage } from './pages/UploadPage'

function Layout() {
  return (
    <div className="app">
      <Header />
      <Outlet />
    </div>
  )
}

/** Remounts the page when the job changes, so no stale state leaks between jobs. */
function PerJob({ page: Page }: { page: ComponentType }) {
  const { jobId } = useParams()
  return <Page key={jobId} />
}

function NotFound() {
  return (
    <main className="page page--narrow">
      <h1>Page introuvable</h1>
      <Link to="/" className="btn btn--primary">
        Retour à l'import
      </Link>
    </main>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<UploadPage />} />
          <Route path="jobs/:jobId" element={<PerJob page={AgentsPage} />} />
          <Route path="jobs/:jobId/images" element={<PerJob page={JobImagesPage} />} />
          <Route path="jobs/:jobId/result" element={<PerJob page={ResultPage} />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
