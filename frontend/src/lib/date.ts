/** Dates travel and are stored as ISO "YYYY-MM-DD"; these are the ways a
 * community can choose to see and type them. */
export const DATE_FORMATS = ['YYYY-MM-DD', 'DD/MM/YYYY', 'MM/DD/YYYY', 'DD.MM.YYYY'] as const;
export type DateFormat = (typeof DATE_FORMATS)[number];

const SEPARATORS = '[./\\-\\s]+';
const PATTERNS = {
  YYYY: '(?<y>(?:19|20)\\d{2})',
  MM: '(?<m>0?[1-9]|1[0-2])',
  DD: '(?<d>0?[1-9]|[12]\\d|3[01])',
};

function layout(format: DateFormat) {
  const separator = format.replace(/[YMD]/g, '')[0];
  return { separator, parts: format.split(separator) as (keyof typeof PATTERNS)[] };
}

/** A calendar day (local time) as ISO "YYYY-MM-DD". */
export function toDateString(d: Date): string {
  const y = String(d.getFullYear()).padStart(4, '0');
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

/** The inverse: ISO "YYYY-MM-DD" as that day's local midnight. */
export function fromDateString(iso: string | null | undefined): Date | null {
  return iso ? new Date(`${iso}T00:00:00`) : null;
}

/** Show an ISO "YYYY-MM-DD" in the community's format. */
export function formatDate(iso: string, format: DateFormat): string {
  const [y, m, d] = iso.slice(0, 10).split('-');
  return format.replace('YYYY', y).replace('MM', m).replace('DD', d);
}

/** Read a typed date, or null if it isn't a real one in this format. Any
 * separator and missing leading zeros are fine, and so is ISO, which can't be
 * mistaken for anything else. The order of day and month is never guessed.
 * `shortYear` also takes a two-digit year, once typing has finished. */
export function parseDate(text: string, format: DateFormat, shortYear = false): Date | null {
  const s = text.normalize('NFKC').trim();
  const pattern = (parts: (keyof typeof PATTERNS)[]) =>
    new RegExp(`^${parts.map((p) => PATTERNS[p]).join(SEPARATORS)}$`);
  const { parts } = layout(format);
  let text4 = s;
  if (shortYear && parts[2] === 'YYYY') {
    text4 = s.replace(/^(\d{1,2}[./\-\s]+\d{1,2}[./\-\s]+)(\d{2})$/, (_, rest: string, yy: string) =>
      `${rest}${Number(yy) < 70 ? 20 : 19}${yy}`,
    );
  }
  const g = (pattern(parts).exec(text4) ?? pattern(['YYYY', 'MM', 'DD']).exec(s))?.groups;
  if (!g) return null;
  const date = new Date(Number(g.y), Number(g.m) - 1, Number(g.d));
  // 31 February rolls over into March; that isn't what was typed.
  return date.getMonth() === Number(g.m) - 1 ? date : null;
}

/** Put the separators in while someone types only digits: 05112026 becomes
 * 05/11/2026. Leaves alone anything that isn't digits and separators. */
export function maskDate(text: string, format: DateFormat): string {
  const s = text.normalize('NFKC');
  const { separator, parts } = layout(format);
  if (!/^[\d./\-\s]*$/.test(s)) return text;
  if (parts[0] !== 'YYYY' && /^\d{4}[./-]/.test(s)) return text; // a pasted ISO date
  const groups = [''];
  for (const ch of s.trimStart()) {
    const i = groups.length - 1;
    if (/\d/.test(ch)) {
      if (i < 2 && groups[i].length === parts[i].length) groups.push(ch);
      else groups[i] += ch;
    } else if (i < 2 && groups[i]) {
      groups.push('');
    }
  }
  const last = groups.length - 1;
  if (last < 2 && groups[last].length === parts[last].length) groups.push('');
  return groups.join(separator);
}
