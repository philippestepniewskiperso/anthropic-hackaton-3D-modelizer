import { ApplicationConfig, inject, provideBrowserGlobalErrorListeners } from '@angular/core';
import { provideHttpClient } from '@angular/common/http';
import { provideRouter, withComponentInputBinding } from '@angular/router';
import { environment } from '../environments/environment';
import { HttpJobService } from './core/http-job.service';
import { JobService } from './core/job.service';
import { MockJobService } from './core/mock-job.service';
import { routes } from './app.routes';

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    provideRouter(routes, withComponentInputBinding()),
    provideHttpClient(),
    HttpJobService,
    {
      provide: JobService,
      useFactory: () => (environment.useMock ? new MockJobService() : inject(HttpJobService)),
    },
  ],
};
