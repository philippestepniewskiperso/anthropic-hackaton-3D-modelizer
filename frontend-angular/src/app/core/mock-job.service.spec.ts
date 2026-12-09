import { firstValueFrom, toArray } from 'rxjs';
import { MockJobService } from './mock-job.service';

describe('MockJobService', () => {
  const svc = new MockJobService(0);

  it('creates a job with an id', async () => {
    const res = await firstValueFrom(svc.createJob(new File(['x'], 'a.png', { type: 'image/png' })));
    expect(res.jobId).toMatch(/^mock-/);
    expect(res.status).toBe('queued');
  });

  it('streams agent events then job.completed with a GLB', async () => {
    const events = await firstValueFrom(svc.events('mock-1').pipe(toArray()));
    expect(events.filter((e) => e.type === 'agent.thread_created').length).toBe(3);
    const last = events.at(-1)!;
    expect(last.type).toBe('job.completed');
    expect(last.artifacts?.glbUrl).toMatch(/\.glb$/);
  });
});
