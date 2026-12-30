import { Autocomplete, type AutocompleteProps, type ComboboxItem } from '@mantine/core';
import { parseTime } from '../lib/time';

const HALF_HOURS = Array.from(
  { length: 48 },
  (_, i) => `${String(Math.floor(i / 2)).padStart(2, '0')}:${i % 2 ? '30' : '00'}`,
);

/** Before anything is typed (or once a time is complete) offer the daytime
 * hours; while typing, offer the half hours that match so far. */
function suggest(search: string): string[] {
  const typed = search.trim();
  if (!typed || /^\d{2}:\d{2}$/.test(typed)) {
    return HALF_HOURS.filter((v) => v >= '07:00' && v <= '21:30');
  }
  const parsed = parseTime(typed);
  return HALF_HOURS.filter(
    (v) => v === parsed || v.startsWith(typed) || v.replace(/^0/, '').startsWith(typed),
  );
}

interface TimeFieldProps extends Omit<AutocompleteProps, 'data' | 'filter' | 'value' | 'onChange'> {
  value?: string;
  onChange?: (value: string) => void;
}

/** A 24-hour time field that looks the same everywhere. The browser's own
 * `<input type="time">` picks 12- or 24-hour by its own rules, which Safari and
 * Firefox get wrong for many locales, and a page can't override it (#90).
 *
 * `value` is the text as typed until the field loses focus, when it is tidied
 * to "HH:MM"; run it through `parseTime` before validating or saving. */
export function TimeField({ value = '', onChange, onBlur, ...props }: TimeFieldProps) {
  return (
    <Autocomplete
      placeholder="HH:MM"
      autoComplete="off"
      maxDropdownHeight={220}
      {...props}
      data={HALF_HOURS}
      filter={({ options, search }) => {
        const shown = new Set(suggest(search));
        return (options as ComboboxItem[]).filter((o) => shown.has(o.value));
      }}
      value={value}
      onChange={onChange}
      onBlur={(event) => {
        const tidy = parseTime(value);
        if (tidy && tidy !== value) onChange?.(tidy);
        onBlur?.(event);
      }}
    />
  );
}
