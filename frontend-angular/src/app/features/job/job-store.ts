import { DestroyRef, Injectable, computed, inject, signal } from '@angular/core';
import { Subscription } from 'rxjs';
import { JobArtifacts, JobEvent, JobStatus } from '../../core/api.models';
import { JobService } from '../../core/job.service';

export interface AgentLane {
  agent: string;
  events: JobEvent[];
  /** true if this lane holds the most recent event of the job. */
  live: boolean;
}

const COORDINATOR = 'Coordinator';

/** State of a job being generated, fed by the event stream. Provided per page. */
@Injectable()
export class JobStore {
  private readonly jobs = inject(JobService);
  private sub?: Subscription;

  readonly status = signal<JobStatus>('queued');
  readonly progress = signal(0);
  readonly events = signal<JobEvent[]>([]);
  readonly artifacts = signal<JobArtifacts | null>(null);
  readonly error = signal<string | null>(null);

  readonly lanes = computed<AgentLane[]>(() => {
    const byAgent = new Map<string, JobEvent[]>();
    const agentEvents = this.events().filter((e) => e.agent);
    for (const e of agentEvents) {
      const list = byAgent.get(e.agent!) ?? [];
      list.push(e);
      byAgent.set(e.agent!, list);
    }
    const latest = agentEvents.at(-1);
    const running = this.status() === 'running' || this.status() === 'queued';
    return [...byAgent.entries()]
      .sort(([a], [b]) => (a === COORDINATOR ? -1 : b === COORDINATOR ? 1 : 0))
      .map(([agent, events]) => ({
        agent,
        events,
        live: running && latest?.agent === agent,
      }));
  });

  constructor() {
    inject(DestroyRef).onDestroy(() => this.sub?.unsubscribe());
  }

  connect(jobId: string): void {
    this.sub?.unsubscribe();
    this.status.set('queued');
    this.progress.set(0);
    this.events.set([]);
    this.artifacts.set(null);
    this.error.set(null);

    this.sub = this.jobs.events(jobId).subscribe({
      next: (event) => this.apply(jobId, event),
      error: (err: unknown) => {
        this.status.set('failed');
        this.error.set(err instanceof Error ? err.message : 'The event stream was interrupted.');
      },
    });
  }

  private apply(jobId: string, event: JobEvent): void {
    if (this.status() === 'queued') this.status.set('running');

    switch (event.type) {
      case 'job.progress':
        if (event.progress !== undefined) this.progress.set(Math.max(this.progress(), event.progress));
        return;
      case 'job.completed':
        this.status.set('succeeded');
        this.progress.set(100);
        if (event.artifacts) {
          this.artifacts.set(event.artifacts);
        } else {
          this.jobs.getArtifacts(jobId).subscribe({
            next: (a) => this.artifacts.set(a),
            error: () => this.error.set('The model is ready but its files could not be fetched.'),
          });
        }
        return;
      case 'job.failed':
        this.status.set('failed');
        this.error.set(event.text ?? 'Generation stopped on the backend.');
        return;
      default:
        this.events.update((list) => [...list, event]);
    }
  }
}
