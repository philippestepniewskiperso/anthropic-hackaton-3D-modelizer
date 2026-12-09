import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { JobService } from '../../core/job.service';
import { UploadSession } from '../../core/upload-session';

const ACCEPTED = ['image/jpeg', 'image/png', 'image/webp'];
const MAX_BYTES = 10 * 1024 * 1024;

@Component({
  selector: 'app-upload',
  imports: [FormsModule],
  templateUrl: './upload.html',
  styleUrl: './upload.scss',
})
export class Upload {
  private readonly jobs = inject(JobService);
  private readonly session = inject(UploadSession);
  private readonly router = inject(Router);

  protected readonly file = signal<File | null>(null);
  protected readonly preview = signal<string | null>(null);
  protected readonly dragging = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly submitting = signal(false);
  protected prompt = '';

  protected onDrop(event: DragEvent): void {
    event.preventDefault();
    this.dragging.set(false);
    const f = event.dataTransfer?.files?.[0];
    if (f) this.pick(f);
  }

  protected onDragOver(event: DragEvent): void {
    event.preventDefault();
    this.dragging.set(true);
  }

  protected onFileInput(input: HTMLInputElement): void {
    const f = input.files?.[0];
    if (f) this.pick(f);
    input.value = '';
  }

  protected clear(): void {
    const p = this.preview();
    if (p) URL.revokeObjectURL(p);
    this.file.set(null);
    this.preview.set(null);
  }

  protected submit(): void {
    const f = this.file();
    const p = this.preview();
    if (!f || !p || this.submitting()) return;
    this.submitting.set(true);
    this.error.set(null);
    this.jobs.createJob(f, this.prompt).subscribe({
      next: ({ jobId }) => {
        this.session.set(f, p);
        this.router.navigate(['/jobs', jobId]);
      },
      error: () => {
        this.submitting.set(false);
        this.error.set('Sending failed. Check that the backend is reachable, then try again.');
      },
    });
  }

  private pick(f: File): void {
    if (!ACCEPTED.includes(f.type)) {
      this.error.set('Unsupported format. Use a JPG, PNG or WebP photo.');
      return;
    }
    if (f.size > MAX_BYTES) {
      this.error.set('That photo is over 10 MB. Compress it or pick a smaller one.');
      return;
    }
    this.error.set(null);
    this.clear();
    this.file.set(f);
    this.preview.set(URL.createObjectURL(f));
  }
}
