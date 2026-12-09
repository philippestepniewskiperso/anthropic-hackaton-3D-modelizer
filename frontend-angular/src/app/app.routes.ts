import { Routes } from '@angular/router';
import { Upload } from './features/upload/upload';

export const routes: Routes = [
  { path: '', component: Upload, title: 'Photo → 3D' },
  {
    path: 'jobs/:id',
    loadComponent: () => import('./features/job/job-page').then((m) => m.JobPage),
    title: 'Generating · Photo → 3D',
  },
  { path: '**', redirectTo: '' },
];
