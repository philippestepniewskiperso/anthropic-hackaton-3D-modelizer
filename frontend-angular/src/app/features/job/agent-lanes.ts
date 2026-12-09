import { Component, input } from '@angular/core';
import { DatePipe } from '@angular/common';
import { AgentLane } from './job-store';

/** One column per agent: the specialists' parallel work. */
@Component({
  selector: 'app-agent-lanes',
  imports: [DatePipe],
  template: `
    @for (lane of lanes(); track lane.agent) {
      <section class="lane" [class.live]="lane.live" [attr.aria-label]="'Agent ' + lane.agent">
        <h3>
          <span class="dot" aria-hidden="true"></span>
          {{ lane.agent }}
        </h3>
        <ol>
          @for (e of lane.events; track $index) {
            <li [class]="kindClass(e.type)">
              <time [attr.datetime]="e.ts">{{ e.ts | date: 'HH:mm:ss' }}</time>
              @switch (e.type) {
                @case ('agent.thread_created') { <span>Started</span> }
                @case ('agent.tool_use') { <span class="tool">{{ e.text }}</span> }
                @default { <span>{{ e.text }}</span> }
              }
            </li>
          }
        </ol>
      </section>
    } @empty {
      <p class="empty">Waiting for the coordinator…</p>
    }
  `,
  styleUrl: './agent-lanes.scss',
})
export class AgentLanes {
  readonly lanes = input.required<AgentLane[]>();

  protected kindClass(type: string): string {
    return type.replace('agent.', '');
  }
}
