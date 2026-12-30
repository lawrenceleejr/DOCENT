import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { api } from '../api/client';
import type { AuthConfig } from '../api/types';
import { useAuth } from '../auth/AuthContext';
import { formatDate, toDateString, type DateFormat } from './date';
import { formatTime, type TimeFormat } from './time';

/** How to show dates and times here: the community's date format, and the
 * member's own clock or else the community's (#90). */
export function useDateTimeFormat() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const { data: config } = useQuery({
    queryKey: ['auth', 'config'],
    queryFn: () => api.get<AuthConfig>('/api/auth/config'),
    staleTime: 5 * 60 * 1000,
  });
  const dateFormat: DateFormat = config?.date_format ?? 'YYYY-MM-DD';
  const communityTimeFormat: TimeFormat = config?.time_format ?? '24h';
  const timeFormat = user?.time_format ?? communityTimeFormat;

  const date = (iso: string) => formatDate(iso, dateFormat);
  const time = (value: string) => formatTime(value, timeFormat);
  return {
    dateFormat,
    timeFormat,
    communityTimeFormat,
    /** A calendar day, ISO "YYYY-MM-DD". */
    date,
    /** A stored time of day, "HH:MM" or "HH:MM:SS". */
    time,
    /** A timestamp, as the reader's local date. */
    localDate: (value: string | Date) => date(toDateString(new Date(value))),
    /** A timestamp, as the reader's local date and time. */
    dateTime: (value: string | Date) => {
      const d = new Date(value);
      const clock = `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
      return `${date(toDateString(d))} ${time(clock)}`;
    },
    /** The date format spelled out in the reader's language, e.g. JJ/MM/AAAA. */
    dateHint: (format: DateFormat = dateFormat) =>
      format
        .replace(/Y/g, t('dateFormat.yearLetter'))
        .replace(/D/g, t('dateFormat.dayLetter')),
  };
}
