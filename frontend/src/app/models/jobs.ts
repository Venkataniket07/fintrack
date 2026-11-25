export type JobState = 'queued' | 'running' | 'succeeded' | 'cancelled' | 'dead';

export interface JobProgress {
  done: number;
  total: number | null; // null when it is not known
  unit: string;
}

export interface Job {
  id: number;
  job_type: string;
  kind: string; // the job type in words
  title: string; // what this one is for; the payload itself is never shown
  state: JobState;
  attempts: number;
  max_attempts: number;
  run_after: string; // a waiting job that failed is not due before this
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  last_error: string | null; // the kind of failure, never its text
  cancel_requested: boolean;
  progress: JobProgress | null;
  cancellable: boolean;
  retryable: boolean; // false for a rules job: its run is resumed on the Rules page
}

export interface JobEvent {
  at: string;
  event: string;
  text: string;
  to_state: JobState;
  attempt: number;
}

export type JobCounts = Record<JobState | 'all', number>;

export interface JobList {
  counts: JobCounts; // not cut by the filters
  jobs: Job[]; // newest first
  running: boolean; // whether the app is running job workers
}

export interface JobDetail {
  job: Job;
  events: JobEvent[];
}

export interface Schedule {
  id: number;
  name: string;
  title: string;
  about: string;
  job_type: string;
  kind: 'interval' | 'daily_at';
  interval_seconds: number | null;
  daily_at: string | null; // HH:MM, UTC
  catch_up: 'skip' | 'run_once' | 'run_bounded';
  enabled: boolean;
  next_run_at: string;
  last_run_at: string | null;
}
