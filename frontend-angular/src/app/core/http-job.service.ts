import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '../../environments/environment';
import { CreateJobResponse, Job, JobArtifacts, JobEvent, TERMINAL_EVENTS } from './api.models';
import { JobService } from './job.service';

@Injectable()
export class HttpJobService extends JobService {
  private readonly http = inject(HttpClient);
  private readonly base = environment.apiBaseUrl;

  createJob(image: File, prompt?: string): Observable<CreateJobResponse> {
    const form = new FormData();
    form.append('image', image, image.name);
    if (prompt?.trim()) form.append('prompt', prompt.trim());
    return this.http.post<CreateJobResponse>(`${this.base}/jobs`, form);
  }

  getJob(jobId: string): Observable<Job> {
    return this.http.get<Job>(`${this.base}/jobs/${encodeURIComponent(jobId)}`);
  }

  getArtifacts(jobId: string): Observable<JobArtifacts> {
    return this.http.get<JobArtifacts>(`${this.base}/jobs/${encodeURIComponent(jobId)}/artifacts`);
  }

  events(jobId: string): Observable<JobEvent> {
    return new Observable<JobEvent>((subscriber) => {
      const source = new EventSource(`${this.base}/jobs/${encodeURIComponent(jobId)}/events`);
      let done = false;

      source.onmessage = (msg: MessageEvent<string>) => {
        let event: JobEvent;
        try {
          event = JSON.parse(msg.data) as JobEvent;
        } catch {
          return; // ignore malformed lines (keep-alive, etc.)
        }
        subscriber.next(event);
        if (TERMINAL_EVENTS.has(event.type)) {
          done = true;
          source.close();
          subscriber.complete();
        }
      };

      source.onerror = () => {
        if (done) return;
        // EventSource reconnects on its own while the connection is CONNECTING.
        if (source.readyState === EventSource.CLOSED) {
          subscriber.error(new Error('Lost connection to the event stream.'));
        }
      };

      return () => source.close();
    });
  }
}
