import { formatInr } from '../../shared/inr';

// Summary figures drop ".00" on a whole-rupee amount; the paise are never rounded. Tables keep formatInr.
export const whole = (paise: number | null): string => formatInr(paise, { whole: true });
