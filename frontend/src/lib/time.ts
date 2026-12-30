/** Read a typed time of day as 24-hour "HH:MM", or null if it isn't one.
 *
 * Accepts the ways people write times: 14:30, 14.30, 14h30, 1430, 9, and
 * 2:30 pm / 2pm. Without am/pm the time is always taken as 24-hour. */
export function parseTime(text: string): string | null {
  const s = text
    .normalize('NFKC') // full-width digits and colons from Chinese keyboards
    .toLowerCase()
    .replace(/\s+/g, '')
    .replace(/([ap])\.m\.?$/, '$1m');
  const m = /^(\d{1,2})(?:[:.h]?(\d{2})|h)?(?:([ap])m)?$/.exec(s);
  if (!m) return null;
  let hour = Number(m[1]);
  const minute = Number(m[2] ?? 0);
  if (m[3]) {
    if (hour < 1 || hour > 12) return null;
    hour = (hour % 12) + (m[3] === 'p' ? 12 : 0);
  }
  if (hour > 23 || minute > 59) return null;
  return `${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}`;
}
