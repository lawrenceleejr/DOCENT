export type TimeFormat = '24h' | '12h';
export type HalfDay = 'AM' | 'PM';

/** Read a typed time of day as 24-hour "HH:MM", or null if it isn't one.
 *
 * Accepts the ways people write times: 14:30, 14.30, 14h30, 1430, 9, and
 * 2:30 pm / 2pm. `half` is what a 12-hour time means when it doesn't say:
 * leave it out to read such times on the 24-hour clock. */
export function parseTime(text: string, half?: HalfDay | 'daytime'): string | null {
  const s = text
    .normalize('NFKC') // full-width digits and colons from Chinese keyboards
    .toLowerCase()
    .replace(/\s+/g, '')
    .replace(/([ap])\.m\.?$/, '$1m');
  const m = /^(\d{1,2})(?:[:.h]?(\d{2})|h)?(am|pm)?$/.exec(s);
  if (!m) return null;
  let hour = Number(m[1]);
  const minute = Number(m[2] ?? 0);
  if (m[3] && (hour < 1 || hour > 12)) return null;
  if (m[3] || (half && hour >= 1 && hour <= 12)) {
    const meant =
      m[3]?.toUpperCase() ?? (half === 'daytime' ? (hour >= 7 && hour <= 11 ? 'AM' : 'PM') : half);
    hour = (hour % 12) + (meant === 'PM' ? 12 : 0);
  }
  if (hour > 23 || minute > 59) return null;
  return `${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}`;
}

export function halfDay(value: string): HalfDay {
  return Number(value.slice(0, 2)) < 12 ? 'AM' : 'PM';
}

/** A stored "HH:MM" on the 12-hour clock, without its AM/PM. */
export function clock12(value: string): string {
  return `${Number(value.slice(0, 2)) % 12 || 12}:${value.slice(3, 5)}`;
}

/** Show a stored "HH:MM" or "HH:MM:SS" in the reader's format. */
export function formatTime(value: string, format: TimeFormat): string {
  return format === '12h' ? `${clock12(value)} ${halfDay(value)}` : value.slice(0, 5);
}
