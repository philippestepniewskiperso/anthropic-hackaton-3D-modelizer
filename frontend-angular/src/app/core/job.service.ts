import { Observable } from 'rxjs';
import { CreateJobResponse, Job, JobArtifacts, JobEvent } from './api.models';

/** Backend access abstraction: HTTP implementation or mock (see app.config.ts). */
export abstract class JobService {
  abstract createJob(image: File, prompt?: string): Observable<CreateJobResponse>;
  abstract getJob(jobId: string): Observable<Job>;
  /** Event stream; completes after job.completed / job.failed. */
  abstract events(jobId: string): Observable<JobEvent>;
  abstract getArtifacts(jobId: string): Observable<JobArtifacts>;
}
