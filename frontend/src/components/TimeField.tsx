import { Autocomplete, SegmentedControl, type AutocompleteProps } from '@mantine/core';
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { clock12, formatTime, halfDay, parseTime, type HalfDay, type TimeFormat } from '../lib/time';
import { useDateTimeFormat } from '../lib/useDateTimeFormat';

const HALF_HOURS = Array.from(
  { length: 48 },
  (_, i) => `${String(Math.floor(i / 2)).padStart(2, '0')}:${i % 2 ? '30' : '00'}`,
);
const DAYTIME = HALF_HOURS.filter((time) => time >= '07:00' && time <= '21:30');
const DAYTIME_FIRST = [...DAYTIME, ...HALF_HOURS.filter((time) => !DAYTIME.includes(time))];

/** The half hours that match what has been typed so far, daytime first. */
function matching(text: string, parsed: string | null, format: TimeFormat): string[] {
  const typed = text.toLowerCase().replace(/\s+/g, '');
  return DAYTIME_FIRST.filter((time) => {
    const label = formatTime(time, format).toLowerCase().replace(' ', '');
    return (
      time === parsed || label.startsWith(typed) || label.replace(/^0/, '').startsWith(typed)
    );
  });
}

interface TimeFieldProps extends Omit<AutocompleteProps, 'data' | 'filter' | 'value' | 'onChange'> {
  value?: string;
  onChange?: (value: string) => void;
}

/** A time field DOCENT draws itself, in the reader's chosen clock. The
 * browser's own `<input type="time">` picks 12- or 24-hour by its own rules,
 * which Safari and Firefox get wrong for many locales, and a page can't
 * override it (#90).
 *
 * On the 12-hour clock an AM/PM switch sits inside the field and always shows
 * which one the time is, including while it is being typed.
 *
 * `value` is always 24-hour "HH:MM", whatever is on screen. Text that isn't a
 * time is passed through as typed, for the form's validation to reject. */
export function TimeField({ value = '', onChange, onFocus, onBlur, error, ...props }: TimeFieldProps) {
  const { t } = useTranslation();
  const { timeFormat: format } = useDateTimeFormat();
  const is12h = format === '12h';
  // What is being typed; null when not editing, so the tidy value shows.
  const [draft, setDraft] = useState<string | null>(null);
  // The AM/PM the person settled on, for times typed without one. Until they
  // do, a bare time means the daytime one: 7-11 AM, 12-6 PM.
  const [half, setHalf] = useState<HalfDay | null>(null);
  const picking = useRef(false);

  const isTime = parseTime(value) === value;
  const parse = (text: string) => parseTime(text, is12h ? (half ?? 'daytime') : undefined);
  const tidy = isTime ? (is12h ? clock12(value) : value) : value;
  const options = draft?.trim() ? matching(draft, parse(draft), format) : DAYTIME;

  return (
    <Autocomplete
      placeholder={is12h ? 'H:MM' : 'HH:MM'}
      autoComplete="off"
      maxDropdownHeight={220}
      rightSectionWidth={is12h ? 72 : undefined}
      rightSectionPointerEvents="all"
      rightSection={
        is12h && (
          <SegmentedControl
            size="xs"
            bg="transparent"
            color="var(--mantine-primary-color-filled)"
            aria-label={t('timeFormat.amPm')}
            data={['AM', 'PM']}
            value={isTime ? halfDay(value) : (half ?? '')}
            onChange={(next) => {
              setHalf(next as HalfDay);
              setDraft(null);
              if (isTime) onChange?.(parseTime(`${clock12(value)} ${next}`)!);
            }}
          />
        )
      }
      {...props}
      error={
        value && !isTime && draft === null
          ? t('timeFormat.invalid', { example: formatTime('14:30', format) })
          : error
      }
      data={options.map((time) => formatTime(time, format))}
      filter={({ options: all }) => all}
      value={draft ?? tidy}
      onChange={(text) => {
        // A time picked from the list is finished; typed text may not be.
        setDraft(picking.current ? null : text);
        picking.current = false;
        if (!text.trim()) setHalf(null);
        onChange?.(parse(text) ?? text.trim());
      }}
      onOptionSubmit={() => {
        picking.current = true;
        setHalf(null);
      }}
      onFocus={(event) => {
        // Keep an evening or early time's AM/PM when its digits are edited.
        if (isTime && halfDay(value) !== halfDay(parseTime(clock12(value), 'daytime')!)) {
          setHalf(halfDay(value));
        }
        onFocus?.(event);
      }}
      onBlur={(event) => {
        setDraft(null);
        onBlur?.(event);
      }}
    />
  );
}
