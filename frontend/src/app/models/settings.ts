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

// Mirrors GET /api/settings/password: when the password was last set or changed; never the password.
export interface PasswordInfo {
  changed_at: string | null;
}

// Mirrors GET /api/settings/recovery. The code itself is never part of it; it comes once, from turning the code on.
export interface RecoveryState {
  on: boolean;
  created_at: string | null;
}
