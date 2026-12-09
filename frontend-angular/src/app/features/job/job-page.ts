import { Component, OnInit, inject, input } from '@angular/core';
import { RouterLink } from '@angular/router';
import { UploadSession } from '../../core/upload-session';
import { AgentLanes } from './agent-lanes';
import { JobStore } from './job-store';
import { ModelViewer } from './model-viewer';

@Component({
  selector: 'app-job-page',
  imports: [AgentLanes, ModelViewer, RouterLink],
  providers: [JobStore],
  templateUrl: './job-page.html',
  styleUrl: './job-page.scss',
})
export class JobPage implements OnInit {
  /** Route parameter :id (withComponentInputBinding). */
  readonly id = input.required<string>();

  protected readonly store = inject(JobStore);
  protected readonly session = inject(UploadSession);

  ngOnInit(): void {
    this.store.connect(this.id());
  }

  protected statusLabel(): string {
    switch (this.store.status()) {
      case 'queued': return 'Queued';
      case 'running': return 'Agents at work';
      case 'succeeded': return 'Model ready';
      case 'failed': return 'Generation failed';
    }
  }
}
