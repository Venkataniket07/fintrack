import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, map } from 'rxjs';
import { Job, JobDetail, JobList, JobState, Schedule } from './models/jobs';

// The job queue as the Jobs page reads it, and the three things a person can do to it.
@Injectable({ providedIn: 'root' })
export class JobsService {
  private readonly http = inject(HttpClient);

  list(state: JobState | null, kind: string | null): Observable<JobList> {
    let params = new HttpParams();
    if (state) params = params.set('state', state);
    if (kind) params = params.set('kind', kind);
    return this.http.get<JobList>('/api/jobs', { params });
  }

  detail(id: number): Observable<JobDetail> {
    return this.http.get<JobDetail>(`/api/jobs/${id}`);
  }

  cancel(id: number): Observable<JobDetail> {
    return this.http.post<JobDetail>(`/api/jobs/${id}/cancel`, null);
  }

  retry(id: number): Observable<JobDetail> {
    return this.http.post<JobDetail>(`/api/jobs/${id}/retry`, null);
  }

  schedules(): Observable<Schedule[]> {
    return this.http
      .get<{ schedules: Schedule[] }>('/api/jobs/schedules')
      .pipe(map((r) => r.schedules));
  }

  setSchedule(id: number, enabled: boolean): Observable<Schedule> {
    return this.http.put<Schedule>(`/api/jobs/schedules/${id}`, { enabled });
  }
}

export type { Job };
