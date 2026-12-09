import { TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { JobEvent } from '../../core/api.models';
import { JobService } from '../../core/job.service';
import { JobStore } from './job-store';

describe('JobStore', () => {
  let stream: Subject<JobEvent>;
  let store: JobStore;
  const ts = '2026-12-09T14:00:00Z';

  beforeEach(() => {
    stream = new Subject<JobEvent>();
    TestBed.configureTestingModule({
      providers: [
        JobStore,
        { provide: JobService, useValue: { events: () => stream.asObservable(), getArtifacts: () => stream } },
      ],
    });
    store = TestBed.inject(JobStore);
    store.connect('j1');
  });

  it('groups events by agent with the coordinator first', () => {
    stream.next({ type: 'agent.thread_created', agent: 'Blender modeler', ts });
    stream.next({ type: 'agent.message', agent: 'Coordinator', text: 'go', ts });
    stream.next({ type: 'job.progress', progress: 40, ts });
    expect(store.status()).toBe('running');
    expect(store.progress()).toBe(40);
    expect(store.lanes().map((l) => l.agent)).toEqual(['Coordinator', 'Blender modeler']);
    expect(store.lanes()[0].live).toBe(true);
  });

  it('exposes the artifacts on job.completed', () => {
    stream.next({ type: 'job.completed', artifacts: { glbUrl: 'm.glb' }, ts });
    expect(store.status()).toBe('succeeded');
    expect(store.artifacts()?.glbUrl).toBe('m.glb');
  });

  it('switches to failed on job.failed', () => {
    stream.next({ type: 'job.failed', text: 'Blender crash', ts });
    expect(store.status()).toBe('failed');
    expect(store.error()).toBe('Blender crash');
  });
});
