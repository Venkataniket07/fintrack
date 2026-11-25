import { Job, JobCounts, JobDetail, JobList, Schedule } from '../models/jobs';

export const job = (id: number, over: Partial<Job> = {}): Job => ({
  id,
  job_type: 'import.after',
  kind: 'After an import',
  title: `Steps after import ${id}`,
  state: 'succeeded',
  attempts: 1,
  max_attempts: 3,
  run_after: '2026-11-25T06:10:00.000000+00:00',
  created_at: '2026-11-25T06:10:00.000000+00:00',
  started_at: '2026-11-25T06:10:01.000000+00:00',
  finished_at: '2026-11-25T06:10:05.000000+00:00',
  last_error: null,
  cancel_requested: false,
  progress: null,
  cancellable: false,
  retryable: false,
  ...over,
});

export const counts = (over: Partial<JobCounts> = {}): JobCounts => ({
  all: 0,
  queued: 0,
  running: 0,
  succeeded: 0,
  cancelled: 0,
  dead: 0,
  ...over,
});

export const list = (jobs: Job[], over: Partial<JobList> = {}): JobList => {
  const c = counts({ all: jobs.length });
  for (const j of jobs) c[j.state] += 1;
  return { counts: c, jobs, running: true, ...over };
};

export const detail = (j: Job, texts: string[] = ['Added', 'Started, try 1']): JobDetail => ({
  job: j,
  events: texts.map((text, i) => ({
    at: `2026-11-25T06:10:0${i}.000000+00:00`,
    event: text.toLowerCase(),
    text,
    to_state: j.state,
    attempt: 1,
  })),
});

export const schedule = (id: number, over: Partial<Schedule> = {}): Schedule => ({
  id,
  name: 'jobs.prune',
  title: 'Housekeeping',
  about: 'Removes finished jobs older than 30 days',
  job_type: 'jobs.prune',
  kind: 'daily_at',
  interval_seconds: null,
  daily_at: '03:30',
  catch_up: 'run_once',
  enabled: true,
  next_run_at: '2026-11-26T03:30:00.000000+00:00',
  last_run_at: null,
  ...over,
});
