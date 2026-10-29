// Mirrors GET /api/settings/session. The ranges come with the values, so the page holds no numbers of its own.
export interface SessionLimits {
  idle_seconds: number;
  max_seconds: number;
  idle_min: number;
  idle_max: number;
  max_min: number;
  max_max: number;
  idle_default: number;
  max_default: number;
}
