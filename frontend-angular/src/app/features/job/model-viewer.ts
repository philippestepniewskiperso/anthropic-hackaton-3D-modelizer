import {
  AfterViewInit,
  Component,
  ElementRef,
  OnDestroy,
  effect,
  input,
  signal,
  viewChild,
} from '@angular/core';
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

/** Three.js viewer: turning wireframe while it waits, then the GLB once glbUrl is set. */
@Component({
  selector: 'app-model-viewer',
  template: `
    <div class="stage" #stage></div>
    @if (loadError(); as msg) {
      <p class="overlay error" role="alert">{{ msg }}</p>
    } @else if (!glbUrl()) {
      <p class="overlay">Modelling in progress</p>
    } @else if (loading()) {
      <p class="overlay">Loading the model</p>
    }
  `,
  styles: `
    :host { position: relative; display: block; min-height: 320px; }
    .stage { position: absolute; inset: 0; }
    .stage :first-child { display: block; width: 100%; height: 100%; }
    .overlay {
      position: absolute; left: 1rem; bottom: 0.75rem; margin: 0;
      font-size: 0.9rem; color: var(--ink-soft); pointer-events: none;
    }
    .error { color: var(--accent-deep); font-weight: 500; }
  `,
})
export class ModelViewer implements AfterViewInit, OnDestroy {
  readonly glbUrl = input<string | null>(null);

  protected readonly loading = signal(false);
  protected readonly loadError = signal<string | null>(null);

  private readonly stage = viewChild.required<ElementRef<HTMLDivElement>>('stage');
  private renderer?: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.PerspectiveCamera(40, 1, 0.01, 1000);
  private controls?: OrbitControls;
  private placeholder?: THREE.LineSegments;
  private model?: THREE.Object3D;
  private resize?: ResizeObserver;
  private frame = 0;
  private readonly reducedMotion =
    typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches;

  constructor() {
    effect(() => {
      const url = this.glbUrl();
      if (url && this.renderer) this.load(url);
    });
  }

  ngAfterViewInit(): void {
    const host = this.stage().nativeElement;
    try {
      this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      this.loadError.set('WebGL is not available in this browser: the 3D viewer is off.');
      return;
    }
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    host.appendChild(this.renderer.domElement);

    this.scene.add(new THREE.HemisphereLight(0xf2f3f5, 0x8c867c, 1.6));
    const key = new THREE.DirectionalLight(0xffffff, 2.2);
    key.position.set(3, 5, 4);
    this.scene.add(key);

    const grid = new THREE.GridHelper(10, 20, 0x9aa0a8, 0xc4c8ce);
    grid.position.y = -1;
    this.scene.add(grid);

    this.placeholder = new THREE.LineSegments(
      new THREE.WireframeGeometry(new THREE.IcosahedronGeometry(0.8, 2)),
      new THREE.LineBasicMaterial({ color: 0x1f8fa6 }),
    );
    this.scene.add(this.placeholder);

    this.camera.position.set(2.2, 1.6, 2.8);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.autoRotate = !this.reducedMotion;
    this.controls.autoRotateSpeed = 1.2;

    this.resize = new ResizeObserver(() => this.fit());
    this.resize.observe(host);
    this.fit();
    this.loop();

    const url = this.glbUrl();
    if (url) this.load(url);
  }

  ngOnDestroy(): void {
    cancelAnimationFrame(this.frame);
    this.resize?.disconnect();
    this.controls?.dispose();
    this.scene.traverse((o) => {
      const mesh = o as THREE.Mesh;
      mesh.geometry?.dispose();
      const mat = mesh.material;
      (Array.isArray(mat) ? mat : mat ? [mat] : []).forEach((m) => m.dispose());
    });
    this.renderer?.dispose();
  }

  private loop = (): void => {
    this.frame = requestAnimationFrame(this.loop);
    if (this.placeholder && !this.reducedMotion) {
      this.placeholder.rotation.y += 0.004;
      this.placeholder.rotation.x += 0.002;
    }
    this.controls?.update();
    this.renderer?.render(this.scene, this.camera);
  };

  private fit(): void {
    const host = this.stage().nativeElement;
    const { clientWidth: w, clientHeight: h } = host;
    if (!this.renderer || !w || !h) return;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
  }

  private load(url: string): void {
    this.loading.set(true);
    this.loadError.set(null);
    new GLTFLoader().load(
      url,
      (gltf) => {
        if (this.model) this.scene.remove(this.model);
        if (this.placeholder) {
          this.scene.remove(this.placeholder);
          this.placeholder = undefined;
        }
        this.model = gltf.scene;
        this.frameObject(this.model);
        this.scene.add(this.model);
        this.loading.set(false);
      },
      undefined,
      () => {
        this.loading.set(false);
        this.loadError.set('The GLB file could not be read. Download it to open it in Blender.');
      },
    );
  }

  /** Centres the object, scales it to ~2 units and places the camera. */
  private frameObject(obj: THREE.Object3D): void {
    const box = new THREE.Box3().setFromObject(obj);
    const size = box.getSize(new THREE.Vector3());
    const center = box.getCenter(new THREE.Vector3());
    const scale = 2 / Math.max(size.x, size.y, size.z || 1);
    obj.scale.setScalar(scale);
    obj.position.sub(center.multiplyScalar(scale));
    obj.position.y += (size.y * scale) / 2 - 1; // rest on the grid (y = -1)
    this.controls?.target.set(0, 0, 0);
    this.camera.position.set(2.4, 1.4, 3);
  }
}
