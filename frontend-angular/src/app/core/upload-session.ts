import { Injectable, signal } from '@angular/core';

/** Keeps the uploaded photo preview so the job page can show it. */
@Injectable({ providedIn: 'root' })
export class UploadSession {
  readonly sourcePreview = signal<string | null>(null);
  readonly sourceName = signal<string | null>(null);

  set(file: File, previewUrl: string): void {
    const previous = this.sourcePreview();
    if (previous && previous !== previewUrl) URL.revokeObjectURL(previous);
    this.sourcePreview.set(previewUrl);
    this.sourceName.set(file.name);
  }
}
