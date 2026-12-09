import { Bounds, ContactShadows, OrbitControls, useGLTF } from '@react-three/drei'
import { Canvas, useThree } from '@react-three/fiber'
import { Suspense, useEffect, useMemo, useRef, useState } from 'react'
import * as THREE from 'three'
import type { OrbitControls as OrbitControlsImpl } from 'three-stdlib'
import { MOCK_PREVIEW_URL } from '../api'

export type ViewName = 'front' | 'side' | 'top' | 'iso'

const VIEW_DIRS: Record<ViewName, [number, number, number]> = {
  front: [0, 0.15, 1],
  side: [1, 0.15, 0],
  top: [0, 1, 0.001],
  iso: [1, 0.7, 1.1],
}

const VIEW_LABELS: Record<ViewName, string> = { front: 'Face', side: 'Profil', top: 'Dessus', iso: 'Iso' }

/** Demo model used by the mock backend: a wooden chair (cm, y up). */
const CHAIR: [number, number, number, number, number, number][] = [
  [0, 43, 0, 45, 4, 50],
  [-20.5, 20.5, 21, 4, 41, 4], [20.5, 20.5, 21, 4, 41, 4],
  [-20.5, 20.5, -21, 4, 41, 4], [20.5, 20.5, -21, 4, 41, 4],
  [-20.5, 65, -21, 4, 40, 4], [20.5, 65, -21, 4, 40, 4],
  [0, 81, -21, 37, 8, 3], [0, 57, -21, 37, 4, 3],
  [-10, 69, -21, 3, 20, 2], [0, 69, -21, 3, 20, 2], [10, 69, -21, 3, 20, 2],
  [0, 12, 21, 37, 3, 3], [0, 12, -21, 37, 3, 3],
]

function DemoChair({ wireframe }: { wireframe: boolean }) {
  return (
    <group scale={0.01}>
      {CHAIR.map(([x, y, z, w, h, d], i) => (
        <mesh key={i} position={[x, y, z]} castShadow receiveShadow>
          <boxGeometry args={[w, h, d]} />
          <meshStandardMaterial color="#C8925A" roughness={0.65} wireframe={wireframe} />
        </mesh>
      ))}
    </group>
  )
}

function GltfModel({ url, wireframe }: { url: string; wireframe: boolean }) {
  const { scene } = useGLTF(url)
  const model = useMemo(() => {
    const clone = scene.clone(true)
    clone.traverse((o) => {
      const mesh = o as THREE.Mesh
      if (mesh.isMesh) {
        mesh.castShadow = true
        mesh.material = Array.isArray(mesh.material) ? mesh.material.map((m) => m.clone()) : mesh.material.clone()
      }
    })
    // Sit the model on the floor (y = 0), centred on x/z, whatever its export origin.
    const box = new THREE.Box3().setFromObject(clone)
    const c = box.getCenter(new THREE.Vector3())
    clone.position.set(-c.x, -box.min.y, -c.z)
    return clone
  }, [scene])

  useEffect(() => {
    model.traverse((o) => {
      const mesh = o as THREE.Mesh
      if (!mesh.isMesh) return
      const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
      mats.forEach((m) => {
        if ('wireframe' in m) (m as THREE.MeshStandardMaterial).wireframe = wireframe
      })
    })
  }, [model, wireframe])

  return <primitive object={model} />
}

/** Moves the camera when a preset view or a zoom step is requested. */
function CameraRig({ view, zoomStep, controls }: { view: { name: ViewName; n: number }; zoomStep: { f: number; n: number }; controls: React.RefObject<OrbitControlsImpl | null> }) {
  const { camera } = useThree()

  useEffect(() => {
    const c = controls.current
    if (!c || view.n === 0) return
    const dist = camera.position.distanceTo(c.target)
    const dir = new THREE.Vector3(...VIEW_DIRS[view.name]).normalize()
    camera.position.copy(c.target).addScaledVector(dir, dist)
    c.update()
  }, [view, camera, controls])

  useEffect(() => {
    const c = controls.current
    if (!c || zoomStep.n === 0) return
    const offset = camera.position.clone().sub(c.target).multiplyScalar(zoomStep.f)
    camera.position.copy(c.target).add(offset)
    c.update()
  }, [zoomStep, camera, controls])

  return null
}

export function ModelViewer({ url }: { url: string }) {
  const [wireframe, setWireframe] = useState(false)
  const [autoRotate, setAutoRotate] = useState(false)
  const [view, setView] = useState<{ name: ViewName; n: number }>({ name: 'iso', n: 0 })
  const [zoomStep, setZoomStep] = useState({ f: 1, n: 0 })
  const controls = useRef<OrbitControlsImpl | null>(null)

  const pickView = (name: ViewName) => {
    setAutoRotate(false)
    setView((v) => ({ name, n: v.n + 1 }))
  }

  return (
    <div className="viewer">
      <Canvas shadows camera={{ position: [1.2, 0.9, 1.4], fov: 40, near: 0.01, far: 100 }} dpr={[1, 2]}>
        <color attach="background" args={['#12151B']} />
        <ambientLight intensity={0.6} />
        <directionalLight position={[3, 5, 2]} intensity={1.6} castShadow shadow-mapSize={[1024, 1024]} />
        <directionalLight position={[-3, 2, -2]} intensity={0.4} />
        <Suspense fallback={null}>
          <Bounds fit observe margin={1.3}>
            {url === MOCK_PREVIEW_URL ? <DemoChair wireframe={wireframe} /> : <GltfModel url={url} wireframe={wireframe} />}
          </Bounds>
        </Suspense>
        <ContactShadows position={[0, 0, 0]} opacity={0.5} scale={4} blur={2.4} far={2} />
        <gridHelper args={[4, 40, '#3A4458', '#262C38']} position={[0, 0.001, 0]} />
        <OrbitControls ref={controls} makeDefault autoRotate={autoRotate} autoRotateSpeed={1.2} enableDamping />
        <CameraRig view={view} zoomStep={zoomStep} controls={controls} />
      </Canvas>

      <div className="viewer-bar viewer-bar--tl">
        {(Object.keys(VIEW_LABELS) as ViewName[]).map((v) => (
          <button key={v} type="button" className="chip" onClick={() => pickView(v)}>
            {VIEW_LABELS[v]}
          </button>
        ))}
      </div>
      <div className="viewer-bar viewer-bar--tr">
        <button type="button" className="chip" aria-pressed={wireframe} onClick={() => setWireframe((w) => !w)}>
          Filaire
        </button>
        <button type="button" className="chip" aria-pressed={autoRotate} onClick={() => setAutoRotate((r) => !r)}>
          Rotation auto
        </button>
      </div>
      <div className="viewer-bar viewer-bar--br viewer-bar--col">
        <button type="button" className="icon-btn" aria-label="Zoomer" onClick={() => setZoomStep((z) => ({ f: 0.8, n: z.n + 1 }))}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
        </button>
        <button type="button" className="icon-btn" aria-label="Dézoomer" onClick={() => setZoomStep((z) => ({ f: 1.25, n: z.n + 1 }))}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M5 12h14" /></svg>
        </button>
      </div>
      <p className="viewer-hint">Glisser pour pivoter · molette pour zoomer · clic droit pour déplacer</p>
    </div>
  )
}
