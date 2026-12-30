import { CloseButton, Popover, Text, TextInput, type TextInputProps } from '@mantine/core';
import { DatePicker } from '@mantine/dates';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { formatDate, maskDate, parseDate, toDateString } from '../lib/date';
import { useDateTimeFormat } from '../lib/useDateTimeFormat';

interface DateFieldProps extends Omit<TextInputProps, 'value' | 'defaultValue' | 'onChange'> {
  value?: Date | null;
  onChange?: (value: Date | null) => void;
  clearable?: boolean;
  /** Spell the expected format out in the label too, for fields that start
   * filled in and so never show their placeholder. */
  formatInLabel?: boolean;
}

/** A date field in the community's format, with a calendar. Digits get their
 * separators as they are typed. Text that isn't a real date in that format
 * stays on screen with an error and counts as no date, where Mantine's
 * DateInput would guess one (5/11 as May 11, "5 nov" as 2001) or put the old
 * one back. */
export function DateField({
  value = null,
  onChange,
  clearable = false,
  formatInLabel = false,
  label,
  error,
  disabled,
  ...props
}: DateFieldProps) {
  const { t } = useTranslation();
  const { dateFormat, dateHint } = useDateTimeFormat();
  const [opened, setOpened] = useState(false);
  // What is being typed; null when not editing, so the tidy value shows.
  const [draft, setDraft] = useState<string | null>(null);
  const [rejected, setRejected] = useState(false);
  const [month, setMonth] = useState<Date | null>(null);

  const iso = value && toDateString(value);
  const shown = draft ?? (iso ? formatDate(iso, dateFormat) : '');

  const emit = (next: Date | null) => {
    if ((next && toDateString(next)) !== iso) onChange?.(next);
    if (next) setMonth(next);
  };
  const settle = (next: Date | null) => {
    emit(next);
    setDraft(null);
    setRejected(false);
  };
  const finish = () => {
    setOpened(false);
    if (draft === null) return;
    const parsed = parseDate(draft, dateFormat, true);
    if (parsed || !draft.trim()) settle(parsed);
    else setRejected(true);
  };

  return (
    <Popover
      opened={opened && !disabled}
      position="bottom-start"
      trapFocus={false}
      withRoles={false}
      withinPortal
    >
      <Popover.Target>
        <TextInput
          autoComplete="off"
          inputMode="numeric"
          placeholder={dateHint()}
          rightSection={
            clearable && shown && !disabled ? (
              <CloseButton
                size="sm"
                variant="transparent"
                aria-label={t('common.clear')}
                tabIndex={-1}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => {
                  settle(null);
                  setOpened(false);
                }}
              />
            ) : undefined
          }
          {...props}
          label={
            formatInLabel && label ? (
              <>
                {label}{' '}
                <Text span inherit c="dimmed" fw={400}>
                  ({dateHint()})
                </Text>
              </>
            ) : (
              label
            )
          }
          error={
            rejected
              ? t('dateFormat.invalid', {
                  format: dateHint(),
                  example: formatDate('2026-12-31', dateFormat),
                })
              : error
          }
          disabled={disabled}
          // Inside a dialog, Escape closes just the calendar, not the dialog too.
          data-mantine-stop-propagation={opened || undefined}
          value={shown}
          onChange={(event) => {
            const { value: text, selectionStart } = event.currentTarget;
            // Only when adding at the end: not while deleting or editing inside.
            const adding = text.length > shown.length && selectionStart === text.length;
            const next = adding ? maskDate(text, dateFormat) : text;
            setDraft(next);
            setRejected(false);
            setOpened(true);
            emit(parseDate(next, dateFormat));
          }}
          onFocus={() => setOpened(true)}
          onClick={() => setOpened(true)}
          onBlur={finish}
          onKeyDown={(event) => {
            if (event.key === 'Escape') setOpened(false);
            if (event.key === 'Enter') finish();
          }}
        />
      </Popover.Target>
      <Popover.Dropdown onMouseDown={(event) => event.preventDefault()}>
        <DatePicker
          value={value}
          date={month ?? value ?? new Date()}
          onDateChange={setMonth}
          onChange={(day) => {
            if (day) settle(day);
            setOpened(false);
          }}
        />
      </Popover.Dropdown>
    </Popover>
  );
}
