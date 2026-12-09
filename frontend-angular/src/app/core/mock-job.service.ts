import { Observable, delay, of } from 'rxjs';
import { CreateJobResponse, Job, JobArtifacts, JobEvent, JobEventType } from './api.models';
import { JobService } from './job.service';

const MOCK_ARTIFACTS: JobArtifacts = {
  glbUrl: 'mock/sample.glb',
};

type Step = [atMs: number, type: JobEventType, agent?: string, text?: string, progress?: number];

/** Simulated script of a coordinator + 3 specialists run, ~15 s. */
const SCRIPT: Step[] = [
  [300, 'agent.message', 'Coordinator', 'Photo received. Planning the work across the specialists.', 3],
  [900, 'agent.thread_created', 'Vision analyst'],
  [1000, 'agent.thread_created', 'Blender modeler'],
  [1100, 'agent.thread_created', 'Material & texture'],
  [1800, 'agent.tool_use', 'Vision analyst', 'image_analysis · silhouette & proportion detection', 10],
  [3000, 'agent.message', 'Vision analyst', 'Main object identified: overall shape, proportions and dominant colours extracted.', 22],
  [3600, 'agent.tool_use', 'Material & texture', 'palette_extract · 5 dominant colours', 28],
  [4200, 'agent.tool_use', 'Blender modeler', 'bpy · base primitive + subdivision', 35],
  [5500, 'agent.message', 'Material & texture', 'Principled BSDF material prepared (roughness 0.45, metallic 0.1).', 45],
  [6500, 'agent.tool_use', 'Blender modeler', 'bpy · sculpting the main volumes', 55],
  [8000, 'agent.message', 'Blender modeler', 'Mesh at 12k triangles, clean topology, UVs unwrapped.', 68],
  [9000, 'agent.tool_use', 'Material & texture', 'bpy · texture bake 2048px', 76],
  [10500, 'agent.message', 'Coordinator', 'Specialist outputs merged. Quality check in progress.', 85],
  [12000, 'agent.tool_use', 'Blender modeler', 'export_scene.gltf · GLB', 94],
  [13500, 'agent.message', 'Coordinator', 'Asset ready: model.glb exported from Blender.', 100],
];

/** Instantiated via factory in app.config.ts (no DI: constructor parameter). */
export class MockJobService extends JobService {
  private readonly speed: number;

  /** @param speed time multiplier (0 in tests to make the script instant). */
  constructor(speed = 1) {
    super();
    this.speed = speed;
  }

  createJob(_image: File, _prompt?: string): Observable<CreateJobResponse> {
    const jobId = 'mock-' + Math.random().toString(36).slice(2, 8);
    return of({ jobId, status: 'queued' as const }).pipe(delay(400 * this.speed));
  }

  getJob(jobId: string): Observable<Job> {
    return of({ jobId, status: 'running' as const });
  }

  getArtifacts(_jobId: string): Observable<JobArtifacts> {
    return of(MOCK_ARTIFACTS);
  }

  events(_jobId: string): Observable<JobEvent> {
    return new Observable<JobEvent>((subscriber) => {
      const timers: ReturnType<typeof setTimeout>[] = [];
      const last = SCRIPT[SCRIPT.length - 1][0];
      for (const [at, type, agent, text, progress] of SCRIPT) {
        timers.push(
          setTimeout(() => {
            subscriber.next({ type, agent, text, ts: new Date().toISOString() });
            if (progress !== undefined) {
              subscriber.next({ type: 'job.progress', progress, ts: new Date().toISOString() });
            }
          }, at * this.speed),
        );
      }
      timers.push(
        setTimeout(() => {
          subscriber.next({ type: 'job.completed', artifacts: MOCK_ARTIFACTS, ts: new Date().toISOString() });
          subscriber.complete();
        }, (last + 600) * this.speed),
      );
      return () => timers.forEach(clearTimeout);
    });
  }
}
