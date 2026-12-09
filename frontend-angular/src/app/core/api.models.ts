/** Types mirroring docs/api-contract.md. Keep in sync. */

export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed';

export interface CreateJobResponse {
  jobId: string;
  status: JobStatus;
}

export interface JobArtifacts {
  glbUrl: string;
  blendUrl?: string;
  previewPngUrl?: string;
}

export interface Job {
  jobId: string;
  status: JobStatus;
  error?: string;
  artifacts?: JobArtifacts;
}

export type JobEventType =
  | 'agent.thread_created'
  | 'agent.message'
  | 'agent.tool_use'
  | 'job.progress'
  | 'job.completed'
  | 'job.failed';

export interface JobEvent {
  type: JobEventType;
  ts: string;
  agent?: string;
  text?: string;
  progress?: number;
  artifacts?: JobArtifacts;
}

export const TERMINAL_EVENTS: ReadonlySet<JobEventType> = new Set(['job.completed', 'job.failed']);
